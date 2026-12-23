#!/usr/bin/env python3
"""panel_check.py: a split screen never shows an empty panel (December 17 2026).

Found on the first two-camera interview: for one frame at the end of each split the host's half was the bare panel
colour, in six versions in a row, and no check noticed. Two parts.

1. One frame grid for a split and what fills it (reconcile, called by assemble.py before anything is drawn).
   A split can be set on the cut itself (a piece with "layout": "split") while the clip that fills the other panel is
   timed by a spoken word, an offset and a length. Each lands on the frame grid by its own rounding, so the clip could
   start a frame late, end a frame early, or run a frame into the next full-frame shot. Now, in whole frames:
     - a clip one frame short of its split's edge, or of the next clip in the same split, is let out by that frame
       (its picture simply runs one frame longer; at the head its source starts one frame earlier, so two cameras
       stay in step);
     - a clip one frame over the edge of its split is pulled in by that frame;
     - anything larger is NOT filled or trimmed. It is reported: which split, how many frames, where. A missing
       stretch of footage is a fact about the edit, and frozen or stretched footage would hide it.

2. A look at every frame of every split in the finished video (scan / check, run by assemble.py after the render,
   or by hand on any earlier render):
       panel_check.py <plan.json> [--video file.mp4] [--json out.json]
   Only the panel is looked at, not the whole frame, and inside it a margin is left off (captions sit on the dividing
   line). A frame counts as EMPTY when the panel is flat (its 10th and 90th percentile brightness within a few levels
   of each other) AND that flat value is the panel's own background colour. Dark footage has texture and is not
   flat; a flat card in another colour is not the background. A flat frame at the edge of a drawn graphic that
   animates in (a chart, a card) is a transition and is listed as such, not as a fault.

Exit 0: no empty panel. Exit 3: at least one (the report says where). stdlib only: ffmpeg does the pixel work."""
import json, os, re, subprocess, sys

FLAT = 5.0        # brightness levels (0-255) between the 10th and 90th percentile of the panel: at or under this it has no picture in it
NEAR = 9.0        # and its average is within this of the panel colour
EDGE = 6          # a drawn graphic may take this many frames to animate in or out
MEDIA = ("video", "gif", "archive", "stock", "screen")


def reconcile(segs, overlays, fps, frames, say=print, head_fr=0):
    """put stage clips and split pieces on one frame grid (see part 1 above). Changes overlays in place.
    -> {"spans": [[a, b], ...] in output frames, "closed": [...], "unfilled": [...], "outside": [...]}"""
    spans, acc = [], head_fr           # head_fr: frames the first frame is held before the first piece (the plan's "head")
    for s in segs:
        L = frames(s["out"]) - frames(s["in"])
        if s.get("layout") == "split":
            if spans and spans[-1][1] == acc: spans[-1][1] = acc + L
            else: spans.append([acc, acc + L])
        acc += L
    stage = [o for o in overlays if o.get("place") == "stage"]
    rep = {"spans": spans, "closed": [], "unfilled": [], "outside": []}
    if not spans or not stage:
        for a, b in spans: rep["unfilled"].append({"from": a, "frames": b - a, "why": "this split has nothing to fill its other panel"})
        return rep
    step = 1.0 / fps
    def edges(o): a = frames(o["_t0"]); return a, a + o["_nfr"]
    def head(o, d, why):                                          # d = -1: start one frame earlier; +1: one frame later
        o["_t0"] = round(o["_t0"] + d * step, 6); o["_nfr"] -= d; o["_D"] = o["_nfr"] / fps
        if o.get("type") in MEDIA and isinstance(o.get("src_start"), (int, float)): o["src_start"] = max(0.0, round(o["src_start"] + d * step, 6))
        rep["closed"].append({"clip": o.get("_k"), "edge": "start", "frames": -d, "why": why})
    def tail(o, d, why):                                          # d = +1: one frame longer; -1: one shorter
        o["_nfr"] += d; o["_D"] = o["_nfr"] / fps
        rep["closed"].append({"clip": o.get("_k"), "edge": "end", "frames": d, "why": why})
    for a, b in spans:
        mine = sorted((o for o in stage if min(edges(o)[1], b) - max(edges(o)[0], a) > 0 or edges(o)[0] in (b,) or edges(o)[1] in (a,)), key=lambda o: edges(o)[0])
        mine = [o for o in mine if min(edges(o)[1], b + 1) - max(edges(o)[0], a - 1) > 1 or (b - a) <= 2]      # really belongs to this split, not a neighbour that only touches it
        if not mine: continue
        first, last = mine[0], mine[-1]
        oa, _ = edges(first)
        if oa == a + 1: head(first, -1, "it started one frame after its split")
        elif oa == a - 1: head(first, +1, "it started one frame before its split")
        _, ob = edges(last)
        if ob == b - 1: tail(last, +1, "it ended one frame before its split")
        elif ob == b + 1: tail(last, -1, "it ran one frame past its split")
        for x, y in zip(mine, mine[1:]):
            if edges(y)[0] - edges(x)[1] == 1: tail(x, +1, "one frame was left between it and the next clip")
    covered = set()
    for o in stage:
        a, b = edges(o); covered.update(range(a, b))
    inside = set()
    for a, b in spans: inside.update(range(a, b))
    def runs(fr):
        out = []
        for f in sorted(fr):
            if out and f == out[-1][1]: out[-1][1] = f + 1
            else: out.append([f, f + 1])
        return out
    for a, b in runs(inside - covered): rep["unfilled"].append({"from": a, "frames": b - a, "at_s": round(a / fps, 3), "why": "no clip is scheduled for the other panel here"})
    for a, b in runs(covered - inside): rep["outside"].append({"from": a, "frames": b - a, "at_s": round(a / fps, 3), "why": "a clip for the split's panel is scheduled where the shot is not split"})
    for c in rep["closed"]: say(f"split timing: clip {c['clip']} {'let out' if (c['frames'] > 0) else 'pulled in'} by one frame at its {c['edge']} ({c['why']})")
    for u in rep["unfilled"]: say(f"WARN split panel: nothing fills the other panel for {u['frames']} frame(s) from {u['at_s'] if 'at_s' in u else u['from'] / fps:.2f}s ({u['why']}). Not filled in: fix the clip's time or length in the plan.")
    for u in rep["outside"]: say(f"WARN split panel: {u['frames']} frame(s) of a panel clip fall outside any split from {u['at_s']:.2f}s. Not trimmed: fix the clip's time or the split in the plan.")
    return rep


def luma(hexcolor):
    h = hexcolor.lstrip("#"); h = "".join(c * 2 for c in h) if len(h) == 3 else h
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return 16 + 219 * (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0          # what that colour is in the video's own brightness scale


def scan(video, fps, spans, rect, bg, line_side="top"):
    """brightness figures for the panel on every frame of every split -> {frame: {"low", "high", "avg"}}"""
    if not spans: return {}
    x, y, w, h = rect; mx, my = int(w * 0.04), int(h * 0.04); cut = int(h * 0.16)      # captions straddle the dividing line: leave that side off
    cy, ch = (y + cut, h - cut - my) if line_side == "top" else (y + my, h - cut - my)
    sel = "+".join(f"between(n\\,{a}\\,{b - 1})" for a, b in spans)
    vf = f"select='{sel}',crop={w - 2 * mx}:{ch}:{x + mx}:{cy},signalstats,metadata=print:file=-"
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", video, "-vf", vf, "-an", "-fps_mode", "passthrough", "-f", "null", "-"], capture_output=True, text=True)
    out, cur = {}, None
    for line in r.stdout.splitlines():
        m = re.search(r"pts_time:([0-9.]+)", line)
        if m: cur = int(round(float(m.group(1)) * fps)); out[cur] = {}; continue
        m = re.match(r"lavfi\.signalstats\.(YLOW|YHIGH|YAVG)=([0-9.]+)", line.strip())
        if m and cur is not None: out[cur][{"YLOW": "low", "YHIGH": "high", "YAVG": "avg"}[m.group(1)]] = float(m.group(2))
    return out


def judge(stats, fps, spans, bg, clips=()):
    """-> {"empty": [{from, frames, at_s}], "transitions": [...], "frames_checked": n}. clips: [(first frame, end frame, type)] if known"""
    y0 = luma(bg); flat = sorted(f for f, s in stats.items() if len(s) == 3 and s["high"] - s["low"] <= FLAT and abs(s["avg"] - y0) <= NEAR)
    runs = []
    for f in flat:
        if runs and f == runs[-1][1]: runs[-1][1] = f + 1
        else: runs.append([f, f + 1])
    empty, trans = [], []
    for a, b in runs:
        row = {"from": a, "frames": b - a, "at_s": round(a / fps, 3)}
        drawn = [c for c in clips if c[2] not in MEDIA and ((c[0] <= a < c[0] + EDGE) or (c[1] - EDGE < b <= c[1])) and b - a <= EDGE]
        (trans if drawn else empty).append(row)
    return {"frames_checked": len(stats), "empty": empty, "transitions": trans}


def check(video, fps, spans, rect, bg, line_side="top", clips=()):
    rep = judge(scan(video, fps, spans, rect, bg, line_side), fps, spans, bg, clips)
    rep["splits"] = [{"from": a, "frames": b - a} for a, b in spans]
    want = sum(b - a for a, b in spans)
    if rep["frames_checked"] != want: rep["note"] = f"{rep['frames_checked']} of {want} split frames could be read"
    return rep


def main():
    a = sys.argv[1:]; opt = lambda k, d=None: a[a.index(k) + 1] if k in a else d
    if not a or a[0].startswith("-"): sys.exit(__doc__)
    plan = os.path.abspath(a[0]); P = json.load(open(plan)); base = os.path.dirname(plan)
    out = P["output"] if os.path.isabs(P["output"]) else os.path.normpath(os.path.join(base, P["output"]))
    video = opt("--video") or out; stem = os.path.splitext(out)[0]
    segs = json.load(open(stem + ".segments.json"))
    pr = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate", "-of", "json", video], capture_output=True, text=True)
    st = json.loads(pr.stdout)["streams"][0]; n, d = st["r_frame_rate"].split("/"); fps = float(n) / float(d); W, H = st["width"], st["height"]
    fr = lambda t: int(round(t * fps)); spans, acc = [], fr(float(P.get("head", 0) or 0))
    for s in segs:
        L = fr(s["out"]) - fr(s["in"])
        if s.get("layout") == "split":
            if spans and spans[-1][1] == acc: spans[-1][1] = acc + L
            else: spans.append([acc, acc + L])
        acc += L
    cfg = {"ratio": 0.5, "bg": "#0a0a0a"}; cfg.update(P.get("stage", {}))
    PH = int(H * cfg["ratio"]) // 2 * 2; top = cfg.get("speaker", "bottom") == "top"
    rect = (0, PH, W, H - PH) if top else (0, 0, W, H - PH)        # the stage: under the speaker when the speaker is on top
    rep = check(video, fps, spans, rect, cfg["bg"], "top" if top else "bottom"); rep["video"] = os.path.basename(video)
    print(json.dumps(rep, indent=1))
    if opt("--json"): json.dump(rep, open(opt("--json"), "w"), indent=1)
    sys.exit(3 if rep["empty"] else 0)


if __name__ == "__main__":
    main()
