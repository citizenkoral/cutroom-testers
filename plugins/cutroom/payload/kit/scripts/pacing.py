#!/usr/bin/env python3
"""pacing.py work/words.json work/silences.txt [--gap 0.4] [--zooms 1.0,1.12,1.22] [--zoom-every 7] [--cut-flip 0.6]
                                              [--duration SECS] [--out plans/segments.json]
Long-form pacing pass: turns one continuous take into plan `segments` that keep every word and drop every pause longer
than --gap seconds (assemble.py's pad_in/pad_out leave ~0.25 s of air at each join). The framing walks a zoom ladder
(--zooms, wide -> mid -> tight -> mid -> wide ...) so there are pull-outs as well as punch-ins:
  * at a pause cut (already a join, nothing to split) the frame changes once --cut-flip x --zoom-every seconds have passed;
  * inside a run of speech it changes at a sentence end once --zoom-every seconds have passed (never mid-sentence), splitting
    the segment there as a contiguous join (snap off both sides, cut in the short pause after the word or at the word end);
  * every third step inward is a smooth push (zoom_to + ramp) and every second step outward a slow pull, the rest are cuts.
--zoom 1.12 (old form) = --zooms 1.0,1.12. Prints how much the pauses cost; writes a JSON list ready to paste into a plan.
Pauses are the -45 dB map from transcribe.sh. Overlays should anchor with after_src / at_src so a re-pace moves them along."""
import json, sys
args = sys.argv[1:]
def opt(name, default, cast=float):
    return cast(args[args.index(name) + 1]) if name in args else default
words = json.load(open(args[0])); sil = [tuple(map(float, l.split())) for l in open(args[1]) if l.strip()]
gap, every = opt("--gap", 0.4), opt("--zoom-every", 7.0)
ladder = [float(x) for x in opt("--zooms", "", str).split(",") if x] or [1.0, opt("--zoom", 1.12)]
cut_flip = opt("--cut-flip", 0.6)        # fraction of --zoom-every after which a pause cut may also change the frame
out_path = opt("--out", None, str)
dur = opt("--duration", None)            # source length (ffprobe); the last segment never runs past it
t_start, t_end = max(0.0, words[0]["start"] - 0.3), words[-1]["end"] + 0.3
if dur: t_end = min(t_end, dur - 0.05)
cuts = [(a, b) for a, b in sil if b - a >= gap and a > t_start and b < t_end]   # pauses worth removing
segs, cur = [], t_start
for a, b in cuts:
    if a - cur > 0.2: segs.append({"in": round(cur, 3), "out": round(a, 3)})
    cur = b
segs.append({"in": round(cur, 3), "out": round(t_end, 3)})
sent_ends = sorted(w["end"] for w in words if w["w"].rstrip('"\')').endswith((".", "?", "!")))
short_sil = [(a, b) for a, b in sil if b - a < gap]
def cut_point(t):
    nxt = [(a, b) for a, b in short_sil if t - 0.15 <= a <= t + 0.4]
    return (nxt[0][0] + nxt[0][1]) / 2 if nxt else t + 0.04
pos, step, ins, outs = 0, 1, 0, 0
def next_zoom():
    """walk the ladder up then down; returns (new zoom, smooth ramp seconds or 0)"""
    global pos, step, ins, outs
    if not 0 <= pos + step < len(ladder): step = -step
    old = ladder[pos]; pos += step; z = ladder[pos]
    if z > old: ins += 1; return z, (0.6 if ins % 3 == 0 else 0)
    outs += 1; return z, (0.9 if outs % 2 == 0 else 0)
z, last_change, edited, out, changes = ladder[0], 0.0, 0.0, [], 0
for si, s in enumerate(segs):
    a, b = s["in"], s["out"]; piece = {"in": a, "out": b, "zoom": z}
    if si and edited - last_change >= every * cut_flip:          # change the frame on the pause cut itself
        z0 = z; z, ramp = next_zoom(); last_change = edited; changes += 1
        piece = {"in": a, "out": b, "zoom": z0, "zoom_to": z, "ramp": ramp} if ramp else {"in": a, "out": b, "zoom": z}
    for t in sent_ends:                                           # ... or at a sentence end inside a long run
        if not (a + 1.0 < t < b - 1.0): continue
        if edited + (t - a) - last_change < every: continue
        c = round(cut_point(t), 3); piece["out"] = c; piece["snap_out"] = False; out.append(piece); edited += c - a; a = c
        z0 = z; z, ramp = next_zoom(); last_change = edited; changes += 1
        piece = {"in": a, "out": b, "zoom": z0, "zoom_to": z, "ramp": ramp, "snap_in": False} if ramp else {"in": a, "out": b, "zoom": z, "snap_in": False}
    out.append(piece); edited += b - a
segs = out
removed = (t_end - t_start) - edited
print(f"{len(segs)} segments, {len(cuts)} pauses >= {gap}s removed ({removed:.1f}s), {t_end - t_start:.1f}s -> ~{edited:.1f}s before snapping; "
      f"{changes} frame changes ({ins} in, {outs} out) on the ladder {ladder}")
if out_path: json.dump(segs, open(out_path, "w"), indent=0); print("wrote", out_path)
else: print(json.dumps(segs))
