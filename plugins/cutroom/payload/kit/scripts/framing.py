#!/usr/bin/env python3
"""framing.py <raw video> <workdir> [--n 12] [--focus 0.5] [--width 1080 --height 1920]
Samples frames, runs Apple Vision person masks + face rectangles, and writes <workdir>/framing.json with
measurements (head top, face box, where the hands travel) and placement suggestions for captions and behind-words."""
import os, sys, json, subprocess, statistics
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from skillconfig import vision_problem
if len(sys.argv) < 3: sys.exit(__doc__)
raw, work = sys.argv[1], sys.argv[2]
if vision_problem(): sys.exit("framing.py: " + vision_problem() + "\n(assemble.py still works without framing.json: captions and behind-words fall back to default placement)")
args = dict(zip(sys.argv[3::2], sys.argv[4::2])); N = int(args.get("--n", 12)); focus = float(args.get("--focus", 0.5))
W, H = int(args.get("--width", 1080)), int(args.get("--height", 1920))
S = os.path.dirname(os.path.abspath(__file__)); fd = os.path.join(work, "framing"); frames, masks = os.path.join(fd, "frames"), os.path.join(fd, "masks")
for d in (frames, masks): os.makedirs(d, exist_ok=True)
for f in os.listdir(frames): os.remove(os.path.join(frames, f))
dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", raw], capture_output=True, text=True).stdout)
times = [dur * (0.03 + 0.94 * i / (N - 1)) for i in range(N)]
for i, t in enumerate(times):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.3f}", "-i", raw, "-frames:v", "1", "-vf",
                    f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}:(iw-ow)*{focus}:(ih-oh)/2", os.path.join(frames, f"f{i:03d}.png")], check=True)
subprocess.run([os.path.join(S, "person_mask"), frames, masks], check=True, capture_output=True)
faces = [json.loads(l) for l in subprocess.run([os.path.join(S, "face_rects"), frames], capture_output=True, text=True, check=True).stdout.splitlines()]
SW, SH = 54, 96   # coarse grid is enough for placement
head_tops, bands = [], [[0.0] * 12 for _ in range(N)]
for i in range(N):
    m = subprocess.run(["ffmpeg", "-v", "error", "-i", os.path.join(masks, f"f{i:03d}.png"), "-vf", f"scale={SW}:{SH}:flags=area", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout
    rows = [sum(1 for x in m[y * SW:(y + 1) * SW] if x > 128) / SW for y in range(SH)]
    top = next((y for y, r in enumerate(rows) if r >= 0.04), SH); head_tops.append(top / SH)
    for b in range(12): bands[i][b] = max(rows[b * SH // 12:(b + 1) * SH // 12] or [0])
fb = [f for f in faces if f.get("x") is not None]
face = {"top": statistics.median(f["y"] for f in fb), "bottom": statistics.median(f["y"] + f["h"] for f in fb),
        "left": statistics.median(f["x"] for f in fb), "right": statistics.median(f["x"] + f["w"] for f in fb), "found": len(fb)} if fb else None
head_top = min(head_tops); head_top_med = statistics.median(head_tops)
band_max = [max(bands[i][b] for i in range(N)) for b in range(12)]   # how much of each 1/12 band the person ever covers
# ---- suggestions ----
cap_h = 0.06                                   # one caption line (72px font, 2 words) in frame fraction
safe_top, safe_bottom = 0.13, 0.78             # platform UI zones (top 250px / bottom 420px)
headroom = head_top - safe_top
above_ok = headroom >= cap_h + 0.05            # room for the caption plus a gap above the head
if above_ok:
    cap_bottom = head_top - 0.03               # caption bottom 3% above the head top
    margin_v = int(round((1 - cap_bottom) * H)); cap_pos = "above head"
else:
    cap_bottom = min(safe_bottom, (face["bottom"] if face else 0.55) + 0.22)
    margin_v = int(round((1 - cap_bottom) * H)); cap_pos = "lower third (below the face)"
word_h = 0.10                                   # a 185px display word
word_y = max(0.10, head_top - word_h * 0.35)    # ~35% of the word tucks behind the hair
def word_size(chars): return int(min(290, 1000 / (0.62 * chars)))
report = {"duration": round(dur, 2), "frames": N, "head_top_min": round(head_top, 3), "head_top_median": round(head_top_med, 3),
          "face": {k: (round(v, 3) if isinstance(v, float) else v) for k, v in face.items()} if face else None,
          "band_coverage": [round(b, 2) for b in band_max],
          "suggest": {"caption_margin_v": margin_v, "caption_position": cap_pos, "caption_above_head_possible": above_ok,
                      "headroom_px": int(round(headroom * H)), "behind_word_y": round(word_y, 3),
                      "behind_word_size": {str(n): word_size(n) for n in (5, 6, 7, 9, 10, 12)}}}
json.dump(report, open(os.path.join(work, "framing.json"), "w"), indent=1)
hp = int(round(head_top * H)); fp = (int(round(face["top"] * H)), int(round(face["bottom"] * H))) if face else ("?", "?")
print(f"framing: head top at {hp}px (min over {N} frames), face {fp[0]}-{fp[1]}px, headroom above the head {report['suggest']['headroom_px']}px")
print(f"  captions: {cap_pos} -> margin_v {margin_v}" + ("" if above_ok else "  (not enough headroom for captions above the head)"))
print(f"  behind-word: y {word_y:.2f}; sizes " + ", ".join(f"{k} chars={v}px" for k, v in report['suggest']['behind_word_size'].items()))
busy = [i for i, b in enumerate(band_max) if 0.15 < b < 0.9 and i >= 6]
if busy: print(f"  hands/arms move through bands {busy} (of 12, top to bottom); captions there get crossed sometimes")
