#!/usr/bin/env python3
"""word_check.py: is a word cut short, or cut into, where two pieces of an edit meet?

    python3 word_check.py <plan.json> [--json] [--no-listen]        exit 3 when a join is CONFIRMED cut short

Found December 17 2026 on a real testimonial: the piece ended on "creating" at the time the transcript gave for the end
of the word. The speaker went straight on ("creating and just thinking"), the transcript's word end sat on the stop
inside the word, and the render said "create". It took the owner four notes to get the word back.

No single measurement settles this, so several are taken and kept apart:

  speech runs on   there is voice within 80 ms after the cut (before it, for a piece's start). On its own this means
                   nothing: cutting between two words of a running sentence is ordinary editing.
  mid-sound        the cut lands while a sound is being held: not on a dip between syllables, and the next dip is 60 ms
                   or more away. That is heard as a chop.
  inside a word    the transcript's own times put the cut inside a word (and the cut is not on a dip).
  heard differs    the speech model listens to the sound up to the cut, and to the same sound with a little more of
                   it. If the last word it hears changes ("create" against "creating"), the cut changed the word.

  CONFIRMED  = the model hears the word cut short AND speech runs on;  or  mid-sound AND inside a word;
               or  heard differs AND mid-sound
  UNCERTAIN  = any one of heard differs, mid-sound, inside a word, without the above
  clean      = none (speech running on does not count)

A confirmed cut gets a suggested new time when one can be found: the first dip after the cut at which the model hears
the whole word. It is always LATER for a piece's end and EARLIER for a piece's start, so nothing that was kept is
removed. An uncertain cut is reported and never moved.

Pure Python (no numpy: an editing run's Python may not have it). The speech model is whisper-cli, the one the
transcript was made with; it is only run for joins where speech runs on, a handful of 3-second clips.
"""
import hashlib, json, math, os, re, struct, subprocess, sys, tempfile, wave

SR = 16000
RUNS_ON = 0.08          # voice this soon after the cut = the speaker was still talking
DIP_NEAR = (0.025, 0.05) # a cut this close before / after a dip counts as on the dip (a 50 ms start of a syllable is not heard)
HOLD = 0.06             # a cut this far or more before the next dip is in the middle of a sound
TAIL = 0.45             # how much more the model is given to hear what the word really was
REACH = 0.5             # how far a suggested time may move

NUMS = {w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}
NUMS.update({"thirty": "30", "forty": "40", "fifty": "50", "sixty": "60", "seventy": "70", "eighty": "80", "ninety": "90", "okay": "ok"})
def norm(w):
    """a word as it is compared: lower case, no punctuation, and "two" the same as "2" (the model writes either)"""
    x = re.sub(r"[^a-z0-9']", "", str(w).lower()); return NUMS.get(x, x)

def tokens(texts):
    """what the model wrote -> the words to compare. "two-minute" is heard as one word in one clip and as two in another,
    so hyphens always split; a bracketed remark ([BLANK_AUDIO], (music)) is not a word."""
    return [x for t in texts if not re.match(r"\s*[\[(]", t) for x in (norm(p) for p in re.split(r"[-\u2010-\u2015\s]+", t)) if x]

class Sound:
    """the source recording's sound: a tuple of 16 kHz samples (the engine has it loaded), or a 16 kHz mono wav read in parts"""
    def __init__(self, src):
        self.sm = src if isinstance(src, (tuple, list)) else None; self.f = None
        if self.sm is None:
            try:
                f = wave.open(src); ok = (f.getframerate(), f.getnchannels(), f.getsampwidth()) == (SR, 1, 2)
            except (wave.Error, EOFError): f, ok = None, False
            if ok: self.f = f
            else:                                                 # any other sound file (a cleaned-up mix a plan names): read whole, as the engine does
                raw = subprocess.run(["ffmpeg", "-v", "error", "-i", src, "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"], capture_output=True).stdout
                if not raw: raise ValueError(f"no sound could be read from {os.path.basename(str(src))}")
                self.sm = struct.unpack(f"<{len(raw) // 2}h", raw)
        self.n = len(self.sm) if self.sm is not None else self.f.getnframes()
    def get(self, a, b):
        i0, i1 = max(0, int(round(a * SR))), min(self.n, int(round(b * SR)))
        if i1 <= i0: return ()
        if self.sm is not None: return self.sm[i0:i1]
        self.f.setpos(i0); raw = self.f.readframes(i1 - i0); return struct.unpack(f"<{len(raw) // 2}h", raw)
    def levels(self, a, b, hop=0.01, win=0.02):
        """[(time at the middle of the window, dB)] every 10 ms"""
        x = self.get(a - win / 2, b + win / 2); t0 = max(0.0, a - win / 2); out = []; w, h = int(win * SR), int(hop * SR); i = 0
        while i + w <= len(x):
            seg = x[i:i + w]; e = sum(v * v for v in seg) / w
            out.append((t0 + (i + w / 2) / SR, 20 * math.log10(max(1e-6, math.sqrt(e) / 32768)))); i += h
        return out

def sounding_level(S, t):
    """the level above which this stretch of the recording counts as voice: relative to how loud the speech around it is, and to the take's own floor"""
    lv = sorted(d for _, d in S.levels(max(0, t - 4), t + 4, hop=0.02))
    if not lv: return -40.0
    loud, floor = lv[int(len(lv) * 0.9)], max(-80.0, lv[int(len(lv) * 0.1)])
    return max(loud - 22.0, floor + 10.0)

def dips(lv, thr):
    """times where the level dips between two sounds (a local low with 2.5 dB of rise on both sides within 120 ms), and where sound stops"""
    if len(lv) < 5: return []
    d = [x[1] for x in lv]; s = [sum(d[max(0, i - 1):i + 2]) / len(d[max(0, i - 1):i + 2]) for i in range(len(d))]; out = []
    for i in range(1, len(s) - 1):
        if s[i] <= min(s[max(0, i - 3):i + 4]) and max(s[max(0, i - 12):i] or [s[i]]) - s[i] >= 2.5 and max(s[i + 1:i + 13] or [s[i]]) - s[i] >= 2.5: out.append(lv[i][0])
        elif s[i] < thr <= s[i - 1] and all(v < thr for v in s[i:i + 4]): out.append(lv[i][0])           # sound stops
        elif s[i - 1] < thr <= s[i] and all(v < thr for v in s[max(0, i - 4):i]): out.append(lv[i - 1][0])  # sound starts (the dip is the quiet before it)
    merged = []
    for t in out:
        if not merged or t - merged[-1] > 0.03: merged.append(t)
    return merged

class Ear:
    """the speech model on a short clip -> the words it hears. Answers are kept, so the same clip is never heard twice."""
    def __init__(self, model=None, cache_dir=None):
        self.model = model or find_model(); self.cache_dir = cache_dir; self.mem = {}; self.calls = 0
        if cache_dir: os.makedirs(cache_dir, exist_ok=True)
    def words(self, samples):
        if not self.model: return None
        raw = struct.pack(f"<{len(samples)}h", *samples); key = hashlib.sha1(raw + os.path.basename(self.model).encode()).hexdigest()[:20]
        if key in self.mem: return self.mem[key]
        cf = os.path.join(self.cache_dir, key + ".json") if self.cache_dir else None
        if cf and os.path.exists(cf):
            try: self.mem[key] = json.load(open(cf)); return self.mem[key]
            except ValueError: pass
        with tempfile.TemporaryDirectory(prefix="wordcheck-") as d:
            p = os.path.join(d, "c.wav"); w = wave.open(p, "wb"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
            pad = b"\0\0" * int(0.25 * SR); w.writeframes(pad + raw + pad); w.close()
            r = subprocess.run(["whisper-cli", "-m", self.model, "-f", p, "-l", "en", "-ml", "1", "-sow", "-oj", "-of", os.path.join(d, "o")], capture_output=True, text=True)
            self.calls += 1
            try: segs = json.load(open(os.path.join(d, "o.json")))["transcription"]
            except (OSError, ValueError, KeyError): return None
        out = tokens(s.get("text", "") for s in segs)
        self.mem[key] = out
        if cf: json.dump(out, open(cf, "w"))
        return out

def find_model():
    try:
        here = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, here)
        from skillconfig import CFG
        m = CFG.get("whisper_model") or ""; md = CFG.get("whisper_model_dir") or os.path.expanduser("~/.whisper")
    except Exception: m, md = "", os.path.expanduser("~/.whisper")
    for c in [m] + [os.path.join(md, f"ggml-{n}.en.bin") for n in ("small", "medium", "base")]:
        if c and os.path.isfile(c): return c
    return None

def check_cut(S, words, t, side="out", ear=None, limit=None, other=None):
    """one cut, at source time t. side "out" = a piece ends here, "in" = a piece starts here.
    other = where the piece on the far side of the join begins (for an end) or ends (for a start), in the recording: the
    model hears the join as it will play. limit = the furthest a suggestion may go. -> the signals, a verdict and maybe "suggest"."""
    fwd = side == "out"; sg = 1 if fwd else -1
    thr = sounding_level(S, t); lv = S.levels(t - 0.7, t + 0.7)
    near = lambda a, b: [d for tt, d in lv if a <= tt <= b]
    beyond = near(t + 0.005, t + RUNS_ON) if fwd else near(t - RUNS_ON, t - 0.005)            # the side that was cut away
    runs_on = bool(beyond) and max(beyond) > thr
    kept = near(t - 0.03, t) if fwd else near(t, t + 0.03); at_level = max(kept) if kept else -99.0
    dd = dips(lv, thr)
    before, after = (DIP_NEAR if fwd else DIP_NEAR[::-1])
    on_dip = any(-after <= (t - x) <= before for x in dd) if fwd else any(-before <= (x - t) <= after for x in dd)
    on_dip = on_dip or any(t - before <= x <= t + after for x in dd)
    nxt = [x for x in dd if (x - t) * sg > DIP_NEAR[1]]; next_dip = (min(nxt) if fwd else max(nxt)) if nxt else None
    mid = runs_on and at_level > thr and not on_dip and (next_dip is None or abs(next_dip - t) >= HOLD)
    inside = None
    for w in words:
        if w["start"] + 0.03 < t < w["end"] - 0.03: inside = w; break
    inside_word = bool(inside) and not on_dip
    kept_words = [w for w in words if (w["start"] <= t - 0.06 if fwd else w["end"] >= t + 0.06)]
    last = (kept_words[-1] if fwd else kept_words[0]) if kept_words else None                  # the last word meant to be heard (the first, for a start)
    R = {"t": round(t, 3), "side": side, "speech_runs_on": runs_on, "mid_sound": mid, "inside_word": inside_word, "heard_differs": False, "level_db": round(at_level, 1),
         "sounding_above_db": round(thr, 1), "next_dip": round(next_dip, 3) if next_dip is not None else None, "word": last["w"].strip() if last else None, "kind": None, "heard": None, "heard_with_more": None}
    # ---- the model listens, only where the speaker was still talking. It hears the join the way the render will play it:
    #      the kept sound up to the cut, then straight into the piece that follows (trailing silence is not the same test:
    #      given "crea-" and then nothing, the model fills the word in from the sentence; given "crea-" and other speech it
    #      hears "create"). Two references: the same stretch of the recording with a little more of it (what was really
    #      said), and the following piece on its own (what it really starts with). A clean join is heard as the first
    #      running into the second. A word that belongs to neither is the cut's doing. The transcript's word times are
    #      not used here: they were what was wrong (the end of "creating" was stamped on the stop inside the word).
    if ear is not None and runs_on:
        if fwd:
            cand = [w["start"] for w in words if t - 3.6 <= w["start"] <= t - 1.5]; a = max(0, (cand[0] - 0.05) if cand else t - 3.0)
            far = tuple(S.get(other, other + 2.0)) if other is not None else ()
            join = lambda end: tuple(S.get(a, end)) + far
            B, N, J = ear.words(S.get(a, t + TAIL)), (ear.words(far) if far else []), ear.words(join(t))
        else:
            cand = [w["end"] for w in words if t + 1.5 <= w["end"] <= t + 3.6]; b = (cand[-1] + 0.05) if cand else t + 3.0
            far = tuple(S.get(max(0, other - 2.0), other)) if other is not None else ()
            join = lambda start: far + tuple(S.get(max(0, start), b))
            B, N, J = ear.words(S.get(max(0, t - TAIL), b)), (ear.words(far) if far else []), ear.words(join(t))
            if None not in (B, N, J): B, N, J = B[::-1], N[::-1], J[::-1]                       # compare from the kept end
        if B and J is not None and N is not None:
            R["heard"], R["heard_with_more"], R["next_piece_heard"] = (J if fwd else J[::-1]), (B if fwd else B[::-1]), (N if fwd else N[::-1])
            m = 0
            while m < len(J) and m < len(B) and J[m] == B[m]: m += 1
            rest = J[m:]; clean = (not rest and not N) or (bool(rest) and rest[0] in N[:2])     # the first word past what was said is how the following piece starts
            if m >= 1: R["word_at_cut"] = B[m - 1]; R["said_before_cut"] = B[max(0, m - 2):m]   # the last word heard whole on the kept side
            if m < 2 and len(B) > 3: R["listen_unclear"] = True                                # the hearings part at once: no evidence either way
            elif not clean and rest and N and not (len(rest) > 1 and rest[1] in N[:2]): R["listen_unclear"] = True   # the odd word is not the one AT the join: two hearings of the same sound disagreeing, not the cut
            elif not clean and rest:
                x = rest[0]; said = B[m] if m < len(B) else ""
                R["heard_differs"] = True; R["heard_word"] = x
                if said and x != said and (said.startswith(x[:3]) or x.startswith(said[:3])) and len(x) >= 2: R["kind"] = "cut short"; R["word"] = said; R["word_at_cut"] = said; R["said_before_cut"] = B[max(0, m - 1):m + 1]
                else: R["kind"] = "a sound that belongs to neither piece"
                if R["kind"] == "cut short":
                    cands = sorted({round(x2 + sg * 0.03, 3) for x2 in dd if 0.02 < (x2 - t) * sg <= REACH}, reverse=not fwd)
                    for c in cands:                                                            # the first dip beyond the cut that gives the word back
                        if limit is not None and (c - limit) * sg > 0: break
                        Jc = ear.words(join(c))
                        if Jc is None: break
                        Jc = Jc if fwd else Jc[::-1]
                        if Jc[:m + 1] == B[:m + 1] and (not N or (len(Jc) > m + 1 and Jc[m + 1] in N[:2])): R["suggest"] = c; break
            elif not clean and not rest and N: R["listen_unclear"] = True                      # the following piece was not heard at all
    if mid and inside_word and "suggest" not in R and next_dip is not None and abs(next_dip - t) <= REACH and (limit is None or (next_dip + sg * 0.03 - limit) * sg <= 0):
        R["suggest"] = round(next_dip + sg * 0.03, 3)                                          # held sound cut through: the next dip ends it
    # a word heard cut short, where the speaker was still talking; or two signs that do not come from the model at all;
    # or an odd sound at the join together with a cut in the middle of a held sound. One odd word alone stays uncertain.
    strong = (R["heard_differs"] and R["kind"] == "cut short" and runs_on) or (mid and inside_word) or (R["heard_differs"] and mid)
    weak = sum(1 for k in ("heard_differs", "mid_sound", "inside_word") if R[k])
    R["verdict"] = "confirmed" if strong else "uncertain" if weak else "clean"
    if R["verdict"] != "confirmed": R.pop("suggest", None)                                     # an uncertain cut is never moved
    return R

def say(R):
    """one plain line for a finding"""
    where = f"{'end' if R['side'] == 'out' else 'start'} of a piece at {R['t']:.2f}s"; word = R.get("word_at_cut") or R["word"]
    why = []
    if R["heard_differs"]:
        why.append(f"played as it will be cut, the model hears \"{R.get('heard_word')}\" where \"{R['word']}\" was said" if R["kind"] == "cut short" else f"played as it will be cut, the model hears \"{R.get('heard_word')}\", {R['kind']}")
    if R["mid_sound"]: why.append("the cut lands in the middle of a sound that is still being held")
    if R["inside_word"]: why.append("the transcript puts it inside a word")
    fix = f"; the sound is finished at {R['suggest']:.2f}s" if "suggest" in R else ""
    return f"{R['verdict'].upper()}: {where} (\"{word}\"): " + ", ".join(why) + fix

def joins_of(segs):
    """every place a piece ends or starts that is a real cut: [(index, side, time, limit, other)]"""
    out = []
    for i, s in enumerate(segs):
        if s.get("word_check", True) is False or s.get("src") or s.get("file"): continue       # a deliberate edge, or a piece that is not from the recording
        prev, nxt = (segs[i - 1] if i else None), (segs[i + 1] if i + 1 < len(segs) else None)
        if prev is None or abs(prev["out"] - s["in"]) > 0.002:
            out.append((i, "in", s["in"], prev["out"] if prev is not None and prev["out"] < s["in"] else None, prev["out"] if prev is not None else None))
        if nxt is None or abs(nxt["in"] - s["out"]) > 0.002:
            out.append((i, "out", s["out"], nxt["in"] if nxt is not None and nxt["in"] > s["out"] else None, nxt["in"] if nxt is not None else None))
    return out

def check(segs, words, sound, ear=None, say_line=None):
    """every cut of an edit -> {"findings": [...], "confirmed": n, "uncertain": n, "listened": n}"""
    S = sound if isinstance(sound, Sound) else Sound(sound); F = []
    for i, side, t, limit, other in joins_of(segs):
        R = check_cut(S, words, t, side, ear, limit, other); R["piece"] = i
        if R["verdict"] != "clean":
            F.append(R)
            if say_line: say_line(say(R))
    return {"findings": F, "confirmed": sum(1 for r in F if r["verdict"] == "confirmed"), "uncertain": sum(1 for r in F if r["verdict"] == "uncertain"), "cuts": len(joins_of(segs)), "listened": ear.calls if ear else 0}

def main():
    a = sys.argv[1:]
    if not a or a[0].startswith("-"): sys.exit(__doc__)
    P = json.load(open(a[0])); base = os.path.dirname(os.path.dirname(os.path.abspath(a[0])))
    absp = lambda p: p if os.path.isabs(p) else os.path.join(base, p)
    wp = absp(P.get("words", "work/words.json")); words = json.load(open(wp)); audio = absp(P.get("audio", os.path.join(os.path.dirname(wp), "audio.wav")))
    ear = None if "--no-listen" in a else Ear(cache_dir=os.path.join(os.path.dirname(wp), "cache", "wordcheck"))
    res = check(P["segments"], words, audio, ear, None if "--json" in a else print)
    if "--json" in a: print(json.dumps(res, indent=1))
    else: print(f"word check: {res['cuts']} cuts, {res['confirmed']} confirmed cut short, {res['uncertain']} uncertain" + (f" ({res['listened']} clips heard)" if res["listened"] else ""))
    sys.exit(3 if res["confirmed"] else 0)

if __name__ == "__main__":
    main()
