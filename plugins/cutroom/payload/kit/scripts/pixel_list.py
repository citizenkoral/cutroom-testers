#!/usr/bin/env python3
"""pixel_list.py spec.json frames_dir
The pixelated list reveal (Nov 30 2026): a numbered list card whose item lines start mosaic-pixelated (you can see how long
each line is, not what it says) and un-pixelate one at a time on the frame the speaker starts that point: block 24 -> 12 -> 6
-> sharp, `step_frames` frames per step. An open loop for the start of a reel.

How: Chrome draws the sharp card once (render_pixel_list.mjs, which also returns each item's text box); ffmpeg then crops
each line, scales it DOWN by the block size (flags=area: each block is the average of its pixels) and back UP with
flags=neighbor, and overlays that on the card while the line is still hidden. Only the distinct states are rendered
(1 + 2 per item + fades); every output frame is a hard link to one of them (a copy on exFAT).

spec (written by assemble.py for an overlay {"type": "pixel_list", ...}; also usable standalone):
  {"width": 1080, "height": 1920, "frames": 300, "fps": 30,
   "title": "3 things i'll cover", "items": ["...", "...", "..."],
   "reveal_frames": [24, 120, 210],      # frame (from the overlay's first frame) each line starts to clear; null = never
   "steps": [24, 12, 6], "step_frames": 2, "pad": 6,
   "fade_in": 0, "fade_out": 6,          # frames
   "ink": 2.2,                           # mosaic contrast: each block is pushed this many times further from the card colour
                                         # (thin handwriting averages to a pale grey otherwise); 1 = plain average
   "style": {...}}                       # card look, see render_pixel_list.mjs
"""
import json, os, subprocess, sys, shutil

SCRIPTS = os.path.dirname(os.path.abspath(__file__))

def run(cmd): subprocess.run(cmd, check=True)

def link(a, b):
    if os.path.lexists(b): os.remove(b)
    try: os.link(a, b)
    except OSError: shutil.copyfile(a, b)   # exFAT has no hard links

def build(spec_path, fdir):
    sp = json.load(open(spec_path))
    # states are hard-linked into fdir: start from an empty work folder so a rerun never rewrites a file another frames dir links to
    work = os.path.join(os.path.dirname(os.path.abspath(spec_path)), "pl-" + os.path.basename(os.path.normpath(fdir)))
    shutil.rmtree(work, ignore_errors=True); os.makedirs(work)
    os.makedirs(fdir, exist_ok=True)
    W, H, nfr = sp.get("width", 1080), sp.get("height", 1920), int(sp["frames"])
    steps = [int(s) for s in sp.get("steps", [24, 12, 6])]; step_fr = max(1, int(sp.get("step_frames", 2))); pad = int(sp.get("pad", 6))
    card, boxes_p = os.path.join(work, "card.png"), os.path.join(work, "boxes.json")
    sys.path.insert(0, SCRIPTS); import draw                     # here, or through the review page inside an editing run
    if draw.run(["node", os.path.join(SCRIPTS, "render_pixel_list.mjs"), spec_path, card, boxes_p])[0]: sys.exit("render_pixel_list.mjs failed (see the message above)")
    bx = json.load(open(boxes_p)); cb = bx["card"]; big = max(steps) if steps else 1
    # each line's mosaic box: its text box + pad, grown to a whole number of the biggest block (so 24 / 12 / 6 all tile it
    # evenly), kept inside the card so the blocks never spill past its edge
    lines = []
    for b in bx["items"]:
        x0, y0 = int(b["x"]) - pad, int(b["y"]) - pad
        w = -(-(int(round(b["w"])) + 2 * pad) // big) * big; h = -(-(int(round(b["h"])) + 2 * pad) // big) * big
        x0 = max(int(cb["x"]), min(x0, int(cb["x"] + cb["w"]) - w)); y0 = max(int(cb["y"]), min(y0, int(cb["y"] + cb["h"]) - h))
        lines.append((x0, y0, w, h))
    rev = list(sp.get("reveal_frames", [])) + [None] * (len(lines) - len(sp.get("reveal_frames", [])))

    def block_at(i, f):
        r0 = rev[i]
        if r0 is None: return steps[0] if steps else 0
        if f < r0: return steps[0] if steps else 0
        for s in range(1, len(steps)):
            if f < r0 + s * step_fr: return steps[s]
        return 0

    fin, fout = int(sp.get("fade_in", 0)), int(sp.get("fade_out", 6))
    # card colour under the lines (sampled just left of the first text box) -> the mosaic is darkened away from it
    ink = float(sp.get("ink", 2.2)); bg_rgb = None
    if ink != 1.0 and lines:
        x, y, w, h = lines[0]
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", card, "-vf", f"crop=4:4:{max(0, int(cb['x']) + 8)}:{y + h // 2},scale=1:1:flags=area", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
        if len(raw) >= 3: bg_rgb = tuple(raw[:3])
    boost = (",lutrgb=" + ":".join(f"{c}='clip({v}-{ink}*({v}-val),0,255)'" for c, v in zip("rgb", bg_rgb))) if bg_rgb else ""
    def alpha_at(f):
        a = 1.0
        if fin and f < fin: a = min(a, (f + 1) / (fin + 1))
        if fout and f >= nfr - fout: a = min(a, (nfr - f) / (fout + 1))
        return round(a, 3)

    states = {}   # (blocks tuple, alpha) -> png
    def state_png(blocks, a):
        key = (blocks, a)
        if key in states: return states[key]
        out = os.path.join(work, f"s{len(states):03d}.png")
        todo = [(i, b) for i, b in enumerate(blocks) if b > 0]
        if not todo and a >= 1.0: shutil.copyfile(card, out)
        else:
            fl, cur = [], "0:v"
            if todo:
                fl.append(f"[0:v]format=rgba,split={len(todo) + 1}[base]" + "".join(f"[c{n}]" for n in range(len(todo)))); cur = "base"
                for n, (i, b) in enumerate(todo):
                    x, y, w, h = lines[i]
                    fl.append(f"[c{n}]crop={w}:{h}:{x}:{y},scale={w // b}:{h // b}:flags=area{boost},scale={w}:{h}:flags=neighbor[p{n}]")
                    fl.append(f"[{cur}][p{n}]overlay={x}:{y}[o{n}]"); cur = f"o{n}"
            fl.append(f"[{cur}]format=rgba" + (f",colorchannelmixer=aa={a}" if a < 1.0 else "") + "[out]")
            run(["ffmpeg", "-y", "-v", "error", "-i", card, "-filter_complex", ";".join(fl), "-map", "[out]", "-frames:v", "1", "-pix_fmt", "rgba", out])
        states[key] = out; return out

    for f in range(nfr):
        link(state_png(tuple(block_at(i, f) for i in range(len(lines))), alpha_at(f)), os.path.join(fdir, f"f{f + 1:06d}.png"))
    print(f"pixel_list: {len(lines)} lines, {len(states)} states for {nfr} frames; reveals at frames {rev} (steps {steps}, {step_fr} fr each)")
    return lines

if __name__ == "__main__":
    if len(sys.argv) != 3: sys.exit(__doc__)
    build(sys.argv[1], sys.argv[2])
