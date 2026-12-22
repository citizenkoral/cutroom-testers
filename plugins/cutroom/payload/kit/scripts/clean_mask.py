#!/usr/bin/env python3
"""clean_mask.py <mask dir> <out dir>
Keeps only the parts of each person mask that connect to the bottom edge of the frame (where a talking head's
torso always is), so background shapes the segmenter mis-labels (ceiling beams, dark furniture) drop out.
Component search runs at quarter resolution; the kept region is scaled back and multiplied into the soft mask.
Frames are independent, so they run in parallel (one process per core, up to 8)."""
import os, subprocess, sys
from collections import deque
from concurrent.futures import ProcessPoolExecutor
SW, SH = 270, 480

def clean(job):
    p, outp = job
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", p, "-vf", f"scale={SW}:{SH}:flags=area", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout
    on = bytearray(1 if b > 100 else 0 for b in raw)
    keep = bytearray(SW * SH); q = deque()
    for y in range(SH - 6, SH):                       # seeds: anything lit on the bottom rows
        for x in range(SW):
            i = y * SW + x
            if on[i] and not keep[i]: keep[i] = 1; q.append(i)
    while q:
        i = q.popleft(); x, y = i % SW, i // SW
        for j in (i - 1 if x > 0 else -1, i + 1 if x < SW - 1 else -1, i - SW if y > 0 else -1, i + SW if y < SH - 1 else -1):
            if j >= 0 and on[j] and not keep[j]: keep[j] = 1; q.append(j)
    comp = bytes(255 if k else 0 for k in keep)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", p, "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{SW}x{SH}", "-i", "-",
                    "-filter_complex", "[1:v]scale=1080:1920:flags=bicubic,gblur=sigma=4[c];[0:v][c]blend=all_mode=multiply,format=gray",
                    "-frames:v", "1", outp], input=comp, check=True)
    return outp

def main():
    src, dst = sys.argv[1], sys.argv[2]; os.makedirs(dst, exist_ok=True)
    jobs = [(os.path.join(src, n), os.path.join(dst, n)) for n in sorted(f for f in os.listdir(src) if f.endswith(".png") and f.startswith("f"))]
    with ProcessPoolExecutor(max_workers=min(8, os.cpu_count() or 4)) as ex: list(ex.map(clean, jobs))
    print(f"cleaned masks -> {dst} ({len(jobs)} frames)")

if __name__ == "__main__": main()
