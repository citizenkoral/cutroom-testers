#!/usr/bin/env python3
"""moves.py: Moves, the saved text effects, transitions and layouts a plan can call by name.

A Move is one trick that can be dropped into any video. The ready-made ones are in moves/<id>/ beside this program; a
person's own are in <their Library>/Moves/<id>/. Each folder holds move.json (what it is and how it is drawn), preview.mp4
and poster.jpg. A person's own Move wins over a ready-made one with the same id. A plan uses one as an overlay:

  {"type": "move", "move": "word-behind", "text": "REPLAY", "on_word": "replay"}

  python3 scripts/moves.py list                      every Move there is, the person's own first
  python3 scripts/moves.py find "words behind me"    the ones that fit a description, best first
  python3 scripts/moves.py show word-behind          one Move in full: its fields and how it is drawn
  python3 scripts/moves.py check <folder>            is the move.json in this folder one that can be drawn?
  python3 scripts/moves.py preview <folder>          draw its preview.mp4 and poster.jpg on the sample speaker (--large keeps a big one too)
  python3 scripts/moves.py clip <file or link> <0:10 or -> <out.mp4>    a few silent seconds round that moment, and a sheet of its frames
  python3 scripts/moves.py save <folder> [clip.mp4]  put a finished Move (and the moment it came from) in the person's Library

move.json is data, never a program (reference/moves.md has the whole format): nothing in it can run, fetch or name a file.
"""
import html as _html, json, os, re, shutil, subprocess, sys
from html.parser import HTMLParser
HERE = os.path.dirname(os.path.abspath(__file__)); KIT = os.path.dirname(HERE); SHIPPED = os.path.join(KIT, "moves")
KINDS = {"text": "Text", "transition": "Transitions", "layout": "Layouts"}
ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,59}$"); HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
YOU = ("name", "handle", "avatar")      # a field that is about the person themselves: filled from their settings ("social") when a plan leaves it out
FIELD_KINDS = ("words", "list", "picture", "number")
LISTS = {"overlays": ("scene", "text", "glass", "counter", "highlight", "lower", "chapter", "circle", "ticklist", "newswall", "magazine", "pictos", "card", "sidepanel"),
         "treatments": ("paper", "camera", "dolly", "greenscreen"), "text_behind": (None,), "sounds": (None,)}
NO_KEYS = {"file", "files", "url", "logo", "photo", "framesDir", "paper", "title_file", "hand_file", "query", "section", "move"}      # a Move never names a file: a picture comes from the plan
TAGS = {"div", "span", "p", "h1", "h2", "h3", "b", "i", "em", "strong", "br", "ul", "ol", "li", "img", "svg", "g", "path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "text", "tspan", "defs",
        "lineargradient", "radialgradient", "stop", "clippath", "mask"}
ATTRS = {"class", "style", "id", "split", "fit", "src", "alt", "viewbox", "width", "height", "x", "y", "x1", "x2", "y1", "y2", "cx", "cy", "r", "rx", "ry", "d", "points", "fill", "stroke", "stroke-width", "stroke-linecap",
         "stroke-linejoin", "stroke-dasharray", "stroke-dashoffset", "pathlength", "opacity", "transform", "offset", "stop-color", "stop-opacity", "gradientunits", "gradienttransform", "clip-path", "mask", "text-anchor",
         "dominant-baseline", "font-size", "font-weight", "font-family", "letter-spacing", "preserveaspectratio", "fill-rule", "vector-effect"}
BAD_CSS = re.compile(r"@import|@font-face|@namespace|expression\s*\(|javascript\s*:|url\s*\(\s*(?!['\"]?#)|image-set|\bsrc\s*\(|-moz-binding|behavior\s*:|</|\\", re.I)      # url(#shape) inside the drawing is fine; nothing else is

class Bad(ValueError): pass

class _Html(HTMLParser):
    def handle_starttag(self, tag, attrs):
        if tag not in TAGS: raise Bad(f"<{tag}> is not allowed in a Move")
        for k, v in attrs:
            if k not in ATTRS: raise Bad(f"the attribute {k!r} is not allowed in a Move")
            if BAD_CSS.search(v or ""): raise Bad(f"{k!r} holds something a Move cannot use")
            if k == "src" and not re.fullmatch(r"\{[a-z][a-z0-9_]*\}", v or ""): raise Bad("a picture in a Move is a field, like src=\"{picture}\"")
    handle_startendtag = handle_starttag
    def handle_decl(self, d): raise Bad("a Move holds no document parts")
    unknown_decl = handle_pi = handle_decl
    def handle_comment(self, d): pass

def _line(v, n): return re.sub(r"[\x00-\x1f]+|\s+", " ", str(v or "")).strip()[:n]
def _num(v, lo, hi, d):
    try: return max(lo, min(hi, float(v)))
    except (TypeError, ValueError): return d

def _plain(v, where, depth=0):
    """a part's own settings: plain values, and no way to a file or the internet"""
    if depth > 8: raise Bad(f"{where} is nested too deep")
    if isinstance(v, dict):
        for k in v:
            if k in NO_KEYS: raise Bad(f"{where} names {k!r}; a Move cannot bring a file of its own")
        return {str(k): _plain(x, f"{where}.{k}", depth + 1) for k, x in v.items()}
    if isinstance(v, list): return [_plain(x, where, depth + 1) for x in v[:60]]
    if isinstance(v, (bool, int, float)) or v is None: return v
    s = str(v)
    if len(s) > 20000: raise Bad(f"{where} is too long")
    if re.search(r"(?:https?|file|ftp|data)\s*:", s, re.I) or s.startswith(("/", "~", "../")): raise Bad(f"{where} points outside the Move")
    return s

def clean(m):
    """a move.json as read -> the same with only what is allowed in it; Bad says what is wrong"""
    if not isinstance(m, dict): raise Bad("move.json is not a description of a Move")
    out = {"id": _line(m.get("id"), 60), "name": _line(m.get("name"), 60), "kind": m.get("kind"), "about": _line(m.get("about"), 240), "words": _line(m.get("words"), 400)}
    if not ID.match(out["id"]): raise Bad("the id is small letters, numbers and dashes")
    if not out["name"]: raise Bad("the Move has no name")
    if out["kind"] not in KINDS: raise Bad("kind is text, transition or layout")
    for k, n in (("note", 600), ("differs", 400), ("made", 40)):
        if m.get(k): out[k] = _line(m[k], n)
    fr = m.get("from") if isinstance(m.get("from"), dict) else {}
    u = str(fr.get("url") or "")
    fr = {k: v for k, v in (("url", u if re.match(r"https://[^\s\"'<>]{4,600}$", u) else ""), ("at", _line(fr.get("at"), 20)), ("by", _line(fr.get("by"), 80))) if v}
    if fr: out["from"] = fr
    out["dur"] = round(_num(m.get("dur"), 0.1, 30, 3.0), 3); out["center"] = round(_num(m.get("center"), 0, out["dur"], out["dur"] / 2 if out["kind"] == "transition" else 0), 3)
    if m.get("shape") in ("tall", "wide"): out["shape"] = m["shape"]
    if m.get("captions") is False or m.get("captions") == "above": out["captions"] = m["captions"]
    if m.get("lead"): out["lead"] = round(_num(m["lead"], 0, 1, 0), 3)
    fields = []
    for f in (m.get("fields") or [])[:8]:
        if not isinstance(f, dict) or not re.fullmatch(r"[a-z][a-z0-9_]{0,20}", str(f.get("key") or "")) or f["key"] in ("accent", "ink", "font", "dur"): raise Bad("a field needs a key in small letters")
        kind = f.get("kind") if f.get("kind") in FIELD_KINDS else "words"
        sm = [_line(x, 80) for x in f["sample"][:8]] if isinstance(f.get("sample"), list) else _num(f.get("sample"), -1e9, 1e9, 0) if kind == "number" else _line(f.get("sample"), 120)
        fields.append({"key": f["key"], "label": _line(f.get("label"), 80) or f["key"], "kind": kind, "sample": sm, **({"optional": True} if f.get("optional") else {}), **({"you": f["you"]} if f.get("you") in YOU else {})})
    out["fields"] = fields; parts = []
    if not isinstance(m.get("parts"), list) or not m["parts"]: raise Bad("the Move has no parts: nothing would be drawn")
    for i, p in enumerate(m["parts"][:12]):
        w = f"part {i + 1}"
        if not isinstance(p, dict) or p.get("list") not in LISTS or not isinstance(p.get("item"), dict): raise Bad(f"{w} needs \"list\" ({', '.join(LISTS)}) and \"item\"")
        it = _plain(p["item"], w)
        for k in ("at", "on_word", "after", "after_src", "at_src", "cut", "cut_near", "offset", "dur"): it.pop(k, None)      # when it plays is the plan's business; "start" and "dur" sit on the part
        t = it.get("type")
        if t not in LISTS[p["list"]]: raise Bad(f"{w}: {t!r} is not something {p['list']} can draw (it can: {', '.join(str(x) for x in LISTS[p['list']])})")
        if t == "scene":
            h, c = str(it.get("html") or ""), str(it.get("css") or "")
            if not h.strip(): raise Bad(f"{w}: the scene has no html")
            pr = _Html(convert_charrefs=True); pr.feed(h); pr.close()
            if "<" in re.sub(r"<[^<>]*>", "", h): raise Bad(f"{w}: the html has a tag that is not closed")
            if BAD_CSS.search(c) or "<" in c: raise Bad(f"{w}: the css holds something a Move cannot use (files, links, imports)")
        if t in ("greenscreen", "paper") and it.get("bg") and not (HEX.match(str(it["bg"])) or it["bg"] in ("{accent}", "{ink}")): raise Bad(f"{w}: the background of a Move is a color")
        if p["list"] == "sounds" and not re.fullmatch(r"[a-z0-9-]{1,40}", str(it.get("name") or "")): raise Bad(f"{w}: a sound is one of the editor's own, by name")
        parts.append({"list": p["list"], "start": round(_num(p.get("start"), 0, out["dur"], 0), 3), **({"dur": round(_num(p["dur"], 0.03, out["dur"], out["dur"]), 3)} if p.get("dur") is not None else {}), "item": it})
    out["parts"] = parts
    return out

def library(cfg=None):
    import looks; return looks.library(cfg)

def home(cfg=None):
    lib = library(cfg); return os.path.join(lib, "Moves") if lib else None

def read(folder):
    with open(os.path.join(folder, "move.json"), encoding="utf-8") as f: m = clean(json.load(f))
    m["dir"] = folder; return m

def _folder(root, own, problems=None):
    out = []
    if not root or not os.path.isdir(root): return out
    for n in sorted(os.listdir(root)):
        d = os.path.join(root, n)
        if n.startswith((".", "_")) or not os.path.isfile(os.path.join(d, "move.json")): continue
        try: m = read(d)
        except (OSError, ValueError) as ex:
            if problems is not None: problems.append(f"{n}: {ex}")
            continue
        m["own"] = own; out.append(m)
    return out

def every(cfg=None, problems=None):
    mine = _folder(home(cfg), True, problems); ids = {m["id"] for m in mine}
    return sorted(mine, key=lambda m: m.get("made", ""), reverse=True) + [m for m in _folder(SHIPPED, False, problems) if m["id"] not in ids]

# ---- finding one by describing it. Plain word matching, with the everyday words people use for the same thing folded together.
SAME = [("behind", "back", "background", "under"), ("word", "words", "text", "title", "type", "caption", "captions", "letters", "saying"), ("head", "person", "me", "speaker", "body", "myself", "face", "him", "her", "them", "guy"),
        ("zoom", "punch", "push", "crash"), ("whip", "swipe", "pan", "swoosh", "slide", "blur"), ("wipe", "sweep", "bars", "blocks", "stripes"), ("flash", "burn", "white", "pop"), ("list", "points", "bullets", "steps"),
        ("picture", "photo", "image", "screenshot", "pic"), ("highlight", "marker", "highlighter", "underline"), ("cut", "transition", "switch", "between"), ("split", "half", "above", "top", "below"), ("typed", "typewriter", "typing", "keyboard"),
        ("number", "count", "counter", "stat"), ("frame", "border", "box", "card"), ("movie", "cinema", "film", "cinematic", "letterbox"), ("big", "huge", "giant", "large")]
STOP = set("the a an that one where when with and of my to in on it is i like want make some kind for from which was were do does this those these at as so thing things effect move style look looks use used using video reel saw had has have you your up over into".split())
_FOLD = {w: g[0] for g in SAME for w in g}
def _tokens(s):
    out = []
    for w in re.findall(r"[a-z0-9]+", str(s).lower()):
        if w in STOP: continue
        w = _FOLD.get(w) or _FOLD.get(re.sub(r"(ing|ed|es|s)$", "", w)) or re.sub(r"(ing|ed|es|s)$", "", w)
        if len(w) > 1 and w not in out: out.append(w)
    return out

def find(q, cfg=None, n=4, moves=None):
    """the Moves that fit a description, best first -> [(score, move)]"""
    want = _tokens(q); hits = []; ql = _line(q, 200).lower()
    for m in (moves if moves is not None else every(cfg)):
        if ql and (m["id"] == ql or m["name"].lower() == ql): hits.append((99.0, m)); continue
        fields = ((3.0, m["name"]), (2.0, m["words"]), (2.0, m.get("note", "")), (1.5, m["about"]), (1.0, KINDS[m["kind"]] + " " + (m.get("from") or {}).get("by", "")))
        toks = [(w, set(_tokens(t))) for w, t in fields]; s = sum(max([w for w, ts in toks if t in ts], default=0) for t in want)
        if s > 0: hits.append((round(s / max(1, len(want)), 3), m))
    hits.sort(key=lambda x: (-x[0], not x[1].get("own")))
    return [h for h in hits if h[0] >= max(0.5, hits[0][0] * 0.45)][:n] if hits else []

# ---- a plan that names a Move becomes a plan that draws it
WHEN = ("at", "on_word", "after", "after_src", "at_src", "cut", "cut_near")
def _font(v): return re.sub(r"[^\w .-]+", "", str(v or ""))[:80] or "Helvetica Neue"
def _light(h): r, g, b = (int(h[i:i + 2], 16) for i in (1, 3, 5)); return 0.299 * r + 0.587 * g + 0.114 * b > 150

def fill(v, vals, inside_html=False):
    if isinstance(v, dict): return {k: fill(x, vals, inside_html or k == "html") for k, x in v.items()}
    if isinstance(v, list):
        out = []
        for x in v:
            y = fill(x, vals, inside_html); out += y if isinstance(x, str) and re.fullmatch(r"\{\w+\}", x) and isinstance(y, list) else [y]
        return out
    if not isinstance(v, str): return v
    one = re.fullmatch(r"\{(\w+)\}", v)
    if one and one.group(1) in vals and not inside_html: return vals[one.group(1)]
    def put(m):
        if m.group(1) not in vals: return m.group(0)
        x = vals[m.group(1)]
        if isinstance(x, list): return "".join(f'<li style="--n:{i}">{_html.escape(str(y))}</li>' for i, y in enumerate(x)) if inside_html else ", ".join(map(str, x))
        x = f"{x:g}" if isinstance(x, float) else str(x); return _html.escape(x).replace("\n", "<br>") if inside_html else x
    return re.sub(r"\{(\w+)\}", put, v)

def expand(P, cfg=None, brand=None, look=None, absp=None, extra=None):
    """every {"type": "move"} in the plan's overlays -> the pieces that draw it. Changes P; returns lines to print."""
    said = []; ovs = P.get("overlays") or []
    if not any(isinstance(o, dict) and o.get("type") == "move" for o in ovs): return said
    known = {m["id"]: m for m in reversed(every(cfg))}
    if extra: known[extra["id"]] = extra
    brand = brand or {}; keep = []; tall = P.get("height", 1920) > P.get("width", 1080)
    for k, o in enumerate(ovs):
        if not isinstance(o, dict) or o.get("type") != "move": keep.append(o); continue
        m = known.get(str(o.get("move")))
        if not m:
            near = find(str(o.get("move")), cfg, 3); said.append(f"WARN overlay {k}: there is no Move called '{o.get('move')}'; left out" + (f" (close: {', '.join(x['id'] for _, x in near)})" if near else "")); continue
        if o.get("skip"): said.append(f"overlay {k} move '{m['id']}': skipped (plan says skip)"); continue
        if m.get("shape") and (m["shape"] == "tall") != tall: said.append(f"WARN overlay {k}: the Move '{m['id']}' is for {m['shape']} videos; left out"); continue
        if not any(q in o for q in WHEN): said.append(f"WARN overlay {k}: the Move '{m['id']}' has no time (at, on_word, cut or cut_near); left out"); continue
        st = o.get("style") or {}; acc = str(st.get("accent") or (look or {}).get("accent") or brand.get("color") or "#FFD700"); acc = acc if HEX.match(acc) else "#FFD700"
        vals = {"accent": acc, "ink": "#141414" if _light(acc) else "#FFFFFF", "font": _font(st.get("font") or ((look or {}).get("sidepanel") or {}).get("title_font") or brand.get("font"))}; pics = {}; miss = []
        for f in m["fields"]:
            v = o.get(f["key"])
            if v in (None, "") and f.get("you"): v = (cfg.get("social") or {}).get(f["you"]) if isinstance(cfg, dict) else None
            if f.get("you") == "handle" and v: v = str(v).lstrip("@")
            if v in (None, "", []):
                if not f.get("optional"): miss.append(f["key"])
                v = [] if f["kind"] == "list" else ""
            elif f["kind"] == "picture":
                p = absp(os.path.expanduser(str(v))) if absp else str(v)
                if not os.path.isfile(p): miss.append(f["key"])
                else: pics[f["key"]] = p
                v = "{" + f["key"] + "}"
            vals[f["key"]] = v
        if miss: said.append(f"WARN overlay {k}: the Move '{m['id']}' needs {', '.join(miss)}; left out"); continue
        D = float(o.get("dur") or m["dur"]); when = {q: o[q] for q in WHEN if q in o}; back = m["center"] if m["kind"] == "transition" else 0
        for j, p in enumerate(m["parts"]):
            it = fill(p["item"], dict(vals, dur=D)); s = p["start"]
            if m["dur"] > 0 and D < m["dur"]: s = min(s, max(0, D - 0.05))
            d = p.get("dur"); d = max(0.03, D - s) if d is None else min(d, max(0.03, D - s)); off = round(float(o.get("offset", -m.get("lead", 0) if "on_word" in o else 0)) + s - back, 4)
            it.update(when)
            if "at" in it: it["at"] = max(0.0, round(float(it["at"]) + off, 4))
            else: it["offset"] = off
            if p["list"] != "sounds": it["dur"] = d
            if p["list"] == "overlays":
                if m.get("captions") is False or o.get("captions") is False: it["captions"] = False
                elif m.get("captions") == "above" and o.get("captions") is not True: it["captions"] = "above"
                if "dur" in o: it.pop("said", None)
                if o.get("sfx") is False: it.pop("typing", None); it.pop("click", None)
                it.setdefault("sfx", None)
                if it["type"] == "scene": it["pictures"] = {q: v for q, v in pics.items() if "{" + q + "}" in it["html"]}; it["say"] = o.get("say") or vals.get("text", ""); it["vars"] = {q: vals[q] for q in ("accent", "ink", "font")}
                keep.append(it)
            else:
                if p["list"] == "sounds" and P.get("sfx") is False: continue
                P.setdefault(p["list"], []).append(it)
        said.append(f"overlay {k} move '{m['name']}' ({m['id']}{', their own' if m.get('own') else ''}): {len(m['parts'])} part(s)")
    P["overlays"] = keep
    return said

# ---- the moment somebody liked: a few seconds out of a recording or a link, kept small and silent
SITES = re.compile(r"(^|\.)(youtube\.com|youtu\.be|youtube-nocookie\.com|instagram\.com|tiktok\.com|vimeo\.com|facebook\.com|fb\.watch|x\.com|twitter\.com|linkedin\.com|threads\.(net|com))$")
RECORD = "Play that part, record it with Shift-Command-5, and drop the recording here instead."
class Unread(Bad): """a link that has to be watched in a browser instead"""
def at_of(s):
    """the first time written in a sentence ("at 10 seconds", "0:10") -> seconds, or None"""
    s = str(s or "").lower().strip()
    if re.fullmatch(r"\d{1,4}(\.\d+)?", s): return float(s)       # just "10"
    m = re.search(r"\b(\d{1,2}):(\d\d)(?::(\d\d))?(\.\d+)?", s)
    if m: a, b, c = int(m.group(1)), int(m.group(2)), m.group(3); return (a * 3600 + b * 60 + int(c) if c else a * 60 + b) + float(m.group(4) or 0)
    m = re.search(r"\b(\d{1,3}) ?m(?:in(?:ute)?s?)? ?(\d{1,2}) ?s", s)
    if m: return int(m.group(1)) * 60 + int(m.group(2))
    m = re.search(r"\b(\d{1,4}(?:\.\d+)?)[ -]?(?:s|secs?|seconds?)\b", s); return float(m.group(1)) if m else None

def link_of(s):
    """a link a person pasted -> (the link, the time in it); Bad when it is not one this can use"""
    import urllib.parse as U
    s = str(s or "").strip(); s = s if "://" in s else "https://" + s; u = U.urlparse(s)
    if u.scheme not in ("http", "https") or not SITES.search((u.hostname or "").lower()) or re.search(r"[\s\"'<>\\]", s) or len(s) > 600 or u.username or u.port: raise Bad("That does not look like a link to a video on YouTube, Instagram, TikTok, Facebook, Vimeo, LinkedIn or X.")
    q = U.parse_qs(u.query); w = (q.get("t") or q.get("start") or [""])[0]; m = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s?)?", w)
    at = sum(int(x or 0) * k for x, k in zip(m.groups(), (3600, 60, 1))) if w and m else None
    return U.urlunparse(("https",) + tuple(u)[1:]), at

def grab(src, at, out, before=2.0, after=4.0):
    """a few seconds round one moment of a file or a link, silent, at most 1280 high -> how far into the clip the moment is. Bad says why not."""
    link = "://" in str(src); s0 = max(0.0, (at or 0) - before); n = (min(at, before) + after) if at is not None else 15.0; tmp = out + ".part.mp4"
    def cut(inp, ss, d):
        r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{ss:.3f}", "-t", f"{d:.3f}", "-i", inp, "-an", "-vf", "scale='min(iw,1280)':'min(ih,1280)':force_original_aspect_ratio=decrease:force_divisible_by=2,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-movflags", "+faststart", tmp], capture_output=True, text=True, timeout=300)
        if r.returncode or not os.path.isfile(tmp) or os.path.getsize(tmp) < 2000: raise Bad("There is no picture at that time in the video." if at else "That file could not be read as a video.")
        os.replace(tmp, out)
    if not link: cut(src, s0, n); return min(at, before) if at is not None else None
    exe = None if os.environ.get("SHORTFORM_NO_DOWNLOADER") else shutil.which("yt-dlp")      # the switch is for tests
    if not exe: raise Unread("This Mac cannot read a video from a link by itself. Open it in the person's browser and look at that moment there (reference/moves.md, \"A link\"), or: " + RECORD)
    raw = out + ".raw.mp4"
    try:      # nobody's sign-in is ever used: a video that needs one has to be recorded by the person
        r = subprocess.run([exe, "--ignore-config", "--no-playlist", "--no-warnings", "--no-cookies", "--no-cookies-from-browser", "--download-sections", f"*{s0:.2f}-{s0 + n:.2f}", "--force-keyframes-at-cuts", "-S", "res:1080,ext:mp4", "-f", "bv*/b", "--recode-video", "mp4", "-o", raw, "--", src], capture_output=True, text=True, timeout=240)
    except subprocess.TimeoutExpired: raise Unread("That link took too long to answer. " + RECORD)
    try:
        if r.returncode or not os.path.isfile(raw): raise Unread("That video could not be read from its link: the site may want a sign-in, or it is private. " + RECORD)
        cut(raw, 0, n)
    finally:
        for x in (raw, raw + ".part"):
            if os.path.exists(x): os.remove(x)
    return min(at, before) if at is not None else None

def sheet(clip, out, n=12):
    """frames of a clip side by side, evenly spaced, for looking at -> the times they are at"""
    d = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", clip], capture_output=True, text=True).stdout.strip() or 0)
    if d <= 0: raise Bad("That file could not be read as a video.")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", clip, "-vf", f"fps={n / d:.5f},scale=320:-2,tile=6x{-(-n // 6)}:padding=6", "-frames:v", "1", "-q:v", "3", out], check=True)
    return [round((i + 0.5) * d / n, 2) for i in range(n)]

def stills(imgs, out, crop=None):
    """pictures of the screen, taken while a video was paused at one moment after another, as one sheet. crop = left, top, width, height of the video in them, in % of the picture"""
    if not 1 <= len(imgs) <= 24: raise Bad("Give 1 to 24 pictures.")
    x, y, w, h = crop or (0, 0, 100, 100)
    if min(x, y) < 0 or min(w, h) < 2 or x + w > 100.01 or y + h > 100.01: raise Bad("The crop is left,top,width,height in % of the picture.")
    from PIL import Image
    fr = []
    for p in imgs:
        try: im = Image.open(p).convert("RGB")
        except OSError: raise Bad(f"{p} is not a picture.")
        W, H = im.size; im = im.crop((round(W * x / 100), round(H * y / 100), round(W * (x + w) / 100), round(H * (y + h) / 100))); im.thumbnail((360, 480) if len(imgs) > 1 else (1600, 1200)); fr.append(im)
    n = min(3, len(fr)) if fr[0].width > fr[0].height else min(6, len(fr)); cw, ch = max(i.width for i in fr), max(i.height for i in fr); g = 6
    s = Image.new("RGB", (n * (cw + g) - g, -(-len(fr) // n) * (ch + g) - g))
    for i, im in enumerate(fr): s.paste(im, (i % n * (cw + g), i // n * (ch + g)))
    s.save(out + ".part", "JPEG", quality=85); os.replace(out + ".part", out)

def save(folder, cfg=None, clip=None):
    """a finished Move goes into the person's Library -> its id"""
    m = read(folder); root = home(cfg)
    if not root: raise Bad("The Library's folder is not set.")
    os.makedirs(root, exist_ok=True); base = m["id"]; taken = {x["id"] for x in _folder(SHIPPED, False)} | set(os.listdir(root)); n = 2
    while m["id"] in taken: m["id"] = f"{base[:56]}-{n}"; n += 1
    dst = os.path.join(root, m["id"]); tmp = os.path.join(root, ".new-" + m["id"]); shutil.rmtree(tmp, ignore_errors=True); os.makedirs(tmp)
    m.setdefault("made", __import__("time").strftime("%Y-%m-%d %H:%M"))
    for n in ("preview.mp4", "poster.jpg"):
        if os.path.isfile(os.path.join(folder, n)): shutil.copyfile(os.path.join(folder, n), os.path.join(tmp, n))
    if clip and os.path.isfile(clip): shutil.copyfile(clip, os.path.join(tmp, "source.jpg" if clip.lower().endswith((".jpg", ".jpeg")) else "source.mp4"))
    json.dump({k: v for k, v in m.items() if k not in ("dir", "own")}, open(os.path.join(tmp, "move.json"), "w"), indent=1); os.rename(tmp, dst)
    job = os.path.dirname(os.path.abspath(folder))                # it came from the page's Moves tab: that page is finished with it now
    if os.path.basename(os.path.dirname(job)) == ".learning" and re.fullmatch(r"[0-9a-f]{12}", os.path.basename(job)): shutil.rmtree(job, ignore_errors=True)
    return m["id"]

# ---- the preview: the Move on the sample speaker, small, silent, a few seconds
def preview(folder, cfg=None, big=False):
    m = read(folder); demo = os.path.join(SHIPPED, "_demo"); work = os.path.join(folder, ".preview"); shutil.rmtree(work, ignore_errors=True); os.makedirs(os.path.join(work, "plans")); os.makedirs(os.path.join(work, "work"))
    wide = m.get("shape") == "wide"; W, H = (1280, 720) if wide else (720, 1280)
    D = min(5.1, m["dur"]); trans = m["kind"] == "transition"; lead = 0.7; total = max(2.4, min(5.9, D + lead + 0.6)); cut = max(1.2, m["center"] + 0.6)
    o = {"type": "move", "move": m["id"], **({"dur": D} if D < m["dur"] else {}), **({"cut": 1} if trans else {"at": lead})}
    for f in m["fields"]: o[f["key"]] = os.path.join(demo, "picture.jpg") if f["kind"] == "picture" else f["sample"]
    words = [w for w in re.findall(r"\S+", str(o.get("text") or ""))] if not trans else []; step = min(0.42, max(0.12, (D - 0.6) / max(1, len(words)))) if words else 0
    ws = [{"w": w, "start": round(lead + 0.15 + i * step, 3), "end": round(lead + 0.12 + (i + 1) * step, 3)} for i, w in enumerate(words)] or [{"w": "hello", "start": 0.1, "end": 0.4}]
    json.dump(ws, open(os.path.join(work, "work", "words.json"), "w"))
    segs = [{"in": 6.0 - cut, "out": 6.0}, {"in": 6.1, "out": round(6.1 + max(1.2, D - m["center"] + 0.6), 3)}] if trans else [{"in": 0.0, "out": round(min(total, 5.9), 3)}]      # the sample speaker: one shot for six seconds, then another
    P = {"source": os.path.join(demo, "speaker.mp4"), "person_video": os.path.join(demo, "speaker-cutout.mp4"), "words": "../work/words.json", "output": "../out.mp4", "width": W, "height": H, "focus": 0.5, "segments": segs, "overlays": [o],
         "captions": {"enabled": False}, "face_check": False, "word_check": False, "join_trim": False, "sfx": False, "loudnorm": False, "encoder": "x264", "crf": 20, "_preview_move": folder}
    if os.path.realpath(folder).startswith(os.path.realpath(SHIPPED) + os.sep): P["brand"] = {"font": "Helvetica Neue", "font2": "Helvetica Neue", "color": "#FFC629"}      # a ready-made one is drawn plain: nobody's own font or color goes out with it
    pj = os.path.join(work, "plans", "p.json"); json.dump(P, open(pj, "w"), indent=1)
    r = subprocess.run([sys.executable, os.path.join(HERE, "assemble.py"), pj], capture_output=True, text=True, cwd=folder)
    out = os.path.join(work, "out.mp4"); warn = [l for l in r.stdout.splitlines() if l.startswith("WARN") and "expected" not in l]
    if r.returncode or not os.path.isfile(out): raise Bad("the preview could not be drawn: " + (r.stdout + r.stderr)[-1500:])
    v = os.path.join(folder, "preview.mp4"); s = "640:-2" if wide else "360:-2"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", out, "-an", "-vf", f"scale={s},format=yuv420p", "-c:v", "libx264", "-preset", "slow", "-crf", "27", "-movflags", "+faststart", v], check=True)
    at = (cut if trans else min(lead + D * 0.6, total - 0.2)); subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{at:.3f}", "-i", v, "-frames:v", "1", "-q:v", "4", os.path.join(folder, "poster.jpg")], check=True)
    if big: shutil.copyfile(out, os.path.join(folder, "preview-large.mp4"))
    shutil.rmtree(work, ignore_errors=True)
    return warn

def main(a):
    sys.path.insert(0, HERE)
    try: from skillconfig import CFG as cfg
    except Exception: cfg = {}
    row = lambda m: f"{m['id']:26} {KINDS[m['kind']][:-1] if m['kind'] != 'text' else 'Text':11} {m['name']}: {m['about']}" + (f" They said: \"{m['note']}\"" if m.get("note") else "") + (" [their own]" if m.get("own") else "")
    if a[:1] == ["list"]:
        bad = []
        for m in every(cfg, bad): print(row(m))
        for b in bad: print("cannot be read: " + b)
    elif a[:1] == ["find"] and len(a) > 1:
        hits = find(" ".join(a[1:]), cfg)
        for s, m in hits: print(row(m))
        if not hits: print("Nothing fits that. `list` shows every Move.")
    elif a[:1] == ["show"] and len(a) == 2:
        m = next((x for x in every(cfg) if x["id"] == a[1]), None)
        if not m: sys.exit("There is no Move with that id.")
        print(json.dumps(m, indent=1))
    elif a[:1] == ["check"] and len(a) == 2:
        try: m = read(os.path.abspath(a[1]))
        except (OSError, ValueError) as ex: sys.exit(f"Not a Move that can be drawn: {ex}")
        print(f"good: {m['name']}, {len(m['parts'])} part(s), {m['dur']:g} s, fields: {', '.join(f['key'] for f in m['fields']) or 'none'}")
    elif a[:1] == ["preview"] and len(a) >= 2:
        try: warn = preview(os.path.abspath(a[1]), cfg, "--large" in a)
        except (OSError, ValueError, subprocess.CalledProcessError) as ex: sys.exit(str(ex))
        print("\n".join(warn + [f"preview drawn in {a[1]}"]))
    elif a[:1] == ["clip"] and len(a) == 4:
        try: src = a[1] if os.path.isfile(a[1]) else link_of(a[1])[0]; k = grab(src, at_of(a[2]) if a[2] != "-" else None, os.path.abspath(a[3])); ts = sheet(a[3], os.path.splitext(a[3])[0] + ".jpg")
        except (OSError, ValueError, subprocess.SubprocessError) as ex: sys.exit(str(ex))
        print(f"saved {a[3]}" + (f"; the moment is {k:g} s in" if k is not None else "") + f"; {os.path.splitext(a[3])[0]}.jpg shows it at " + ", ".join(f"{x:g}" for x in ts) + " s")
    elif a[:1] == ["stills"] and len(a) >= 3:
        crop = None; imgs = a[2:]
        if imgs[0] == "--crop": crop = imgs[1] if len(imgs) > 1 else ""; imgs = imgs[2:]
        try: stills(imgs, os.path.abspath(a[1]), tuple(float(v) for v in crop.split(",")) if crop is not None else None)
        except (OSError, ValueError, TypeError) as ex: sys.exit(str(ex))
        print(f"saved {a[1]}, {len(imgs)} picture(s)")
    elif a[:1] == ["save"] and len(a) in (2, 3):
        try: print("saved as " + save(os.path.abspath(a[1]), cfg, a[2] if len(a) == 3 else None))
        except (OSError, ValueError) as ex: sys.exit(str(ex))
    else: sys.exit(__doc__)
if __name__ == "__main__": main(sys.argv[1:])
