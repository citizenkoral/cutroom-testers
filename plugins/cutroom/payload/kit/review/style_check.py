#!/usr/bin/env python3
"""style_check.py: does this plan keep to the fonts its video's style allows?

  python3 review/style_check.py <plan.json>              # the style picked for that video (<project>/style.txt)
  python3 review/style_check.py <plan.json> --style <id> # or a style named here

It reads the fonts the plan names, plus the ones config.json would fall back to where the plan names none (brand.font,
captions.font and so on), and compares them with the style's "use only" and "never use" lists in <library>/styles.json.
Exit 0: fine, or nothing to check. Exit 1: at least one font the style rules out. It looks at the plan, not the pixels:
a font set some other way (a hand-made image, a graphic's own HTML) is not seen."""
import json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__)); SKILL = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(SKILL, "scripts"))
try: from skillconfig import CFG
except Exception: CFG = {}

def norm(x): return re.sub(r"[^a-z0-9]+", "", os.path.splitext(os.path.basename(str(x)))[0].lower() if ("/" in str(x) or str(x).lower().endswith((".ttf", ".otf"))) else str(x).lower())
def same(a, b): a, b = norm(a), norm(b); return bool(a and b) and (a == b or a.startswith(b) or b.startswith(a))

def library():
    r = CFG.get("review", {}) if isinstance(CFG, dict) else {}
    p = os.environ.get("SHORTFORM_REVIEW_LIBRARY") or r.get("library") or (os.path.join(r.get("home") or (r.get("roots") or ["."])[0], "Library"))
    return os.path.abspath(os.path.expanduser(p))

def fonts_in(o, path=""):
    """every string under a key with 'font' in its name -> [(where, font)]"""
    out = []
    if isinstance(o, dict):
        for k, v in o.items():
            if str(k).startswith("_"): continue
            here = f"{path}.{k}" if path else str(k)
            if "font" in str(k).lower() and isinstance(v, str) and v.strip() and not re.fullmatch(r"[\d.]+(px|em|%)?", v.strip()): out.append((here, v.strip()))
            else: out += fonts_in(v, here)
    elif isinstance(o, list):
        for i, v in enumerate(o): out += fonts_in(v, f"{path}[{i}]")
    return out

def main():
    args = sys.argv[1:]
    if not args or args[0].startswith("-"): sys.exit(__doc__)
    plan_path = os.path.abspath(args[0]); sid = args[args.index("--style") + 1] if "--style" in args else ""
    try: plan = json.load(open(plan_path))
    except (OSError, ValueError) as ex: sys.exit(f"style_check: cannot read the plan: {ex}")
    if not sid:
        d = os.path.dirname(plan_path)
        for _ in range(5):                                            # the video's own pick, else the one its project follows
            f = os.path.join(d, "style.txt"); pj = os.path.join(d, "project.json")
            if os.path.exists(f): sid = open(f).read().strip(); break
            if os.path.exists(pj):
                try: sid = str(json.load(open(pj)).get("style") or "")
                except (OSError, ValueError, AttributeError): sid = ""
                break
            d = os.path.dirname(d)
    if not sid: print("style_check: no style is picked for this video, so there is nothing to check."); return 0
    try: styles = json.load(open(os.path.join(library(), "styles.json"))).get("styles", [])
    except (OSError, ValueError): styles = []
    st = next((x for x in styles if x.get("id") == sid), None)
    if not st: print(f"style_check: the style \"{sid}\" is not in the library ({library()}), so there is nothing to check."); return 0
    if st.get("look") and plan.get("look") not in (sid, st["look"]):
        print(f"style_check: \"{st.get('name')}\" is drawn in a look of its own, and this plan does not ask for it. Put \"look\": \"{sid}\" at the top of the plan."); return 1
    only, never = st.get("fonts_only") or [], st.get("fonts_never") or []
    if not (only or never): print(f"style_check: \"{st.get('name')}\" has no font rules."); return 0
    named = fonts_in(plan)
    # where the plan names no font, the settings decide: those count too
    fall = []
    for block in ("brand", "captions"):
        for where, font in fonts_in(CFG.get(block, {}) if isinstance(CFG, dict) else {}, block):
            key = where.split(".", 1)[1] if "." in where else where
            mine = plan.get(block) if isinstance(plan.get(block), dict) else {}
            if not (isinstance(mine.get(key), str) and mine.get(key).strip()): fall.append((where, font))
    bad = []
    for where, font in named + fall:
        src = "the plan" if (where, font) in named else "config.json (the plan names no font there, so this one is used: name one in the plan)"
        if any(same(font, n) for n in never): bad.append(f"  {font}  at {where}, from {src}: the style says never to use it")
        elif only and not any(same(font, n) for n in only): bad.append(f"  {font}  at {where}, from {src}: not one of the style's fonts ({', '.join(only)})")
    print(f"style_check: \"{st.get('name')}\"  |  fonts in the plan: {', '.join(sorted({f for _, f in named})) or 'none named'}  |  from the settings: {', '.join(sorted({f for _, f in fall})) or 'none'}")
    if bad:
        print("NOT in the style:"); print("\n".join(bad)); return 1
    print("Fonts are within the style."); return 0

if __name__ == "__main__":
    sys.exit(main())
