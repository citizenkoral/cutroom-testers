#!/usr/bin/env python3
"""archive.py <url> <start-end> <out.mp4> [--max-height 1080]
One SECTION of a public video (YouTube or anything yt-dlp reads), video only, re-encoded at the cut points so the clip
starts exactly where asked: `yt-dlp --download-sections "*m:ss-m:ss" --force-keyframes-at-cuts`.
Times are m:ss or m:ss.s (e.g. 1:02-1:05). Skips the download when out.mp4 already exists.
Prints title / uploader / licence so the shot list can carry the source.

LICENSING (the one asset type that needs a human call): a clip pulled from YouTube is someone's footage. Safe sources:
public-domain and government archives (NASA, NARA, Library of Congress, Prelinger), CC-BY uploads (credit them), the
client's own channel, or clips the user has rights to. Anything else is fair-use commentary at best; say so in the shot list
so the owner decides before the render."""
import os, re, subprocess, sys
if len(sys.argv) < 4: sys.exit(__doc__)
url, sect, out = sys.argv[1:4]
args = dict(zip(sys.argv[4::2], sys.argv[5::2])); mh = int(args.get("--max-height", 1080))
if not re.fullmatch(r"\d+:\d\d(\.\d+)?-\d+:\d\d(\.\d+)?", sect): sys.exit(f"section must look like 1:02-1:05, got {sect!r}")
out = os.path.abspath(out); os.makedirs(os.path.dirname(out), exist_ok=True)
if os.path.exists(out) and os.path.getsize(out) > 0: print(f"exists, not re-downloading: {out}"); sys.exit(0)
cmd = ["yt-dlp", "--no-playlist", "--no-simulate", "--print", "ARCHIVE %(title)s | %(uploader)s | licence=%(license)s | %(webpage_url)s",
       "--download-sections", f"*{sect}", "--force-keyframes-at-cuts",
       "-f", f"bv*[ext=mp4][height<={mh}]/bv*[height<={mh}]", "--remux-video", "mp4", "-o", out, url]
r = subprocess.run(cmd, capture_output=True, text=True)
for l in r.stdout.splitlines():
    if l.startswith("ARCHIVE "): print(l[8:])
if r.returncode or not os.path.exists(out):
    print(r.stderr.strip().splitlines()[-1] if r.stderr.strip() else r.stdout[-400:]); sys.exit("yt-dlp failed")
d = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", out], capture_output=True, text=True).stdout.strip()
print(f"saved {out} ({d}s, section {sect}). Licence check is on the human: see the docstring.")
