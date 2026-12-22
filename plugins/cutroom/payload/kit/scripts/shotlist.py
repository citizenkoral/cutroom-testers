#!/usr/bin/env python3
"""shotlist.py <work/words.json> [--out plans/draft.json] [--start S --end E] [--every 2.5] [--source ../raw.mp4] [--md]
Drafts an `explainer` plan from the transcript: one segment per sentence (snap on), and ONE VISUAL PER SENTENCE on the
stage (a long sentence gets a visual every --every seconds), each with a type guess, a search query / data stub and the
edited-timeline timing. The hook (first sentence) and the landing line (last sentence) stay full-frame with no visual.
Claude edits the draft by hand (swap types, write the real chart numbers, pick archive URLs + sections, drop a visual),
writes the shot list for the user to approve, then renders with assemble.py.

Type guesses (all are just starting points):
  numbers / $ / %  -> chart (values pulled from the sentence, labels "TODO")
  a list (3+ comma parts, or "if you're X, if you're Y") -> card (items = the parts)
  2+ capitalised names that are not sentence starts -> logos (files "TODO: assets/<name>.png")
  screen / app / page / site / link / dashboard / email / post -> screen (file TODO: a recording the user supplies)
  otherwise alternating archive (url + section TODO) and stock (query = the content words)
--md prints the shot list as a Markdown table (time, line, visual, source) for the approval message."""
import json, os, re, sys
if len(sys.argv) < 2: sys.exit(__doc__)
wp = sys.argv[1]; rest = sys.argv[2:]; md = "--md" in rest; rest = [a for a in rest if a != "--md"]
args = dict(zip(rest[0::2], rest[1::2]))
outp = args.get("--out", "plans/draft.json"); every = float(args.get("--every", 2.5))
t_start, t_end = float(args.get("--start", 0)), float(args.get("--end", 1e9))
words = [w for w in json.load(open(wp)) if t_start <= w["start"] < t_end]
if not words: sys.exit("no words in that range")
# sentences: end punctuation, or 14 words, or a pause > 0.8 s
sents, cur = [], []
for i, w in enumerate(words):
    cur.append(w); nxt = words[i + 1] if i + 1 < len(words) else None
    if re.search(r"[.!?]$", w["w"]) or len(cur) >= 14 or (nxt and nxt["start"] - w["end"] > 0.8): sents.append(cur); cur = []
if cur: sents.append(cur)
STOP = set("a an the and or but so if of to in on at for with from by as is are was were be been being this that these those it its i i'm i've i'll you your " \
           "we our they them he she his her my me what which who how when where why not no yes do does did done have has had can could would should will " \
           "just like very really also then than there here about into out up down over under again more most some any all each every both few own same " \
           "too only gonna wanna gotta because while though okay ok listen say bye well".split())
cap_re = re.compile(r"^[A-Z][a-zA-Z0-9&.-]+$")
def words_of(s): return [w["w"].strip(".,!?;:\"'") for w in s]
def content(s): return [x.lower() for x in words_of(s) if x and x.lower() not in STOP and not re.fullmatch(r"[\d$%.,]+", x)]
def guess(s, idx):
    txt = " ".join(words_of(s)); nums = re.findall(r"\$?\d[\d,]*\.?\d*%?[kKmMbB]?", txt)
    caps = [x for j, x in enumerate(words_of(s)) if j > 0 and cap_re.match(x) and x not in ("I",) and x.lower() not in STOP]
    low = txt.lower()
    if nums: return {"type": "chart", "chart": {"kind": "bar" if len(nums) <= 4 else "line", "title": "TODO: what the number means", "labels": ["TODO"] * len(nums),
                                                   "values": [float(re.sub(r"[^\d.]", "", n) or 0) for n in nums], "prefix": "$" if "$" in txt else ""}}
    parts = [p.strip() for p in re.split(r",|;| if you're | if you are ", txt) if p.strip()]
    if len(parts) >= 3: return {"type": "card", "title": "TODO: card title", "items": [p[:40] for p in parts[:5]]}
    if len(set(caps)) >= 2: return {"type": "logos", "files": [f"TODO: assets/{c.lower()}.png" for c in dict.fromkeys(caps)], "labels": list(dict.fromkeys(caps))}
    if re.search(r"\b(screen|app|page|site|website|link|dashboard|email|post|browser|phone)\b", low): return {"type": "screen", "file": "TODO: assets/<recording>.mov", "src_start": 0, "_note": "a screen recording the user supplies"}
    q = " ".join(content(s)[:4]) or "TODO"
    return {"type": "archive", "url": "TODO: https://youtube.com/watch?v=...", "section": "TODO m:ss-m:ss", "file": f"assets/archive-{idx:02d}.mp4", "_query": q} if idx % 2 else \
           {"type": "stock", "query": q, "file": f"assets/stock-{idx:02d}.mp4"}
segments, overlays, acc, rows = [], [], 0.0, []
for si, s in enumerate(sents):
    a, b = s[0]["start"], s[-1]["end"]
    prev_end = sents[si - 1][-1]["end"] if si else None; next_start = sents[si + 1][0]["start"] if si + 1 < len(sents) else None
    # pad into the gaps, never past the midpoint of a gap; a gap under 0.25 s is continuous speech: cut there once, contiguous, no snapping
    gin = (a - prev_end) if prev_end is not None else 1.0; gout = (next_start - b) if next_start is not None else 1.0
    seg = {"in": round(max(0, a - min(0.1, gin / 2)), 3), "out": round(b + min(0.1, gout / 2), 3), "snap_in": gin >= 0.25, "snap_out": gout >= 0.25}
    if segments and not seg["snap_in"]: seg["in"] = segments[-1]["out"]
    segments.append(seg); L = seg["out"] - seg["in"]; line = " ".join(w["w"] for w in s)
    if si == 0 or si == len(sents) - 1:
        rows.append((acc, line, "full frame (hook)" if si == 0 else "full frame (landing line)", "")); acc += L; continue
    n = max(1, int(round(L / every))); k = 0
    for j in range(n):
        at = acc + j * (L / n); dur = L / n
        ws = [w for w in s if acc + (w["start"] - seg["in"]) >= at - 0.01] or s
        g = guess(ws[: max(3, len(ws) // n)], len(overlays)); g.update({"at": round(at, 2), "dur": round(dur, 2), "_line": " ".join(w["w"] for w in ws[: max(3, len(ws) // n)])})
        overlays.append(g); rows.append((at, g["_line"], g["type"], g.get("query") or g.get("_query") or g.get("url") or g.get("file") or g.get("title", "")))
    acc += L
overlays.append({"type": "endcard", "text": "TODO: see details<br>yoursite.com", "dur": 2.0, "_note": "logo: add \"logo\": \"assets/logo.png\""})
plan = {"source": args.get("--source", "../raw.mp4"), "words": os.path.relpath(wp, os.path.dirname(os.path.abspath(outp))) if not os.path.isabs(wp) else wp,
        "output": "../out/" + os.path.splitext(os.path.basename(outp))[0] + ".mp4", "focus": 0.5, "hwaccel": "videotoolbox",
        "silences": "../work/silences.txt", "silences_tight": "../work/silences-tight.txt", "pad_in": 0.15, "pad_out": 0.08,
        "layout": "auto", "stage": {"ratio": 0.5, "bg": "#0a0a0a", "zoom": 1.0, "headroom": 60}, "tail": 2.0,
        "captions": {"enabled": True, "preset": "mono-word", "engine": "png"}, "segments": segments, "overlays": overlays,
        "_draft": "shotlist.py draft: every TODO needs a human; visuals are one per sentence, the hook and landing line stay full"}
os.makedirs(os.path.dirname(os.path.abspath(outp)) or ".", exist_ok=True); json.dump(plan, open(outp, "w"), indent=1)
print(f"draft plan -> {outp}: {len(segments)} sentences, {len(overlays) - 1} visuals + end card, {acc:.1f}s before the tail")
if md:
    print("\n| time | line | visual | source / data |\n|---|---|---|---|")
    for at, line, typ, srcx in rows: print(f"| {int(at // 60)}:{at % 60:04.1f} | {line} | {typ} | {srcx} |")
    print(f"| {int(acc // 60)}:{acc % 60:04.1f} | (tail) | endcard | TODO text + logo |")
