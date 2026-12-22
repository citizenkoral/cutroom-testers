#!/usr/bin/env python3
"""verify.py: the application establishes for itself whether a reported fault is gone (Phase 2.5, item D).

December 17 2026: a note about a clipped word was answered "fixed" four times and one about a blank frame twice.
December 18: the first version of this file accepted a measurement that had measured nothing, proof of the wrong kind,
proof from another file, and could not see the real fault at all (an empty split-screen panel is half a frame, so the
frame is not "one flat colour"). All of that was reproduced and is in tests/test_verify.py.

How it works now. Nothing here trusts what an editing run says or supplies:

  verify_note()   For a note that is being closed, the application measures the note's own moment in the version it was
                  written on (BEFORE) and the same moment, carried through the cuts, in the newest version (AFTER). Both
                  come from this edit's own versions; no file can be named from outside.

      fixed       the fault was measured before and is not measured after
      not_fixed   the fault is measured after (the note stays open, with what was measured)
      unchecked   the note reads like a fault, or the run said what should be heard, but nothing could be measured, or a
                  measurement could not be made (no decode, no speech model, moment not in the video). NEVER a pass.
      judgment    nothing measurable: a creative request. It closes as it always did; a person decides.

  The measurements, each answering ok True / False / None (None = could not be measured, with the reason):
      blank_regions()   the picture, or a band of it (two or more sixths, one above the other), goes flat for under half
                        a second with picture just before and just after. That is what an empty split-screen panel looks
                        like, measured without the plan. A fade, a wipe or a designed card is not that.
      frames_ok()       every frame of a span decoded, counted against the span, none one flat colour (strict: a span the
                        run itself names)
      word_findings()   the engine's word check for a version (its record, or run here on that version's own cuts)
      heard()           the speech model on the finished video close to a moment
      quiet()           a stretch with no sound at all

A person's own Done button is not touched by any of this, and neither is the second press to approve.
"""
import json, os, re, struct, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__)); SCRIPTS = os.path.join(os.path.dirname(HERE), "scripts")

CUT = re.compile(r"\b(cut(s|ting)?\s+(\S+\s+){0,4}?(off|short|out)\b|clipp(ed|ing|s)|chopp(ed|ing|y)|swallow(s|ed|ing)?|truncat\w+)", re.I)
SPOKEN = re.compile(r"\b(words?|syllables?|saying|says|said)\b|[\"“‘'][^\"”’']{2,40}[\"”’']", re.I)
FRAME = re.compile(r"\b((blank|black|empty|white)\s+(frame|screen|flash|panel|box|half|side)s?|flash(es)?\s+of\s+(black|white)|flicker\w*|glitch\w*|(frame|panel|screen|side|half)\s+(is|goes|went|flashes)\s+(blank|black|empty)|disappear\w*|vanish\w*)\b", re.I)
NAMED = re.compile(r"^\W*[\"'\u201c\u2018]?\w[\w'-]*[\"'\u201d\u2019]?\s+(is|gets|got|was|keeps\s+getting)\s+(being\s+)?(cut|clipped|chopped)\b", re.I)   # "creating is cut short!!"
SOUND = re.compile(r"\b(no\s+(sound|audio)|(sound|audio)\s+(drops?|cuts?\s+out|is\s+missing|disappears)|missing\s+(sound|audio)|goes\s+silent|silent\s+(gap|part))\b", re.I)

def measurable(text):
    """-> "word", "frame", "sound" or None: does the note READ like a fault that can be measured? This is only one of
    three ways a note comes to be measured (the others: a fault measured at its moment, and what the run says should be
    heard), because people do not word faults predictably ("i disappeared here", "didn't fix it")."""
    t = str(text or "")
    if t.startswith("Undo this change"): return None                              # the page's own undo note quotes the old one: the quoted words are not a fault to measure
    return "word" if (CUT.search(t) and (SPOKEN.search(t) or NAMED.search(t))) else "frame" if FRAME.search(t) else "sound" if SOUND.search(t) else None

def tc(t): return f"{int(t // 60)}:{t % 60:04.1f}"

# ---------------------------------------------------------------- the measurements
def info(video):
    """-> {"dur", "fps", "w", "h"} or None when the file is not a video that can be read"""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate:format=duration", "-of", "json", video], capture_output=True, text=True, timeout=60)
        j = json.loads(r.stdout); st = j["streams"][0]; n, d = st["r_frame_rate"].split("/"); fps = float(n) / float(d); dur = float(j["format"]["duration"])
        return {"dur": dur, "fps": fps, "w": int(st["width"]), "h": int(st["height"])} if fps > 0 and dur > 0 else None
    except Exception: return None

def _span(video, a, b):
    """the span as it can be measured -> (info, a, b, None) or (None, a, b, why not)"""
    i = info(video) if video and os.path.isfile(video) else None
    if not i: return None, a, b, "the video could not be read"
    try: a, b = float(a), float(b)
    except (TypeError, ValueError): return None, a, b, "the span is not two numbers"
    if not b > a: return None, a, b, "the span ends before it starts"
    if a < -0.001 or a >= i["dur"]: return None, a, b, f"the span starts outside the video (it is {i['dur']:.1f} s long)"
    return i, max(0.0, a), min(b, i["dur"]), None

BANDS = 6; FLAT = 6; SHORT = 0.5; PICTURE = 15        # six bands; a band is flat at a spread of 6 or less, and picture at 15 or more

def _bands(video, a, b):
    """every frame from a to b, in six bands top to bottom -> (ok, [(time, [spread of each band])]); spread = 90th minus 10th percentile of brightness"""
    with tempfile.TemporaryDirectory(prefix="verify-") as d:
        fc = f"[0:v]split={BANDS}" + "".join(f"[s{i}]" for i in range(BANDS)) + ";" + ";".join(
            f"[s{i}]crop=iw:floor(ih/{BANDS}):0:{i}*floor(ih/{BANDS}),signalstats,metadata=print:file={d}/b{i}.txt[o{i}]" for i in range(BANDS))
        cmd = ["ffmpeg", "-v", "error", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", video, "-filter_complex", fc]
        for i in range(BANDS): cmd += ["-map", f"[o{i}]", "-f", "null", "-"]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800); cols = []
        for i in range(BANDS):
            rows, t, lo = [], None, None
            try:
                with open(f"{d}/b{i}.txt") as f: lines = f.read().splitlines()
            except OSError: lines = []
            for line in lines:
                m = re.search(r"pts_time:([\d.]+)", line)
                if m: t = float(m.group(1)) + a; lo = None; continue
                m = re.search(r"signalstats\.YLOW=([\d.]+)", line)
                if m: lo = float(m.group(1)); continue
                m = re.search(r"signalstats\.YHIGH=([\d.]+)", line)
                if m and lo is not None and t is not None: rows.append((round(t, 3), float(m.group(1)) - lo)); lo = None
            cols.append(rows)
    n = min(len(c) for c in cols) if cols else 0
    return r.returncode == 0, [(cols[0][k][0], [cols[i][k][1] for i in range(BANDS)]) for k in range(n)]

def blank_regions(video, a, b):
    """-> {"ok", "blank": [{"at_s", "frames", "what"}], "frames_checked", "from", "to"}.
    ok False: a frame that is one flat colour, or a band of the picture that goes flat for under half a second.
    ok None: the span could not be measured in full (never counted as a pass)."""
    i, a, b, why = _span(video, a, b)
    if not i: return {"ok": None, "from": a, "to": b, "blank": [], "flat_stretches": [], "frames_checked": 0, "why": why}
    a0, b0 = max(0.0, a - 0.6), min(i["dur"], b + 0.6)                         # the frames either side say whether a flat band is a moment or a design
    decoded, rows = _bands(video, a0, b0); want = int((b0 - a0) * i["fps"])
    if not decoded or len(rows) < max(1, int(want * 0.9) - 1):
        return {"ok": None, "from": a, "to": b, "blank": [], "flat_stretches": [], "frames_checked": len(rows), "why": f"only {len(rows)} of about {want} frames could be read" if decoded else "the video could not be decoded"}
    # A fault is ABRUPT: the region is picture, then flat for a few frames, then picture again. A fade, a wipe or a card
    # sliding in goes flat by degrees and stays flat, and a designed card is flat for seconds (measured on a course lesson,
    # December 18 2026: every one of its 20 flags under a looser rule was a transition). So a run counts only when it is
    # short AND the frame before and the frame after both show picture in (all but one of) the bands that went flat.
    found, other = [], []; n = len(rows); short = max(1, int(SHORT * i["fps"])); inside = lambda t: a - 0.5 / i["fps"] <= t <= b
    flat = [[s <= FLAT for s in sp] for _, sp in rows]
    picture = lambda k, run: 0 <= k < n and sum(1 for bi in run if rows[k][1][bi] >= PICTURE) >= max(2, len(run) - 1)
    k = 0
    while k < n:
        on = [bi for bi in range(BANDS) if flat[k][bi]]
        run = [bi for bi in on if (bi - 1 in on or bi + 1 in on)]                # two or more bands, one above the other (all six = the whole frame)
        if not run: k += 1; continue
        j = k
        while j + 1 < n and all(flat[j + 1][bi] for bi in run): j += 1
        L = j - k + 1; at = rows[k][0]
        if inside(at) or (at < a and rows[j][0] >= a):
            what = "the whole frame" if len(run) == BANDS else f"{'the top' if run[0] == 0 else 'the bottom' if run[-1] == BANDS - 1 else 'a band'} of the picture ({len(run)} sixths)"
            if L <= short and picture(k - 1, run) and picture(j + 1, run): found.append({"at_s": at, "frames": L, "what": what + " goes flat", "bands": run})
            else: other.append({"at_s": at, "frames": L, "what": what + " is flat", "bands": run})     # flat, but not an abrupt moment: a design, a fade, or a fault that lasts
        k = j + 1
    return {"ok": not found, "from": a, "to": b, "blank": found, "flat_stretches": other, "frames_checked": sum(1 for t, _ in rows if inside(t)),
            "flat_frames": [t for (t, _), f in zip(rows, flat) if all(f) and inside(t)]}

def frames_ok(video, a, b):
    """-> {"ok", "from", "to", "flat": [times], "frames_checked"}: every frame from a to b was read, and none is one flat colour.
    A span that is reversed or outside the video, a file that cannot be decoded, or too few frames read answers ok None."""
    r = blank_regions(video, a, b)
    if r["ok"] is None: return {"ok": None, "from": r["from"], "to": r["to"], "flat": [], "frames_checked": r["frames_checked"], "why": r["why"]}
    return {"ok": not r["flat_frames"], "from": r["from"], "to": r["to"], "flat": r["flat_frames"], "frames_checked": r["frames_checked"]}

def _wc():
    if SCRIPTS not in sys.path: sys.path.insert(0, SCRIPTS)
    import word_check as WC
    return WC

def heard(video, t, words, span=2.0):
    """-> {"ok", "wanted", "heard", "at"}: are those words heard, whole and in order, within `span` seconds of t in the finished video?
    ok None when the model cannot be run or nothing could be read. Hearing the words does not prove a word's ending is whole
    (the model fills words in), so on its own this never makes a note "fixed"."""
    WC = _wc(); want = WC.tokens([words]); i = info(video) if video and os.path.isfile(video) else None
    if not i: return {"ok": None, "wanted": want, "heard": None, "at": t, "why": "the video could not be read"}
    if not 0 <= t <= i["dur"]: return {"ok": None, "wanted": want, "heard": None, "at": t, "why": "that moment is not in the video"}
    if not want: return {"ok": None, "wanted": want, "heard": None, "at": t, "why": "no words were given"}
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, t - span):.3f}", "-t", f"{2 * span:.3f}", "-i", video, "-vn", "-f", "s16le", "-ac", "1", "-ar", "16000", "-"], capture_output=True).stdout
    try: got = WC.Ear().words(struct.unpack(f"<{len(raw) // 2}h", raw)) if len(raw) > 3200 else None
    except (OSError, ValueError): got = None
    if got is None: return {"ok": None, "wanted": want, "heard": None, "at": t, "why": "the speech model could not be run"}
    return {"ok": any(got[k:k + len(want)] == want for k in range(len(got))), "wanted": want, "heard": got, "at": t}

def quiet(video, a, b):
    """-> {"ok", "silent": [(start, seconds)]}: ok False when the sound drops out completely for 1.2 s or more between a and b
    (a recording with a noise gate is digitally silent in every pause, so a shorter stretch says nothing)"""
    i, a, b, why = _span(video, a, b)
    if not i: return {"ok": None, "silent": [], "why": why}
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", video, "-vn", "-af", "silencedetect=noise=-60dB:d=1.2", "-f", "null", "-"], capture_output=True, text=True)
    if r.returncode != 0 or "Audio:" not in r.stderr: return {"ok": None, "silent": [], "why": "the sound could not be read"}
    s = [(round(float(x) + a, 2), round(float(d), 2)) for x, d in re.findall(r"silence_end: ([\d.]+) \| silence_duration: ([\d.]+)", r.stderr)]
    return {"ok": not s, "silent": s}

def _record(video, kind):
    d, n = os.path.split(video); p = os.path.join(d, os.path.splitext(n)[0] + f".{kind}.json")
    try:
        with open(p) as f: return json.load(f)
    except (OSError, ValueError): return None

def defects(video):
    """-> (blocking, look): plain sentences from the check records the engine wrote beside this video (the whole version;
    used when a person approves, never to decide one note)"""
    block, look = [], []
    pc = _record(video, "panelcheck")
    if pc:
        for e in pc.get("empty") or []: block.append(f"A split-screen panel is empty at {tc(e.get('at_s', 0))} ({e.get('frames', 1)} frame{'s' if e.get('frames', 1) != 1 else ''}).")
    wc = _record(video, "wordcheck")
    if wc:
        for r in wc.get("findings") or []:
            word = r.get("word_at_cut") or r.get("word") or "a word"; at = (r.get("render") or {}).get("at_s")
            where = f"at {tc(at)}" if at is not None else f"at {r.get('t', 0):.1f}s of the recording"
            if r.get("verdict") == "confirmed" and (r.get("render") or {}).get("whole_word_heard") is False: block.append(f"\"{word}\" is not heard whole {where}.")
            elif r.get("verdict") == "confirmed" and "moved" not in r:
                # only a cut the speech model HEARS as a broken word asks for a second press; one confirmed by the two sound
                # signs alone (not yet checked against anyone's ear) is listed as worth a listen and holds nothing up
                if r.get("heard_differs") is False: look.append(f"A cut {where} may clip \"{word}\": worth a listen.")
                else: block.append(f"\"{word}\" is cut short {where}.")
            elif r.get("verdict") == "uncertain": look.append(f"A cut {where} may clip \"{word}\": worth a listen.")
    return block, look

# ---------------------------------------------------------------- is it the same moment? is the record of the cuts true?
# Everything in a project folder can be written by an editing run: the plan, the list of cuts, the engine's check records,
# the transcript, any cache. So none of it is taken on trust. It is used as a HYPOTHESIS ("this moment of the old version
# is that moment of the new one", "the piece ends here in the recording") and the hypothesis is tested on the one thing a
# run cannot talk round: the sound of the delivered videos themselves.
def _pcm(media, a, dur):
    if a < 0: dur += a; a = 0.0
    if dur <= 0.1: return None
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{a:.3f}", "-t", f"{dur:.3f}", "-i", media, "-vn", "-f", "s16le", "-ac", "1", "-ar", "2000", "-"], capture_output=True).stdout
    return struct.unpack(f"<{len(raw) // 2}h", raw) if len(raw) >= 300 else None

def align(m1, t1, m2, t2, dur=0.8, slack=0.12):
    """how well the sound of m1 from t1 matches the sound of m2 near t2 -> (best match 0..1, how far from t2 it was found, in seconds)
    or (None, None) when it is too quiet or unreadable to tell. Level, music underneath and encoding are allowed for: it is
    the shape of the wave that is compared. The offset matters: an encoder delays sound by a few hundredths of a second,
    the same amount all the way through a file."""
    left = min(slack, max(0.0, t2)); x, y = _pcm(m1, t1, dur), _pcm(m2, t2 - left, dur + left + slack)
    if not x or not y or len(y) < len(x) or t1 < 0: return None, None
    n = len(x); mx = sum(x) / n; x = [v - mx for v in x]; ex = sum(v * v for v in x)
    if ex / n < 30.0 ** 2: return None, None                                     # near silence proves nothing
    best, at = -1.0, 0
    for lag in range(0, len(y) - n + 1):
        w = y[lag:lag + n]; mw = sum(w) / n; ey = sum((v - mw) ** 2 for v in w)
        if ey <= 0: continue
        c = sum(a * (b - mw) for a, b in zip(x, w)) / (ex * ey) ** 0.5
        if c > best: best, at = c, lag
    return best, at / RATE - left

def same_sound(m1, t1, m2, t2, dur=0.8, slack=0.12):
    """is the sound of m1 from t1 the same recording as the sound of m2 from t2? -> True / False / None (cannot tell)"""
    c, _ = align(m1, t1, m2, t2, dur, slack)
    return None if c is None else c >= SAME

SAME = 0.6; RATE = 2000

def map_strict(pa, pb, t):
    """where the moment at t of one version sits in another, by their lists of pieces ({"e0","e1","in","out"}: place in the
    finished video, place in the recording). Unlike the page's navigation, nothing is rounded to "the next thing there is":
    -> {"how": "same", "t": place in the other version}   the same moment of the recording is in both
       {"how": "removed"}                                 that moment of the recording is not in the other version
       {"how": "invalid"}                                 t is not inside any piece of the first version (a card, or past the end)
       {"how": "unknown"}                                 one of the versions has no list of pieces"""
    if not pa or not pb: return {"how": "unknown", "t": None}
    p = next((x for x in pa if x["e0"] <= t < x["e1"]), None)
    if p is None and abs(t - pa[-1]["e1"]) < 1e-6: p = pa[-1]
    if p is None: return {"how": "invalid", "t": None}
    src = p["in"] + (t - p["e0"])
    q = next((x for x in pb if x["in"] <= src < x["out"] or abs(src - x["out"]) < 1e-6), None)
    if q is None: return {"how": "removed", "t": None, "src": round(src, 3)}
    return {"how": "same", "t": round(q["e0"] + (src - q["in"]), 3), "src": round(src, 3)}

def moment(old, new, t):
    """the moment at t of the old version, found in the new one AND borne out by the sound of the two videos
    -> {"how": "same" | "removed" | "invalid" | "unconfirmed", "t": place in the new version or None, "why"}"""
    if old is None or old.get("stem") == new.get("stem"): return {"how": "same", "t": float(t), "why": ""}
    m = map_strict((old.get("cuts") or {}).get("pieces"), (new.get("cuts") or {}).get("pieces"), float(t))
    if m["how"] in ("removed", "invalid"): return dict(m, why="that moment is not in the new version" if m["how"] == "removed" else "the note's time is not inside the edit")
    guess = m["t"] if m["how"] == "same" else float(t)                             # no list of cuts: the same place is only a guess
    for off in (-0.9, 0.1):                                                        # just before the moment, and just after
        s = same_sound(old["video"], float(t) + off, new["video"], guess + off)
        if s: return {"how": "same", "t": round(guess, 3), "why": ""}
    return {"how": "unconfirmed", "t": round(guess, 3), "why": "the page could not establish that this is the same moment in the new version"}

# ---------------------------------------------------------------- words: measured by the page, on the cuts as delivered
def _wc():
    if SCRIPTS not in sys.path: sys.path.insert(0, SCRIPTS)
    import word_check as WC
    return WC

def _fingerprint(path):
    import hashlib
    st = os.stat(path); h = hashlib.sha1(f"{st.st_size}".encode())
    with open(path, "rb") as f:
        h.update(f.read(1 << 20))
        if st.st_size > (2 << 20): f.seek(st.st_size - (1 << 20)); h.update(f.read(1 << 20))
    return h.hexdigest()[:20]

def joins_near(cuts, a, b, key="t"):
    """the real cuts of a version whose place (in the finished video, key "t"; or in the recording, key "src") lies in a..b"""
    P = (cuts or {}).get("pieces") or []; out = []
    for i, p in enumerate(P):
        prv, nxt = (P[i - 1] if i else None), (P[i + 1] if i + 1 < len(P) else None)
        if nxt is None or abs(nxt["in"] - p["out"]) > 0.002: out.append({"side": "out", "t": p["e1"], "src": p["out"], "other": nxt["in"] if nxt else None, "len": p["e1"] - p["e0"]})
        if prv is None or abs(prv["out"] - p["in"]) > 0.002: out.append({"side": "in", "t": p["e0"], "src": p["in"], "other": prv["out"] if prv else None, "len": p["e1"] - p["e0"]})
    return [j for j in out if a <= j[key] <= b]

def join_check(ver, j, store=None):
    """one cut of one version, measured by the page -> {"ok": True (clean) / False (a word is cut short) / None (cannot say), ...}.
    First the record of the cut is tested against the delivered video: the sound on the kept side of the cut, in the video,
    has to be the sound at that place in the recording. Only then is the word check run on that cut. The engine's own
    records beside the video are never read here."""
    cuts = ver.get("cuts") or {}; audio = cuts.get("audio"); video = ver.get("video") or ""
    if not audio or not os.path.isfile(audio) or not os.path.isfile(cuts.get("words") or ""): return {"ok": None, "why": "this version has no usable record of its cuts"}
    # 1. the piece: is the sound of the video, on the kept side of the cut, the sound at that place in the recording?
    span = max(0.3, min(0.8, j["len"] - 0.15)); out = j["side"] == "out"; kept = -span - 0.1 if out else 0.1
    c, off = align(video, j["t"] + kept, audio, j["src"] + kept, dur=span)
    if c is None: return {"ok": None, "why": "the sound at this cut is too quiet to place"}
    if c < SAME: return {"ok": None, "why": "the record of this cut does not match the sound of the video"}
    # 2. the cut itself: the last fifth of a second before it (the first, for a start) has to be the recording right up to
    #    the place the record names. A cut that really falls earlier than the record says leaves other sound in that stretch.
    e0 = -0.20 if out else 0.02; c2, _ = align(video, j["t"] + e0, audio, j["src"] + e0 + off, dur=0.18, slack=0.004)
    if c2 is not None and c2 < 0.5: return {"ok": None, "why": "the cut is not where the record of this version says it is"}
    key = f"{_fingerprint(video)}-{j['side']}-{j['src']:.3f}-{j['other'] if j['other'] is None else round(j['other'], 3)}"; cf = os.path.join(store, "joins", key + ".json") if store else None
    try:
        c = json.load(open(cf)) if cf else None
        if isinstance(c, dict) and c.get("key") == key and c.get("verdict") in ("confirmed", "uncertain", "clean") and isinstance(c.get("said"), list): return dict(c["answer"])
    except (OSError, ValueError, KeyError, TypeError): pass
    try:
        WC = _wc(); ear = WC.Ear(cache_dir=os.path.join(store, "heard") if store and os.access(store, os.W_OK) else None)
        if not ear.model or not shutil_which("whisper-cli"): return {"ok": None, "why": "the speech model could not be run"}
        with open(cuts["words"]) as f: words = json.load(f)
        r = WC.check_cut(WC.Sound(audio), words, j["src"], j["side"], ear, None, j["other"])
    except Exception as ex: return {"ok": None, "why": f"the word check could not be run on this cut ({type(ex).__name__})"}
    if r["speech_runs_on"] and r.get("heard") is None: return {"ok": None, "why": "the speech model could not be run"}
    ans = {"ok": r["verdict"] != "confirmed", "verdict": r["verdict"], "word": r.get("word_at_cut") or r.get("word") or "a word", "said": r.get("said_before_cut") or [], "at_s": round(j["t"], 2), "src": j["src"], "side": j["side"]}
    if cf:
        try: os.makedirs(os.path.dirname(cf), exist_ok=True); json.dump({"key": key, "verdict": r["verdict"], "said": ans["said"], "answer": ans}, open(cf, "w"))
        except OSError: pass                                                      # inside an editing run the page's store cannot be written: measured again by the page afterwards
    return ans

def shutil_which(name):
    import shutil
    return shutil.which(name)

def words_at(ver, t, store=None, by="t", near=None):
    """the cuts near a moment of one version, measured -> {"ok": False + the cut (a word is cut short there) / True (cuts there, all clean)
    / None (no cut there, or it cannot be said), "cuts": n}"""
    lo, hi = near or WORD_NEAR; js = joins_near(ver.get("cuts"), t - lo, t + hi, by)
    if not (ver.get("cuts") or {}).get("pieces"): return {"ok": None, "cuts": 0, "why": "this version has no record of its cuts"}
    if not js: return {"ok": None, "cuts": 0, "why": "there is no cut at this moment"}
    got = [join_check(ver, j, store) for j in js]; bad = [g for g in got if g["ok"] is False]
    if bad: return {"ok": False, "cuts": len(js), "cut": bad[0], "what": f"\"{bad[0]['word']}\" is cut short at {tc(bad[0]['at_s'])}"}
    blind = [g for g in got if g["ok"] is None]
    if blind: return {"ok": None, "cuts": len(js), "why": blind[0]["why"]}
    return {"ok": True, "cuts": len(js), "clean": got, "what": "the cut there does not clip a word"}

# ---------------------------------------------------------------- one note, measured by the application
FRAME_NEAR = (1.5, 0.75)        # a person pauses just after what they saw: this far before the note's time, this far after
WORD_NEAR = (2.5, 1.0)

def _frame(old, new, t, mn, hints, checks):
    """-> ("not_fixed" | "fixed" | "unchecked" | None, why). None = nothing of this kind was measured before or after."""
    seen = lambda r: f"{r['what']} at {tc(r['at_s'])} ({r['frames']} frame{'s' if r['frames'] != 1 else ''})"
    after = blank_regions(new["video"], max(0.0, mn["t"] - FRAME_NEAR[0]), mn["t"] + FRAME_NEAR[1]) if mn.get("t") is not None else None
    if after and after["blank"]: checks.append({"kind": "frame", "after": seen(after["blank"][0]), "after_ok": False}); return "not_fixed", seen(after["blank"][0])
    before = blank_regions(old["video"], max(0.0, t - FRAME_NEAR[0]), t + FRAME_NEAR[1]) if old else None
    fault = (before or {}).get("blank") or []
    if not fault:
        if after is None or after["ok"] is None: return "unchecked", "it could not be measured: " + ((after or {}).get("why") or mn.get("why") or "the moment is not in the new version")
        return None, ""
    f = fault[0]; mf = moment(old, new, f["at_s"])                               # the fault's OWN moment, not the note's
    c = {"kind": "frame", "before": seen(f), "before_ok": False}; checks.append(c)
    if mf["how"] != "same": c.update(after=mf["why"], after_ok=None); return "unchecked", f"before: {seen(f)}. {mf['why'][:1].upper() + mf['why'][1:]}"
    now = blank_regions(new["video"], max(0.0, mf["t"] - 0.5), mf["t"] + 0.5)
    if now["ok"] is None: c.update(after=now["why"], after_ok=None); return "unchecked", "it could not be measured: " + now["why"]
    if now["blank"]: c.update(after=seen(now["blank"][0]), after_ok=False); return "not_fixed", seen(now["blank"][0])
    still = [x for x in now["flat_stretches"] if set(x["bands"]) & set(f["bands"])]
    if still:                                                                    # flat for longer than a moment where the fault was: a design, or the same fault lasting. Never "fixed".
        c.update(after=seen(still[0]), after_ok=None); return "unchecked", f"before: {seen(f)}. Now {seen(still[0])}, which may be the design or the same fault: have a look"
    c.update(after=f"{now['frames_checked']} frames looked at, all picture", after_ok=True)
    return "fixed", f"before: {seen(f)}. Now: {now['frames_checked']} frames there, all picture"

def _word(old, new, t, mn, hints, checks, store):
    after = words_at(new, mn["t"], store) if mn.get("t") is not None else {"ok": None, "why": mn.get("why") or "the moment is not in the new version"}
    if after["ok"] is False: checks.append({"kind": "word", "after": after["what"], "after_ok": False}); return "not_fixed", after["what"]
    before = words_at(old, t, store) if old else {"ok": None}
    if before["ok"] is not False:
        if after["ok"] is None and after.get("cuts"): return "unchecked", "it could not be measured: " + after["why"]
        return None, ""
    f = before["cut"]; c = {"kind": "word", "before": before["what"], "before_ok": False}; checks.append(c)
    # the same cut in the new version: by its place in the recording, on the same side
    same = [j for j in joins_near(new.get("cuts"), f["src"] - 0.5, f["src"] + 1.0, "src") if j["side"] == f["side"]]
    got = [join_check(new, j, store) for j in same]
    bad = [g for g in got if g["ok"] is False]
    if bad: c.update(after=f"\"{bad[0]['word']}\" is cut short at {tc(bad[0]['at_s'])}", after_ok=False); return "not_fixed", c["after"]
    blind = [g for g in got if g["ok"] is None]
    if blind: c.update(after=blind[0]["why"], after_ok=None); return "unchecked", f"before: {before['what']}. Now it could not be measured: {blind[0]['why']}"
    where = got[0]["at_s"] if got else moment(old, new, f["at_s"] - 0.3 if f["side"] == "out" else f["at_s"] + 0.3).get("t")
    if where is None: c.update(after="that place is not in the new version", after_ok=None); return "unchecked", f"before: {before['what']}. That place is no longer in the new version: have a listen"
    said = " ".join(f.get("said") or [f["word"]]); h = heard(new["video"], where, said)        # and the word has to be HEARD, whole, in the delivered video
    checks.append({"kind": "heard", "after": (h.get("why") if h["ok"] is None else f"the model hears \"{' '.join((h.get('heard') or [])[-8:])}\""), "after_ok": h["ok"], "wanted": h.get("wanted")})
    if h["ok"] is not True:
        c.update(after="the cut measures clean" if got else "the cut is no longer there", after_ok=None)
        return "unchecked", f"before: {before['what']}. Now {'the cut measures clean' if got else 'that cut is gone'}, but the model does not hear \"{said}\" there: have a listen"
    c.update(after=("the cut does not clip a word" if got else "that cut is gone") + f", and \"{said}\" is heard whole", after_ok=True)
    return "fixed", f"before: {before['what']}. Now: {c['after']}"

def _hint_span(new, hints):
    """a span the run itself named, checked on its own: -> (a, b) or None when it is not a real span of the new version"""
    try:
        a, b = (float(x) for x in hints["frames"]); i = info(new["video"])
        return (a, b) if i and 0 <= a < b <= i["dur"] + 0.05 and b - a <= 30 else None
    except (TypeError, ValueError, KeyError): return None

def verify_note(n, old, new, store=None, hints=None):
    """a note that is being closed, measured by the application.
    old = the version the note was written on (None when it is the newest), new = this edit's newest version:
          {"stem", "video", "cuts": {"pieces": [...], "audio": the recording's sound, "words": its transcript} or None}
    store = a folder only the page can write (measurements are kept there; None = keep nothing)
    hints = what the run said should also be true ({"heard": words, "frames": [a, b]}); they can fail a note, never pass one
    -> {"status": "fixed" | "not_fixed" | "unchecked" | "judgment", "kind", "why", "also", "from", "to", "t", "checks", "at"}"""
    hints = hints if isinstance(hints, dict) else {}; said = measurable(n.get("text")); checks = []
    old = old if old and old.get("stem") != new.get("stem") and os.path.isfile(old.get("video") or "") else None
    base = {"from": (old or {}).get("stem") or new.get("stem"), "to": new.get("stem"), "t": None, "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "wording": said, "checks": checks}
    try: t = float(n.get("t"))
    except (TypeError, ValueError): t = None
    heard_hint = hints.get("heard") if isinstance(hints.get("heard"), str) and hints["heard"].strip() else None
    asked = [k for k in ("frame", "word", "sound") if k == said or (k == "word" and heard_hint)]
    if t is None or not os.path.isfile(new.get("video") or ""):
        return dict(base, status="unchecked" if asked else "judgment", kind=said, why="this note has no moment in the new version to measure" if asked else "")
    mn = moment(old, new, t); base["t"] = mn.get("t"); base["mapping"] = mn["how"]
    res = {}
    try: res["frame"] = _frame(old, new, t, mn, hints, checks)
    except Exception as ex: res["frame"] = ("unchecked", f"the measurement itself failed ({type(ex).__name__})")
    try: res["word"] = _word(old, new, t, mn, hints, checks, store)
    except Exception as ex: res["word"] = ("unchecked", f"the measurement itself failed ({type(ex).__name__})")
    if "sound" in asked:
        q = quiet(new["video"], max(0.0, mn["t"] - 2.0), mn["t"] + 2.0) if mn.get("t") is not None else {"ok": None, "why": mn.get("why")}
        res["sound"] = ("not_fixed", f"the sound drops out at {tc(q['silent'][0][0] - q['silent'][0][1])} for {q['silent'][0][1]} s") if q["ok"] is False else ("unchecked", "a drop in the sound cannot be told from a pause here: have a listen")
    extra = []                                                                    # what the run named has to hold as well
    if heard_hint and mn.get("t") is not None:
        h = heard(new["video"], mn["t"], heard_hint); checks.append({"kind": "heard", "named_by_run": True, "after_ok": h["ok"], "wanted": h.get("wanted"), "heard": h.get("heard")})
        if h["ok"] is False: extra.append(("word", f"the model hears \"{' '.join((h['heard'] or [])[-8:])}\" there, not \"{heard_hint[:80]}\""))
    if "frames" in hints:
        sp = _hint_span(new, hints)
        if sp is None: checks.append({"kind": "frames", "named_by_run": True, "after_ok": None, "after": "the span the run named is not a span of this video: ignored"})
        else:
            fo = frames_ok(new["video"], *sp); checks.append({"kind": "frames", "named_by_run": True, "after_ok": fo["ok"], "span": list(sp)})
            if fo["ok"] is False: extra.append(("frame", f"{len(fo['flat'])} frame{'s are' if len(fo['flat']) != 1 else ' is'} one flat colour, the first at {tc(fo['flat'][0])}"))
    # ---- a note that does not read like a fault is the person's to judge. A fault measured at its moment is said beside it, and reopens nothing.
    if not asked:
        also = [why for k in ("frame", "word") for st, why in [res[k]] if st == "not_fixed"] + [w for _, w in extra]
        return dict(base, status="judgment", kind=None, why="", also="; ".join(also) or None)
    bad = [(k, res[k][1]) for k in asked if res[k][0] == "not_fixed"] + extra
    also = "; ".join(res[k][1] for k in ("frame", "word") if k not in asked and res[k][0] == "not_fixed") or None
    if bad: return dict(base, status="not_fixed", kind=bad[0][0], why=bad[0][1], also=also)
    if mn["how"] != "same" and all(res[k][0] != "fixed" for k in asked):
        return dict(base, status="unchecked", kind=asked[0], why=mn["why"] or "it could not be measured", also=also)
    if all(res[k][0] == "fixed" for k in asked if k != "sound") and "sound" not in asked: return dict(base, status="fixed", kind=asked[0], why=res[asked[0]][1], also=also)
    k = next((k for k in asked if res[k][0] == "unchecked"), asked[0]); why = res[k][1] or ("the model hears the words there, which does not prove a word's ending is whole: have a listen" if heard_hint else "nothing was measured at this moment, before or after: have a look")
    return dict(base, status="unchecked", kind=k, why=why, also=also)

LINE = {"fixed": "Checked: fixed.", "not_fixed": "Checked: not fixed.", "unchecked": "Not checked."}

def line(v):
    """one plain sentence for a person"""
    if not v: return ""
    also = f" Also measured at this moment: {v['also']}." if v.get("also") else ""
    if v.get("status") not in LINE: return also.strip()
    return LINE[v["status"]] + (" " + v["why"][:1].upper() + v["why"][1:] + "." if v.get("why") else "") + also
