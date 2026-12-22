#!/usr/bin/env python3
"""normalize_words.py whisper.json outdir -> words.json, transcript.txt, transcript.timed.txt"""
import json, re, sys, os
src, out = sys.argv[1], sys.argv[2]
j = json.load(open(src))
words = []
for seg in j.get("transcription", []):
    t = seg.get("text", "").strip()
    if not t or re.fullmatch(r"\[.*?\]|\(.*?\)|[^\w]+", t):   # skip [BLANK_AUDIO], (music), stray punctuation
        continue
    s, e = seg["offsets"]["from"] / 1000.0, seg["offsets"]["to"] / 1000.0
    if e <= s: e = s + 0.05
    words.append({"w": t, "start": round(s, 3), "end": round(e, 3)})
# whisper.cpp quirk: after a pause, the first words of a segment share one timestamp (e.g. 4 words at 8.16-8.21).
# Re-spread each such run plus the next word across [run start, next word end], weighted by character count.
i = 0
while i < len(words):
    j = i
    while j + 1 < len(words) and words[j + 1]["start"] == words[i]["start"]: j += 1
    if j > i:
        k = min(j + 1, len(words) - 1)
        t0, t1 = words[i]["start"], max(words[k]["end"], words[j]["end"])
        run = words[i:k + 1]; total = sum(max(2, len(w["w"])) for w in run); t = t0
        for w in run:
            d = (t1 - t0) * max(2, len(w["w"])) / total
            w["start"], w["end"] = round(t, 3), round(t + d, 3); t += d
        i = k + 1
    else:
        i += 1
for i, w in enumerate(words):   # clamp words stretched across a pause (VAD/last-word artifact)
    nxt = words[i + 1]["start"] if i + 1 < len(words) else w["end"]
    w["end"] = round(min(w["end"], max(w["start"] + 0.12, min(nxt, w["start"] + 1.2))), 3)
json.dump(words, open(os.path.join(out, "words.json"), "w"), indent=0)
open(os.path.join(out, "transcript.txt"), "w").write(" ".join(w["w"] for w in words) + "\n")
# timed view: one line per ~sentence (or 14 words), prefixed with [mm:ss.s] so Claude can pick moments
lines, cur = [], []
def flush():
    if cur:
        s = cur[0]["start"]; lines.append(f"[{int(s//60):02d}:{s%60:05.2f}] " + " ".join(w["w"] for w in cur)); cur.clear()
for w in words:
    cur.append(w)
    if re.search(r"[.!?]$", w["w"]) or len(cur) >= 14: flush()
flush()
open(os.path.join(out, "transcript.timed.txt"), "w").write("\n".join(lines) + "\n")
print(f"{len(words)} words, {len(lines)} lines, {words[-1]['end'] if words else 0:.1f}s")
