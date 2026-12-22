#!/usr/bin/env python3
"""pexels.py "<search>" <out.mp4> [--pick N] [--orientation landscape|portrait] [--min-dur 3] [--list]
Stock video from the Pexels API with the key from $PEXELS_API_KEY or the file named by config.json "pexels_key_file" (never printed).
Lists the candidates (id, length, size, author), downloads one (default: the first) at the largest file <= 1920 px wide.
Pexels licence: free for commercial use, no attribution required (credit is appreciated). Exit 2 when there is no key,
so the caller can say so and skip the shot instead of improvising."""
import os, sys, json, urllib.request, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from skillconfig import key_file
if len(sys.argv) < 3: sys.exit(__doc__)
q, out = sys.argv[1], sys.argv[2]
rest = sys.argv[3:]; listing = "--list" in rest; rest = [a for a in rest if a != "--list"]
args = dict(zip(rest[0::2], rest[1::2])); pick = int(args.get("--pick", 1)); orient = args.get("--orientation", "landscape"); mind = float(args.get("--min-dur", 3))
kp = key_file("pexels")
key = os.environ.get("PEXELS_API_KEY") or (open(kp).read().strip() if os.path.exists(kp) else "")
if not key or key.startswith("PASTE"):
    print(f"no Pexels key in {kp} (config.json pexels_key_file; free key at https://www.pexels.com/api/): stock shot skipped"); sys.exit(2)
url = "https://api.pexels.com/videos/search?" + urllib.parse.urlencode({"query": q, "orientation": orient, "per_page": 10, "size": "medium"})
req = urllib.request.Request(url, headers={"Authorization": key})
data = json.load(urllib.request.urlopen(req, timeout=30)).get("videos", [])
data = [v for v in data if v.get("duration", 0) >= mind]
if not data: sys.exit("no results")
def best_file(v):
    fs = [f for f in v["video_files"] if f.get("width") and f["width"] <= 1920 and (f.get("file_type") == "video/mp4")]
    return max(fs, key=lambda f: f["width"]) if fs else None
for i, v in enumerate(data, 1):
    f = best_file(v); print(f"  {i}. id={v['id']}  {v['duration']}s  {f['width']}x{f['height'] if f else '?'}  by {v['user']['name']}  {v['url']}")
if listing: sys.exit(0)
v = data[min(pick, len(data)) - 1]; f = best_file(v)
if not f: sys.exit("no mp4 file <= 1920 px for that pick")
os.makedirs(os.path.dirname(os.path.abspath(out)) or ".", exist_ok=True)
urllib.request.urlretrieve(f["link"], out)
print(f"saved pick {pick} -> {out}  (Pexels video {v['id']} by {v['user']['name']}, {v['url']}; Pexels licence, credit appreciated)")
