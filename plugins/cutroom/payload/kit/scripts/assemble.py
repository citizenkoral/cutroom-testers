#!/usr/bin/env python3
"""assemble.py plan.json [--dry-run] [--stills 6] [--x264] [--no-cache]
Turns an edit plan into a finished vertical MP4 with ffmpeg: trims + jump cuts, 9:16 reframe with per-segment
punch-in zoom, muted B-roll inserts, word-synced captions (remapped to the EDITED timeline), -14 LUFS loudness.

Fast path (Oct 27 2026): everything expensive is cached under work/cache/ and keyed by CONTENT, so a tweak re-renders
only what it touched:
  pieces/   each segment reframed once (x264 crf 12 + PCM) keyed by source + cut + geometry   -> a retime rebuilds one piece
  masks/    Apple Vision person masks keyed by source frame + geometry                           -> never recomputed for a retime
  ov/       Chrome overlay frames keyed by the overlay spec (+ media file signature)             -> moving an overlay renders nothing
  caps/     one PNG per distinct caption (text + highlight + style)                             -> a retime renders nothing
  words/    behind-the-speaker word poses
Overlays are SHORT PNG inputs placed with -itsoffset (frame-exact: framesync picks the nearest frame), and every layer
that sits behind the speaker is stacked first and masked ONCE, so the ffmpeg graph has one person composite instead
of one per layer. The final encode is h264_videotoolbox (hardware) unless --x264 or "encoder": "x264".

plan.json:
{
  "source": "raw.mp4",                  # the A-roll
  "words": "work/words.json",           # from transcribe.sh (source timeline)
  "output": "out/clip-01.mp4",
  "width": 1080, "height": 1920,        # 9:16 default; use 1080x1080 or 1920x1080 for other formats
  "focus": 0.5,                         # horizontal crop focus 0..1 when reframing 16:9 -> 9:16 (0.5 = center); a segment's own "focus" overrides it (centre a speaker who shifts between takes)
  "segments": [ {"in": 12.40, "out": 19.80}, {"in": 21.05, "out": 30.20, "zoom": 1.15, "layout": "split"},        # source seconds, in order
                {"in": 31.0, "out": 36.0, "zoom": 1.0, "zoom_to": 1.12, "ramp": 0.5} ],                            # smooth push-in over 0.5 s from the cut
                # a segment can carry "caption_margin_v": 565 to move its own captions (a lean-in close-up when the captions sit up top); PNG engine only
  "broll":    [ {"at": 3.0, "dur": 2.5, "file": "broll/a.mp4", "offset": 0} ],              # at = EDITED-timeline seconds
  "captions": {"enabled": true, "max_words": 3, "font": "Arial", "size": 84, "color": "#FFD700",      # hex or ASS color
               "highlight": "current", "margin_v": 560, "upper": true, "engine": "auto",          # auto: libass if present, else Chrome PNGs
               "png": {"stroke": 6, "weight": 800}},                                           # extra CSS knobs for the PNG engine
               # "preset": "mono-word" -> one word at a time, small mono font in a dark box, sits ON the split line when split is active
               # "preset": "coral-box" -> 1-2 lowercase words, white marker lettering on a solid #F15B46 box, said word in dark ink (png.boxBg / boxText / boxTilt)
               # "boil": {"drawings": 3, "fps": 4, "px": 2.5, "freq": 0.04} (or true) -> each caption drawn 3x through an SVG noise displacement, cycled 4x/s (hand-lettered boil); PNG engine
               #   config captions.boil is the default for plans without a preset ("boil": false turns it off); presets boil only when the plan says so
               #   config captions.png.letterSpacing applies only while the captions use config captions.font (it is tuned to that font)
  "loudnorm": true, "crf": 18, "fps": null,
  "encoder": "videotoolbox",            # or "x264" (slower, software); "bitrate": "16M" for videotoolbox

  # ---- explainer layout (speaker reframed into the lower part of the frame, a STAGE for visuals on top) ----
  "layout": "auto",                     # auto: split wherever a stage overlay is on screen (or a segment says "layout": "split"); or "full" / "split" for the whole clip
  "split": [ {"at": 4.0, "dur": 6.0} ], # optional explicit split windows (edited seconds); merged with the auto ones
  "stage": {"ratio": 0.5, "bg": "#0a0a0a", "zoom": 1.0, "headroom": 60, "eyeline_at": 0.38, "lock_zoom": true, "speaker": "bottom"},   # speaker panel = ratio*H ("speaker": "top" puts it on top, stage below); crop centred on the head (framing.json), head top kept >= headroom px inside
  "audio": "work/audio-fixed.wav",                    # optional: full-length audio track aligned with the source, used instead of the source's own sound
  "tighten": {"min": 0.3, "keep": 0.12, "map": "work/silences-30.txt"},   # cut every in-take pause >= min down to keep s (per segment: "tighten": false)
  "join_trim": {"max": 0.12, "lead": 0.05, "db": -30},   # ON by default: every non-contiguous join keeps <= max s of quiet measured at db (false = off; per segment "join_trim": false)
  "tail": 2.0,                          # freeze the last frame + silence for N s (room for the end card without covering the landing line)
  "head": 4.5,                          # freeze the FIRST frame + silence for N s (room for an opening card); every edited time counts from the start of the hold
  "overlays": [                         # stage asset types (default place "stage": fills the top part, hard cut in/out):
     {"type": "archive", "url": "https://youtu.be/...", "section": "1:02-1:05", "file": "assets/a.mp4", "on_word": "factory", "dur": 2.5},  # scripts/archive.py fetches when file is missing
     {"type": "stock",   "query": "assembly line", "file": "assets/s.mp4", "at": 9.0, "dur": 2.5},                                       # scripts/pexels.py fetches (skipped with a message when there is no key)
     {"type": "screen",  "file": "assets/rec.mov", "src_start": 4.0, "crop": "1200:800:300:200", "on_word": "dashboard", "dur": 3},      # user-supplied recording, fit inside the stage
     {"type": "chart",   "chart": {"kind": "bar", "title": "$221M a month", "labels": ["2025","2026"], "values": [37, 221], "prefix": "$", "suffix": "M"}, "at": 12, "dur": 3},
     {"type": "card",    "title": "Who this is for", "items": ["coaches", "speakers", "anyone with a message"], "at": 15, "dur": 3},
     {"type": "logos",   "files": ["assets/a.png", "assets/b.png"], "title": "", "at": 18, "dur": 2.5},
     {"type": "endcard", "text": "see details<br>yourdomain.com", "logo": "assets/logo.png", "dur": 2.0},                               # full frame, last 2 s by default (at = end - dur)
     {"type": "titlecard", "role": "open", "tag": "Lesson 02", "course": "My Course", "title": ["Build a studio", "that's always ready."], "hl": ["always ready."], "excuse": "..."},   # opening card over "head" (wide videos only); builds on, then leaves to show the speaker
     {"type": "sidepanel", "side": "right", "on_word": "five", "dur": 24, "kicker": "Five reasons", "title": ["Why we stop"], "numbered": True,                          # wide videos: the speaker moves over, the points land as they are said
      "items": [{"text": "I have to set up every time.", "on_word": "set up", "strike_on_word": "module one"}], "note": {"text": ["Pick one."], "on_word": "pick"}},      # colors, paper and faces come from the plan's "look" (reference/looks.md)
     {"type": "titlecard", "role": "close", "tag": "Up next · Lesson 03", "title": ["Light, sound, framing."], "move": ["Pick your one spot."]},                                       # closing card over "tail"; "look": "plain" | "paper", "photo": a cutout PNG; config "titlecards" holds the defaults (reference/titlecards.md)
     {"type": "pixel_list", "title": "3 things i'll cover", "items": ["...", "...", "..."], "at": 0, "dur": 12,                          # free overlay: list card, item lines mosaic-pixelated
      "reveal": [{"on_word": "first", "after_src": 10}, 7.9, {"on_word": "third"}], "style": {"y": 0.62}}                               # each line clears 24 -> 12 -> 6 -> sharp (2 fr/step) at its reveal (word or edited s); pixel_list.py
  ],
  "brand": {"font": "My Brand Font", "color": "#EAC11E"}   # optional: overrides the brand block of <skill>/config.json for this plan (behind-words, chips, charts, paper bg)
}
User-specific defaults (brand font + colour, caption font/size/colour, Chrome path, key files) come from <skill>/config.json
via scripts/skillconfig.py; a plan always wins over the config."""
import json, os, re, subprocess, sys, math, hashlib, time, shutil, platform
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from words_to_ass import build_ass, build_srt, build_events, ass_to_hex
from skillconfig import CFG, vision_problem
from publish import publish, rendering_path, discard, RenderInvalid, refuse_if_approved

def node(args):
    """run one of the Chrome renderers; they print their own one-line reason when something is missing (puppeteer-core, Chrome)"""
    import draw                                                  # here, or through the review page when this is inside an editing run (scripts/draw.py)
    if draw.run(["node"] + args)[0]: sys.exit(f"{os.path.basename(args[0])} failed (see the message above)")

STAGE_TYPES = ("archive", "stock", "screen", "chart", "card", "logos")   # default place: the stage above the speaker
MEDIA_TYPES = ("video", "gif", "archive", "stock", "screen")              # frames come from a video file

def probe(path):
    j = json.loads(subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format", path],
                                  capture_output=True, text=True, check=True).stdout)
    v = next(s for s in j["streams"] if s["codec_type"] == "video")
    a = next((s for s in j["streams"] if s["codec_type"] == "audio"), None)
    n, d = v["r_frame_rate"].split("/")
    # a rotation flag (a camera shot sideways: Canon -90, some phones 90) is applied by ffmpeg's decoder, so the frames the filters see are the
    # DISPLAY size: swap width/height here so every crop/zoom is computed on what actually arrives (Nov 4 2026, Canon R vertical clips)
    rot = next((abs(float(sd.get("rotation", 0))) for sd in v.get("side_data_list", []) if "rotation" in sd), abs(float(v.get("tags", {}).get("rotate", 0) or 0)))
    w, h = (int(v["height"]), int(v["width"])) if rot % 180 == 90 else (int(v["width"]), int(v["height"]))
    if rot % 180 == 90: print(f"source carries a {rot:.0f} degree rotation flag: treating it as {w}x{h}")
    return {"w": w, "h": h, "fps": float(n) / float(d), "fps_frac": f"{n}/{d}", "fps_num": int(n), "fps_den": int(d),
            "dur": float(j["format"]["duration"]), "audio": a is not None, "nb_frames": int(v.get("nb_frames", 0) or 0)}

def has_filter(name):
    # packaged copy: this ffmpeg can burn captions itself (libass), the one the kit was made with cannot. "auto" therefore keeps
    # drawing captions with Chrome, so they look the way they were designed; a plan that says "engine": "ass" still gets libass.
    if name == "ass" and not os.environ.get("SHORTFORM_LIBASS"): return False
    r = subprocess.run(["ffmpeg", "-hide_banner", "-h", f"filter={name}"], capture_output=True, text=True)
    return "Unknown filter" not in (r.stdout + r.stderr)

_LEAD = {}
def sfx_lead_ms(wav):
    """milliseconds from a sound file's start to its onset (first sample within 20 dB of the peak, at most 60), cached per file.
    The generated set carries 30-45 ms of lead-in (earshot timeline read our pops 28-48 ms late, Nov 3 2026); placing the onset on the cue removes that."""
    if wav not in _LEAD:
        import array
        r = subprocess.run(["ffmpeg", "-v", "error", "-i", wav, "-ac", "1", "-ar", "48000", "-f", "f32le", "-"], capture_output=True)
        a = array.array("f"); a.frombytes(r.stdout[: len(r.stdout) // 4 * 4]); peak = max((abs(x) for x in a), default=0.0)
        idx = next((k for k, x in enumerate(a) if abs(x) >= peak * 0.1), 0) if peak > 0 else 0   # -20 dB of peak = audible
        _LEAD[wav] = min(60.0, idx / 48.0)   # capped: a slow-rising swipe is placed by its start, never pulled more than 60 ms early
    return _LEAD[wav]

def load_audio(path):
    """16 kHz mono samples of the source audio (transcribe.sh writes work/audio.wav); None if missing."""
    if not os.path.exists(path): return None
    import struct
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "s16le", "-ac", "1", "-ar", "16000", "-"], capture_output=True).stdout
    return struct.unpack(f"<{len(raw)//2}h", raw)

def energy_valley(sm, a, b, hop=0.01):
    """time of the quietest 20 ms window between a and b"""
    best, bt = None, a
    t = a
    while t + 0.02 <= b:
        seg = sm[int(t * 16000):int((t + 0.02) * 16000)]
        e = sum(x * x for x in seg)
        if best is None or e <= best * 1.05: best, bt = min(e, best) if best is not None else e, t + 0.01   # ties -> latest
        t += hop
    return bt

def skip_click(sm, t0, t1):
    """a lip smack / mic bump right before the first word of a take: a burst under 40 ms (> -12 dBFS), then >= 30 ms of quiet
    (< -17 dBFS), then the voice. Returns the time to cut at instead (end of that quiet, 20 ms early) or None."""
    if sm is None or t1 - t0 < 0.08: return None
    win = 0.005; n = int((t1 - t0) / win)
    pk = [max((abs(x) for x in sm[int((t0 + k * win) * 16000):int((t0 + (k + 1) * win) * 16000)]), default=0) / 32768.0 for k in range(n)]
    loud = [p > 0.25 for p in pk]; quiet = [p < 0.14 for p in pk]      # burst > -12 dBFS, quiet < -17 dBFS (room after a smack sits near -25)
    k = 0
    while k < n:
        if not loud[k]: k += 1; continue
        j = k
        while j < n and not quiet[j]: j += 1
        q = j
        while q < n and quiet[q]: q += 1
        if (j - k) * win <= 0.04 and (q - j) * win >= 0.03 and q < n: return round(t0 + q * win - 0.02, 3)
        k = max(q, k + 1)
    return None

def peak_guard(path, ceiling=-1.0):
    # a 10-20 ms click (lip smack, plosive) overshoots the limiter once AAC encodes it: re-limit the audio only, video copied
    def peak(f):
        r = subprocess.run(["ffmpeg", "-hide_banner", "-i", f, "-vn", "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True).stderr
        m = re.search(r"max_volume: (-?[0-9.]+) dB", r); return float(m.group(1)) if m else None
    first = peak(path)
    if first is None or first <= ceiling: return
    tmp = os.path.splitext(path)[0] + ".peakguard.mp4"; limit = 0.8; now = first
    for _ in range(3):                                   # the codec overshoots again on the same click, so step the ceiling down until it lands
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", path, "-map", "0:v", "-map", "0:a", "-c:v", "copy", "-af", f"alimiter=limit={limit:.3f}:attack=1:release=40:level=0",
                        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", tmp], check=True)
        now = peak(tmp)
        if now is None or now <= ceiling: break
        limit *= 10 ** (-(now - ceiling + 0.3) / 20)
    if now is not None and now > ceiling:               # still over: the overshoot does not track the limiter, so finish with a plain trim of the whole track
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", path, "-map", "0:v", "-map", "0:a", "-c:v", "copy", "-af", f"alimiter=limit=0.8:attack=1:release=40:level=0,volume={ceiling - now - 0.3:.2f}dB",
                        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", tmp], check=True)
        now = peak(tmp)
    os.replace(tmp, path); print(f"peak guard: audio peaked at {first} dBFS after encoding, re-limited to {now} dBFS (video untouched)")

def cap_track(evs, caps, n, fps, boil=None):
    """the caption picture for each output frame -> [file name inside `caps`] * n. Frame-locked: frame i shows the event
    whose time holds the middle of that frame, else the blank. This list IS the caption track; no file is made per frame."""
    out, j = [], 0
    for i in range(n):
        t = (i + 0.5) / fps
        while j < len(evs) and evs[j]["end"] <= t: j += 1
        # boil: drawing k on a global clock, a new drawing every 1/fps s (4/s at 30 fps = every 7-8 frames, like the reference reel)
        dk = f"-d{int(i / fps * boil['fps'] + 1e-9) % int(boil['drawings'])}" if boil else ""
        out.append(f"cap-{j:04d}{dk}.png" if j < len(evs) and evs[j]["start"] <= t < evs[j]["end"] else "blank.png")
    return out

def feed_frames(proc, files):
    """write one PNG per output frame to the encoder's standard input, in order. Each distinct picture is read from disk once."""
    blobs = {}
    try:
        for f in files:
            b = blobs.get(f)
            if b is None:
                with open(f, "rb") as fh: b = blobs[f] = fh.read()
            proc.stdin.write(b)
    except (BrokenPipeError, OSError): pass                      # the encoder stopped early: its exit code says why
    finally:
        try: proc.stdin.close()
        except OSError: pass

def even(x): return int(math.ceil(x / 2.0) * 2)

def remap_words(words, segments, t0=0.0):
    """Map source-time words onto the edited timeline. A word belongs to the segment its START falls in
    (ends are unreliable for the last word before a pause). Words carry "seg" (the take they came from) so captions
    never group across a cut; a layout change inside one take is not a cut."""
    out, warn, t = [], [], t0          # t0: the edit starts after a held first frame ("head")
    joins = {round(segments[i]["out"], 3) for i in range(len(segments) - 1) if abs(segments[i]["out"] - segments[i + 1]["in"]) < 1e-3}  # contiguous: nothing removed
    for si, seg in enumerate(segments):
        a, b = seg["in"], seg["out"]
        a_join, b_join = round(a, 3) in joins, round(b, 3) in joins
        for w in words:
            if a <= w["start"] < b:
                if not b_join and w["end"] > b + 0.05 and (w["end"] - w["start"]) < 0.9:
                    warn.append(f"cut lands inside the word '{w['w']}' ({w['start']:.2f}-{w['end']:.2f}s) at the END of segment {a}-{b}")
                out.append({"w": w["w"], "start": t + w["start"] - a, "end": min(t + (b - a), t + w["end"] - a), "seg": seg.get("take", si), "src": w["start"]})
            elif not a_join and w["start"] < a < w["end"] - 0.05 and (w["end"] - w["start"]) < 0.9:
                warn.append(f"cut lands inside the word '{w['w']}' ({w['start']:.2f}-{w['end']:.2f}s) at the START of segment {a}-{b}")
                # keep its caption, clamped to the in-point: whisper/join-trim often put a take's FIRST word a few
                # frames before the cut ("I've" at 73.40, cut at 73.45), and dropping it lost the opening word (Nov 18 2026)
                out.append({"w": w["w"], "start": t, "end": min(t + (b - a), t + w["end"] - a), "seg": seg.get("take", si), "src": a})
        t += b - a
    return out, warn, t

CUTS = []                                                         # where the finished video cuts, in edited seconds (set once the cut list is final)
def find_word_time(spec, words_edited, label):
    """edited-timeline start for an overlay/effect: "at" seconds, or the first "on_word" match after "after" (+ "offset").
    Source-time forms for long-form plans that get re-paced: "at_src" / "after_src" are seconds in the RAW footage (the
    transcript's own times); they map onto the edited timeline through the nearest kept word, so a new pacing pass moves
    every callout with the footage instead of leaving it on a stale edited second."""
    if "at" in spec: return spec["at"]
    if "cut" in spec or "cut_near" in spec:                       # on a cut of the finished video: the 1st, 2nd ..., or the one nearest a time
        if not CUTS: print(f"WARN {label}: this video has no cuts"); return None
        if "cut" in spec:
            if not 1 <= int(spec["cut"]) <= len(CUTS): print(f"WARN {label}: there are {len(CUTS)} cuts, not {spec['cut']}"); return None
            c = CUTS[int(spec["cut"]) - 1]
        else: c = min(CUTS, key=lambda x: abs(x - float(spec["cut_near"])))
        return max(0.0, c + spec.get("offset", 0.0))
    if "at_src" in spec:
        prev = [w for w in words_edited if w.get("src", 0) <= spec["at_src"]]
        if not prev: print(f"WARN {label}: at_src before the first kept word"); return None
        w = max(prev, key=lambda w: w["src"]); return w["start"] + (spec["at_src"] - w["src"]) + spec.get("offset", 0.0)
    key = ("src", spec["after_src"]) if "after_src" in spec else ("start", spec.get("after", 0))
    m = [w for w in words_edited if w["w"].lower().strip(".,!?;:\"'") == spec["on_word"].lower() and w.get(key[0], 0) >= key[1]]
    if not m: print(f"WARN {label}: word not found", spec.get("on_word")); return None
    return m[0]["start"] + spec.get("offset", 0.0)

def said_at(ov, words_edited):
    """where a line starts: the first place (after `after` / `after_src`) its opening words are said in a row: 4 of them, else 3, else 2"""
    norm = lambda w: re.sub(r"[^\w']", "", str(w).lower().replace("\u2019", "'")); toks = [norm(t) for t in ov["say"].split()]; ws = [norm(w["w"]) for w in words_edited]
    key, lo = ("src", ov["after_src"]) if "after_src" in ov else ("start", ov.get("after", 0))
    for n in (4, 3, 2):
        if len(toks) < n: continue
        for i in range(len(ws) - n + 1):
            if words_edited[i].get(key, 0) >= lo and ws[i:i + n] == toks[:n]: return words_edited[i]["start"]
    return None

def typed_letters(ov, t0, fps, words_edited, k, dur=None, cps=28):
    """For words typed as they are said: each word with the frame (from t0) every letter of it lands. At most `cps` letters a second."""
    toks = str(ov.get("say", "")).split(); D = dur or 3.0 + 0.6 * len(toks)
    ws = highlight_words({"text": ov["say"], **({"on_word": ov["on_word"]} if ov.get("on_word") else {})}, t0, D, fps, words_edited, k); last = 0
    for j, o in enumerate(ws):
        f0 = max(o["f"], last); n = len(o["w"]); nf = ws[j + 1]["f"] if j + 1 < len(ws) else f0 + n * fps / cps
        step = min(fps / cps, max(0.0, nf - f0) / (n + 1)) if j + 1 < len(ws) else fps / cps
        o["l"] = [int(round(f0 + q * step)) for q in range(n)]; last = o["l"][-1]
    return ws

def typing_wav(times, out_wav, seed=7):
    """one soft key tap per letter (closer than 45 ms: one tap), each a little different in pitch, time and level so it is not a machine. Made here: a dull 35 ms knock with a breath of noise, no file needed."""
    import array, math, wave, random
    rnd = random.Random(seed); keep = []; sr = 48000; L = int(0.045 * sr)
    for t in times:
        if not keep or t - keep[-1] >= 0.045: keep.append(t)
    buf = array.array("f", bytes(4 * (int((keep[-1] + 0.4) * sr) + L)))
    for n, t in enumerate(keep):
        g = 0.55 + 0.45 * rnd.random(); hz = rnd.uniform(215, 285); o = max(0, int((t + (rnd.uniform(-0.006, 0.006) if n else 0)) * sr)); low = 0.0
        for q in range(L):
            x = q / sr; low += 0.22 * (rnd.uniform(-1, 1) - low)
            buf[o + q] += g * min(1.0, x / 0.0012) * (0.8 * math.sin(2 * math.pi * hz * x) * math.exp(-x / 0.009) + 1.1 * low * math.exp(-x / 0.005))
    sc = 0.7 / (max(abs(x) for x in buf) or 1.0); pcm = array.array("h", (int(max(-32767.0, min(32767.0, x * sc * 32767))) for x in buf))
    os.makedirs(os.path.dirname(out_wav), exist_ok=True); tmp = out_wav + ".tmp.wav"
    with wave.open(tmp, "wb") as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(pcm.tobytes())
    os.replace(tmp, out_wav)

def highlight_words(ov, t0, D, fps, words_edited, k):
    """For a `highlight` callout: each word of the text with the frame (from t0) it is said. Words are matched in order
    against the edited transcript inside the window; a word that is not found is spread evenly between its neighbours."""
    norm = lambda w: w.lower().strip(".,!?;:\"'()")
    toks = str(ov.get("text", "")).split(); nfr = int(round(D * fps))
    cand = [w for w in words_edited if t0 - 3.0 <= w["start"] <= t0 + D + 0.3]   # words said just before the quote appears land at frame 0 (already lit)
    fr = lambda j: max(0, int(round((cand[j]["start"] - t0) * fps)))
    # anchor first: the token that is the overlay's on_word is pinned to the occurrence nearest t0; tokens before it are matched
    # backwards (nearest earlier occurrence), tokens after it forwards. A plain left-to-right match grabbed an earlier "I'm" 3 s
    # back and the marker sat lit on it while the real one was said (letter 13 v2, 0:54).
    anchor = ov.get("on_word"); ai = next((j for j, t in enumerate(toks) if anchor and norm(t) == norm(anchor)), None)
    out = [{"w": t, "f": None} for t in toks]
    if ai is not None:
        occ = [j for j in range(len(cand)) if norm(cand[j]["w"]) == norm(anchor)]
        if occ:
            aj = min(occ, key=lambda j: abs(cand[j]["start"] - t0)); out[ai]["f"] = fr(aj)
            pos = aj
            for ti in range(ai - 1, -1, -1):
                hit = next((j for j in range(pos - 1, -1, -1) if norm(cand[j]["w"]) == norm(toks[ti])), None)
                if hit is None: continue
                out[ti]["f"] = fr(hit); pos = hit
            pos = aj
            for ti in range(ai + 1, len(toks)):
                hit = next((j for j in range(pos + 1, len(cand)) if norm(cand[j]["w"]) == norm(toks[ti])), None)
                if hit is None: continue
                out[ti]["f"] = fr(hit); pos = hit
    else:
        pos = 0
        for ti, tok in enumerate(toks):
            hit = next((j for j in range(pos, len(cand)) if norm(cand[j]["w"]) == norm(tok)), None)
            if hit is None: continue
            out[ti]["f"] = fr(hit); pos = hit + 1
    known = [o["f"] for o in out if o["f"] is not None]
    if not known: print(f"WARN overlay {k} highlight: none of the words found near {t0:.2f}s; spreading evenly"); known = []
    for j, o in enumerate(out):      # fill the gaps: evenly between the previous and next known frame (or across the window)
        if o["f"] is not None: continue
        prev = max([x["f"] for x in out[:j] if x["f"] is not None], default=0)
        nxt_i = next((i2 for i2 in range(j + 1, len(out)) if out[i2]["f"] is not None), None)
        nxt = out[nxt_i]["f"] if nxt_i is not None else max(prev + 1, nfr - 6)
        span = (nxt_i if nxt_i is not None else len(out)) - j + 1; o["f"] = int(prev + (nxt - prev) * 1 / span)
        out[j] = o
    if len(known) < len(toks): print(f"overlay {k} highlight: {len(known)}/{len(toks)} words matched the transcript, the rest spaced evenly")
    return out

def main():
    args = sys.argv[1:]
    dry = "--dry-run" in args
    stills = int(args[args.index("--stills") + 1]) if "--stills" in args else 0
    nocache = "--no-cache" in args
    soft = "--x264" in args
    plan_path = next(a for a in args if a.endswith(".json"))
    base = os.path.dirname(os.path.abspath(plan_path))
    P = json.load(open(plan_path))
    absp = lambda p: p if os.path.isabs(p) else os.path.join(base, p)
    src = absp(P["source"]); out = absp(P["output"]); outdir = os.path.dirname(out)
    try: refuse_if_approved(out)
    except RenderInvalid as ex: sys.exit(str(ex))
    # ---- preflight: say what is missing in one line instead of a traceback (INSTALL.md has the fixes)
    for tool, how in (("ffmpeg", "brew install ffmpeg"), ("ffprobe", "brew install ffmpeg")):
        if not shutil.which(tool): sys.exit(f"{tool} not found: {how} (see INSTALL.md)")
    if not os.path.exists(src): sys.exit(f"source not found: {src} (paths in a plan are relative to the plan file)")
    for key, hint in (("words", "run scripts/transcribe.sh first"), ("silences", "written by scripts/transcribe.sh"), ("silences_tight", "written by scripts/transcribe.sh")):
        if P.get(key) and not os.path.exists(absp(P[key])): sys.exit(f"{key} file not found: {absp(P[key])} ({hint})")
    LOOK = None
    if P.get("look"):
        import looks as _looks
        LOOK = _looks.resolve(P["look"], CFG)
        if LOOK: print(f"look: {LOOK['name']}" + (f" (made from {LOOK['from']})" if LOOK["from"] != LOOK["id"] else ""))
        else: print(f"WARN look '{P['look']}' is not one there is; the settings are used (scripts/looks.py lists them)")
    if any(isinstance(o, dict) and o.get("type") == "move" for o in P.get("overlays") or []):      # a Move by name becomes the pieces that draw it (scripts/moves.py)
        import moves as _moves
        _one = None
        if P.get("_preview_move"): _one = _moves.read(absp(P["_preview_move"]))
        for _l in _moves.expand(P, CFG, {**CFG["brand"], **P.get("brand", {})}, LOOK, absp, _one): print(_l)
    if LOOK and not (P.get("captions") or {}).get("preset"):                       # the look's caption face and color, under anything the plan says
        _c = P.get("captions") or {"enabled": True}; _w = {"weight": 400 if "Marker Felt" in str(LOOK["captions"].get("font")) else 800, "stroke": 0, "letterSpacing": "normal"}
        P["captions"] = {**LOOK["captions"], **_c, "png": {**({} if "font" in _c else _w), **(_c.get("png") or {})}}
        if "font" not in _c: P["captions"].setdefault("boil", False)
    cap0 = P.get("captions", {"enabled": True})
    needs_node = bool(P.get("overlays") or P.get("text_behind") or P.get("treatments")) or \
        bool(cap0.get("enabled", True) and P.get("words") and (cap0.get("engine", "auto") == "png" or (cap0.get("engine", "auto") == "auto" and not has_filter("ass"))))
    if needs_node and not shutil.which("node"):
        msg = "node not found: brew install node, then  cd scripts && npm install  (Chrome renders the captions and overlays; see INSTALL.md)"
        if dry: print("WARN " + msg)
        else: sys.exit(msg)
    if platform.system() != "Darwin":
        print("WARN not macOS: hardware encoding (videotoolbox) is off and libx264 is used; person masks (Apple Vision) are unavailable here")
        soft = True; P.pop("hwaccel", None)
    BRAND = {**CFG["brand"], **P.get("brand", {})}   # brand font / colour for behind-words, chips, charts, paper: config.json, overridden by the plan
    os.makedirs(outdir, exist_ok=True)
    info = probe(src)
    if not info["audio"]: sys.exit("source has no audio track; this assembler expects speech on the A-roll")
    def unit(v, default, what):
        """a 0..1 number from a plan, or the default with a warning: these values go into the encoder's filter text, so nothing but a number in range may pass"""
        try:
            x = float(v)
            if x != x or isinstance(v, bool): raise ValueError
        except (TypeError, ValueError): print(f"WARN {what} is not a number ({str(v)[:40]!r}); using {default}"); return default
        if not 0.0 <= x <= 1.0: print(f"WARN {what} {x:g} is outside 0 to 1; using {min(1.0, max(0.0, x)):g}")
        return min(1.0, max(0.0, x))
    W, H = P.get("width", 1080), P.get("height", 1920); fx = unit(P.get("focus", 0.5), 0.5, "the plan's focus"); fx_focus = fx
    # "eyeline": source-frame fraction where the eyes sit (face top + 0.4 x face height from framing.json when "auto"); every
    # punch-in then crops so the eyes land on "eyeline_at" (default 1/3, the top-third line) instead of drifting up with a centre crop
    eye = P.get("eyeline"); eye_at = P.get("eyeline_at", 1 / 3)
    if eye == "auto":
        try:
            fr = json.load(open(os.path.join(os.path.dirname(absp(P["words"])), "framing.json")))["face"]; eye = fr["top"] + 0.4 * (fr["bottom"] - fr["top"])
        except Exception: eye = None
    def crop_fy(z):
        """fraction of the spare height (ih-oh) to cut above the window at zoom z so eye*ih - y == oh*eye_at"""
        if not eye or z <= 1.0: return 0.5
        return round(max(0.0, min(1.0, (eye * z - eye_at) / (z - 1.0))), 4)
    if eye: print(f"eyeline {eye:.3f} of the source -> crop focus y {crop_fy(1.12)} @1.12, {crop_fy(1.22)} @1.22 (target {eye_at:.3f})")
    fps = P.get("fps") or info["fps"]; fps_str = str(P["fps"]) if P.get("fps") else info["fps_frac"]   # exact fraction (24000/1001) for filters
    def grid(t): return round(round(t * fps) / fps, 6)                                                  # snap a time to the source frame grid
    def frames(d): return int(round(d * fps))
    segs = P["segments"]
    if P.get("silences"):   # snap cuts to real speech edges: start = silence end - pad_in, end = silence start + pad_out
        sil = [tuple(map(float, l.split())) for l in open(absp(P["silences"])) if l.strip()]
        wsrc = json.load(open(absp(P["words"]))) if P.get("words") else []
        # ends use the "tight" map (louder threshold) when given: breath and movement after a word are not speech
        silt = [tuple(map(float, l.split())) for l in open(absp(P["silences_tight"])) if l.strip()] if P.get("silences_tight") else sil
        pin, pout = P.get("pad_in", 0.15), P.get("pad_out", 0.08)
        audio = load_audio(absp(P.get("audio", os.path.join(os.path.dirname(P["words"]), "audio.wav")))) if P.get("words") else None
        for sg in segs:
            a, b = sg["in"], sg["out"]
            inside = [w for w in wsrc if a - 0.1 <= w["start"] < b]
            if not inside or sg.get("snap", True) is False: continue
            fw, lw = inside[0], inside[-1]
            prev = max([w["start"] for w in wsrc if w["start"] < lw["start"] - 0.05], default=0.0)
            # start: the silence that ends closest to the first word's onset; with no silence (mid-sentence join)
            # cut at the quietest 10 ms between the previous word and this one
            # whisper puts the start of a word that follows a pause early (its 'duration' swallows the pause): when the first word
            # looks longer than 0.5 s, accept a silence that ends up to that much later and take the LATEST one (the real onset).
            # The tight map joins in when the quiet map has nothing there (studio room tone sits above -45 dB).
            slack = max(0.0, min(1.5, (fw.get("end", fw["start"]) - fw["start"]) - 0.35))   # a 1.2 s "I" is a false start + pause + the real "I"
            cands = [e0 for s0, e0 in sil if fw["start"] - 0.6 <= e0 <= fw["start"] + 0.12]
            if not cands: cands = [e0 for s0, e0 in silt if e0 - s0 >= 0.25 and fw["start"] - 0.3 <= e0 <= fw["start"] + 0.12]
            late = [e0 for s0, e0 in sil + silt if e0 - s0 >= 0.25 and fw["start"] + 0.12 < e0 <= fw["start"] + 0.12 + slack] if not cands else []
            if late: cands = [max(late)]     # no silence at the whisper start: the word really starts after a pause whisper swallowed
            if cands and sg.get("snap_in", True):
                cand = round(max(0.0, min(cands, key=lambda e0: abs(e0 - fw["start"])) - pin), 3)
                cand = max(cand, round(fw["start"] - 0.25, 3))      # a pause that ends early (breath before the word) must not buy more than 0.25 s of lead-in
                ck = skip_click(audio, cand, fw["start"] + 0.08)    # a lip smack / mic bump between the silence end and the word: start after it
                if ck and cand < ck < b - 0.15: print(f"click skipped before {fw['w']!r}: {cand} -> {ck}"); cand = ck
                if cand < b - 0.15: sg["in"] = cand
            elif sg.get("snap_in", True) and audio is not None:
                sg["in"] = round(energy_valley(audio, fw["start"] - 0.2, fw["start"] + 0.02), 3)   # the LAST dip before the onset, never past it
            # end: the first real pause (>= 0.3 s, so stop consonants inside a word do not count) after the last word,
            # allowing for whisper placing a stretched word's start late
            nxt = min([w["start"] for w in wsrc if w["start"] > lw["start"] + 0.05], default=info["dur"])
            cands = [s0 for s0, e0 in silt if e0 - s0 >= 0.3 and max(prev + 0.1, lw["start"] - 0.3) <= s0 < nxt and s0 <= b + 0.8]
            if cands and sg.get("snap_out", True): sg["out"] = round(min(info["dur"], cands[0] + pout), 3)
            if (sg["in"], sg["out"]) != (a, b): print(f"snap {a}-{b} -> {sg['in']}-{sg['out']}")
    # ---- tighten: cut every in-take pause >= min down to `keep` seconds (two pieces, same zoom, a jump cut on the pause).
    #      Default map = the tight (-35 dB) map; a louder one (silencedetect -30 dB, "map") finds the studio pauses room tone hides.
    #      Words whose whisper start sits inside a removed pause really start at its end: they are moved so captions keep them.
    tg = P.get("tighten")
    if tg and P.get("silences"):
        tg = {} if tg is True else dict(tg)
        tmap = [tuple(map(float, l.split())) for l in open(absp(tg["map"])) if l.strip()] if tg.get("map") else silt
        mn, keep, edge = tg.get("min", 0.3), tg.get("keep", 0.12), tg.get("edge", 0.25)
        mrg = []                                             # silencedetect splits one long pause into back-to-back rows: join them, or only the first row gets cut
        for s0, e0 in sorted(tmap):
            if mrg and s0 - mrg[-1][1] < 0.03: mrg[-1] = (mrg[-1][0], max(mrg[-1][1], e0))
            else: mrg.append((s0, e0))
        tmap = mrg
        tsegs, removed = [], 0.0
        for sg in segs:
            if sg.get("tighten", True) is False or sg.get("snap", True) is False or "zoom_to" in sg: tsegs.append(sg); continue
            a, b = sg["in"], sg["out"]; cur = dict(sg)
            for s0, e0 in tmap:
                if e0 - s0 < mn or s0 < cur["in"] + edge or e0 > b - edge: continue
                ca, cb = round(s0 + keep / 2, 3), round(e0 - keep / 2, 3)
                if cb - ca < 0.08: continue
                if sum(1 for w in wsrc if ca <= w["start"] < cb) >= 2: continue   # two word starts packed in there: real speech whisper mistimed, not a pause (one lone start is whisper early: moved below)
                for w in wsrc:
                    if ca <= w["start"] < cb: w["start"] = cb; w["end"] = max(w.get("end", cb), cb + 0.12)
                first = dict(cur); first["out"] = ca; first["snap_out"] = False; first["tighten_join"] = True
                tsegs.append(first); cur = dict(cur); cur["in"] = cb; cur["snap_in"] = False
                removed += cb - ca; print(f"tighten {a}-{b}: cut {ca}-{cb} ({cb - ca:.2f}s pause -> {keep:.2f}s)")
            tsegs.append(cur)
        if len(tsegs) != len(segs): print(f"tighten: {len(tsegs) - len(segs)} pauses removed, {removed:.2f}s")
        segs = tsegs; P["segments"] = segs
    # ---- join trim (Nov 18 2026; the owner flagged dead air between cuts on four reels in a row): the snaps use the -45 / -35 dB
    #      maps, but breath tails and room tone between those and -30 dB still read as dead air. Measure every
    #      NON-contiguous join on the waveform at `db` (default -30, the same level the QA silencedetect uses) and trim the quiet
    #      on both sides so the join carries at most `max` s (lead-in <= `lead`). Speech = 20 ms above `db` (a lone 10 ms click is not).
    #      On by default; plan `"join_trim": false` turns it off, a segment's `"join_trim": false` keeps its own edges (a deliberate beat).
    jt = P.get("join_trim", True)
    if jt is not False and P.get("words"):
        jt = {} if jt is True else dict(jt)
        sm = load_audio(absp(P.get("audio", os.path.join(os.path.dirname(P["words"]), "audio.wav"))))
        if sm is not None:
            gmax, lead_max, thr = jt.get("max", 0.12), jt.get("lead", 0.05), 32768.0 * 10 ** (jt.get("db", -30) / 20.0)
            nfr = len(sm)
            def _loud(t):
                i0, i1 = int(t * 16000), int((t + 0.01) * 16000)
                if i0 < 0 or i1 > nfr or i1 <= i0: return False
                seg = sm[i0:i1]; return (sum(x * x for x in seg) / len(seg)) ** 0.5 > thr
            def _onset(t0, t1):
                t = t0
                while t + 0.02 <= t1:
                    if _loud(t) and _loud(t + 0.01): return t
                    t += 0.01
                return None
            def _offset(t0, t1):
                t = t1 - 0.01
                while t - 0.01 >= t0:
                    if _loud(t) and _loud(t - 0.01): return t + 0.01
                    t -= 0.01
                return None
            thr_soft = 32768.0 * 10 ** ((jt.get("db", -30) - 6) / 20.0)
            def _voice(t0, t1):          # any 80 ms run above db-6: a guard for soft speech (breath and room tone sit at -37 to -45 dB on the Canon studio mic; a lip click is 10-20 ms)
                run, t = 0, t0
                while t + 0.01 <= t1:
                    i0 = int(t * 16000); seg = sm[i0:i0 + 160]
                    run = run + 1 if seg and (sum(x * x for x in seg) / len(seg)) ** 0.5 > thr_soft else 0
                    if run >= 8: return True
                    t += 0.01
                return False
            _wl = locals().get("wsrc") or []     # the same word list tighten retimes (whisper starts run ~1 s early over a pause)
            def _move_words(a, b, to):                       # words whose start falls in a removed range [a, b) start at `to`, so captions survive
                for w in _wl:
                    if a <= w["start"] < b: w["start"] = to; w["end"] = max(w.get("end", to), to + 0.12)
            ntrim, cut = 0, 0.0
            # a piece with no speech in it at all (tighten can leave 0.4 s of room tone + a lip click between two pauses) is dead air: drop it
            keep_segs, dropped = [], []
            for sg in segs:
                if sg.get("join_trim", True) is not False and "zoom_to" not in sg and _onset(sg["in"], sg["out"]) is None \
                        and not _voice(sg["in"], sg["out"]):
                    print(f"join trim: dropped a {sg['out'] - sg['in']:.2f}s piece with no speech ({sg['in']:.2f}-{sg['out']:.2f})"); cut += sg["out"] - sg["in"]
                    dropped.append((sg["in"], sg["out"])); continue
                keep_segs.append(sg)
            for a0, b0 in dropped:      # a word whisper stamped inside the dropped piece really starts in the next one (checked Nov 18 2026: "And I'd", "Which")
                nxt = next((x["in"] for x in keep_segs if x["in"] >= b0 - 0.001), None)
                if nxt is not None: _move_words(a0, b0, nxt)
            segs = keep_segs; P["segments"] = segs
            for i, sg in enumerate(segs):
                if sg.get("join_trim", True) is False: continue
                prev = segs[i - 1] if i else None
                if prev is not None and abs(prev["out"] - sg["in"]) < 0.002: continue          # contiguous (layout split, snap zoom)
                on = _onset(sg["in"], min(sg["out"], sg["in"] + 0.8))
                L = (on - sg["in"]) if on is not None else 0.0
                T = 0.0
                if prev is not None and prev.get("join_trim", True) is not False:
                    off = _offset(max(prev["in"], prev["out"] - 0.8), prev["out"])
                    T = (prev["out"] - off) if off is not None else 0.0
                if T + L <= gmax: continue
                kL = min(L, lead_max); kT = min(T, max(0.0, gmax - kL))
                if L - kL > 0.005 and sg["in"] + (L - kL) < sg["out"] - 0.15:
                    _move_words(sg["in"], sg["in"] + (L - kL), round(sg["in"] + (L - kL), 3))
                    sg["in"] = round(sg["in"] + (L - kL), 3); sg["snap_in"] = False; cut += L - kL
                if prev is not None and T - kT > 0.005 and prev["out"] - (T - kT) > prev["in"] + 0.15:
                    prev["out"] = round(prev["out"] - (T - kT), 3); prev["snap_out"] = False; cut += T - kT
                ntrim += 1
                print(f"join trim @{sg['in']:.2f}: {T:.2f}s tail + {L:.2f}s lead -> {kT:.2f} + {kL:.2f}")
            if ntrim: print(f"join trim: {ntrim} joins, {cut:.2f}s of quiet removed (max {gmax}s per join at {jt.get('db', -30)} dB)")
    # ---- word check (Dec 18 2026; a real testimonial ended a piece on "creating" where the transcript stamped the end of the
    #      word, the render said "create", and it took the owner four notes to get the word back). Every real cut is measured
    #      AFTER the snaps and the join trim, so it is the cut that will be rendered: see scripts/word_check.py for the signals.
    #      A CONFIRMED cut that has a later (for an end) or earlier (for a start) time at which the whole word is heard is
    #      moved there: speech is only ever added. An UNCERTAIN cut is reported and never moved. Plan "word_check": "report"
    #      reports without moving, false turns it off; a segment's "word_check": false keeps its own edges.
    WORDCHECK = None
    wc_mode = P.get("word_check", "fix")
    if wc_mode is not False and P.get("words") and not P.get("preview"):
        try:
            import word_check as wcm
            wav = absp(P.get("audio", os.path.join(os.path.dirname(P["words"]), "audio.wav")))
            wc_words = json.load(open(absp(P["words"])))
            ear = wcm.Ear(cache_dir=os.path.join(os.path.dirname(absp(P["words"])), "cache", "wordcheck"))
            WORDCHECK = wcm.check(segs, wc_words, wav, ear); moved = []
            for r in WORDCHECK["findings"]:
                sg = segs[r["piece"]]
                # Only a cut where the speech model HEARS a broken word is moved (December 18 2026). On four fresh edits that sign was
                # right every time it fired; the two sound-only signs confirmed five more cuts that nobody has checked by ear, so
                # those are reported and left for the person. Plan "word_check": "fix-all" moves every confirmed cut, as before.
                heard = r.get("heard_differs") and r.get("kind") == "cut short"
                if r["verdict"] == "confirmed" and "suggest" in r and (wc_mode == "fix-all" or (wc_mode == "fix" and heard)) and sg.get("word_check", True) is not False:
                    key = "out" if r["side"] == "out" else "in"; was = sg[key]
                    if (r["suggest"] - was) * (1 if key == "out" else -1) > 0:
                        sg[key] = round(r["suggest"], 3); r["moved"] = {"from": was, "to": sg[key]}; moved.append(r)
                        print(f"word check: kept the whole of \"{r.get('word_at_cut') or r['word']}\": the {'end' if key == 'out' else 'start'} of piece {r['piece'] + 1} moved from {was:.2f} to {sg[key]:.2f} ({abs(sg[key] - was) * 1000:.0f} ms more of the recording)")
                        continue
                print("word check: " + wcm.say(r) + ("" if r["verdict"] != "confirmed" else "  (not moved: have a listen)" if not heard and wc_mode == "fix" else "  (not moved)"))
            WORDCHECK["moved"] = len(moved)
            left = [r for r in WORDCHECK["findings"] if r["verdict"] == "confirmed" and "moved" not in r]
            print(f"word check: {WORDCHECK['cuts']} cuts, {len(moved)} moved to keep a whole word, {len(left)} confirmed and not moved, {WORDCHECK['uncertain']} uncertain" + (f" ({WORDCHECK['listened']} clips heard)" if WORDCHECK["listened"] else ""))
        except Exception as ex:                                  # a check never stops a render: no speech model, no 16 kHz sound, an odd transcript
            print(f"word check: skipped ({type(ex).__name__}: {str(ex)[:120]})"); WORDCHECK = None
    for s in segs:
        s["in"], s["out"] = grid(s["in"]), grid(s["out"])
        if not (0 <= s["in"] < s["out"] <= info["dur"] + 0.01): sys.exit(f"bad segment {s} (source is {info['dur']:.2f}s)")
    # ---- framing report (head/face box) drives caption placement, behind-words and the split-layout crop
    framing_full, framing = None, None
    if P.get("words"):
        fjp = os.path.join(os.path.dirname(absp(P["words"])), "framing.json")
        if os.path.exists(fjp): framing_full = json.load(open(fjp)); framing = framing_full.get("suggest")
    # ---- layout: resolve overlay times on the edited timeline FIRST (they do not depend on where layout changes are),
    #      then cut the segments at every layout change so each piece is rendered full or split: joins are contiguous
    #      and on the frame grid, so nothing is duplicated or dropped
    SCRIPTS = os.path.dirname(os.path.abspath(__file__))
    words_src = wsrc if (P.get("silences") and P.get("words")) else (json.load(open(absp(P["words"]))) if P.get("words") else [])   # wsrc carries the tighten retimes
    head = float(P.get("head", 0) or 0); head_fr = frames(head); head = head_fr / fps      # hold the FIRST frame + silence for N s (an opening card plays there); every edited time below counts from the start of the hold
    we0, _, total0 = remap_words(words_src, segs, head)
    _acc = head; CUTS.clear()
    for _i, _s in enumerate(segs):
        _p = segs[_i - 1] if _i else None                          # a punch-in with nothing taken out is a cut to whoever is watching
        if _i and (abs(_s["in"] - _p["out"]) > 0.02 or any(_s.get(q) != _p.get(q) for q in ("zoom", "focus", "layout"))): CUTS.append(round(_acc, 4))
        _acc += _s["out"] - _s["in"]
    stage_cfg = {"ratio": 0.5, "bg": "#0a0a0a", "zoom": 1.0, "headroom": 60, "eyeline_at": 0.38, "lock_zoom": True}; stage_cfg.update(P.get("stage", {}))
    PH = even(H * stage_cfg["ratio"]); STAGE_H = H - PH                      # speaker panel height, stage height
    SPK_TOP = stage_cfg.get("speaker", "bottom") == "top"                    # the owner, Nov 18 2026: "my video on the TOP half, the calculator on the bottom half"
    PANEL_Y, STAGE_Y = (0, PH) if SPK_TOP else (STAGE_H, 0)                  # y of the speaker panel / the stage in the frame
    SPLIT_LINE = PH if SPK_TOP else STAGE_H                                  # the dividing line (captions sit on it while split)
    tail = float(P.get("tail", 0) or 0); tail_fr = frames(tail); tail = tail_fr / fps
    overlays = []; ov_caption_gaps = []   # overlays with "captions": false hide the captions while they are up (a split-stage text card)
    for k, ov in enumerate(P.get("overlays", [])):
        ov = dict(ov); ov["place"] = ov.get("place", "stage" if ov["type"] in STAGE_TYPES else ("full" if ov["type"] in ("endcard", "titlecard", "sidepanel", "scene") else "free"))
        if ov["type"] == "sidepanel":   # half the frame for words, the speaker in the other half (wide videos)
            if W < H: print(f"WARN overlay {k} sidepanel: side panels are for wide (16:9) videos; use a card or the split stage on a tall one; skipped"); continue
            _sp = {q: v for q, v in (CFG.get("sidepanel") or {}).items() if not q.startswith("_")}
            ov["style"] = {**_sp, **((LOOK or {}).get("sidepanel") or {}), **(ov.get("style") or {})}; ov.setdefault("captions", False)
            ov["side"] = "left" if ov.get("side") == "left" else "right"
        if ov["type"] == "titlecard":   # opening / closing card of a whole video: defaults from config "titlecards", placed on the held first / last frame
            if W < H: print(f"WARN overlay {k} titlecard: opening and closing cards are for wide (16:9) videos; skipped"); continue
            _tc = {q: v for q, v in (CFG.get("titlecards") or {}).items() if not q.startswith("_")}
            if LOOK: _tc = {**_tc, **LOOK["titlecards"], "style": dict(LOOK["titlecards"]["style"])}      # the plan's look wins over the settings (their course name and photo stay)
            ov = {**_tc, **ov}; ov["style"] = {**(_tc.get("style") or {}), **(ov.get("style") or {})}
            ov["role"] = "close" if ov.get("role") == "close" else "open"; ov.setdefault("captions", False)
            if ov["role"] == "open":
                if head <= 0: print(f"WARN overlay {k} titlecard: an opening card needs \"head\" in the plan (seconds the first frame is held; 4.5 is usual), or it covers the start of the talk")
                ov.setdefault("dur", round(head + 0.45, 4) if head > 0 else 4.5)
                if "at" not in ov and "on_word" not in ov: ov["at"] = 0.0
            else:
                if tail <= 0: print(f"WARN overlay {k} titlecard: a closing card needs \"tail\" in the plan (seconds the last frame is held; 4 is usual), or it covers the last words")
                ov.setdefault("dur", tail if tail > 0 else 4.0)
                if "at" not in ov and "on_word" not in ov: ov["at"] = max(0.0, total0 + tail - ov["dur"])
        if ov["type"] == "endcard" and "at" not in ov and "on_word" not in ov: ov["at"] = max(0.0, total0 + tail - ov.get("dur", 2.0))
        if ov["type"] == "scene" and ov.get("said") and ov.get("say") and ov.get("on_word") and "at" not in ov:      # the line itself, not the first place its opening word happens to be said
            hit = said_at(ov, we0)
            if hit is not None: ov["at"] = max(0.0, hit + ov.get("offset", 0.0))
        t0 = find_word_time(ov, we0, f"overlay {k}")
        if t0 is None: continue
        if ov["type"] == "scene" and ov.get("said") and ov.get("say"):      # it stays until its line has been said and typed, then `said` seconds more
            t0 = max(0.0, t0); c_in = max((c for c in CUTS if t0 < c <= t0 + 0.45), default=None)
            if c_in is not None and any(w["start"] >= c_in - 0.05 and w["start"] < c_in + 0.5 for w in we0): t0 = c_in      # a cut just before the line: come in on it
            t0 = grid(t0); ov["_typed"] = typed_letters(ov, t0, fps, we0, k); ov["dur"] = ov["_typed"][-1]["l"][-1] / fps + float(ov["said"])
        t0 = grid(t0); D = min(ov.get("dur", 3.0), total0 + tail - t0); nfr = frames(D)
        if nfr <= 0: print(f"WARN overlay {k}: no time left at {t0:.2f}s"); continue
        if ov.get("captions", True) is False: ov_caption_gaps.append((t0, t0 + D))
        if ov.get("captions") == "above" and ov["type"] == "scene":      # the drawing carries the line: captions rest while it is said, then come back above the drawing
            _tw = ov.get("_typed") or typed_letters(ov, t0, fps, we0, k, D); _ls = t0 + _tw[-1]["f"] / fps
            _nx = next((w["start"] for w in we0 if w["start"] > _ls + 0.02), None); ov["_gap"] = t0 + D if _nx is None else max(t0, min(_nx - 0.02, t0 + D)); ov_caption_gaps.append((t0, ov["_gap"]))
        typ = ov["type"]
        if ov.get("skip"): print(f"overlay {k} {typ}: skipped (plan says skip)"); continue
        # fetch media that is not there yet (archive: yt-dlp section; stock: Pexels, skipped without a key); a shot that
        # will not render must not open a split window, so this happens before the layout is cut
        if typ == "archive" and ov.get("url") and not os.path.exists(absp(ov["file"])):
            if dry: print(f"overlay {k} archive: will fetch {ov['url']} section {ov.get('section')} -> {ov['file']}")
            else: subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "archive.py"), ov["url"], ov.get("section", "0:00-0:03"), absp(ov["file"])], check=True)
        if typ == "stock" and not os.path.exists(absp(ov.get("file", ""))):
            if not ov.get("query"): print(f"WARN overlay {k} stock: no file and no query; skipped"); continue
            if dry: print(f"overlay {k} stock: will search Pexels for '{ov['query']}' -> {ov.get('file')} (a dry run does not fetch; the shot is left out of the layout)"); continue
            r = subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "pexels.py"), ov["query"], absp(ov["file"])] + (["--pick", str(ov["pick"])] if ov.get("pick") else []), capture_output=True, text=True)
            print(r.stdout.strip())
            if r.returncode: print(f"WARN overlay {k} stock '{ov['query']}' skipped" + ("" if r.returncode == 2 else f": {r.stderr.strip()[-200:]}")); continue
        if typ in MEDIA_TYPES and not os.path.exists(absp(ov.get("file", ""))): print(f"WARN overlay {k} {typ}: file missing {ov.get('file')}; skipped"); continue
        if typ == "logos":
            missing = [q for q in ov.get("files", []) if not os.path.exists(absp(q))]
            if missing: print(f"WARN overlay {k} logos: missing {missing}; skipped"); continue
        ov["_t0"], ov["_nfr"], ov["_D"], ov["_k"] = t0, nfr, nfr / fps, k; overlays.append(ov)
    windows = [(grid(w["at"]), grid(w.get("end", w["at"] + w.get("dur", 0)))) for w in P.get("split", [])]
    layout_mode = P.get("layout", "auto")
    if layout_mode == "auto": windows += [(ov["_t0"], grid(ov["_t0"] + ov["_D"])) for ov in overlays if ov["place"] == "stage"]
    windows = [(a, b) for a, b in windows if b > a]; windows.sort(); merged = []
    for a, b in windows:
        if merged and a <= merged[-1][1] + 1e-6: merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else: merged.append((a, b))
    windows = merged
    # side panels: each one is a stretch of the edit where the speaker is reframed into one half (seg_vf "side"); two that touch
    # on the same side are one stretch, so the speaker does not swing back between them
    MORPH = max(1, frames(0.45)); sides = []
    for ov in sorted([o for o in overlays if o["type"] == "sidepanel"], key=lambda o: o["_t0"]):
        a = frames(ov["_t0"]); b = a + ov["_nfr"]
        if sides and a < sides[-1]["b"]:
            cut = sides[-1]["b"] - a; print(f"WARN overlay {ov['_k']} sidepanel starts before the panel ahead of it is over; it starts {cut} frame(s) later"); a = sides[-1]["b"]
            if b - a < MORPH * 2: ov["_nfr"] = 0; continue
            ov["_t0"], ov["_nfr"], ov["_D"] = a / fps, b - a, (b - a) / fps
        w = {"a": a, "b": b, "side": ov["side"], "ov": ov, "min": 0 if sides and sides[-1]["b"] == a and sides[-1]["side"] == ov["side"] else MORPH, "mout": MORPH}
        if w["min"] == 0: sides[-1]["mout"] = 0
        if a < head_fr: print(f"WARN overlay {ov['_k']} sidepanel sits on the held first frame; the speaker cannot move there")
        sides.append(w); ov["_side"] = w
    overlays = [o for o in overlays if o["_nfr"] > 0]
    def cut_segments(segs, windows):
        out, acc_fr = [], head_fr
        for si, s in enumerate(segs):
            fi, fo = frames(s["in"]), frames(s["out"]); L = fo - fi; a_e, b_e = acc_fr, acc_fr + L
            lay_fixed = s.get("layout") if s.get("layout") in ("full", "split") else (layout_mode if layout_mode in ("full", "split") else None)
            edges = [e for w in sides for e in (w["a"], w["b"]) if a_e < e < b_e]
            if edges or any(w["a"] <= a_e and b_e <= w["b"] for w in sides):      # a side panel is up during (part of) this take
                cuts = sorted({a_e, b_e, *edges}); base_s = {q: v for q, v in s.items() if q not in ("zoom_to", "ramp")}
                for i in range(len(cuts) - 1):
                    ea, eb = cuts[i], cuts[i + 1]; w = next((w for w in sides if w["a"] <= ea and eb <= w["b"]), None)
                    q = dict(s) if i == 0 and not w else dict(base_s, zoom=s.get("zoom_to") or s.get("zoom", 1.0))      # a push-in plays once, then its size holds
                    q.update({"in": round((fi + ea - a_e) / fps, 6), "out": round((fi + eb - a_e) / fps, 6), "layout": "side" if w else (lay_fixed or "full"), "take": si})
                    if w: q["_side"] = {"side": w["side"], "off": ea - w["a"], "n": w["b"] - w["a"], "min": w["min"], "mout": w["mout"], "style": w["ov"]["style"]}
                    out.append(q)
                acc_fr = b_e; continue
            if lay_fixed: out.append(dict(s, take=si, layout=lay_fixed)); acc_fr = b_e; continue
            cuts = sorted({a_e, b_e} | {frames(w) for wa, wb in windows for w in (wa, wb) if a_e < frames(w) < b_e})
            for i in range(len(cuts) - 1):
                ea, eb = cuts[i], cuts[i + 1]; mid = (ea + eb) / 2.0 / fps
                lay = "split" if any(wa <= mid < wb for wa, wb in windows) else "full"
                out.append(dict(s, **{"in": round((fi + ea - a_e) / fps, 6), "out": round((fi + eb - a_e) / fps, 6), "layout": lay, "take": si}))
            acc_fr = b_e
        return out
    segs = cut_segments(segs, windows)
    # one frame grid for a split and the clip that fills its other panel (panel_check.py, Dec 17 2026): a split set on the
    # cut itself and a clip timed by a word each rounded to the grid on their own, which left the panel bare for a frame
    PANELS = None
    if any(s["layout"] == "split" for s in segs):
        import panel_check as pcm
        PANELS = pcm.reconcile(segs, overlays, fps, frames, head_fr=head_fr)
    if any(s["layout"] == "split" for s in segs):
        print(f"layout: {sum(1 for s in segs if s['layout']=='split')} split + {sum(1 for s in segs if s['layout']=='full')} full pieces; stage {W}x{STAGE_H} " + ("below, speaker panel on top" if SPK_TOP else "on top, speaker panel below") + f" ({W}x{PH})")
    # split crop: centre the head box (hairline to chin, from framing.json) in the speaker panel, keep the head top inside
    if framing_full and framing_full.get("face"):
        head_c = (framing_full["head_top_median"] + framing_full["face"]["bottom"]) / 2 * H; head_top_px = framing_full["head_top_median"] * H
        split_eye_px = (framing_full["face"]["top"] + 0.4 * (framing_full["face"]["bottom"] - framing_full["face"]["top"])) * H
    else:
        head_c, head_top_px = H * 0.5, H * 0.3; split_eye_px = None
        if any(s["layout"] == "split" for s in segs): print("WARN split layout without framing.json: speaker panel crops the middle of the frame")
    SIDE_W = even(W * 0.52); GROUND_FR = max(4, frames(0.5)); meta_w, meta_h = 0, 0
    if sides:
        _r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height:stream_side_data=rotation", "-of", "json", src], capture_output=True, text=True)
        try:
            _s = json.loads(_r.stdout)["streams"][0]; meta_w, meta_h = _s["width"], _s["height"]
            if any(abs(int(x.get("rotation", 0))) in (90, 270) for x in _s.get("side_data_list", [])): meta_w, meta_h = meta_h, meta_w
        except (ValueError, KeyError, IndexError): pass
        if not (framing_full and framing_full.get("face")): print("WARN side panel without a face in framing.json: the middle of the picture is used as the speaker")
    def split_crop_y(z):
        """top of the panel crop inside the (zoomed) W x H reframe: head box centred, head top >= headroom px inside, clamped to the frame"""
        c = (head_c - H / 2) * z + H / 2; ht = (head_top_px - H / 2) * z + H / 2
        cy = min(c - PH / 2, ht - stage_cfg["headroom"])
        if stage_cfg.get("eyeline_at") and split_eye_px is not None:      # eyes on a line of the panel (0.38 = just under the top third), hair may crop: a close-up framing
            cy = (split_eye_px - H / 2) * z + H / 2 - stage_cfg["eyeline_at"] * PH
        return int(round(max(0, min(H - PH, cy))))
    def seg_focus(s):
        return unit(s["focus"], fx_focus, "a piece's focus") if "focus" in s else fx_focus
    def seg_vf(s):
        """scale/crop chain for one segment (no trim): full = 9:16 reframe at its zoom; split = that, then the speaker panel padded onto the stage.
        "zoom_to" + "ramp" (seconds, default 0.5) on a full-layout segment = a smooth push from zoom to zoom_to starting at the cut (ease-out):
        the source is reframed at the LARGER zoom, then zoompan picks the window, so the push is scaled from the 4K source, not from 1080p."""
        z = s.get("zoom", 1.0) * (stage_cfg["zoom"] if s.get("layout") == "split" else 1.0)
        if s.get("layout") == "split" and stage_cfg.get("lock_zoom"): z = stage_cfg["zoom"]      # the panel keeps one size whatever punch-in the take had
        sw, sh = even(W * z), even(H * z)
        if s.get("zoom_to") and s.get("layout") != "split":
            z1 = s["zoom_to"]; zmax = max(z, z1); sw, sh = even(W * zmax), even(H * zmax); R = max(1, frames(s.get("ramp", 0.5)))
            zy = f"max(0,min(ih-ih/zoom,{eye}*ih-ih/zoom*{eye_at}))" if eye else "ih/2-ih/zoom/2"
            vf = (f"scale={sw}:{sh}:force_original_aspect_ratio=increase:flags=lanczos,crop={sw}:{sh}:(iw-ow)*{seg_focus(s)}:(ih-oh)/2,"
                  f"zoompan=z='{z}+({z1}-{z})*(1-pow(1-min(max(in-1,0)/{R},1),2))':x='iw/2-iw/zoom/2':y='{zy}':d=1:s={W}x{H}:fps={fps_str}")
            return vf + f",setsar=1,fps={fps_str}"
        vf = f"scale={sw}:{sh}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H}:(iw-ow)*{seg_focus(s)}:(ih-oh)*{crop_fy(z)}"
        if s.get("layout") == "side":      # the speaker glides over into the free half while the panel comes in from its own edge
            q = s["_side"]; sc = max(sw / meta_w, sh / meta_h) if meta_w and meta_h else 1.0
            fx = framing_full["face"] if framing_full and framing_full.get("face") else {"left": 0.5, "right": 0.5}
            hx = (fx["left"] + fx["right"]) / 2 * meta_w * sc - (meta_w * sc - W) * seg_focus(s) if meta_w else W / 2
            FW = W - SIDE_W; right = q["side"] == "right"; sx = hx - (FW / 2 if right else SIDE_W + FW / 2); sx = max(0, min(SIDE_W, sx)) if right else max(-SIDE_W, min(0, sx))
            rise = f"(1-pow(1-min(max((n+{q['off']})/{q['min']},0),1),3))" if q["min"] else "1"; fall = f"(1-pow(1-min(max(({q['n'] - 1}-n-{q['off']})/{q['mout']},0),1),3))" if q["mout"] else "1"
            e = f"min({rise},{fall})"
            vf += (f",setsar=1,fps={fps_str},pad=iw+{2 * SIDE_W}:ih:{SIDE_W}:0:color=black,crop={W}:{H}:x='{SIDE_W}+({sx:.1f})*{e}':y=0[spk];[GROUND]trim=start_frame={q['off'] % GROUND_FR},setpts=PTS-STARTPTS[gnd];"
                   f"[spk][gnd]overlay=x='" + (f"{W}-{SIDE_W}*{e}" if right else f"-{SIDE_W}+{SIDE_W}*{e}") + f"':y=0:eval=frame,format=yuv420p")      # the paper loops for ever; build_piece stops at the piece's own frame count
            return vf + f",setsar=1,fps={fps_str}"
        if s.get("layout") == "split": vf += f",crop={W}:{PH}:0:{split_crop_y(z)},pad={W}:{H}:0:{PANEL_Y}:color={stage_cfg['bg']}"
        return vf + f",setsar=1,fps={fps_str}"
    if any(s["layout"] == "split" for s in segs):
        print(f"split crop: head box centre {head_c:.0f}px, head top {head_top_px:.0f}px, eyes {split_eye_px or 0:.0f}px -> panel crop y {split_crop_y(stage_cfg['zoom'])} (eyes at {stage_cfg.get('eyeline_at')} of the panel)")

    # ---- cache plumbing: content keys, hard links, stage timings
    stem = os.path.splitext(os.path.basename(out))[0]
    workdir = os.path.dirname(absp(P["words"])) if P.get("words") else os.path.join(base, "work")
    cache_root = os.path.join(workdir, "cache")
    timings, T0 = [], [time.time()]
    def lap(name): timings.append((name, time.time() - T0[0])); T0[0] = time.time()
    def h(*parts): return hashlib.sha1(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:16]
    def fsig(p):
        if not os.path.exists(p): return [os.path.abspath(p), 0, 0]   # a dry run may name files the real run will create
        st_ = os.stat(p); return [os.path.abspath(p), st_.st_size, int(st_.st_mtime)]
    def link(a, b):
        if os.path.lexists(b): os.remove(b)
        try: os.link(a, b)
        except OSError: shutil.copyfile(a, b)
    def fresh(d): shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
    def done(d): return (not nocache) and os.path.exists(os.path.join(d, "done"))
    def mark(d): open(os.path.join(d, "done"), "w").write("ok")
    RSIG = {n: (int(os.stat(os.path.join(SCRIPTS, n)).st_mtime) if os.path.exists(os.path.join(SCRIPTS, n)) else 0) for n in ("render_overlay.mjs", "render_text.mjs", "render_captions.mjs", "person_mask", "clean_mask.py")}
    src_sig = fsig(src); half = 0.5 / fps
    # plan "person_video": a black and white film of where the person is, frame for frame with the source (a drawn or keyed speaker Apple's detector does not know)
    psrc = absp(P["person_video"]) if P.get("person_video") else None
    if psrc and not os.path.exists(psrc): sys.exit(f"person_video not found: {psrc}")
    if psrc: src_sig = [src_sig, fsig(psrc)]
    # plan "audio": a full-length replacement audio track, sample-aligned with the source (a repaired word, a cleaned-up track); the picture still comes from "source"
    asrc = absp(P["audio"]) if P.get("audio") else None
    if asrc and not os.path.exists(asrc): sys.exit(f"audio not found: {asrc}")
    if asrc: src_sig = [src_sig, fsig(asrc)]; print(f"audio: taken from {os.path.basename(asrc)}, picture from {os.path.basename(src)}")

    # ---- 1. pieces: each segment reframed ONCE into work/cache/pieces/<key>.mov (x264 crf 12 + PCM audio), keyed by
    #      source + cut + geometry. -ss lands half a frame early so the first kept frame is exactly the one at `in`;
    #      trim/atrim then take the exact frame count. A retime or zoom change rebuilds only the piece it touched.
    hw = ["-hwaccel", P["hwaccel"]] if P.get("hwaccel") else []   # e.g. "videotoolbox" for HEVC phone footage
    pieces_dir = os.path.join(cache_root, "pieces"); piece_files = []; built = 0
    def side_ground(st):
        """the paper (or solid colour) under a side panel: half a second that loops, four drawings of the same sheet -> path"""
        pics = [p for p in (st.get("paper") or []) if os.path.exists(os.path.expanduser(p))] if isinstance(st.get("paper"), list) else []
        color = st.get("ground") or "#17181A"; key = h("ground2", [fsig(p) for p in pics], color if not pics else "", SIDE_W, H, fps_str, GROUND_FR); g = os.path.join(cache_root, "grounds", key + ".mov")
        if dry or (os.path.exists(g) and not nocache): return g, key
        os.makedirs(os.path.dirname(g), exist_ok=True); tmp = g + ".tmp.mov"; enc = ["-frames:v", str(GROUND_FR), "-r", fps_str, "-c:v", "libx264", "-preset", "fast", "-crf", "12", "-pix_fmt", "yuv420p", tmp]
        if pics:
            ins = [x for p in pics for x in ("-loop", "1", "-framerate", f"{len(pics) * 2}", "-t", f"{1 / (len(pics) * 2):.6f}", "-i", p)]
            fc = "".join(f"[{i}:v]scale=-2:{H}:flags=lanczos:in_color_matrix=bt601:in_range=pc:out_color_matrix=bt709:out_range=tv,format=yuv420p,crop={SIDE_W}:{H}:0:0,setsar=1[g{i}];" for i in range(len(pics))) + "".join(f"[g{i}]" for i in range(len(pics))) + f"concat=n={len(pics)}:v=1,tpad=stop=-1:stop_mode=clone,fps={fps_str}[v]"      # a JPEG's colors are told apart from a video's, or the paper turns green
            cmd = ["ffmpeg", "-y", "-v", "error"] + ins + ["-filter_complex", fc, "-map", "[v]"] + enc
        else: cmd = ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c={color}:s={SIDE_W}x{H}:r={fps_str}"] + enc
        subprocess.run(cmd, check=True); os.replace(tmp, g); return g, key
    def build_piece(s, n, what="piece"):
        """the reframed piece for segment dict s (n frames) from the cache, rendered when missing -> (path, key, built_now)"""
        vf = seg_vf(s); ground, gkey = side_ground(s["_side"]["style"]) if s.get("layout") == "side" else (None, None)
        key = h(*(["piece2", src_sig, round(s["in"], 6), n, vf, fps_str] + ([gkey] if gkey else []))); pf = os.path.join(pieces_dir, f"{key}.mov")      # piece2: exact first frame in HEVC footage
        if dry or (os.path.exists(pf) and not nocache): return pf, key, False
        os.makedirs(pieces_dir, exist_ok=True); tmp = pf + ".tmp.mov"
        # Seek a full second early and take frames by their own timestamps. Seeking to half a frame before `in` and
        # counting from there starts a frame or two late when `in` sits just before a keyframe in HEVC footage (iPhones,
        # most cameras): reproduced Dec 17 2026, tests/test_piece_frames.py. `lead` is how far ahead of `in` the seek lands.
        ss = max(0.0, s["in"] - 1.0); lead = s["in"] - ss
        seek = ["-ss", f"{ss:.6f}", "-t", f"{lead + (n + 2) / fps:.6f}"]
        subprocess.run(["ffmpeg", "-y", "-v", "error"] + hw + seek + ["-i", src] + (seek + ["-i", asrc] if asrc else []) + (["-stream_loop", "-1", "-i", ground] if ground else []) + [
                        "-filter_complex", f"[0:v]select='gte(t\\,{max(0.0, lead - half):.6f})',trim=end_frame={n},setpts=PTS-STARTPTS,{vf.replace('[GROUND]', f'[{2 if asrc else 1}:v]')}[v];[{1 if asrc else 0}:a]atrim=start={lead:.6f}:duration={n / fps:.6f},asetpts=PTS-STARTPTS[a]",
                        "-map", "[v]", "-map", "[a]", "-frames:v", str(n), "-c:v", "libx264", "-preset", "veryfast", "-crf", "12", "-pix_fmt", "yuv420p", "-r", fps_str,
                        "-c:a", "pcm_s16le", "-ar", "48000", tmp], check=True)
        got = probe(tmp)
        if got["nb_frames"] != n: sys.exit(f"{what} ({s['in']}-{s['out']}): rendered {got['nb_frames']} frames, wanted {n}")
        os.replace(tmp, pf); return pf, key, True
    for i, s in enumerate(segs):
        n = frames(s["out"] - s["in"]); pf, key, b = build_piece(s, n, f"piece {i}"); piece_files.append((pf, n, s, key)); built += b
    if not dry: print(f"pieces: {len(segs)} ({built} rebuilt, {len(segs) - built} cached)"); lap("pieces")
    seg_start, acc = [], head_fr
    for (pf, n, s, key) in piece_files: seg_start.append(acc); acc += n
    def locate(i):
        """output frame i -> (piece index, frame inside that piece); (None, None) in the tail"""
        for pi, (pf, n, s, key) in enumerate(piece_files):
            if seg_start[pi] <= i < seg_start[pi] + n: return pi, i - seg_start[pi]
        return None, None

    # ---- 3. person masks: Apple Vision on the reframed piece frames, cached per (source frame, geometry) so a retime
    #      never recomputes them; one full-length gray track for the whole edit (black where nothing sits behind)
    def mask_dir(s):
        """cache folder for masks of frames reframed like segment s (a ramped piece gets its own, since every frame's geometry differs)"""
        return os.path.join(cache_root, "masks", h("mask", src_sig, seg_vf(s), round(s["in"], 6) if s.get("zoom_to") else None, RSIG["person_mask"], RSIG["clean_mask.py"]))
    def masks_for_piece(pf, s, js):
        """cleaned person masks for frames js inside piece pf (segment dict s) -> {j: png path}; computes the missing ones"""
        d = mask_dir(s); out_map, todo = {}, []
        for j in sorted(set(js)):
            p = os.path.join(d, f"f{frames(s['in']) + j:06d}.png"); out_map[j] = p
            if nocache or not os.path.exists(p): todo.append((j, frames(s["in"]) + j, d))
        if todo and not dry: compute_masks(pf, todo, s)
        elif todo: print(f"masks: {len(todo)} frame(s) of a ramped piece to compute")
        return out_map
    def ensure_masks(frame_ids):
        """cleaned person masks for these output frames -> {i: png path}"""
        out_map, todo = {}, {}
        for i in sorted(set(frame_ids)):
            pi, j = locate(i)
            if pi is None: continue
            pf, n, s, key = piece_files[pi]; sf = frames(s["in"]) + j
            p = os.path.join(mask_dir(s), f"f{sf:06d}.png"); out_map[i] = p
            if nocache or not os.path.exists(p): todo.setdefault(pi, []).append((j, sf, mask_dir(s)))
        n_todo = sum(len(v) for v in todo.values())
        print(f"masks: {len(out_map)} frame(s), {n_todo} to compute, {len(out_map) - n_todo} cached")
        if dry: return out_map
        for pi, items in todo.items(): compute_masks(piece_files[pi][0], items, piece_files[pi][2])
        return out_map
    def compute_masks(pf, items, s):
        """Apple Vision + clean_mask on frames of piece pf; items = [(frame in piece, source frame, cache dir)]"""
        if psrc:                                                  # the cutout was handed over: frame it the way the picture was framed
            tmp = os.path.join(cache_root, "tmp-mask"); fresh(tmp); last = max(j for j, _, _ in items); ss = max(0.0, s["in"] - 1.0); lead = s["in"] - ss
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{ss:.6f}", "-i", psrc, "-vf", f"select='gte(t\\,{max(0.0, lead - half):.6f})',setpts=PTS-STARTPTS,{seg_vf(s)},format=gray", "-frames:v", str(last + 1), "-start_number", "0", os.path.join(tmp, "f%06d.png")], check=True)
            for j, sf, d in items: os.makedirs(d, exist_ok=True); os.replace(os.path.join(tmp, f"f{j:06d}.png"), os.path.join(d, f"f{sf:06d}.png"))
            shutil.rmtree(tmp, ignore_errors=True); return
        if vision_problem(): sys.exit("cannot compute person masks: " + vision_problem())
        if True:
            items.sort(); runs = []
            for j, sf, d in items:
                if runs and j == runs[-1][1] + 1: runs[-1][1] = j
                else: runs.append([j, j])
            tmp = os.path.join(cache_root, "tmp-mask"); fresh(tmp)
            for sub in ("src", "raw", "clean"): os.makedirs(os.path.join(tmp, sub))
            for a, b in runs:
                subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{max(0.0, a / fps - half):.6f}", "-i", pf, "-frames:v", str(b - a + 1),
                                "-start_number", str(a), os.path.join(tmp, "src", "f%06d.png")], check=True)
            subprocess.run([os.path.join(SCRIPTS, "person_mask"), os.path.join(tmp, "src"), os.path.join(tmp, "raw")], check=True)
            # keep only mask regions connected to the bottom edge (the torso): drops mis-labelled background shapes
            subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "clean_mask.py"), os.path.join(tmp, "raw"), os.path.join(tmp, "clean")], check=True)
            for j, sf, d in items:
                os.makedirs(d, exist_ok=True); os.replace(os.path.join(tmp, "clean", f"f{j:06d}.png"), os.path.join(d, f"f{sf:06d}.png"))
            shutil.rmtree(tmp, ignore_errors=True)

    # ---- 2. base graph: concat the pieces, hold the tail, b-roll cutaways
    f, inputs = [], []
    for i, (pf, n, s, key) in enumerate(piece_files):
        inputs += ["-i", pf]
        f.append(f"[{i}:v]setpts=PTS-STARTPTS[v{i}]"); f.append(f"[{i}:a]asetpts=PTS-STARTPTS[a{i}]")
    f.append("".join(f"[v{i}][a{i}]" for i in range(len(segs))) + f"concat=n={len(segs)}:v=1:a=1[vc0][ac0]")
    total = head + sum(s["out"] - s["in"] for s in segs)
    # hold the first frame (+ silence): the opening card plays there, then leaves to show the speaker. Hold the last frame
    # (+ silence): the end card lands there, not on the landing line. ONE tpad does both: two tpad filters in a row lose
    # the second one's frames (measured Dec 22 2026: 60 + 167 + 30 frames came out as 227).
    vpad = ([f"start={head_fr}:start_mode=clone"] if head_fr > 0 else []) + ([f"stop_mode=clone:stop_duration={tail}"] if tail_fr > 0 else [])
    f.append(f"[vc0]{'tpad=' + ':'.join(vpad) if vpad else 'null'}[vc]")
    if head_fr > 0:
        # The quiet before the talk is made from the recording's own sound (same channels, same format), padded to the
        # hold's length and replaced by noise 100 dB down, which nobody hears. Not adelay and not exact silence: this
        # ffmpeg's AAC encoder never finishes when a mono track STARTS with a stretch of exact zeros (measured Dec 22 2026
        # with adelay, with a silent concat and with aresample: all stalled at 192k; zeros at the END are fine).
        hs = int(round(head * 48000))
        f.append("[ac0]asplit[ach1][ach2]")
        f.append(f"[ach1]apad=whole_len={hs},atrim=end_sample={hs},asetpts=PTS-STARTPTS,aeval='0.00001*(random(0)*2-1)':c=same[achs]")
        f.append("[achs][ach2]concat=n=2:v=0:a=1" + (f",apad=pad_dur={tail}" if tail_fr > 0 else "") + "[ac]")
    else: f.append(f"[ac0]{'apad=pad_dur=' + str(tail) if tail_fr > 0 else 'anull'}[ac]")
    if head_fr > 0: print(f"head: first frame held {head:.2f}s")
    if tail_fr > 0: total += tail; print(f"tail: last frame held {tail:.2f}s")
    expected_frames = sum(frames(s["out"] - s["in"]) for s in segs) + tail_fr + head_fr
    cur = "vc"
    next_idx = [len(segs)]
    def add_input(*a):
        """append one ffmpeg input, return its index"""
        inputs.extend(a); idx = next_idx[0]; next_idx[0] += 1; return idx
    def add_short(frames_dir, t0):
        """a SHORT PNG sequence placed on the edited timeline at t0 (no padding: framesync maps it frame-exact)"""
        return add_input("-framerate", fps_str, "-itsoffset", f"{t0:.6f}", "-i", os.path.join(frames_dir, "f%06d.png"))
    # A short clip laid over the picture lost its LAST frame (found Dec 17 2026 on a two-camera split: the host's half was
    # bare for one frame at the end of every split, in six versions). ffmpeg ends a laid-over stream one tick after its
    # last frame's time stamp, and the picture's own frame for that moment arrives a tick or more later, so it saw no
    # clip. The end of the video had a patch for this since Dec 1 ("to_end"); every other clip did not. Now a short clip
    # (in front of the speaker or behind) carries one spare copy of its last frame, and is switched on by FRAME NUMBER for
    # exactly its own frames: first frame t0, last frame t0 + nfr - 1, whatever the time stamps do.
    SHORT = {}                                                    # label -> (first output frame, end frame) of a clip gated this way
    def short_clip(idx, name, t0, nfr):
        f.append(f"[{idx}:v]format=rgba,tpad=stop=1:stop_mode=clone[{name}]"); SHORT[f"[{name}]"] = (frames(t0), frames(t0) + nfr)
    def gate_of(lab):
        g = SHORT.get(lab) or SHORT.get(f"[{lab[1:-3]}]" if lab.endswith("fc]") else lab)      # a clip the face check moved keeps its frames
        return f":enable='between(n,{g[0]},{g[1] - 1})'" if g else ""
    endcard_at0 = min([ov["_t0"] for ov in overlays if ov["type"] == "endcard"], default=None)
    caption_gaps, broll_sfx, cut_wins = list(ov_caption_gaps), [], []   # cut_wins: full-frame b-roll windows (the face is not on screen: the face check skips them)   # b-roll with "captions": false hides the captions while it is up (text cards); "sfx" names a sound on its cut
    for k, b in enumerate(P.get("broll", [])):
        at = find_word_time(b, we0, f"b-roll {k}")   # "at" (edited seconds) or on_word/after/offset like an overlay
        if at is None: continue
        at = grid(max(0.0, at)); dur = b["dur"]
        if at + dur > total + 0.01: print(f"WARN b-roll {b['file']} runs past the end of the edit ({at+dur:.2f} > {total:.2f})")
        if b.get("captions", True) is False: caption_gaps.append((at, at + dur))
        cut_wins.append((at, at + dur))
        for s_ in (b["sfx"] if isinstance(b.get("sfx"), list) else [b.get("sfx")]):   # one sound, or a list; a dict adds an offset ({"name", "offset", "gain"})
            if not s_: continue
            if isinstance(s_, dict): broll_sfx.append((at + float(s_.get("offset", 0)), s_["name"], s_.get("gain", b.get("sfx_gain"))))
            else: broll_sfx.append((at, s_, b.get("sfx_gain")))
        bi = add_input("-i", absp(b["file"]))
        # source start: "src_start"; for an `at`-anchored insert the old "offset" key still means the source start, for a word-anchored one
        # "offset" shifts the anchor time (as on overlays) and must NOT trim the file (it cut 2 frames off every text card until Nov 8 2026)
        src0 = b.get("src_start", 0 if any(k in b for k in ("on_word", "at_src", "after_src")) else b.get("offset", 0))
        f.append(f"[{bi}:v]trim=start={max(0.0, float(src0))}:duration={dur + 0.25},setpts=PTS-STARTPTS+{at}/TB,"
                 f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,fps={fps_str}[b{k}]")
        # window is [at, at+dur): the end instant belongs to the next piece; inclusive 'between' asked for one frame more than a dur-long file has
        f.append(f"[{cur}][b{k}]overlay=enable='between(t,{at},{at + dur - 0.5 / fps:.6f})':eof_action=repeat[vb{k}]"); cur = f"vb{k}"   # repeat: a file one frame short holds its last frame instead of flashing the speaker
    front_info = {}   # front label -> what the face check needs (frames dir, window, type)
    behind, behind_frames, front = [], set(), []   # rgba stream labels: behind the speaker (treatments, words, overlays in plan order) / in front
    # ---- treatments of the speaker layer over a window (plan key "treatments", at/on_word + dur like overlays):
    #   paper        the speaker as a paper cutout (white edge + drop shadow) over "bg" (a colour "#hex" or an image/video file)
    #   greenscreen  the background swapped for "bg" (colour / image / video), the speaker kept by the person mask
    #   dolly        the background pushes in to "zoom_to" (x the segment's zoom) over the window while the speaker stays put
    treatments = []
    cameras = []
    for n, tr in enumerate(P.get("treatments", [])):
        t0 = find_word_time(tr, we0, f"treatment {n}")
        if t0 is None: continue
        t0 = grid(t0); D = min(tr.get("dur", 3.0), total - tail - t0); nfr = frames(D); typ = tr["type"]
        if nfr <= 0: print(f"WARN treatment {n} {typ}: no time left at {t0:.2f}s"); continue
        if typ == "camera":                                       # the whole picture moves for a moment: a punch, a whip, a shake (scripts/moves.py uses it for transitions)
            ks = sorted(({"t": float(q.get("t", 0)), "zoom": max(1.0, min(6.0, float(q.get("zoom", 1)))), "x": float(q.get("x", 0)), "y": float(q.get("y", 0))} for q in tr.get("keys", []) if isinstance(q, dict)), key=lambda q: q["t"])
            if len(ks) < 2: print(f"WARN treatment {n} camera: needs at least two keys; skipped"); continue
            for q in ks: room = (q["zoom"] - 1) / 2; q["x"] = max(-room, min(room, q["x"])); q["y"] = max(-room, min(room, q["y"]))      # never past the picture's own edge
            cameras.append({"t0": t0, "nfr": nfr, "keys": ks, "blur": max(0, min(120, int(tr.get("blur", 0)))), "blur_dir": tr.get("blur_dir", "x")}); print(f"treatment {n} camera at {t0:.2f}s for {nfr / fps:.2f}s"); continue
        rec = {"type": typ, "t0": t0, "nfr": nfr, "D": nfr / fps, "edge": tr.get("edge", 14), "shadow": tr.get("shadow", True)}
        if typ in ("paper", "greenscreen"):
            bg = tr.get("bg", BRAND["color"]); kind, filep = "image", None
            if str(bg).startswith("#"):   # a solid colour: one PNG in the cache
                filep = os.path.join(cache_root, "bg", h("bg", bg, W, H) + ".png")
                if not dry and not os.path.exists(filep):
                    os.makedirs(os.path.dirname(filep), exist_ok=True)
                    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c={bg}:s={W}x{H}", "-frames:v", "1", filep], check=True)
            else:
                filep = absp(bg); kind = "gif" if filep.lower().endswith(".gif") else ("video" if filep.lower().endswith((".mp4", ".mov", ".m4v", ".webm", ".mkv")) else "image")
                if not os.path.exists(filep): print(f"WARN treatment {n} {typ}: bg file missing {bg}; skipped"); continue
            overlays.insert(len([t for t in treatments if t.get("_ov")]), {"type": kind, "file": filep, "behind": True, "place": "free", "sfx": tr.get("sfx"), "src_start": tr.get("src_start", 0),
                "style": {"w": W, "h": H, "x": 0.5, "y": 0.5, "rotate": 0, "radius": 0, "bezel": False, "shadow": False, "fit": "cover"},
                "anim": {"in": tr.get("in", "fade"), "out": tr.get("out", "fade"), "inFrames": 6, "outFrames": 6}, "_t0": t0, "_nfr": nfr, "_D": nfr / fps, "_k": f"t{n}"}); rec["_ov"] = True
        elif typ == "dolly":
            pi, j0 = locate(frames(t0))
            if pi is None: print(f"WARN treatment {n} dolly: starts in the tail; skipped"); continue
            pf0, n0, s0, key0 = piece_files[pi]
            if j0 + nfr > n0: print(f"WARN treatment {n} dolly: window crosses a cut at {(seg_start[pi] + n0) / fps:.2f}s; shortened to the piece"); nfr = n0 - j0; rec["nfr"] = nfr; rec["D"] = nfr / fps
            sd = dict(s0); sd["in"] = grid(s0["in"] + j0 / fps); sd["out"] = grid(sd["in"] + nfr / fps); z = s0.get("zoom", 1.0)
            sd["zoom"] = z; sd["zoom_to"] = round(z * tr.get("zoom_to", 1.3), 4); sd["ramp"] = nfr / fps; sd.pop("snap_in", None); sd.pop("snap_out", None)
            pfd, keyd, b = build_piece(sd, nfr, f"dolly {n}")
            dm = masks_for_piece(pfd, sd, range(nfr)); ddir = os.path.join(outdir, "fx", f"{stem}-dolly{n}")
            if not dry:
                fresh(ddir)
                for j in range(nfr): link(dm[j], os.path.join(ddir, f"f{j + 1:06d}.png"))
            di = add_input("-itsoffset", f"{t0:.6f}", "-i", pfd); mi = add_short(ddir, t0)
            # the zoomed background still contains the speaker, larger. Inside that (dilated) region use the UNZOOMED frame instead:
            # around the real silhouette those pixels are background, so no ghost and no smear (trim keeps pts, so it lines up with the window)
            f.append(f"[{cur}]split[{cur}k{n}][dzbase{n}]"); cur = f"{cur}k{n}"
            f.append(f"[dzbase{n}]trim=start={t0 - half:.6f}:end={t0 + (nfr - 0.5) / fps:.6f},format=rgba,gblur=sigma=5[dzb{n}]")
            f.append(f"[{mi}:v]format=gray,lutyuv=y='if(gt(val,110),255,0)',gblur=sigma=7,lutyuv=y='if(gt(val,4),255,0)',gblur=sigma=4[dzM{n}]")
            f.append(f"[dzb{n}][dzM{n}]alphamerge[dzbm{n}]")
            f.append(f"[{di}:v]format=rgba[dzA{n}]"); f.append(f"[dzA{n}][dzbm{n}]overlay=0:0:eof_action=pass[dz{n}]"); behind.append(f"[dz{n}]")
            print(f"treatment {n} dolly at {t0:.2f}s for {rec['D']:.2f}s: background {z} -> {sd['zoom_to']}, speaker fixed ({'rendered' if b else 'cached'})")
        else: print(f"WARN treatment {n}: unknown type {typ}; skipped"); continue
        behind_frames.update(range(frames(t0), frames(t0) + nfr)); treatments.append(rec)
        if typ != "dolly": print(f"treatment {n} {typ} at {t0:.2f}s for {rec['D']:.2f}s (bg {tr.get('bg', BRAND['color'])})")
    sfx_events = []   # (time, name, gain) -> mixed under the voice; sounds live in <skill>/sfx/<name>.wav
    SFX_DEFAULT = {"video": "swoosh", "gif": "scratch", "image": "pop", "text": "pop", "arrow": None, "behind": "swoosh",
                   "archive": None, "stock": None, "screen": None, "chart": None, "card": None, "logos": None, "endcard": None,
                   "ticklist": "paper", "magazine": "swoosh", "newswall": "pop", "glass": "pop",
                   "counter": "drop", "highlight": "scribble", "lower": "swoosh", "chapter": None, "circle": None, "pictos": "drop",
                   "pixel_list": None}   # explainer stage cuts are silent, like the reference (pixel_list ticks on each reveal instead: reveal_sfx)
    SFX_GAIN = {"pop": 0.10, "tick": 0.10, "whoosh": 0.12, "swoosh": 0.12, "ding": 0.12, "typing": 0.12, "scratch": 0.20, "laugh": 0.26, "fahh": 0.28,
                "scribble": 0.07, "paper": 0.07, "drop": 0.08}   # generated set is peak-normalised to -3 dB; these sit a few dB under the voice (memes a touch louder);
    # the paper set (scribble / paper / drop, Oct 29 2026) is quieter still: accents, never the event. Plan "sfx_gain_scale": 0.7 turns the whole bed down.
    SFX_SCALE = float(P.get("sfx_gain_scale", 1.0))
    SFX_MAP = P.get("sfx_map", {})   # role -> file name or "earshot:<id>[?dur=&apex=&pitch=&seed=]" (scripts/sfx_bank.py); gains stay keyed by the role
    def sgain(n): return SFX_GAIN.get(n, 0.10 if str(n).startswith("earshot:") else 0.2)   # bank renders are peak -3 dB like the set
    # plan "sounds": [{"name": "typing-es-long", "on_word": "prompt", "after_src": 372, "offset": 0, "gain": 0.12}] (Dec 1 2026):
    # a sound on a word with no visual attached (typing under "the prompt"); same anchoring keys as an overlay
    for k, sd in enumerate(P.get("sounds", [])):
        at = find_word_time(sd, we0, f"sound {k}")
        if at is not None: broll_sfx.append((max(0.0, at), sd["name"], sd.get("gain")))
    for ts, name, g in broll_sfx:
        if P.get("sfx", True): sfx_events.append((ts, name, g if g is not None else sgain(name)))

    # ---- 4. text behind the speaker: big word layered between background and person
    # plan: "text_behind": [{"word": "REPLAY", "on_word": "replay", "dur": 2.0, "style": {"size": 230, "y": 0.22}}]
    words_cache = os.path.join(cache_root, "words"); word_jobs = []; word_links = []
    for k, fxs in enumerate(P.get("text_behind", [])):
        if not P.get("words"): break
        t0 = find_word_time(fxs, we0, "text_behind")
        if t0 is None: continue
        t0 = grid(t0); acc, src0 = head, None
        for i, sgm in enumerate(segs):
            L = sgm["out"] - sgm["in"]
            if acc <= t0 < acc + L: src0 = sgm["in"] + (t0 - acc); break
            acc += L
        if src0 is None: print("WARN text_behind: time outside the edit", t0); continue
        D = fxs.get("dur", 2.0); t1 = min(t0 + D, total - tail); nfr = frames(t1 - t0); D = nfr / fps
        style = {"font": BRAND["font"], "size": "auto", "color": BRAND["color"], "rotate": -7, "y": "auto", "letterSpacing": "0.04em"}; style.update(fxs.get("style", {}))
        if style["y"] == "auto": style["y"] = framing["behind_word_y"] if framing else 0.17
        if style["size"] == "auto": style["size"] = int(min(290, 1000 / (0.62 * max(3, len(fxs["word"])))))
        print(f"text_behind '{fxs['word']}': y {style['y']}, size {style['size']}" + ("" if framing else " (no framing.json: defaults)"))
        if fxs.get("sfx", SFX_DEFAULT["behind"]) and P.get("sfx", True): sfx_events.append((t0, fxs.get("sfx", SFX_DEFAULT["behind"]), fxs.get("sfx_gain", sgain(fxs.get("sfx", "whoosh")))))
        punch = [1.35, 1.22, 1.12, 1.06, 1.02, 1.0]; fade = [0.85, 0.7, 0.5, 0.35, 0.2, 0.08]
        keys = [(f"p{i}", sc, 1.0) for i, sc in enumerate(punch)] + [("h", 1.0, 1.0)] + [(f"f{i}", 1.0, op) for i, op in enumerate(fade)]
        poses = {}
        for name, sc, op in keys:   # one PNG per pose, cached by content
            st = dict(style); st.update({"scale": sc, "opacity": op, "width": W, "height": H})
            pth = os.path.join(words_cache, h("word", fxs["word"], st, RSIG["render_text.mjs"]) + ".png"); poses[name] = pth
            if (nocache or not os.path.exists(pth)) and not any(j["out"] == pth for j in word_jobs): word_jobs.append({"text": fxs["word"], "out": pth, "style": st})
        fdir = os.path.join(outdir, "fx", f"{stem}-word{k}")
        seq = [(keys[j][0] if j < len(punch) else (f"f{j - (nfr - len(fade))}" if j >= nfr - len(fade) else "h")) for j in range(nfr)]
        word_links.append((fdir, [poses.get(nm, poses["h"]) for nm in seq]))
        idx = add_short(fdir, t0); short_clip(idx, f"bw{k}", t0, nfr); behind.append(f"[bw{k}]")
        behind_frames.update(range(frames(t0), frames(t0) + nfr))
        print(f"text_behind '{fxs['word']}' at {t0:.2f}s for {D:.2f}s (source {src0:.2f}s)")
    if not dry and word_links:
        os.makedirs(words_cache, exist_ok=True)
        if word_jobs:
            jp = os.path.join(words_cache, "jobs.json"); json.dump(word_jobs, open(jp, "w"))
            node([os.path.join(SCRIPTS, "render_text.mjs"), jp])
        for fdir, paths in word_links:
            fresh(fdir)
            for j, p in enumerate(paths): link(p, os.path.join(fdir, f"f{j + 1:06d}.png"))
        print(f"words: {len(word_jobs)} pose(s) rendered, {sum(len(p) for _, p in word_links) - 0} frame links")

    # ---- 5. overlays: on top of the speaker (mini reels, images, chips, gifs, arrows), behind the speaker (behind: true),
    #      on the STAGE above the speaker (archive / stock / screen clips, charts, cards, logo rows) or the full-frame end card.
    #      Chrome bakes the animation; frames are cached by the overlay spec, so a move or a retime renders nothing.
    cap_lifts = []; ov_cache = os.path.join(cache_root, "ov"); ov_rendered = ov_cached = 0; glass_map = {}
    RENDERER_SIG = hashlib.sha1(open(os.path.join(SCRIPTS, "render_overlay.mjs"), "rb").read()).hexdigest()[:12]
    for ov in overlays:
        t0, nfr, D, k = ov["_t0"], ov["_nfr"], ov["_D"], ov["_k"]; typ = ov["type"]
        if typ == "titlecard":    # the opening or closing card of a whole video (scripts/render_titlecard.mjs); "head" / "tail" hold the frame under it
            tc_files = {q: absp(os.path.expanduser(str(ov[q]))) for q in ("photo", "paper") if ov.get(q)}
            for q, pth in list(tc_files.items()):
                if not os.path.exists(pth): print(f"WARN overlay {k} titlecard: {q} not found ({ov[q]}); left out"); tc_files.pop(q)
            spec = {"width": W, "height": H, "fps": fps, "frames": nfr, "role": ov["role"], "look": ov.get("look", "plain"),
                    "off": round(max(0.5, D - 0.9), 4) if ov["role"] == "open" else None, "tag": ov.get("tag", ""), "course": ov.get("course", ""),
                    "title": ov.get("title", []), "hl": ov.get("hl", []), "excuse": ov.get("excuse", ""), "move": ov.get("move", []),
                    "move_label": ov.get("move_label", ""), "style": ov.get("style", {}), "brand": BRAND, **tc_files}
            _fonts = [os.path.expanduser(str(x)) for x in (spec["style"].get("title_file"), spec["style"].get("hand_file"), BRAND.get("card_font")) if x]
            tsig = [hashlib.sha1(open(os.path.join(SCRIPTS, "render_titlecard.mjs"), "rb").read()).hexdigest()[:12]] + [fsig(x) for x in list(tc_files.values()) + _fonts if os.path.exists(x)]
            odir = os.path.join(ov_cache, h("ov", [spec, tsig])); fdir = os.path.join(odir, "frames")
            if not dry and done(odir): ov_cached += 1
            elif not dry:
                fresh(odir); os.makedirs(fdir); json.dump(spec, open(os.path.join(odir, "spec.json"), "w"))
                node([os.path.join(SCRIPTS, "render_titlecard.mjs"), os.path.join(odir, "spec.json"), fdir])
                for i in range(1, nfr + 1):      # Chrome writes a fully covered frame as RGB and the rest as RGBA; one pixel format for the whole sequence (see the note further down)
                    fp = os.path.join(fdir, f"f{i:06d}.png")
                    if not os.path.exists(fp): sys.exit(f"titlecard: frame {i} of {nfr} was not drawn")
                _fm = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "frame=pix_fmt", "-of", "csv=p=0", "-framerate", "1", "-i", os.path.join(fdir, "f%06d.png")], capture_output=True, text=True).stdout.split()
                for i, x in enumerate(_fm, 1):
                    if x != "rgba":
                        fp = os.path.join(fdir, f"f{i:06d}.png"); tmp = fp + ".rgba.png"
                        if os.path.islink(fp) or os.stat(fp).st_nlink > 1: shutil.copyfile(fp, fp + ".own"); os.replace(fp + ".own", fp)      # a held frame is a link to the one before: convert its own copy
                        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", fp, "-pix_fmt", "rgba", tmp], check=True); os.replace(tmp, fp)
                mark(odir); ov_rendered += 1
            idx = add_short(fdir, t0); short_clip(idx, f"ov{k}", t0, nfr); front.append(f"[ov{k}]")
            front_info[f"[ov{k}]"] = {"k": k, "typ": typ, "fdir": fdir, "t0": t0, "nfr": nfr, "place": "full", "ov": ov}
            cut_wins.append((t0, t0 + D))                      # the card covers the frame: nothing under it for the face check to protect
            print(f"overlay {k} titlecard ({ov['role']}, {spec['look']}) '{' '.join(spec['title']) if isinstance(spec['title'], list) else spec['title']}' at {t0:.2f}s for {D:.2f}s")
            if ov.get("sfx") and P.get("sfx", True): sfx_events.append((t0 + 0.35, ov["sfx"], ov.get("sfx_gain", sgain(ov["sfx"]))))
            continue
        if typ == "scene":        # the drawing inside a Move: html and css, no program in it (scripts/render_scene.mjs)
            ws_ = highlight_words({"text": ov.get("say", ""), **({"on_word": ov["on_word"]} if ov.get("on_word") else {})}, t0, D, fps, we0, k) if ov.get("say") and re.search(r"--at\b", ov.get("css", "")) else []
            tw_ = ov.get("_typed") or (typed_letters(ov, t0, fps, we0, k, D) if ov.get("say") and (ov.get("typing") or re.search(r"--t\b", ov.get("css", ""))) else None)
            if tw_: ws_ = tw_
            spec = {"width": W, "height": H, "fps": fps, "frames": nfr, "html": ov.get("html", ""), "css": ov.get("css", ""), "vars": ov.get("vars") or {"accent": BRAND.get("color"), "font": BRAND.get("font")}, "words": ws_, "pictures": ov.get("pictures", {}), **({"room": 0} if tw_ and nfr - tw_[-1]["l"][-1] < 0.4 * fps else {})}
            odir = os.path.join(ov_cache, h("ov", [spec, hashlib.sha1(open(os.path.join(SCRIPTS, "render_scene.mjs"), "rb").read()).hexdigest()[:12], [fsig(x) for x in spec["pictures"].values()]])); fdir = os.path.join(odir, "frames")
            if not dry and done(odir): ov_cached += 1
            elif not dry:
                fresh(odir); os.makedirs(fdir); json.dump(spec, open(os.path.join(odir, "spec.json"), "w")); node([os.path.join(SCRIPTS, "render_scene.mjs"), os.path.join(odir, "spec.json"), fdir])
                if not os.path.exists(os.path.join(fdir, f"f{nfr:06d}.png")): sys.exit(f"scene: frame {nfr} was not drawn")
                _fm = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "frame=pix_fmt", "-of", "csv=p=0", "-framerate", "1", "-i", os.path.join(fdir, "f%06d.png")], capture_output=True, text=True).stdout.split()
                for i, x in enumerate(_fm, 1):                     # a frame that covers everything is written without transparency; one kind of picture for the whole run
                    if x != "rgba":
                        fp = os.path.join(fdir, f"f{i:06d}.png"); tmp = fp + ".rgba.png"
                        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", fp, "-pix_fmt", "rgba", tmp], check=True); os.replace(tmp, fp)
                mark(odir); ov_rendered += 1
            idx = add_short(fdir, t0); short_clip(idx, f"ov{k}", t0, nfr)
            if ov.get("behind"): behind.append(f"[ov{k}]"); behind_frames.update(range(frames(t0), frames(t0) + nfr))
            else: front.append(f"[ov{k}]"); front_info[f"[ov{k}]"] = {"k": k, "typ": typ, "fdir": fdir, "t0": t0, "nfr": nfr, "place": ov["place"], "ov": ov}
            if ov.get("_gap") is not None and ov["_gap"] < t0 + D - 0.02 and not dry and os.path.exists(os.path.join(odir, "layout.json")):
                _b = json.load(open(os.path.join(odir, "layout.json"))); cap_lifts.append((ov["_gap"], t0 + D, f"[ov{k}]", (_b["left"], _b["top"], _b["right"], _b["bottom"])))
            if tw_ and P.get("sfx", True):
                lt = [round(x / fps, 4) for o in tw_ for x in o["l"] if x < nfr]
                def keys(times, t, gain):
                    wv = os.path.join(cache_root, "typing", h("typing 2", times) + ".wav")
                    if not dry and not os.path.exists(wv): typing_wav(times, wv)
                    sfx_events.append((t, wv[:-4], gain))
                if ov.get("typing") and lt: keys([round(x - lt[0], 4) for x in lt], t0 + lt[0], float(ov["typing"]))
                if ov.get("click") and spec.get("room") != 0: keys([0.0], t0 + D - float(ov["click"]), 0.26)
            print(f"overlay {k} scene at {t0:.2f}s for {D:.2f}s{' behind the speaker' if ov.get('behind') else ''}")
            if ov.get("sfx") and P.get("sfx", True): sfx_events.append((t0, ov["sfx"], ov.get("sfx_gain", sgain(ov["sfx"]))))
            continue
        if typ == "sidepanel":    # the words of a side panel (scripts/render_sidepanel.mjs); the paper and the speaker moving over are in the piece itself
            w = ov["_side"]; board = 1920 / W; t_in = w["min"] / fps
            def when(d, what, word="on_word", num="at"):
                """a point's own moment, in seconds from the start of the panel"""
                if d.get(num) is not None: return round(float(d[num]) - t0, 4)
                if d.get(word) is None: return None
                toks = str(d[word]).split(); norm = lambda x: x.lower().replace("\u2019", "'").strip(".,!?;:\"'()")
                if len(toks) > 1:                                  # a phrase: the first place its words are said one after the other
                    hit = next((we0[i]["start"] for i in range(len(we0) - len(toks) + 1) if we0[i]["start"] >= d.get("after", t0) - 0.5 and all(norm(we0[i + q]["w"]) == norm(toks[q]) for q in range(len(toks)))), None)
                    if hit is None: print(f"WARN overlay {k} sidepanel {what}: '{d[word]}' is not said after {d.get('after', t0):.1f}s"); return None
                    return round(hit + d.get("offset", 0.0) - t0, 4)
                v = find_word_time({**{q: d[q] for q in ("after", "after_src", "offset") if q in d}, "after": d.get("after", t0), "on_word": d[word]}, we0, f"overlay {k} sidepanel {what}")
                return None if v is None else round(v - t0, 4)
            items = []
            for i, it in enumerate(ov.get("items", [])):
                it = {"text": it} if isinstance(it, str) else dict(it); a = when(it, f"point {i + 1}"); b = when(it, f"point {i + 1} strike", "strike_on_word", "strike_at")
                items.append({"text": it.get("text", ""), "tag": it.get("tag", ""), "at": None if a is None else max(0.0, a - 0.05), "strike": b})
            note = ov.get("note"); note = {"text": [note]} if isinstance(note, str) else dict(note) if note else None
            if note: a = when(note, "note"); note = {"text": note.get("text"), "label": note.get("label", ""), "at": a}
            late = [x for x in [i["at"] for i in items] + [i["strike"] for i in items] + [(note or {}).get("at")] if x is not None and not -0.5 <= x <= D - w["mout"] / fps]
            if late: print(f"WARN overlay {k} sidepanel: {len(late)} point(s) land while the panel is not up ({', '.join(f'{t0 + x:.2f}s' for x in late)}); move them or make the panel longer")
            spec = {"width": W, "height": H, "fps": fps, "frames": nfr, "x": round(((W - SIDE_W) if w["side"] == "right" else 0) * board), "w": round(SIDE_W * board), "start": round(t_in * 0.8, 3), "off": round(D - w["mout"] / fps - 0.1, 4) if w["mout"] else None,
                    "kicker": ov.get("kicker", ""), "title": ov.get("title", []), "hl": ov.get("hl", []), "items": items, "numbered": bool(ov.get("numbered")), "note": note,
                    "style": {q: v for q, v in ov["style"].items() if q != "paper"}, "brand": BRAND}
            _ff = [os.path.expanduser(str(spec["style"][q])) for q in ("title_file", "hand_file") if spec["style"].get(q)]
            odir = os.path.join(ov_cache, h("ov", [spec, hashlib.sha1(open(os.path.join(SCRIPTS, "render_sidepanel.mjs"), "rb").read()).hexdigest()[:12], [fsig(x) for x in _ff]])); fdir = os.path.join(odir, "frames")
            if not dry and done(odir): ov_cached += 1
            elif not dry:
                fresh(odir); os.makedirs(fdir); json.dump(spec, open(os.path.join(odir, "spec.json"), "w")); node([os.path.join(SCRIPTS, "render_sidepanel.mjs"), os.path.join(odir, "spec.json"), fdir])
                if not os.path.exists(os.path.join(fdir, f"f{nfr:06d}.png")): sys.exit(f"sidepanel: frame {nfr} was not drawn")
                mark(odir); ov_rendered += 1
            idx = add_short(fdir, t0); short_clip(idx, f"ov{k}", t0, nfr); front.append(f"[ov{k}]")
            front_info[f"[ov{k}]"] = {"k": k, "typ": typ, "fdir": fdir, "t0": t0, "nfr": nfr, "place": "full", "ov": ov}
            print(f"overlay {k} sidepanel ({w['side']}) '{ov.get('kicker') or ' '.join(ov['title'] if isinstance(ov.get('title'), list) else [ov.get('title', '')])}' at {t0:.2f}s for {D:.2f}s" + (", points at " + ", ".join("with the panel" if i["at"] is None else f"{t0 + i['at']:.2f}s" for i in items) if items else ""))
            if ov.get("sfx") and P.get("sfx", True): sfx_events.append((t0, ov["sfx"], ov.get("sfx_gain", sgain(ov["sfx"]))))
            continue
        if typ == "pixel_list":   # Nov 30 2026: numbered list, lines mosaic-pixelated until the speaker starts each point (scripts/pixel_list.py)
            revs = []
            for j, rv in enumerate(ov.get("reveal", [])):
                rt = rv if isinstance(rv, (int, float)) else (find_word_time(rv, we0, f"overlay {k} pixel_list reveal {j + 1}") if isinstance(rv, dict) else None)
                revs.append(None if rt is None else max(0, frames(grid(rt)) - frames(t0)))
            spec = {"width": W, "height": H, "fps": fps, "frames": nfr, "title": ov.get("title"), "items": ov.get("items", []), "reveal_frames": revs,
                    "steps": ov.get("steps", [24, 12, 6]), "step_frames": ov.get("step_frames", 2), "pad": ov.get("pad", 6), "ink": ov.get("ink", 2.2),
                    "fade_in": ov.get("fade_in", 0 if t0 < 0.05 else 4), "fade_out": ov.get("fade_out", 6), "style": ov.get("style", {})}
            psig = [hashlib.sha1(open(os.path.join(SCRIPTS, n), "rb").read()).hexdigest()[:12] for n in ("pixel_list.py", "render_pixel_list.mjs")]
            odir = os.path.join(ov_cache, h("ov", [spec, psig])); fdir = os.path.join(odir, "frames")
            if not dry and done(odir): ov_cached += 1
            elif not dry:
                fresh(odir); json.dump(spec, open(os.path.join(odir, "spec.json"), "w"))
                subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "pixel_list.py"), os.path.join(odir, "spec.json"), fdir], check=True)
                mark(odir); ov_rendered += 1
            idx = add_short(fdir, t0); short_clip(idx, f"ov{k}", t0, nfr); front.append(f"[ov{k}]")
            front_info[f"[ov{k}]"] = {"k": k, "typ": typ, "fdir": fdir, "t0": t0, "nfr": nfr, "place": ov["place"], "ov": ov}
            print(f"overlay {k} pixel_list '{spec['title'] or str(len(spec['items'])) + ' things'}' at {t0:.2f}s for {D:.2f}s, lines clear at "
                  + ", ".join("never" if r is None else f"{t0 + r / fps:.2f}s" for r in revs))
            rs = ov.get("reveal_sfx", "tick")   # a soft tick as each line clears (null = silent)
            if rs and P.get("sfx", True):
                for r in revs:
                    if r is not None: sfx_events.append((t0 + r / fps, rs, ov.get("sfx_gain", sgain(rs))))
            continue
        style = dict(ov.get("style", {})); anim = dict(ov.get("anim", {}))
        label = ov.get("text") or ov.get("title") or ov.get("chart", {}).get("title") or ov.get("query") or (str(ov.get("value")) if "value" in ov else "") or os.path.basename(ov.get("file", "") or "")
        if ov["place"] == "stage":      # fill the stage: no bezel, no rotation, hard cuts (the reference reel cuts, it does not pop)
            style = {**{"w": W, "h": STAGE_H, "x": 0.5, "y": (STAGE_Y + STAGE_H / 2) / H, "rotate": 0, "radius": 0, "bezel": False, "shadow": False,
                        "bg": stage_cfg["bg"], "fit": "contain" if typ == "screen" else "cover"}, **style}
            anim = {**{"in": "cut", "out": "cut"}, **anim}
        elif ov["place"] == "full":     # end card: the whole frame, fades in
            style = {**{"w": W, "h": H, "x": 0.5, "y": 0.5, "rotate": 0, "radius": 0, "bezel": False, "shadow": False, "bg": "#0a0a0a"}, **style}
            anim = {**{"in": "fade", "out": "cut", "inFrames": 8}, **anim}
        elif typ in ("magazine", "newswall"):   # full-frame compositions; put a magazine behind the speaker so the head overlaps the masthead
            style = {**{"w": W, "h": H, "x": 0.5, "y": 0.5, "rotate": 0, "radius": 0, "bezel": False, "shadow": False}, **style}
            anim = {**({"in": "fade", "out": "fade", "inFrames": 8, "outFrames": 6} if typ == "magazine" else {"in": "cut", "out": "fade", "outFrames": 6}), **anim}
        elif typ == "ticklist": style = {**{"w": 440, "x": 0.22, "y": 0.3, "rotate": -3}, **style}
        elif typ == "glass": style = {**{"size": 64, "color": "#FFFFFF", "padding": "18px 40px", "radius": 26, "rotate": -3}, **style}
        # ---- callout pack (Oct 28 2026): defaults sized for 9:16; a 16:9 plan gets the wide variants
        elif typ == "counter": style = {**{"size": 150, "x": 0.5, "y": 0.3, "rotate": -2, "padding": "22px 48px 26px", "radius": 30}, **style}; anim = {**{"in": "pop", "out": "fade", "outFrames": 6}, **anim}
        elif typ == "highlight":          # modes: marker (default) | underline | color | quote (font2 caps) | note (handwriting + drawn underline)
            hsz = {"quote": 72 if W < H else 84}.get(style.get("mode"), 64 if W < H else 72)
            style = {**{"w": int(W * 0.74), "size": hsz, "x": 0.5, "y": 0.3, "rotate": 0}, **style}; anim = {**{"in": "fade", "out": "fade", "inFrames": 5, "outFrames": 6}, **anim}
        elif typ == "pictos":             # count as icons: value=12, label="pilgrims", style.icon=hiker|person|star|heart|check|dot|<image path>
            style = {**{"x": 0.5 if W < H else 0.8, "y": 0.3 if W < H else 0.2, "iconSize": 60 if W < H else 72, "perRow": 6, "rotate": 0, "bg": "none"}, **style}
            anim = {**{"in": "cut", "out": "fade", "outFrames": 6}, **anim}
        elif typ == "lower":
            lw = style.get("w", 640 if W < H else 760); style = {**{"w": lw, "size": 56 if W < H else 60, "x": (60 + lw / 2) / W, "y": 0.78 if W < H else 0.84, "rotate": 0, "padding": "18px 30px 20px", "radius": 18}, **style}   # 9:16: under the caption line (~0.67); move it with y
            anim = {**{"in": "slide-left", "out": "fade", "inFrames": 8, "outFrames": 6}, **anim}
        elif typ == "chapter":
            style = {**{"w": int(W * 0.8), "size": 96 if W < H else 110, "x": 0.5, "y": 0.42, "rotate": 0}, **style}
            if style.get("wash"): style.update({"x": 0.5, "y": 0.5, "w": style.get("w", int(W * 0.8))})
            anim = {**{"in": "fade", "out": "fade", "inFrames": 6, "outFrames": 8}, **anim}
        elif typ == "circle": style = {**{"w": 320, "h": 220, "x": 0.5, "y": 0.35, "rotate": 0, "drawFrames": 14}, **style}; anim = {**{"in": "cut", "out": "fade", "outFrames": 5}, **anim}
        w_px = style.get("w", 380 if typ not in ("text", "arrow") else 0)
        spec = {"width": W, "height": H, "fps": fps, "frames": nfr, "type": {"gif": "video", "archive": "video", "stock": "video"}.get(typ, typ),
                "style": style, "anim": anim, "text": ov.get("text", ""), "title": ov.get("title", ""), "items": ov.get("items", []),
                "chart": ov.get("chart", {}), "sub": ov.get("sub", ""), "brand": BRAND}
        if typ in ("counter", "pictos"): spec.update({k2: ov[k2] for k2 in ("value", "from", "prefix", "suffix", "label", "decimals") if k2 in ov})
        if typ == "highlight": spec["words"] = highlight_words(ov, t0, D, fps, we0, k)
        if ov["place"] in ("stage", "full"): spec["box"] = {"w": style["w"], "h": style["h"]}
        sig = [spec, RSIG["render_overlay.mjs"]]
        if typ in MEDIA_TYPES: sig += [fsig(absp(ov["file"])), ov.get("src_start", 0), ov.get("crop"), w_px]
        elif typ == "image": sig.append(fsig(absp(ov["file"])))
        elif typ == "logos": sig += [fsig(absp(q)) for q in ov["files"]]
        elif typ == "endcard" and ov.get("logo"): sig.append(fsig(absp(ov["logo"])))
        sig.append(RENDERER_SIG)   # the renderer code is part of the key: a change to render_overlay.mjs re-renders, never serves stale frames (Nov 4 2026)
        odir = os.path.join(ov_cache, h("ov", sig)); fdir = os.path.join(odir, "frames")
        if not dry and done(odir): ov_cached += 1
        elif not dry:
            fresh(odir); os.makedirs(fdir)
            if typ in MEDIA_TYPES:
                rd = os.path.join(odir, "reel"); os.makedirs(rd)
                if ov["place"] == "stage":
                    bw, bh = style["w"], style["h"]; pre = f"crop={ov['crop']}," if ov.get("crop") else ""
                    vf = pre + (f"scale={bw}:{bh}:force_original_aspect_ratio=decrease" if style["fit"] == "contain" else f"scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh}")
                elif style.get("fit") == "cover" and style.get("h"): vf = f"scale={w_px}:{style['h']}:force_original_aspect_ratio=increase,crop={w_px}:{style['h']}"
                else: vf = f"scale={w_px}:-2"
                subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{ov.get('src_start', 0):.3f}", "-i", absp(ov["file"]), "-frames:v", str(nfr), "-vf", f"{vf},fps={fps_str}", os.path.join(rd, "r%06d.png")], check=True)
                got = len([f for f in os.listdir(rd) if not f.startswith("._")])   # exFAT drives grow ._ sidecars next to every frame
                if got < nfr: print(f"WARN overlay {k} {typ}: clip gives {got} frames for {nfr} needed ({got/fps:.2f}s of {D:.2f}s); last frame holds")
                spec["framesDir"] = rd
            elif typ == "image": spec["file"] = absp(ov["file"])
            elif typ == "logos": spec["files"] = [absp(p) for p in ov["files"]]; spec["labels"] = ov.get("labels", [])
            elif typ == "endcard" and ov.get("logo"): spec["logo"] = absp(ov["logo"])
            json.dump(spec, open(os.path.join(odir, "spec.json"), "w"))
            node([os.path.join(SCRIPTS, "render_overlay.mjs"), os.path.join(odir, "spec.json"), fdir])
            # Chrome writes a fully opaque frame (end card, full-frame cutaway) as RGB and the rest as RGBA; a pixel-format change
            # inside one PNG sequence makes ffmpeg rebuild the whole filter graph mid-render, which hangs with 30+ inputs.
            # Force every frame to RGBA once, in the cache.
            for d in ([fdir] + ([fdir + "-mask"] if typ == "glass" else [])):
                fmts = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "frame=pix_fmt", "-of", "csv=p=0", "-framerate", "1", "-i", os.path.join(d, "f%06d.png")], capture_output=True, text=True).stdout.split()
                if any(x != "rgba" for x in fmts):
                    for i in range(1, nfr + 1):
                        fp = os.path.join(d, f"f{i:06d}.png"); tmp = fp + ".rgba.png"
                        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", fp, "-pix_fmt", "rgba", tmp], check=True); os.replace(tmp, fp)
                    print(f"overlay {k}: {sum(1 for x in fmts if x != 'rgba')} opaque frame(s) converted to RGBA")
            mark(odir); ov_rendered += 1
        idx = add_short(fdir, t0); short_clip(idx, f"ov{k}", t0, nfr)
        if typ == "glass": glass_map[f"[ov{k}]"] = (k, t0, D, nfr, fdir + "-mask")
        if ov.get("behind"): behind.append(f"[ov{k}]"); behind_frames.update(range(frames(t0), frames(t0) + nfr))
        else: front.append(f"[ov{k}]"); front_info[f"[ov{k}]"] = {"k": k, "typ": typ, "fdir": fdir, "t0": t0, "nfr": nfr, "place": ov["place"], "ov": ov}
        print(f"overlay {k} {typ} '{label}' at {t0:.2f}s for {D:.2f}s ({ov['place']}{', behind' if ov.get('behind') else ''})")
        sname = ov.get("sfx", SFX_DEFAULT.get(typ))
        if sname and P.get("sfx", True): sfx_events.append((t0, sname, ov.get("sfx_gain", sgain(sname))))
    if not dry: print(f"overlays: {ov_rendered} rendered in Chrome, {ov_cached} from cache"); lap("overlays")

    # ---- captions config, resolved before the composite: the face check needs to know where the caption band sits
    cap = P.get("captions", {"enabled": True})
    def _preset(defaults, cap):   # plan keys win; a plan's "png" block is merged into the preset's instead of replacing it
        return {**defaults, **cap, "png": {**defaults.get("png", {}), **cap.get("png", {})}}
    if cap.get("preset") == "mono-word":   # one word at a time, small mono font in a dark box; sits on the split line when split is active
        cap = _preset({"max_words": 1, "max_chars": 24, "font": "Menlo", "size": 36, "color": "#FFFFFF", "upper": True, "lower": False, "highlight": "current",
                  "margin_v": "auto", "engine": "png", "png": {"stroke": 0, "weight": 700, "box": True, "boxBg": "rgba(8,8,8,0.92)", "boxPad": "10px 18px", "boxRadius": 6, "letterSpacing": "0.06em", "shadow": False}}, cap)
    if cap.get("preset") == "coral-box":   # Nov 30 2026: 1-2 lowercase words in white marker lettering on a solid red box; the word being said
        # turns dark ink (the pair highlight); each new caption tilts 1.5 deg the other way (cut paper). "color" = highlight, png.boxBg = box colour
        cap = _preset({"max_words": 2, "max_chars": 16, "highlight": "pair", "lower": True, "upper": False, "margin_v": 400, "engine": "png",
                       "font": "Marker Felt", "size": 84, "color": "#1C2435",
                       "png": {"stroke": 0, "weight": 400, "box": True, "boxBg": "#F15B46", "boxText": "#FFFFFF", "boxPad": "6px 26px 14px", "boxRadius": 4,
                               "boxShadow": "0 8px 22px rgba(0,0,0,.28)", "boxTilt": 1.5, "shadow": False, "letterSpacing": "-0.06em"}}, cap)
    # Nov 30 2026: hand-lettered boil. true or {"drawings": 3, "fps": 4, "px": 2.5, "freq": 0.04, "octaves": 2}. Config captions.boil is the default
    # (the owner's config: on) for plans without a preset; a preset boils only when the plan asks; "boil": false turns it off
    boil = cap.get("boil", None if cap.get("preset") else CFG["captions"].get("boil"))
    cap_on = bool(cap.get("enabled", True) and P.get("words"))
    cap_size = cap.get("size", CFG["captions"]["size"]); cap_png = {**CFG["captions"]["png"], **cap.get("png", {})}
    cap_mv = cap.get("margin_v", "auto")
    if cap_mv == "auto" and W > H: cap_mv = int(H * 0.075)      # a wide picture: along the bottom. framing.json's advice is for a tall one, and put the words across the mouth (Dec 23 2026)
    if cap_mv == "auto": cap_mv = framing["caption_margin_v"] if framing else int(H * 0.29)
    _bp = [float(x.rstrip("px") or 0) for x in str(cap_png.get("boxPad", "10px 18px")).split()] if cap_png.get("box") else [0]
    _bp_tb = (_bp[0], _bp[2]) if len(_bp) >= 3 else (_bp[0], _bp[0])   # CSS padding shorthand: top, (right), bottom
    cap_h = cap_size * cap_png.get("lineHeight", 1.1) + sum(_bp_tb)   # one caption line, box included

    # ---- 5b. face check (Nov 30 2026, the owner: "you would check to make sure that that's not happening in the final edit"): nothing
    #      opaque on the speaker's face. scripts/face_check.py: faces from the reframed pieces 4x/s, opaque boxes of every front overlay;
    #      an overlay that would touch the face (+ margin) gets one static move (below the chin / above the head / smaller / captions
    #      down). The final pixel check runs after the captions are built. Plan "face_check": false = off; {"fps", "margin",
    #      "min_scale", "auto_place"} tune it; an overlay's own "face_check": false skips it, "auto_place": false = report only.
    fcfg = P.get("face_check", True); fcfg = {} if fcfg is True else fcfg
    cap_feed = None                                               # the caption picture for each output frame, when captions are drawn as pictures
    FC, fc_moves, cap_moves = None, {}, []   # cap_moves: [(t0, t1, margin_v)] caption bottoms the face check forces lower
    if fcfg is not False and not dry and (front_info or cap_on):
        import face_check as fcm
        if vision_problem(): print("face check: skipped (" + vision_problem() + ")")
        else:
            step = max(1, int(round(fps / float(fcfg.get("fps", 4)))))
            samples = list(range(0, expected_frames, step)) + ([expected_frames - 1] if (expected_frames - 1) % step else [])
            fc_tmp = os.path.join(cache_root, "tmp-face")
            raw_track = fcm.face_track([(pf, n, key) for (pf, n, s, key) in piece_files], seg_start, samples, W, H,
                                       os.path.join(cache_root, "faces"), os.path.join(SCRIPTS, "face_rects"), fc_tmp)
            track = fcm.fill_gaps(raw_track, samples, int(round(0.5 * fps)))
            for i in samples:
                if any(a <= i / fps < b for a, b in cut_wins): track[i] = None      # b-roll cutaway: no face on screen
            margin = float(fcfg.get("margin", 0.1)); limit = H * 1600 / 1920 if H > W else H * 0.92
            def cap_shown(t): return cap_on and not any(a <= t < b for a, b in caption_gaps) and (endcard_at0 is None or t < endcard_at0)
            items = {}
            for lab, inf in front_info.items():
                if inf["ov"].get("face_check", True) is False: continue
                f0 = frames(inf["t0"]); idxs = [i for i in samples if f0 <= i < f0 + inf["nfr"]]
                boxes = fcm.alpha_boxes([os.path.join(inf["fdir"], f"f{i - f0 + 1:06d}.png") for i in idxs], W, H, fc_tmp)
                items[lab] = dict(inf, idxs=idxs, boxes=boxes, cutaway=set())
                for i, (bo, _) in zip(idxs, boxes):   # a full-frame card / end card: the face is not on screen under it
                    if bo and (bo[2] - bo[0]) * (bo[3] - bo[1]) > 0.6 * W * H: items[lab]["cutaway"].add(i)
            for it in items.values():
                for i in it["cutaway"]: track[i] = None
            def union(bs):
                bs = [b for b in bs if b]
                return (min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)) if bs else None
            for lab, it in items.items():
                hits = [i for i, (bo, _) in zip(it["idxs"], it["boxes"]) if track.get(i) and fcm.overlap(bo, fcm.with_margin(track[i], margin))[1] > 0]
                if not hits: continue
                ov = it["ov"]
                if it["typ"] in fcm.NO_MOVE_TYPES or it["place"] != "free" or ov.get("auto_place", fcfg.get("auto_place", True)) is False or lab in glass_map:
                    print(f"face check: overlay {it['k']} {it['typ']} touches the face but is not moved ({it['place']}{', ' + it['typ'] if it['typ'] in fcm.NO_MOVE_TYPES else ''})"); continue
                U = union(b[0] for b in it["boxes"]); V = union(b[1] for b in it["boxes"])
                faces = [fcm.with_margin(track[i], margin) for i in it["idxs"] if track.get(i)]
                t0w, t1w = it["t0"], it["t0"] + it["nfr"] / fps
                if ov.get("captions") != "above" and any(cap_shown(i / fps) for i in it["idxs"]):
                    bands = [(min(limit, H - cap_mv - cap_h - 28), None)]   # 28 px: handwriting ascenders and the boil reach a little above the estimated line
                    mv_low = int(round(H - limit))       # captions as low as the readable limit allows
                    if mv_low < cap_mv: bands.append((min(limit, H - mv_low - cap_h - 28), (t0w, t1w, mv_low)))
                else: bands = [(limit, None)]
                mvd = fcm.plan_move(U, faces, bands, W, H, min_scale=float(fcfg.get("min_scale", 0.6)))
                if not mvd:   # say why: how much room under the lowest chin vs what the overlay needs, and when the chin is that low
                    low_i = max((i for i in it["idxs"] if track.get(i)), key=lambda i: fcm.with_margin(track[i], margin)[3])
                    chin = fcm.with_margin(track[low_i], margin)[3]; room = max(fl for fl, _ in bands) - chin - 24
                    seg_lo = next((s_ for (pf_, n_, s_, k_), st_ in zip(piece_files, seg_start) if st_ <= low_i < st_ + n_), {})
                    print(f"face check: overlay {it['k']} {it['typ']} covers the face and has no room to move: it is {U[3] - U[1]:.0f} px tall "
                          f"(at least {(U[3] - U[1]) * float(fcfg.get('min_scale', 0.6)):.0f} px at min_scale), the space under the chin is {max(0, room):.0f} px "
                          f"(lowest chin {chin:.0f} px at {low_i / fps:.2f}s, zoom {seg_lo.get('zoom', 1.0)}). Fix: no punch-in while it is up, a smaller card, or captions off for it")
                    continue
                mvd["V"] = V; fc_moves[lab] = mvd
                if mvd["captions"]: cap_moves.append(mvd["captions"])
                print(f"face check: overlay {it['k']} {it['typ']} moved {mvd['how']} ({'down' if mvd['dy'] >= 0 else 'up'} {abs(mvd['dy'])} px"
                      + (f", scaled to {mvd['s']:.0%}" if mvd["s"] < 0.999 else "") + ")"
                      + (f"; captions down to margin_v {mvd['captions'][2]} for {t0w:.2f}-{t1w:.2f}s" if mvd["captions"] else ""))
            FC = {"step": step, "samples": samples, "track": track, "raw": raw_track, "margin": margin, "limit": limit, "items": items, "fcm": fcm, "tmp": fc_tmp}

    # ---- 6. composite: background -> every behind layer -> person (masked once) -> front overlays
    if behind:
        if dry and vision_problem(): print("WARN the real render needs person masks and " + vision_problem())
        mp = ensure_masks(behind_frames)
        mdir = os.path.join(outdir, "fx", f"{stem}-mask")
        if not dry:
            fresh(mdir); black = os.path.join(mdir, "black.png")
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=black:s={W}x{H}", "-frames:v", "1", "-pix_fmt", "gray", black], check=True)
            for i in range(expected_frames + 1): link(mp.get(i, black), os.path.join(mdir, f"f{i:06d}.png"))
            lap("masks")
        im = add_input("-framerate", fps_str, "-i", os.path.join(mdir, "f%06d.png"))
        f.append(f"[{cur}]split[bh_bg0][bh_fg]"); cb = "bh_bg0"
        for n, lab in enumerate(behind): f.append(f"[{cb}]{lab}overlay=0:0:eof_action=pass{gate_of(lab)}[bh_bg{n + 1}]"); cb = f"bh_bg{n + 1}"      # the same frame-exact switch as in front
        papers = [t for t in treatments if t["type"] == "paper"]
        if papers:   # paper cutout: a white edge (dilated silhouette) and a soft offset shadow under the person, only inside paper windows
            en = "+".join(f"between(t,{t['t0']:.3f},{t['t0'] + t['D']:.3f})" for t in papers); E = papers[0]["edge"]
            # Vision masks stop a few px short of the frame edge; smear the border so the silhouette (and its edge ring) reaches it
            f.append(f"[{im}:v]format=gray,fillborders=left=8:right=8:top=0:bottom=8:mode=smear,split=3[bh_m0][bh_me][bh_ms]")
            f.append(f"color=c=white:s={W}x{H}:r={fps_str}:d={total + 1:.3f},format=rgba[pw]")
            f.append(f"[bh_me]lutyuv=y='if(gt(val,110),255,0)',gblur=sigma={E / 1.6:.2f},lutyuv=y='if(gt(val,6),255,0)',gblur=sigma=1.2[pe]")
            f.append("[pw][pe]alphamerge[pedge]")
            if papers[0]["shadow"]:
                f.append(f"color=c=black:s={W}x{H}:r={fps_str}:d={total + 1:.3f},format=rgba[pb]")
                f.append(f"[bh_ms]lutyuv=y='if(gt(val,110),255,0)',gblur=sigma={E / 1.6:.2f},lutyuv=y='if(gt(val,6),255,0)',gblur=sigma=14,lutyuv=y='val*0.6'[ps]")
                f.append("[pb][ps]alphamerge[pshadow]")
                f.append(f"[{cb}][pshadow]overlay=x=18:y=26:eof_action=pass:enable='{en}'[bh_sh]"); cb = "bh_sh"
            else: f.append("[bh_ms]nullsink")
            f.append(f"[{cb}][pedge]overlay=0:0:eof_action=pass:enable='{en}'[bh_ed]"); cb = "bh_ed"
        else: f.append(f"[{im}:v]format=gray,fillborders=left=8:right=8:top=0:bottom=8:mode=smear[bh_m0]")
        # clean the mask: Vision marks dark background shapes as ~50% person; below 140 -> transparent, above 200 -> solid
        f.append("[bh_m0]lutyuv=y='clip((val-60)*255/60,0,255)',tmix=frames=3[bh_m]")
        f.append(f"[bh_fg][bh_m]alphamerge[bh_fgm]")
        f.append(f"[{cb}][bh_fgm]overlay=0:0:eof_action=pass[vbh]"); cur = "vbh"
        print(f"behind the speaker: {len(behind)} layer(s) under one person mask" + (f", {len(papers)} paper cutout window(s)" if papers else ""))
    for n, lab in enumerate(front):   # face check moves: crop the overlay's visible box, scale, pad it back to full frame at its new place
        if lab in fc_moves: nl = f"[{lab[1:-1]}fc]"; f.append(fcm.pad_filter(lab, nl, fc_moves[lab]["V"], fc_moves[lab], W, H)); front[n] = nl
    for n, c in enumerate(cameras):                               # under the words and pictures, over the speaker and everything behind them
        a0, a1 = frames(c["t0"]), frames(c["t0"]) + c["nfr"] - 1; T = f"(t-{c['t0']:.6f})"
        def curve(name, d):
            """straight from key to key, with a soft landing on each -> an ffmpeg expression in t"""
            ks = c["keys"]; ex = f"{ks[-1][name]:.5f}"
            for p, q in reversed(list(zip(ks, ks[1:]))):
                sp_ = max(1e-3, q["t"] - p["t"]); u_ = f"clip(({T}-{p['t']:.4f})/{sp_:.4f},0,1)"; ex = f"if(lt({T},{q['t']:.4f}),{p[name]:.5f}+({q[name] - p[name]:.5f})*{u_}*{u_}*(3-2*{u_}),{ex})"
            return ex.replace(",", "\\,")
        z = curve("zoom", 1); f.append(f"[{cur}]split[cmA{n}][cmB{n}]")
        bl = f",avgblur=sizeX={c['blur'] if c['blur_dir'] == 'x' else 1}:sizeY={c['blur'] if c['blur_dir'] == 'y' else 1}" if c["blur"] else ""
        f.append(f"[cmB{n}]trim=start_frame={a0}:end_frame={a1 + 2}{bl},scale=w='2*trunc({W}*({z})/2)':h='2*trunc({H}*({z})/2)':eval=frame,setsar=1[cmC{n}]")
        f.append(f"[cmA{n}][cmC{n}]overlay=x='(W-w)/2+W*({curve('x', 0)})':y='(H-h)/2+H*({curve('y', 0)})':eval=frame:eof_action=pass:enable='between(n,{a0},{a1})'[cm{n}]"); cur = f"cm{n}"
    for n, lab in enumerate(front):
        if lab in glass_map:   # frosted glass: blur the video under the panel (full-length panel-alpha track, transparent elsewhere), then the panel
            k, t0, D, nfr, mdir = glass_map[lab]; gdir = os.path.join(outdir, "fx", f"{stem}-glass{k}")
            if not dry:
                fresh(gdir); blank = os.path.join(gdir, "blank.png")
                subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=black@0:s={W}x{H},format=rgba", "-frames:v", "1", "-pix_fmt", "rgba", blank], check=True)
                for i in range(expected_frames + 1):
                    j = i - frames(t0); link(os.path.join(mdir, f"f{j + 1:06d}.png") if 0 <= j < nfr else blank, os.path.join(gdir, f"f{i:06d}.png"))
            gi = add_input("-framerate", fps_str, "-i", os.path.join(gdir, "f%06d.png"))
            f.append(f"[{cur}]split[gA{k}][gB{k}]"); f.append(f"[gB{k}]gblur=sigma=16:enable='between(t,{t0:.3f},{t0 + D:.3f})'[gBl{k}]")
            f.append(f"[{gi}:v]format=rgba,alphaextract[gM{k}]"); f.append(f"[gBl{k}][gM{k}]alphamerge[gBm{k}]")
            f.append(f"[gA{k}][gBm{k}]overlay=0:0:eof_action=pass[gX{k}]"); cur = f"gX{k}"
        fi = front_info.get(lab) or front_info.get(f"[{lab[1:-3]}]" if lab.endswith("fc]") else lab) or {}
        to_end = bool(fi) and frames(fi["t0"]) + fi["nfr"] >= expected_frames - 1   # runs to the last frame: hold it, or the last frame shows an empty (black) stage (Dec 1 2026)
        on = "" if to_end else gate_of(lab)
        f.append(f"[{cur}]{lab}overlay=0:0:eof_action={'repeat' if to_end else 'pass'}{on}[vfr{n}]"); cur = f"vfr{n}"
    endcard_at = min([ov["_t0"] for ov in overlays if ov["type"] == "endcard"], default=None)

    # ---- 7. captions
    words_edited, warns = [], []
    # the final cut list (after snaps, tighten and join trim), in source seconds: lets a later stage rebuild the audio
    # sample-exact from the original track (course-lesson mix) or place graphics without re-deriving the cut
    json.dump([{k: s[k] for k in ("in", "out", "zoom", "zoom_to", "ramp", "layout") if k in s} for s in segs], open(os.path.join(outdir, f"{stem}.segments.json"), "w"), indent=0)   # "layout": the review page marks split-screen pieces
    # dropped-word audit (Dec 2 2026, the owner: "didn't think I'd have to have you double check your work on captions"):
    # every transcript word inside a PLANNED segment that no final piece keeps was removed by a snap / tighten / join trim.
    # Print each one: either it is a whisper phantom over silence (fine) or real speech the trims ate (fix the plan).
    if P.get("words"):
        _wa = json.load(open(absp(P["words"]))); _wa = _wa if isinstance(_wa, list) else _wa.get("words", [])
        _dropped = []
        for _ps in P.get("segments", []):
            for _w in _wa:
                _mid = (_w["start"] + _w["end"]) / 2
                if _ps["in"] <= _mid <= _ps["out"] and not any(sg["in"] <= _mid <= sg["out"] for sg in segs): _dropped.append(_w)
        if _dropped: print("CAPTION AUDIT: words inside planned segments that the trims removed (check each one is NOT spoken): "
                           + ", ".join(f"'{w['w']}'@{w['start']:.2f}" for w in _dropped))
        else: print("CAPTION AUDIT: no planned words dropped by trims")
        # words stamped just past a cut's edge: whisper often places a fast tail ("without you, buddy") 0.1 s late, so the AUDIO
        # is inside the cut but the caption is not (Dec 2 2026). Any word starting within 0.4 s after a piece's out (or ending within
        # 0.4 s before its in) that no piece keeps gets flagged: re-whisper that island boosted (+30 dB) and retime it onto the waveform.
        _edge = [w for w in _wa if not any(sg["in"] <= (w["start"] + w["end"]) / 2 <= sg["out"] for sg in segs)
                 and any(0 < w["start"] - sg["out"] <= 0.4 or 0 < sg["in"] - w["end"] <= 0.4 for sg in segs)]
        if _edge: print("CAPTION AUDIT: words stamped just outside a cut (their audio may be INSIDE it, uncaptioned): "
                        + ", ".join(f"'{w['w']}'@{w['start']:.2f}" for w in _edge))
    if not cap.get("enabled", True) and P.get("words"):   # long-form / course: nothing burned in, but keep the edited words for SRT + graphics timing
        _we, _wn, _ = remap_words(words_src, segs, head)
        json.dump(_we, open(os.path.join(outdir, f"{stem}.words.edited.json"), "w"))
        for w in _wn: print("WARN", w)
    if boil: boil = {**{"drawings": 3, "fps": 4, "px": 2.5, "freq": 0.04, "octaves": 2, "seed": 3}, **({} if boil is True else boil)}
    if cap.get("enabled", True) and P.get("words"):
        words_edited, warns, _ = remap_words(words_src, segs, head)
        cuts, _t = [], 0.0   # edited time of every piece end (a cut, or a contiguous join: harmless there)
        for _s in segs: _t += _s["out"] - _s["in"]; cuts.append(round(_t, 3))
        mw, hl, upper, lower = cap.get("max_words", 3), cap.get("highlight", "current"), cap.get("upper", True), cap.get("lower", False)
        if hl == "pair": hl = "current"                      # alias: a pair shows together; never append a word to a caption on screen
        import words_to_ass as _w2a; _w2a.MAX_CHARS = cap.get("max_chars", 16)
        color = cap.get("color", CFG["captions"]["color"]); margin_v = cap.get("margin_v", "auto"); font = cap.get("font", CFG["captions"]["font"]); size = cap.get("size", CFG["captions"]["size"])
        if margin_v == "auto":
            margin_v = cap_mv
            print(f"captions: margin_v {margin_v} ({'along the bottom of a wide picture' if W > H else framing['caption_position'] if framing else 'default, no framing.json'})")
        open(os.path.join(outdir, f"{stem}.captions.ass"), "w").write(build_ass(words_edited, W, H, mw, font, size, color=color, margin_v=margin_v, highlight=hl, upper=upper, lower=lower, cuts=cuts, gaps=caption_gaps))
        open(os.path.join(outdir, f"{stem}.captions.srt"), "w").write(build_srt(words_edited, mw))
        json.dump(words_edited, open(os.path.join(outdir, f"{stem}.words.edited.json"), "w"))
        engine = cap.get("engine", "auto")
        if engine != "png" and (boil or cap.get("png", {}).get("box")):   # boil drawings and boxes exist only in the Chrome PNG engine
            if engine == "ass": print("captions: boil / box need the PNG engine; using it instead of libass")
            engine = "png"
        if cap_lifts: engine = "png"      # captions that move above a drawing for a moment: only the Chrome engine places each one
        if engine == "auto": engine = "ass" if has_filter("ass") else "png"
        if engine == "ass":
            f.append(f"[{cur}]ass={stem}.captions.ass[vcap]"); cur = "vcap"
        else:   # libass missing in this ffmpeg: render caption PNGs with Chrome and overlay them as one frame-locked input
            caps = os.path.join(outdir, "caps", stem); os.makedirs(caps, exist_ok=True)
            evs = build_events(words_edited, mw, "current" if hl == "fill" else hl, lower=lower, cuts=cuts, gaps=caption_gaps)
            if endcard_at is not None: evs = [dict(e, end=min(e["end"], endcard_at)) for e in evs if e["start"] < endcard_at]   # no captions over the end card
            if windows:   # split-line position while split is active: cut events at layout changes, then tag each with its bottom margin
                png = cap.get("png", {}); box_h = size * png.get("lineHeight", 1.1) + 2 * float(str(png.get("boxPad", "10px")).split()[0].rstrip("px")) if png.get("box") else size * 1.1
                mb_split = int(round(H - SPLIT_LINE - box_h / 2 + cap.get("split_offset", 0)))
                bounds = sorted({b for w in windows for b in w}); cut = []
                for e in evs:
                    pieces, s0 = [], e["start"]
                    for b in bounds:
                        if s0 < b < e["end"]: pieces.append((s0, b)); s0 = b
                    pieces.append((s0, e["end"]))
                    for a, b in pieces:
                        if b > a: cut.append(dict(e, start=a, end=b, mb=mb_split if any(wa <= (a + b) / 2 < wb for wa, wb in windows) else margin_v))
                evs = cut; print(f"captions: on the split line (margin_v {mb_split}) while split, margin_v {margin_v} when full")
            if any(s.get("caption_margin_v") is not None for s in segs):   # a segment can move its own captions (a lean-in close-up where the head fills the top of the frame)
                spans, _t = [], 0.0
                for _s in segs:
                    _d = _s["out"] - _s["in"]
                    if _s.get("caption_margin_v") is not None and _s.get("layout") != "split": spans.append((_t, _t + _d, int(_s["caption_margin_v"])))
                    _t += _d
                moved = 0
                for e in evs:
                    mid = (e["start"] + e["end"]) / 2
                    for a, b, mb in spans:
                        if a <= mid < b: e["mb"] = mb; moved += 1; break
                print(f"captions: {moved} caption(s) moved by a segment's caption_margin_v ({', '.join(f'{a:.2f}-{b:.2f}s -> {mb}' for a, b, mb in spans)})")
            for a_, b_, lab_, box_ in cap_lifts:
                if FC and lab_ in fc_moves: box_ = fcm.transform_box(box_, fc_moves[lab_])   # the face check moved the drawing: follow it
                mb_l = int(round(H - box_[1] + 18)); prev = None
                for e in evs:   # a caption still up when the drawing leaves stays where it is until it is done
                    if a_ <= (e["start"] + e["end"]) / 2 < b_ or (prev is not None and e["words"] == prev["words"] and e["start"] - prev["end"] < 0.02): e["mb"] = mb_l; prev = e
                    else: prev = None
                print(f"captions: {a_:.2f}-{b_:.2f}s above the drawing (bottom at {H - mb_l} px)")
            if FC:   # face check: captions under an overlay that had to move down go lower with it; a caption that would sit on the chin moves below it
                moved_c = 0
                for e in evs:
                    mid = (e["start"] + e["end"]) / 2
                    for a_, b_, mb_ in cap_moves:
                        if a_ <= mid < b_ and mb_ < e.get("mb", margin_v): e["mb"] = mb_; moved_c += 1
                    mb0 = e.get("mb", margin_v)
                    fbs = [fcm.with_margin(FC["track"][i], FC["margin"]) for i in FC["samples"] if e["start"] <= i / fps < e["end"] and FC["track"].get(i)]
                    if cap_png.get("box") and fbs and max(b[3] for b in fbs) > H - mb0 - cap_h and min(b[1] for b in fbs) < H - mb0:   # a caption BOX would cross the face
                        need = max(b[3] for b in fbs) + 12 + cap_h
                        if need <= FC["limit"]: e["mb"] = int(H - need); moved_c += 1
                if moved_c: print(f"face check: {moved_c} caption move(s): off the face / under a moved overlay")
            cfg_png = dict(CFG["captions"]["png"])
            if font != CFG["captions"]["font"]: cfg_png.pop("letterSpacing", None)   # the config spacing is tuned to the config caption font
            seq = os.path.join(caps, "seq"); style_json = {"width": W, "height": H, "font": font, "size": size, "color": ass_to_hex(color), "marginBottom": margin_v, "upper": upper, **{**cfg_png, **cap.get("png", {})}}
            if boil: style_json["boil"] = boil
            stamp = os.path.join(caps, "rendered.json")   # written only after the track was built for THESE events with THIS style
            n_cap = int(round(total * fps)) + 1; track = cap_track(evs, caps, n_cap, fps, boil)
            cap_reuse = (not nocache) and os.path.exists(stamp) and json.load(open(stamp)) == {"events": evs, "style": style_json, "sig": RSIG["render_captions.mjs"]} \
                        and all(os.path.exists(os.path.join(caps, n)) for n in set(track))
            if cap_reuse: print("captions: track unchanged (same events + style)")
            json.dump(evs, open(os.path.join(caps, "events.json"), "w")); json.dump(style_json, open(os.path.join(caps, "style.json"), "w"))
            if not dry and not cap_reuse:
                if os.path.exists(stamp): os.remove(stamp)
                # Chrome renders only captions it has not drawn before (cache keyed by text + highlight + style); the rest are links
                node([os.path.join(SCRIPTS, "render_captions.mjs"), os.path.join(caps, "events.json"), caps, os.path.join(caps, "style.json"), os.path.join(cache_root, "caps")] + (["fresh"] if nocache else []))   # --no-cache really draws again
                missing = sorted(n for n in set(track) if not os.path.exists(os.path.join(caps, n)))
                if missing: sys.exit(f"captions: Chrome did not draw {len(missing)} caption picture(s), first {missing[0]}")
                json.dump({"events": evs, "style": style_json, "sig": RSIG["render_captions.mjs"]}, open(stamp, "w"))
            # frame-locked caption track, fed to the encoder frame by frame (one PNG per output frame on its standard input):
            # exact sync, and no file per frame. Before Dec 17 2026 every frame was a hard link, and on a drive with no hard
            # links (exFAT) a full copy: a 19 s reel put 571 files and 570 MB of 1 MB slots beside every version.
            if os.path.isdir(seq) and not dry: shutil.rmtree(seq, ignore_errors=True)      # what earlier renders left: give the space back
            cap_feed = [os.path.join(caps, n) for n in track]
            cidx = add_input("-f", "image2pipe", "-framerate", fps_str, "-c:v", "png", "-i", "pipe:0")
            f.append(f"[{cidx}:v]format=rgba[caps]"); f.append(f"[{cur}][caps]overlay=0:0:eof_action=pass[vcap]"); cur = "vcap"
        print(f"captions: engine={engine}, {len(words_edited)} words" + (f", preset {cap['preset']}" if cap.get("preset") else "")
              + (f", boil {boil['drawings']} drawings at {boil['fps']}/s, {boil['px']} px" if boil else ""))
        if not dry: lap("captions")
    if FC:   # ---- face check, final: the pixels as they will be composited (moved overlays + the caption track) against the face boxes
        track, margin = FC["track"], FC["margin"]; rep = {"fps": round(fps / FC["step"], 2), "margin": margin, "items": [], "blockers": []}
        checks = []
        for lab, it in FC["items"].items():
            mv = fc_moves.get(lab)
            checks.append((f"overlay {it['k']} {it['typ']}", [(i, fcm.transform_box(bo, mv)) for i, (bo, _) in zip(it["idxs"], it["boxes"]) if i not in it["cutaway"]], mv))
        if cap_on and engine == "png" and cap_feed:
            cb = fcm.alpha_boxes([cap_feed[min(i, len(cap_feed) - 1)] for i in FC["samples"]], W, H, FC["tmp"])
            checks.append(("captions" if cap_png.get("box") else "captions (plain text)", [(i, b[0]) for i, b in zip(FC["samples"], cb)], None))
        elif cap_on: rep["note"] = "captions burned by libass: not checked"
        for name, pts, mv in checks:
            hits = []
            for i, bo in pts:
                if not track.get(i) or not bo: continue
                ow, oh = fcm.overlap(bo, fcm.with_margin(track[i], margin))
                if ow > 0: hits.append((i, ow, oh))
            rep["items"].append({"item": name, "samples": len(pts), "moved": ({k_: mv[k_] for k_ in ("how", "dy", "s", "captions")} if mv else None),
                                 "hits": [[round(i / fps, 2), int(ow), int(oh)] for i, ow, oh in hits]})
            if hits:
                runs = []   # consecutive samples -> time ranges
                for i, ow, oh in hits:
                    if runs and i - runs[-1][1] <= FC["step"] * 1.5: runs[-1][1] = i; runs[-1][2] = max(runs[-1][2], oh)
                    else: runs.append([i, i, oh])
                entry = {"item": name, "ranges": [[round(a_ / fps, 2), round(min(total, (b_ + FC["step"]) / fps), 2), int(m_)] for a_, b_, m_ in runs]}
                (rep.setdefault("notes", []) if name == "captions (plain text)" else rep["blockers"]).append(entry)
        found = sum(1 for i in FC["samples"] if FC["raw"].get(i)); rep["faces_found"] = [found, len(FC["samples"])]
        json.dump(rep, open(os.path.join(outdir, f"{stem}.facecheck.json"), "w"), indent=1)
        moved = [f"{e['item']} {e['moved']['how']}" for e in rep["items"] if e["moved"]]
        head = f"face check: {rep['fps']:g}/s, face found in {found} of {len(FC['samples'])} samples, {len(checks)} item(s) checked" + (f"; moved: {', '.join(moved)}" if moved else "")
        for nb in rep.get("notes", []):   # text captions over a close-up are normal; say so, do not block
            print("face check: note, plain-text captions cross the face at " + ", ".join(f"{a_:.2f}-{c_:.2f}s" for a_, c_, m_ in nb["ranges"]) + " (a close-up; text, not a box: not a blocker)")
        if rep["blockers"]:
            print(head + "; BLOCKER: " + "; ".join(f"{b['item']} on the face at " + ", ".join(f"{a_:.2f}-{c_:.2f}s (up to {m_} px)" for a_, c_, m_ in b["ranges"]) for b in rep["blockers"]))
        else: print(head + "; clear (nothing opaque on the face)")
        FC["blockers"] = rep["blockers"]
    # A graphic that runs to the very last frame is held with eof_action=repeat and carries a spare frame, and the picture
    # then comes out two frames longer than the plan (it always did with an end card on a tail: "WARN expected"). A plan with a
    # closing title card always has one, so there the picture is cut to the planned length. Other plans are left as they were.
    _cap = f"trim=end_frame={expected_frames}," if any(o["type"] == "titlecard" for o in overlays) else ""
    f.append(f"[{cur}]{_cap}format=yuv420p[vout]")

    # ---- 8. sound: voice normalised first, sound effects mixed under it at fixed gains, then only a peak limiter
    amain = "ac"
    extra = []   # audio layers under the voice: sound effects, then the music bed
    if sfx_events:
        sdir = os.path.join(os.path.dirname(SCRIPTS), "sfx")
        cues = {"fps": fps, "events": []}   # what should sound when: earshot timeline OUT.mp4 --cues OUT.cues.json checks it landed
        for n, (ts, name, gain) in enumerate(sfx_events):
            fname = SFX_MAP.get(name, name)
            if str(fname).startswith("earshot:"):
                try: import sfx_bank; wav = sfx_bank.spec_path(fname[len("earshot:"):])
                except Exception as e: print(f"WARN sfx {fname}: {e}"); continue
            else: wav = os.path.join(sdir, f"{fname}.wav")
            if not os.path.exists(wav): print(f"WARN sfx '{fname}' not found in {sdir}"); continue
            name = "typing" if os.path.isabs(str(name)) else name; cues["events"].append({"t": round(ts, 3), "kind": str(name).split(":")[-1], "id": f"{name}" + (f" -> {fname}" if fname != name else "")})
            ai = add_input("-i", wav); ms = max(0, int(round(ts * 1000 - sfx_lead_ms(wav))))   # the sound's ONSET on the cue, not the file start
            f.append(f"[{ai}:a]aformat=sample_rates=48000:channel_layouts=stereo,adelay={ms}|{ms},volume={gain * SFX_SCALE:.4f}[sfx{n}]"); extra.append(f"[sfx{n}]")
        if extra:
            print(f"sfx: {len(extra)} sounds " + ", ".join(f"{'typing' if os.path.isabs(str(name)) else name}@{ts:.2f}" for ts, name, g in sfx_events))
            cpath = os.path.splitext(out)[0] + ".cues.json"; os.makedirs(outdir, exist_ok=True); json.dump(cues, open(cpath, "w"), indent=1); print(f"cues: {cpath}")
    # music bed: {"file", "gain" 0.09 (-21 dB; a bed, never a competitor), "start" (source seconds), "fade_in" 1.0, "fade_out" 2.5, "duck" true}
    # duck = sidechain on the voice (pulls the bed ~6 dB further down while speech is present, back up in the gaps)
    music = P.get("music")
    if music and music.get("file"):
        mfile = absp(music["file"])
        if not os.path.exists(mfile): print(f"WARN music file missing: {mfile}")
        else:
            mi = add_input("-ss", str(float(music.get("start", 0))), "-i", mfile) if float(music.get("start", 0)) else add_input("-i", mfile)
            mg = float(music.get("gain", 0.09)); fi = float(music.get("fade_in", 1.0)); fo = float(music.get("fade_out", 2.5))
            chain = (f"[{mi}:a]aformat=sample_rates=48000:channel_layouts=stereo,aloop=loop=-1:size=2147483647,atrim=0:{total:.3f},asetpts=PTS-STARTPTS,"
                     f"afade=t=in:st=0:d={fi:.2f},afade=t=out:st={max(0.0, total - fo):.3f}:d={fo:.2f},volume={mg:.4f}")
            if music.get("duck", True):
                f.append(chain + "[mus0]")
                f.append("[ac]asplit[acA][acB]")
                f.append("[mus0][acB]sidechaincompress=threshold=0.02:ratio=4:attack=40:release=600:makeup=1[mus]")
                voice_src = "[acA]"
            else:
                f.append(chain + "[mus]"); voice_src = "[ac]"
            extra.append("[mus]"); print(f"music: {os.path.basename(mfile)} gain {mg} ({20 * math.log10(mg):.0f} dB){', ducked under the voice' if music.get('duck', True) else ''}")
    else: voice_src = "[ac]"
    if extra:
        # loudnorm after the mix would pull every sound burst back up toward the target: normalise the voice first, then mix under it
        voice = f"{voice_src}loudnorm=I=-14:TP=-1.5:LRA=11,aformat=sample_rates=48000:channel_layouts=stereo[acs]" if P.get("loudnorm", True) else f"{voice_src}aformat=sample_rates=48000:channel_layouts=stereo[acs]"
        f.append(voice)
        f.append(f"[acs]{''.join(extra)}amix=inputs={len(extra) + 1}:normalize=0:duration=first,alimiter=limit=0.76:attack=3:release=60:level=0[aout]")
        amain = None
    # loudnorm works at 192 kHz inside and hands that rate on: resample here, as the sfx branch above does, or AAC ships at 96 kHz
    if amain: f.append(f"[{amain}]loudnorm=I=-14:TP=-1.5:LRA=11,aformat=sample_rates=48000[aout]" if P.get("loudnorm", True) else f"[{amain}]aformat=sample_rates=48000[aout]")

    # ---- 9. encode: hardware H.264 by default (several times faster than x264 at this size); --x264 for the software encoder
    if soft or P.get("encoder") == "x264": venc = ["-c:v", "libx264", "-preset", "medium", "-crf", str(P.get("crf", 18))]; enc_name = f"libx264 crf {P.get('crf', 18)}"
    else: venc = ["-c:v", "h264_videotoolbox", "-b:v", P.get("bitrate", "16M"), "-maxrate", "24M", "-bufsize", "32M", "-profile:v", "high", "-allow_sw", "1"]; enc_name = f"h264_videotoolbox {P.get('bitrate', '16M')}"
    cmd = ["ffmpeg", "-y", "-v", "error", "-stats"] + inputs + ["-filter_complex", ";".join(f), "-map", "[vout]", "-map", "[aout]"] + venc + \
          ["-r", fps_str, "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", os.path.basename(rendering_path(out))]
    if os.environ.get("ASSEMBLE_SAVE_CMD"):                       # for diagnosis: the exact encoder command of this render, one argument per line
        with open(os.environ["ASSEMBLE_SAVE_CMD"], "w") as _cf: _cf.write("\n".join(cmd) + "\n")
    for w in warns: print("WARN", w)
    print(f"edit length {total:.2f}s ({expected_frames} frames), {len(segs)} pieces, {len(P.get('broll', []))} b-roll, {len(overlays)} overlays, {len(words_edited)} caption words, {inputs.count('-i')} inputs, {enc_name}")
    if dry: print(" ".join(repr(c) if " " in c else c for c in cmd)); return
    # the encode writes beside the deliverable under a hidden name; it takes the real name only once it reads back whole,
    # so a failed or interrupted render leaves the last good version of this file exactly as it was
    tmp_out = rendering_path(out)
    try:
        if cap_feed:                                              # the caption frames go in on the encoder's standard input
            proc = subprocess.Popen(cmd, cwd=outdir, stdin=subprocess.PIPE)
            try: feed_frames(proc, cap_feed)
            finally: code = proc.wait()
            if code: raise subprocess.CalledProcessError(code, cmd)
        else: subprocess.run(cmd, cwd=outdir, check=True, stdin=subprocess.DEVNULL)
    except (subprocess.CalledProcessError, KeyboardInterrupt) as ex:
        discard(tmp_out)
        sys.exit(f"render failed in the final encode ({type(ex).__name__}); " + (f"{out} was left untouched" if os.path.exists(out) else "nothing was published"))
    lap("ffmpeg")
    try:
        peak_guard(tmp_out)
        publish(tmp_out, out, want_dur=total)
    except (RenderInvalid, subprocess.CalledProcessError) as ex:
        discard(tmp_out); discard(os.path.splitext(tmp_out)[0] + ".peakguard.mp4")
        sys.exit(str(ex) if isinstance(ex, RenderInvalid) else f"render failed after the encode ({ex}); " + (f"{out} was left untouched" if os.path.exists(out) else "nothing was published"))
    got = probe(out); print(f"OK {out}  {got['w']}x{got['h']} {got['dur']:.2f}s @ {got['fps']:.3g}fps, {got['nb_frames']} frames" +
                            (" (matches the plan)" if got["nb_frames"] == expected_frames else f"  WARN expected {expected_frames} frames"))
    print("time: " + ", ".join(f"{n} {t:.0f}s" for n, t in timings) + f", total {sum(t for _, t in timings):.0f}s")
    if stills:
        qa = os.path.join(outdir, "qa", os.path.splitext(os.path.basename(out))[0]); os.makedirs(qa, exist_ok=True)
        for i in range(stills):
            t = got["dur"] * (i + 0.5) / stills
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.2f}", "-i", out, "-frames:v", "1", os.path.join(qa, f"still-{i+1:02d}-{t:05.1f}s.jpg")], check=True)
        print(f"stills -> {qa}")
    if PANELS is not None and not dry:                # every frame of every split: is the other panel showing something?
        try:
            clips = [(frames(o["_t0"]), frames(o["_t0"]) + o["_nfr"], o["type"]) for o in overlays if o.get("place") == "stage"]
            prep = pcm.check(out, fps, PANELS["spans"], (0, STAGE_Y, W, STAGE_H), stage_cfg["bg"], "top" if SPK_TOP else "bottom", clips)
        except Exception as ex: prep = {"frames_checked": 0, "empty": [], "transitions": [], "note": f"the check itself failed: {type(ex).__name__}: {ex}"}
        prep["timing"] = {k: PANELS[k] for k in ("closed", "unfilled", "outside")}
        json.dump(prep, open(os.path.join(outdir, f"{stem}.panelcheck.json"), "w"), indent=1)
        if prep["empty"] or PANELS["unfilled"] or PANELS["outside"]:
            where = ", ".join(f"{e['at_s']:.2f}s ({e['frames']} frame{'s' if e['frames'] != 1 else ''})" for e in prep["empty"]) or "see the timing notes above"
            print(f"panel check: BLOCKER, do not deliver {os.path.basename(out)}: a split-screen panel is empty at {where} (details: {stem}.panelcheck.json). "
                  "Give the clip that fills the panel the same start and length as the split, and re-render.")
            sys.exit(3)
        print(f"panel check: {prep['frames_checked']} split frames looked at, no empty panel" + (f" ({prep['note']})" if prep.get("note") else ""))
    if WORDCHECK is not None and not dry:              # the findings, and what the model hears in the RENDERED sound at each cut that was moved or confirmed
        try:
            for r in WORDCHECK["findings"]:
                if r["verdict"] != "confirmed" or not r.get("said_before_cut"): continue
                i = r["piece"]; T = (seg_start[i] + (piece_files[i][1] if r["side"] == "out" else 0)) / fps        # where that cut plays in the finished video
                tail = r["said_before_cut"] if r["side"] == "out" else r["said_before_cut"][::-1]          # the word at the cut and its neighbour on the kept side, as they were said
                raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0, T - 3.5):.3f}", "-t", "5.5", "-i", out, "-vn", "-f", "s16le", "-ac", "1", "-ar", "16000", "-"], capture_output=True).stdout
                import struct as _st
                heard = ear.words(_st.unpack(f"<{len(raw) // 2}h", raw)) or []
                ok = any(heard[j:j + len(tail)] == tail for j in range(len(heard)))
                r["render"] = {"at_s": round(T, 2), "heard": heard, "whole_word_heard": ok}
                print(f"word check: in the render at {T:.2f}s the model hears " + (f"\"{' '.join(tail)}\": the word is whole" if ok else f"{' '.join(heard[-8:])!r}: \"{r.get('word_at_cut') or r['word']}\" is NOT heard whole"))
            json.dump(WORDCHECK, open(os.path.join(outdir, f"{stem}.wordcheck.json"), "w"), indent=1)
        except Exception as ex: print(f"word check: the after-render listen was skipped ({type(ex).__name__}: {str(ex)[:120]})")
    if FC and FC.get("blockers"):   # never shipped by accident: the render is there to look at, but the run fails
        print(f"face check: BLOCKER, do not deliver {os.path.basename(out)}: something opaque sits on the face (details: {stem}.facecheck.json). "
              "Move or shrink the overlay (style.y / style.w), or the captions (margin_v), and re-render.")
        sys.exit(3)

if __name__ == "__main__": main()
