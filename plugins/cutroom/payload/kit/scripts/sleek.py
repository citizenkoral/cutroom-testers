#!/usr/bin/env python3
"""sleek.py plans/clip.json [--stills 1.2,4.5] [--skip-assemble]

The `sleek` preset (Phase 2i in SKILL.md): rise captions + dark-glass motion graphics + sound cues, drawn in Chrome
(scripts/sleek/stage.html) over a cut that assemble.py makes with its own captions switched off.

  1. writes plans/.<stem>.sleek-base.json (the plan minus `sleek`, captions off, output out/<stem>.base.mp4) and runs assemble.py
     (twice when a `split` scene needs the speaker panel: the second pass adds the split windows; timing never changes)
  2. resolves every scene's time from the edited words (`at`, or `on_word` + optional `after`; `dur`, `end`, or `until_word`)
  3. builds the caption blocks (automatic phrases, or the plan's own `blocks`) and audits that every spoken word is on screen
  4. renders the overlay over the base (scripts/sleek/render_sleek.mjs, frames piped, nothing on disk per frame)
  5. mixes the cut's audio + the scene sound cues (+ optional music, ducked) and writes the plan's `output`

A plan with no `source` is a gallery: the scenes over a black stage, sound cues only (`sleek.duration` sets the length).
"""
import json, os, re, subprocess, sys, shutil

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from publish import publish, rendering_path, discard, RenderInvalid, refuse_if_approved
W, H = 1080, 1920
STOP = set("a an the and or but so to of in on at for with from by is are was were be been it its it's that that's this these those you your you're i i'm me my we our they them their he she his her as if then than not no do does did just very really can could would should will gonna get got all any some what what's which who".split())
PALETTES = {  # one accent family per brand; override with sleek.palette
    "ryan":    {"a": "#F6D44A", "b": "#EAC11E", "c": "#F15B46", "k": "#11ACC5", "bg": "#07080b"},
    "tell":    {"a": "#E9E4D8", "b": "#C9A45C", "c": "#E07A4F", "k": "#5FA8B8", "bg": "#08090b"},
    "sherpas": {"a": "#7FD8E8", "b": "#11ACC5", "c": "#F15B46", "k": "#EAC11E", "bg": "#07090c"},
}
SFX = {  # role -> (earshot bank spec, apex s: the sound's peak lands on the cue)
    "whoosh": ("whoosh_fast/crisp", .131), "key": ("fit/key/lubed", .075), "click": ("click/soft", .004),
    "tick": ("hover_tick/mid", .004), "swish": ("swish/soft", .11), "hit": ("cut_hit/sub", .021),
    "zip": ("swipe/glide", .258), "pop": ("ui_pop/soft", .042), "rise": ("riser/swell?dur=1.2", 0.0),
    "shimmer": ("swish/soft", .11),   # was a chime (shimmer/m0): the owner, Dec 10 2026 "don't love the chimes"
}
ROLE_GAIN = {"whoosh": .5, "zip": .5, "swish": .55, "shimmer": .45}   # the owner, Dec 10 2026: the whoosh/swipe "a little intense... could be more subtle"

def sh(cmd, **kw):
    r = subprocess.run(cmd, **kw)
    if r.returncode: sys.exit(f"failed: {' '.join(map(str, cmd))[:300]}")
    return r

def probe(path, entries):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", entries, "-of", "json", path],
                         capture_output=True, text=True).stdout
    return json.loads(out)

def norm(s): return re.sub(r"[^a-z0-9']", "", s.lower().replace("’", "'"))

# ---------------------------------------------------------------- scene timing
def find_word(words, w, after=0.0):
    for x in words:
        if x["start"] >= after - 1e-6 and norm(x["w"]) == norm(w): return x
    sys.exit(f"sleek: word '{w}' not found after {after:.2f}s in the edited transcript")

def resolve_scenes(scenes, words, total):
    out = []
    for s in scenes:
        s = dict(s)
        if "at" in s: t0 = float(s["at"])
        elif "on_word" in s: t0 = find_word(words, s["on_word"], s.get("after", 0))["start"] + s.get("offset", 0)
        else: sys.exit(f"sleek: scene {s.get('type')} needs `at` or `on_word`")
        if "until_word" in s: t1 = find_word(words, s["until_word"], t0)["start"] - 0.02
        elif "end_word" in s: t1 = find_word(words, s["end_word"], t0)["end"] + s.get("hold", 0.15)
        elif "end" in s: t1 = float(s["end"])
        else: t1 = t0 + float(s.get("dur", 3.0))
        s["t0"], s["t1"] = round(t0, 3), round(min(t1, total), 3)
        # word cues inside a scene ("steps_on" for a carousel, "at_words" for stack lines) -> scene-local seconds
        if "steps_on" in s:   # the carousel slides in at the scene start, then steps on each cue word
            st = [round(find_word(words, w, t0 - .05)["start"] - t0, 3) for w in s["steps_on"]]
            s["steps"] = st if st and st[0] <= .3 else [0.0] + st
        if "lines_on" in s: s["line_at"] = [round(find_word(words, w, t0 - .05)["start"] - t0, 3) for w in s["lines_on"]]
        if s["type"] == "particles":
            for it in s.get("items", []):
                if "on_word" in it: it["at"] = round(find_word(words, it["on_word"], t0 - .05)["start"] - t0, 3)
        if s["type"] == "comments":   # each comment lands on the word that starts it and types word by word, as said, until the word that ends it
            for c in s.get("comments", []) + ([s["reply"]] if s.get("reply", {}).get("on_word") else []):
                if c.get("on_word"):
                    w = find_word(words, c["on_word"], c.get("after", t0 - .05)); c["at"] = round(w["start"] - t0, 3)
                    if c.get("end_word"):
                        we = find_word(words, c["end_word"], w["start"]); c["dur"] = round(we["end"] - w["start"], 3)
                        c["wt"] = [round(x["start"] - t0, 3) for x in words if w["start"] - 1e-6 <= x["start"] <= we["start"] + 1e-6]
        out.append(s)
    return out

# ---------------------------------------------------------------- caption blocks
def auto_blocks(words, cuts, accent, max_words=8):
    """Phrases: break at . ? !, at a comma once 4+ words are in, at 8 words, at a pause > 0.45 s, and at every scene edge."""
    blocks, cur = [], []
    for i, w in enumerate(words):
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        tail = w["w"].rstrip().rstrip('"\'\u201d\u2019)')   # see past a closing quote: `it."` ends a sentence too
        end = nxt is None or tail[-1:] in ".?!" or (tail.endswith(",") and len(cur) >= 4) or len(cur) >= max_words \
            or (nxt and nxt["start"] - w["end"] > 0.45) or (nxt and any(w["start"] < c <= nxt["start"] for c in cuts))
        if end: blocks.append(cur); cur = []
    out = []
    for b in blocks:
        toks = [x["w"] for x in b]
        if len(b) <= 2: k = len(b)
        else:  # big line = the last 1-3 words, at most 18 characters
            k = 1
            while k < 3 and len(" ".join(toks[-(k + 1):])) <= 18: k += 1
        small, big = b[:-k], b[-k:]
        acc = [x for x in big if norm(x["w"]) in accent] or [max((x for x in big if norm(x["w"]) not in STOP and len(norm(x["w"])) >= 4),
                                                               key=lambda x: len(norm(x["w"])), default=None)]
        acc = [a for a in acc if a][:1]
        lines = []
        if small: lines.append({"cls": "sm", "words": [{"t": x["w"], "s": x["start"]} for x in small]})
        lines.append({"cls": "bg_", "words": [{"t": x["w"], "s": x["start"], "acc": x in acc} for x in big]})
        out.append({"start": b[0]["start"], "last": b[-1]["end"], "lines": lines})
    return out

def manual_blocks(words, spec):
    """plan blocks: [{"lines": [["sm", "But if all you do is"], ["bg", "teach in your content,"]], "acc": ["teach"], "center": false}]"""
    wi, out = 0, []
    for b in spec:
        blk = {"lines": [], "center": bool(b.get("center"))}
        for cls, txt in b["lines"]:
            cls = {"bg": "bg_", "big": "bg_", "small": "sm", "huge": "hg"}.get(cls, cls)
            ln = []
            for tk in txt.split():
                j = wi
                while j < len(words) and norm(words[j]["w"]) != norm(tk): j += 1
                if j >= len(words): sys.exit(f"sleek: block word '{tk}' not found in order")
                ln.append({"t": tk, "s": words[j]["start"], "acc": tk in b.get("acc", [])}); wi = j + 1
            blk["lines"].append({"cls": cls, "words": ln})
        blk["start"] = blk["lines"][0]["words"][0]["s"]; blk["last"] = words[wi - 1]["end"]
        out.append(blk)
    return out

def timed_blocks(spec):
    """captions.timed: [{"at": 3.2, "end": 6.0, "lines": [["sm", "Behind the scenes of"], ["bg", "a real business."]], "acc": ["real"], "step": .12}]
    headline text placed by seconds (B-roll-only edits, galleries); each word rises `step` s after the one before."""
    out = []
    for b in spec:
        t, st, lines = float(b["at"]), b.get("step", .12), []
        for cls, txt in b["lines"]:
            cls = {"bg": "bg_", "big": "bg_", "small": "sm", "huge": "hg"}.get(cls, cls); ln = []
            for tk in txt.split(): ln.append({"t": tk, "s": round(t, 3), "acc": norm(tk) in {norm(a) for a in b.get("acc", [])}}); t += st
            lines.append({"cls": cls, "words": ln})
        out.append({"start": float(b["at"]), "last": t, "end": float(b["end"]) if "end" in b else None, "lines": lines, "center": bool(b.get("center", True))})
    return out

def close_blocks(blocks, total):
    for i, b in enumerate(blocks):
        nxt = blocks[i + 1]["start"] if i + 1 < len(blocks) else total
        last = b.pop("last")
        b["end"] = round(b["end"] if b.get("end") is not None else min(nxt, last + 1.0), 3)   # hold until the next phrase, at most 1 s past the last word
    return blocks

# ---------------------------------------------------------------- timeline assets
def timeline_assets(s, src, segs, work, src_dur):
    d = os.path.join(work, "timeline"); os.makedirs(d, exist_ok=True)
    n = 16; vert = None
    thumbs = []
    for i in range(n):
        t = (i + .5) / n * src_dur; f = os.path.join(d, f"t{i:02d}.jpg")
        if not os.path.exists(f):
            sh(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{t:.2f}", "-i", src, "-frames:v", "1",
                "-vf", "scale=180:320:force_original_aspect_ratio=increase,crop=180:320", f])
        thumbs.append("/f" + f)
    wf = os.path.join(d, "wave1600.json")
    if not os.path.exists(wf):
        raw = os.path.join(d, "a.f32")
        sh(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", src, "-ac", "1", "-ar", "8000", "-f", "f32le", raw])
        import array, math
        a = array.array("f"); a.frombytes(open(raw, "rb").read()); os.remove(raw)
        nb = 1600; L = max(1, len(a) // nb)
        r = [math.sqrt(sum(v * v for v in a[i * L:(i + 1) * L]) / L) for i in range(nb)]; m = max(r) or 1
        json.dump([round(math.sqrt(x / m), 3) for x in r], open(wf, "w"))
    s["thumbs"] = thumbs; s["wave"] = json.load(open(wf))
    s.setdefault("cuts", {"raw": round(src_dur, 2), "keep": [[g["in"], g["out"]] for g in segs]})
    s["cuts"].setdefault("raw", round(src_dur, 2))

def carousel_frames(s, work, absp, fps):
    """carousel `videos`: [{"file": reel.mp4, "start": 3}, ...] -> each card plays its clip (JPEG frames at 432x768 in the work folder)."""
    dur = s["t1"] - s["t0"] + .6; s["frames"] = []; s["fps"] = round(fps, 3)
    for i, v in enumerate(s["videos"]):
        v = {"file": v} if isinstance(v, str) else v; f = absp(v["file"]); st = float(v.get("start", 2))
        od = os.path.join(work, "carousel", f"v{i}_{os.path.splitext(os.path.basename(f))[0]}_{st:g}")
        if not os.path.exists(os.path.join(od, "0001.jpg")):
            os.makedirs(od, exist_ok=True)
            sh(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{st:.2f}", "-t", f"{dur:.2f}", "-i", f, "-vf",
                f"fps={fps:.4f},scale=432:768:force_original_aspect_ratio=increase,crop=432:768", "-q:v", "4", os.path.join(od, "%04d.jpg")])
        s["frames"].append(["/f" + os.path.join(os.path.abspath(od), x) for x in sorted(os.listdir(od)) if x.endswith(".jpg") and not x.startswith("._")])   # ._ = macOS sidecars on the exFAT drive
    s["images"] = [fr[0] for fr in s["frames"]]

def fileurls(o, base):
    if isinstance(o, list): return [fileurls(x, base) for x in o]
    if isinstance(o, dict): return {k: fileurls(v, base) for k, v in o.items()}
    if isinstance(o, str) and not o.startswith("/f/") and re.search(r"\.(png|jpe?g|webp|svg)$", o, re.I):
        p = o if os.path.isabs(o) else os.path.join(base, o)
        if os.path.exists(p): return "/f" + os.path.abspath(p)
        print(f"WARN sleek: image not found {p}")
    return o

# ---------------------------------------------------------------- audio
def bank(spec):
    r = subprocess.run([sys.executable, "-I", os.path.join(HERE, "sfx_bank.py"), "spec", spec], capture_output=True, text=True)
    p = (r.stdout.strip().splitlines() or [""])[-1]
    return p if os.path.exists(p) else None

def mix_audio(base_av, cues, music, dur, out_wav, voice_end=None):
    args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
    fl, labels, n = [], [], 0
    if base_av:
        args += ["-i", base_av]
        fade = f",afade=t=out:st={voice_end - 0.08:.3f}:d=0.08" if voice_end else ""
        fl.append(f"[0:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{dur:.3f}{fade},apad=whole_dur={dur:.3f}[v]"); labels.append("[v]"); n = 1
    for c in cues:
        spec, apex = SFX.get(c["id"], (None, 0))
        p = bank(spec) if spec else None
        if not p: print(f"WARN sleek: no sound for cue {c['id']}"); continue
        args += ["-i", p]; d = max(0, int((c["t"] - apex) * 1000))
        fl.append(f"[{n}:a]aresample=48000,aformat=channel_layouts=stereo,volume={c['gain'] * 2.2 * ROLE_GAIN.get(c['id'], 1):.3f},adelay={d}|{d}[s{n}]"); labels.append(f"[s{n}]"); n += 1
    if music:
        args += ["-stream_loop", "-1", "-i", music["file"]]
        fl.append(f"[{n}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{dur:.3f},volume={music.get('gain', .09)},"
                  f"afade=t=in:d={music.get('fade_in', .6)},afade=t=out:st={max(0, dur - music.get('fade_out', 1.5)):.3f}:d={music.get('fade_out', 1.5)}[m]")
        if base_av and music.get("duck", True):
            fl[0] = fl[0].replace("[v]", "[v0]"); fl.append("[v0]asplit[v][vk]")
            fl.append("[m][vk]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=400[md]"); labels.append("[md]")
        else: labels.append("[m]")
        n += 1
    norm_ = "" if base_av else ",loudnorm=I=-18:TP=-2:LRA=11"   # no voice to sit against: bring a sounds-only (gallery / B-roll) mix up to level
    fl.append("".join(labels) + f"amix=inputs={len(labels)}:normalize=0:dropout_transition=0,apad=whole_dur={dur:.3f},atrim=0:{dur:.3f}{norm_},alimiter=limit=0.89:level=0[out]")
    sh(args + ["-filter_complex", ";".join(fl), "-map", "[out]", "-c:a", "pcm_s16le", out_wav])

# ---------------------------------------------------------------- main
def main():
    a = sys.argv[1:]
    plan_path = next(x for x in a if x.endswith(".json"))
    stills = a[a.index("--stills") + 1] if "--stills" in a else None
    base_dir = os.path.dirname(os.path.abspath(plan_path)); absp = lambda p: p if os.path.isabs(p) else os.path.join(base_dir, p)
    P = json.load(open(plan_path)); SL = P.get("sleek") or sys.exit("plan has no `sleek` block")
    out = absp(P["output"]); outdir = os.path.dirname(out); os.makedirs(outdir, exist_ok=True)
    try: refuse_if_approved(out)
    except RenderInvalid as ex: sys.exit(str(ex))
    stem = os.path.splitext(os.path.basename(out))[0]
    work = os.path.join(outdir, f"{stem}.sleek-work"); os.makedirs(work, exist_ok=True)
    os.environ["TMPDIR"] = work
    gallery = not P.get("source")
    words, segs, src, src_dur = [], [], None, 0
    if gallery:
        fps_num, fps_den = map(int, str(SL.get("fps", "24000/1001")).split("/"))
        total = float(SL.get("duration", 10)); base_mp4 = "black"
    else:
        src = absp(P["source"]); segs = P.get("segments", [])
        src_dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", src], capture_output=True, text=True).stdout)
        bp = dict(P); bp.pop("sleek", None)
        bp["captions"] = {**P.get("captions", {}), "enabled": False}
        bp["output"] = os.path.join(os.path.relpath(outdir, base_dir), f"{stem}.base.mp4")
        if SL.get("loop"): bp["tail"] = 0
        base_mp4 = absp(bp["output"]); bplan = os.path.join(base_dir, f".{stem}.sleek-base.json")
        def assemble(plan):
            json.dump(plan, open(bplan, "w"), indent=1)
            sh([sys.executable, "-I", os.path.join(HERE, "assemble.py"), bplan])
        if "--skip-assemble" not in a or not os.path.exists(base_mp4): assemble(bp)
        words = json.load(open(os.path.join(outdir, f"{stem}.base.words.edited.json")))
        total = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", base_mp4], capture_output=True, text=True).stdout)
        rf = probe(base_mp4, "stream=r_frame_rate")["streams"][0]["r_frame_rate"]; fps_num, fps_den = map(int, rf.split("/"))
    scenes = resolve_scenes(SL.get("scenes", []), words, total)
    splits = [{"at": s["t0"], "end": s["t1"]} for s in scenes if (s.get("mode") or ("split" if s["type"] in ("comments", "hub") else "")) == "split"]
    if splits and not gallery:
        bp["split"] = splits; bp["layout"] = "auto"; bp["stage"] = {"ratio": .5, "bg": PALETTES.get(SL.get("brand", "ryan"), PALETTES["ryan"])["bg"], **P.get("stage", {}), "speaker": "bottom"}
        print(f"sleek: {len(splits)} split window(s) -> re-assembling with the speaker panel below the stage")
        assemble(bp)
    for s in scenes:
        if s["type"] == "timeline" and not gallery: timeline_assets(s, src, segs, work, src_dur)
        elif s["type"] == "timeline":   # gallery: the scene names its own raw clip + cut list
            if not s.get("source_video") or not s.get("cuts"): sys.exit("sleek: a gallery timeline needs `source_video` + `cuts`")
            sv = absp(s["source_video"]); c = s["cuts"]
            if isinstance(c, str): s["cuts"] = c = json.load(open(absp(c)))
            sd = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", sv], capture_output=True, text=True).stdout)
            timeline_assets(s, sv, [], work, c.get("raw", sd))
    for s in scenes:
        if s["type"] == "carousel" and s.get("videos"): carousel_frames(s, work, absp, fps_num / fps_den)
    # loop: end on the last word (no tail) so a replay runs straight back into the opening line
    dur = total
    if SL.get("loop") and words:
        dur = min(total, words[-1]["end"] + 0.12)
        print(f"sleek loop: ends {dur:.2f}s (last word '{words[-1]['w']}' ends {words[-1]['end']:.2f}); first word starts {words[0]['start']:.2f}s"
              + ("  WARN: more than 0.15 s before the first word, the loop seam will show" if words[0]["start"] > 0.15 else ""))
    frames = int(round(dur * fps_num / fps_den))
    # captions
    cap = SL.get("captions", {})
    accent = {norm(x) for x in cap.get("accent", [])}
    cuts = sorted({s["t0"] for s in scenes} | {s["t1"] for s in scenes})
    blocks = [] if cap.get("enabled", True) is False or not words else \
        (manual_blocks(words, cap["blocks"]) if cap.get("blocks") else auto_blocks(words, cuts, accent))
    if cap.get("timed"): blocks = sorted(blocks + timed_blocks(cap["timed"]), key=lambda b: b["start"])
    blocks = close_blocks(blocks, dur)
    framing = {}
    fj = os.path.join(os.path.dirname(absp(P["words"])), "framing.json") if P.get("words") else None
    if fj and os.path.exists(fj): framing = json.load(open(fj))
    face_bottom = (framing.get("face") or {}).get("bottom", .53) * H     # framing.json holds "face": null when no face was found
    cap_y = cap.get("y", "auto"); cap_y = int(max(1080, min(1320, face_bottom + 120))) if cap_y == "auto" else int(cap_y)
    print(f"sleek captions: {len(blocks)} blocks at y {cap_y} (face bottom {face_bottom:.0f} px)")
    # audit: words that land under a scene with no header slot are not on screen
    hidden = []
    for b in blocks:
        for ln in b["lines"]:
            for w in ln["words"]:
                host = [s for s in scenes if s["t0"] - .25 <= w["s"] - .05 and w["s"] < s["t1"] and s["type"] != "glow"]
                if not host: continue
                h = host[0]
                if h["type"] == "comments":   # header captions run until the first comment types; from then on the typed cards carry the words
                    tms = sorted([c for c in h.get("comments", []) + [h.get("reply") or {}] if "at" in c], key=lambda c: c["at"])
                    rel = w["s"] - h["t0"]
                    if any(c["at"] - .1 <= rel <= (c["wt"][-1] if c.get("wt") else c["at"] + c.get("dur", 2.0)) + .02 for c in tms): continue   # only the words the card types; the next word after the line is NOT carried
                    spoken = [c for c in tms if c is not h.get("reply") or c.get("on_word")]
                    if h.get("header", True) and (not spoken or rel < spoken[0]["at"] - .02): continue
                    hidden.append((w["t"], w["s"], "comments"))
                elif not h.get("header", h["type"] in ("prompt", "carousel", "hub")): hidden.append((w["t"], w["s"], h["type"]))
    print("CAPTION AUDIT: " + ("every spoken word is on screen" if not hidden else
          "said under a scene with no caption slot (the graphic must carry them, or add header:true): " + ", ".join(f"'{t}'@{s:.2f} ({k})" for t, s, k in hidden)))
    brand = SL.get("brand", "ryan")
    job = {"fps_num": fps_num, "fps_den": fps_den, "frames": frames, "base": base_mp4, "out": os.path.join(work, "video.mp4"), "tmp": work,
           "palette": {**PALETTES.get(brand, PALETTES["ryan"]), **SL.get("palette", {})},
           "captions": {"y": cap_y, "maxW": 900, "scale": cap.get("scale", 1)}, "splitY": H // 2,
           "blocks": blocks, "scenes": fileurls(scenes, base_dir)}
    jp = os.path.join(work, "job.json"); json.dump(job, open(jp, "w"))
    node = ["node", os.path.join(HERE, "sleek", "render_sleek.mjs"), jp]
    import draw                                                  # here, or through the review page inside an editing run (scripts/draw.py)
    def chrome(cmd):
        if draw.run(cmd)[0]: sys.exit(f"failed: {' '.join(map(str, cmd))[:300]}")
    if stills: chrome(node + ["--stills", stills]); print(f"stills: {work}/stills"); return
    if "--remix" in a and os.path.exists(job["out"]): print("sleek: --remix, reusing the rendered overlay")
    else: chrome(node)
    cues = json.load(open(os.path.join(work, "video.sfx.json")))
    music = SL.get("music"); music = {**music, "file": absp(music["file"])} if music else None
    wav = os.path.join(work, "mix.wav")
    mix_audio(None if gallery else base_mp4, cues if SL.get("sfx", True) else [], music, dur, wav,
              voice_end=dur if SL.get("loop") else None)
    # written under a hidden name and moved into place only once it reads back whole (publish.py): a failed mux never costs the last good file
    tmp_out = rendering_path(out)
    try:
        sh(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", job["out"], "-i", wav, "-map", "0:v", "-map", "1:a", "-c:v", "copy",
            "-c:a", "aac", "-b:a", "256k", "-shortest", "-movflags", "+faststart", tmp_out])
        publish(tmp_out, out, want_dur=dur)
    except (RenderInvalid, subprocess.CalledProcessError, SystemExit) as ex:
        discard(tmp_out)
        sys.exit(str(ex) if isinstance(ex, RenderInvalid) else f"sleek: the final mux failed ({ex}); " + (f"{out} was left untouched" if os.path.exists(out) else "nothing was published"))
    lu = subprocess.run(["ffmpeg", "-hide_banner", "-i", out, "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True).stderr
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", lu); pk = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", lu)
    print(f"sleek: wrote {out} ({dur:.2f}s, {frames} frames, {len(cues)} sound cues, {m[-1] if m else '?'} LUFS, peak {pk[-1] if pk else '?'} dBFS)")

if __name__ == "__main__":
    main()
