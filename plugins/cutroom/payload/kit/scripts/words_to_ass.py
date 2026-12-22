#!/usr/bin/env python3
"""Caption helpers shared by assemble.py (also usable standalone):
  words_to_ass.py words.json out.ass [--width 1080 --height 1920 --max-words 3 --font Arial --size 84
                  --color '#FFD700' --highlight current|fill|none --margin-v 560 --no-upper]
Colors may be CSS hex (#RRGGBB) or ASS (&HAABBGGRR); both are converted as needed."""
import json, sys, argparse

def hex_to_ass(c):
    c = c.strip()
    if c.upper().startswith("&H"): return c
    h = c.lstrip("#"); r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H00{b}{g}{r}".upper()

def ass_to_hex(c):
    c = c.strip()
    if c.startswith("#"): return c
    h = c.upper().replace("&H", "").rjust(8, "0"); return f"#{h[6:8]}{h[4:6]}{h[2:4]}"

def ts(t):
    t = max(0.0, t); h = int(t // 3600); m = int(t % 3600 // 60); s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"

def srt_ts(t):
    t = max(0.0, t); h = int(t // 3600); m = int(t % 3600 // 60); s = int(t % 60); ms = int(round((t - int(t)) * 1000))
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

MAX_CHARS = 16
def group_words(words, max_words=3, max_gap=0.6, max_dur=1.8, max_chars=None):
    max_chars = MAX_CHARS if max_chars is None else max_chars
    """A group is what shows on screen at once. max_chars: a pair only forms if both words fit ("if there's room")."""
    groups, cur = [], []
    for w in words:
        if cur and (len(cur) >= max_words or w["start"] - cur[-1]["end"] > max_gap or w["end"] - cur[0]["start"] > max_dur
                    or cur[-1]["w"][-1:] in ".!?" or w.get("seg") != cur[-1].get("seg")
                    or sum(len(x["w"]) for x in cur) + 1 + len(w["w"]) > max_chars):
            groups.append(cur); cur = []
        cur.append(w)
    if cur: groups.append(cur)
    return groups

KEEP_CASE = {"Claude"}   # proper names that stay capitalised in lowercase captions (add the person's own names here)

def fmt_word(w, upper=False, lower=False):
    """lower: everything lowercase except the pronoun I (I, I'll, I've...) and all-caps acronyms (AI, DM)"""
    if upper: return w.upper()
    if lower:
        core = w.strip(".,!?;:")
        if core == "I" or core.startswith("I'") or (len(core) >= 2 and core.isalpha() and core.isupper()): return w
        if core in KEEP_CASE or core.split("'")[0] in KEEP_CASE: return w   # names keep their capital (the owner, Dec 1 2026)
        return w.lower()
    return w

def build_events(words, max_words=3, highlight="current", hold=0.08, lower=False, cuts=None, gaps=None):
    """[{start,end,words:[...],active:i}] — one event per visible caption state (active=-1 when no highlight)."""
    ev = []
    for g in group_words(words, max_words):
        g_start, g_end = g[0]["start"], g[-1]["end"] + hold
        if highlight == "none":
            ev.append({"start": g_start, "end": g_end, "words": [fmt_word(w["w"], False, lower) for w in g], "active": -1}); continue
        for i, w in enumerate(g):
            t0 = g_start if i == 0 else w["start"]
            t1 = g[i + 1]["start"] if i + 1 < len(g) else g_end
            shown = g[: i + 1] if highlight == "build" else g      # build: words append; pair/current: whole group at once
            if t1 > t0: ev.append({"start": t0, "end": t1, "words": [fmt_word(x["w"], False, lower) for x in shown], "active": i})
    for i in range(len(ev) - 1):          # the hold after a group must never overlap the next group
        if ev[i]["end"] > ev[i + 1]["start"]: ev[i]["end"] = ev[i + 1]["start"]
    for e in ev:                          # a caption never holds across a cut into the next clip (the owner, Nov 4 2026)
        nxt = next((c for c in sorted(cuts or []) if c > e["start"] + 0.001), None)
        if nxt is not None and e["end"] > nxt: e["end"] = nxt
    for g0, g1 in (gaps or []):           # no captions inside a gap (a full-frame text card carries the line itself)
        for e in ev:
            if e["end"] <= g0 or e["start"] >= g1: continue
            if e["start"] < g0: e["end"] = g0          # started before the card: cut it at the card
            else: e["end"] = e["start"]                 # started under the card: gone (never let it pop up stale after the card)
    return [e for e in ev if e["end"] > e["start"]]

def build_srt(words, max_words=3):
    out = []
    for n, g in enumerate(group_words(words, max_words), 1):
        out.append(f"{n}\n{srt_ts(g[0]['start'])} --> {srt_ts(g[-1]['end'])}\n{' '.join(w['w'] for w in g)}\n")
    return "\n".join(out)

def build_ass(words, width=1080, height=1920, max_words=3, font="Arial", size=84, primary="&H00FFFFFF",
              color="#FFD700", outline=5, margin_v=560, highlight="current", upper=True, hold=0.08, lower=False, cuts=None, gaps=None):
    color = hex_to_ass(color)
    esc = lambda s: s.replace("{", "(").replace("}", ")")
    fmt = lambda s: fmt_word(s, upper, lower)
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{font},{size},{color if highlight=='fill' else primary},{primary},&H00000000,&H80000000,-1,0,0,0,100,100,1,0,1,{outline},2,2,60,60,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, Effect, Text
"""
    lines = []
    if highlight == "fill":
        for g in group_words(words, max_words):
            txt = "".join(f"{{\\k{max(1,int(round((w['end']-w['start'])*100)))}}}{esc(fmt(w['w']))} " for w in g).strip()
            lines.append(f"Dialogue: 0,{ts(g[0]['start'])},{ts(g[-1]['end']+hold)},Cap,,0,0,,{txt}")
    else:
        for e in build_events(words, max_words, highlight, hold, lower, cuts, gaps):
            parts = [f"{{\\c{color}&}}{esc(fmt(x))}{{\\c{primary}&}}" if j == e["active"] else esc(fmt(x)) for j, x in enumerate(e["words"])]
            lines.append(f"Dialogue: 0,{ts(e['start'])},{ts(e['end'])},Cap,,0,0,,{' '.join(parts)}")
    return head + "\n".join(lines) + "\n"

if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("words"); p.add_argument("out")
    p.add_argument("--width", type=int, default=1080); p.add_argument("--height", type=int, default=1920)
    p.add_argument("--max-words", type=int, default=3); p.add_argument("--font", default="Arial")
    p.add_argument("--size", type=int, default=84); p.add_argument("--color", default="#FFD700")
    p.add_argument("--highlight", default="current", choices=["current", "build", "fill", "none"])
    p.add_argument("--margin-v", type=int, default=560); p.add_argument("--no-upper", action="store_true")
    a = p.parse_args(); words = json.load(open(a.words))
    open(a.out, "w").write(build_ass(words, a.width, a.height, a.max_words, a.font, a.size, color=a.color,
                                      margin_v=a.margin_v, highlight=a.highlight, upper=not a.no_upper))
    print(f"wrote {a.out} ({len(words)} words)")
