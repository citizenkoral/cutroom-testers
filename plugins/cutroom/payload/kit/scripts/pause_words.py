#!/usr/bin/env python3
"""pause_words.py work/words.json work/silences.txt [--min-overlap 0.6]
Whisper (-ml 1) hands the pause before or after a word to that word, so the word 'spans' audio that is below -45 dB.
A cut on that pause then looks like it lands inside the word, and the caption fires during the silence. This moves every
word that sits mostly (>= min-overlap of its span) inside a silence to the side it belongs on: a word with closing
punctuation goes BEFORE the pause, otherwise whichever side has room; a neighbour that then has no room shares its
span 55/45. Conservative: words longer than 0.9 s and silences shorter than 0.25 s are left alone. Edits words.json in
place (backup words.pre-pause.json) and prints each move."""
import json, sys, shutil
args = sys.argv[1:]; wp, sp = args[0], args[1]
mo = float(args[args.index("--min-overlap") + 1]) if "--min-overlap" in args else 0.6
words = json.load(open(wp)); sil = [tuple(map(float, l.split())) for l in open(sp) if l.strip()]
moved = []
for a, b in sil:
    if b - a < 0.25: continue
    for i, w in enumerate(words):
        dur = w["end"] - w["start"]
        if dur <= 0 or dur > 0.9: continue
        ov = min(w["end"], b) - max(w["start"], a)
        if ov / dur < mo: continue
        prev, nxt = (words[i - 1] if i else None), (words[i + 1] if i + 1 < len(words) else None)
        room_b = a - (prev["end"] if prev else 0.0); room_a = (nxt["start"] if nxt else 1e9) - b
        before = w["w"].rstrip('"\')').endswith((".", ",", "?", "!", ";", ":")) or (room_b >= room_a and not (nxt and nxt["start"] <= b + 0.1 and room_a > room_b))
        old = (w["start"], w["end"]); L = max(0.12, min(dur, 0.35))
        if before:
            w["end"] = a
            if room_b >= 0.1: w["start"] = max(prev["end"] if prev else 0.0, a - L)
            elif prev:   # no room: share the previous word's span 55/45
                span = a - prev["start"]; w["start"] = prev["start"] + 0.55 * span; prev["end"] = w["start"]
            else: w["start"] = max(0.0, a - L)
        else:
            w["start"] = b
            if room_a >= 0.1: w["end"] = min(nxt["start"] if nxt else b + L, b + L)
            elif nxt:        # no room: share the next word's span 45/55
                span = nxt["end"] - b; w["end"] = b + min(0.3, 0.45 * span); nxt["start"] = w["end"]
            else: w["end"] = b + L
        moved.append(f"{w['w']} {old[0]:.2f}-{old[1]:.2f} -> {w['start']:.2f}-{w['end']:.2f} ({'before' if before else 'after'} the pause {a:.2f}-{b:.2f})")
if moved:
    shutil.copy(wp, wp.replace(".json", ".pre-pause.json")); json.dump(words, open(wp, "w"))
print(f"{len(moved)} word(s) moved out of pauses"); print("\n".join("  " + m for m in moved))
