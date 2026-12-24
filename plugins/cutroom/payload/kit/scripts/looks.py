#!/usr/bin/env python3
"""looks.py: the ready-made looks (looks/looks.json) and a person's own versions of them.

A look is a set of defaults for everything the kit draws: the paper behind a side panel, its colors and faces, the opening
and closing cards, the captions. A plan names one: "look": "handmade". A person's own look is a style in their Library
(styles.json) that starts from one of these: {"id": "my-course", "look": "handmade", "own": {"accent": "#0A7", ...}};
the plan then names the style's id. Anything the plan itself says still wins.

  python3 scripts/looks.py            lists every look there is, the person's own first
"""
import json, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__)); KIT = os.path.dirname(HERE)
PAPERS = ("kraft", "legal-pad", "black-grid", "blue-graph")
OWN = ("accent", "paper", "title_font", "hand_font", "photo", "course")      # what a person can change on a look
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")

def shipped():
    try:
        with open(os.path.join(KIT, "looks", "looks.json")) as f: return json.load(f)["looks"]
    except (OSError, ValueError, KeyError): return []

def library(cfg=None):
    r = (cfg or {}).get("review") or {}
    p = os.environ.get("SHORTFORM_REVIEW_LIBRARY") or r.get("library") or (os.path.join(r["home"], "Library") if r.get("home") else None)
    return os.path.expanduser(p) if p else None

def styles(cfg=None):
    lib = library(cfg)
    if not lib: return []
    try:
        with open(os.path.join(lib, "styles.json")) as f: return [s for s in json.load(f).get("styles", []) if isinstance(s, dict) and s.get("look")]
    except (OSError, ValueError, AttributeError): return []

def clean_own(o):
    """a person's changes, only the ones that make sense"""
    o = o if isinstance(o, dict) else {}; out = {}
    if HEX.match(str(o.get("accent") or "")): out["accent"] = o["accent"].upper()
    if o.get("paper") in PAPERS: out["paper"] = o["paper"]
    for k, n in (("title_font", 120), ("hand_font", 120), ("photo", 400), ("course", 80)):
        v = re.sub(r"[\x00-\x1f\"\\;{}<>]+", " ", str(o.get(k) or "")).strip()[:n]
        if v: out[k] = v
    return out

def papers(name):
    return [p for p in (os.path.join(KIT, "assets", "paper", f"{name}-{i}.jpg") for i in range(1, 5)) if os.path.exists(p)] if name in PAPERS else []

def dark(hexv):
    r, g, b = (int(hexv[i:i + 2], 16) for i in (1, 3, 5)); return (0.299 * r + 0.587 * g + 0.114 * b) < 140

def fonts(v):
    """a face is a family this Mac has, or a font file -> (family or None, file or None)"""
    p = os.path.expanduser(str(v or ""))
    return (None, p) if re.search(r"\.(ttf|otf|ttc|woff2?)$", p, re.I) else (v or None, None)

PAPER_INK = {"kraft": ("#1B1815", "#3D3226"), "legal-pad": ("#1C2A44", "#3C4A63"), "black-grid": ("#F6F4EE", "#A9ADB2"), "blue-graph": ("#14233B", "#46566F")}

def resolve(name, cfg=None):
    """the look called `name` (a person's own first), as the defaults the renderers take -> dict, or None"""
    if not name: return None
    base = {x["id"]: x for x in shipped()}; mine = next((s for s in styles(cfg) if s.get("id") == name), None)
    L = base.get(mine["look"]) if mine else base.get(name)
    if not L: return None
    own = clean_own(mine.get("own")) if mine else {}
    L = json.loads(json.dumps(L)); swap = own.get("paper") and own["paper"] != L["paper"]
    L.update({k: own[k] for k in ("accent", "paper", "title_font", "hand_font") if k in own})
    a = L["accent"]; fill = lambda v: a if v == "accent" else v
    sp = {k: fill(v) for k, v in L["sidepanel"].items()}; tc = L["titlecards"]; ts = {k: fill(v) for k, v in tc.get("style", {}).items()}
    if swap:                                                            # another paper needs ink that can be read on it
        sp["ink"], sp["soft"] = PAPER_INK[L["paper"]]; sp.pop("ground", None)
        if sp["accent"].upper() in ("#1B1815", "#14110F"): sp["accent"] = sp["ink"]
    if L["id"] == "bold" and "accent" in own and dark(a):               # type stays readable on a dark color of their own
        for d in (sp, ts): d.update(ink="#FFFFFF", soft="#FFFFFF", accent="#FFFFFF")
        ts.update(on_accent=a, mark="#14110F"); sp["strike"] = "#14110F"; sp["note_ink"] = "#14110F"
    ts.setdefault("accent", a)
    tf, tfile = fonts(L["title_font"]); hf, hfile = fonts(L["hand_font"])
    face = {k: v for k, v in (("title_font", tf), ("title_file", tfile), ("hand", hf), ("hand_file", hfile), ("label_font", L["label_font"])) if v}
    sp.update(face, paper=papers(L["paper"])); ts.update(face)
    if "on_accent" not in ts: ts["on_accent"] = "#FFFFFF" if dark(ts["accent"]) else "#151515"
    card = {"look": tc["look"], "style": ts}
    if own.get("photo"): card["photo"] = own["photo"]
    if own.get("course"): card["course"] = own["course"]
    cap = dict(L.get("captions") or {})
    if tf and "title_font" in own: cap["font"] = tf
    return {"id": name, "from": L["id"], "name": (mine or {}).get("name") or L["name"], "accent": a, "sidepanel": sp, "titlecards": card, "captions": cap}

if __name__ == "__main__":
    sys.path.insert(0, HERE)
    try: from skillconfig import CFG
    except Exception: CFG = {}
    for s in styles(CFG): print(f"{s['id']:24} {s.get('name', '')} (the person's own, made from {s['look']})")
    for x in shipped(): print(f"{x['id']:24} {x['name']}: {x['about']} Good for: {x['good_for']}")
