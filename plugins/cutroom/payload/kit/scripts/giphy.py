#!/usr/bin/env python3
"""giphy.py "<search>" <out.gif> [--pick N] [--rating g|pg]
Searches Giphy with the key from $GIPHY_API_KEY or the file named by config.json "giphy_key_file" (never printed),
downloads one GIF (default: top result).
Prints the candidates (title, size, id) so the pick can be changed with --pick."""
import os, sys, json, urllib.request, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from skillconfig import key_file
if len(sys.argv) < 3: sys.exit(__doc__)
q, out = sys.argv[1], sys.argv[2]
args = dict(zip(sys.argv[3::2], sys.argv[4::2])); pick = int(args.get("--pick", 1)); rating = args.get("--rating", "pg")
kp = key_file("giphy")
key = os.environ.get("GIPHY_API_KEY") or (open(kp).read().strip() if os.path.exists(kp) else "")
if not key or key.startswith("PASTE"): sys.exit(f"no Giphy key: put it in {kp} (config.json giphy_key_file) or export GIPHY_API_KEY; free key at https://developers.giphy.com")
url = "https://api.giphy.com/v1/gifs/search?" + urllib.parse.urlencode({"api_key": key, "q": q, "limit": 8, "rating": rating, "lang": "en"})
data = json.load(urllib.request.urlopen(url, timeout=20))["data"]
if not data: sys.exit("no results")
for i, g in enumerate(data, 1):
    im = g["images"]["original"]; print(f"  {i}. {g.get('title') or '(untitled)'}  {im.get('width')}x{im.get('height')}  {int(im.get('size', 0))//1024} KB  id={g['id']}")
g = data[min(pick, len(data)) - 1]; im = g["images"]["original"]
os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
urllib.request.urlretrieve(im["url"], out)
print(f"saved pick {pick} -> {out}  (Giphy id {g['id']}; Giphy asks for 'Powered by GIPHY' attribution where their content is used)")
