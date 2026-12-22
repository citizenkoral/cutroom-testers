#!/usr/bin/env python3
"""skillconfig.py: the one place user-specific values live (brand font + colour, caption defaults, Chrome path,
whisper model dir, API key files). Values come from <skill>/config.json (SHORTFORM_CONFIG overrides the path),
merged over the built-in defaults below. Plan files override anything from here.

  from skillconfig import CFG, chrome_path, key_file, SKILL_DIR
  python3 skillconfig.py whisper_model_dir      # prints one value (used by transcribe.sh)
  python3 skillconfig.py --check                # prints what will be used and warns about missing pieces"""
import json, os, sys, shutil, platform

SCRIPTS = os.path.dirname(os.path.abspath(__file__)); SKILL_DIR = os.path.dirname(SCRIPTS)
DEFAULTS = {
    "brand": {"font": "Helvetica Neue", "weight": 800, "color": "#FFD700", "cta_font": "Helvetica Neue", "font2": "Helvetica Neue", "font2_weight": 800,
              "card_font": ""},
    "captions": {"font": "Helvetica Neue", "size": 84, "color": "#FFD700", "png": {"weight": 800, "stroke": 0}},
    "chrome": "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "whisper_model_dir": "~/.cutroom/models",
    "whisper_model": "",
    "giphy_key_file": "~/.cutroom/keys/giphy-key",
    "pexels_key_file": "~/.cutroom/keys/pexels-key",
    "puppeteer_root": "~/.cutroom/runtime/puppeteer",
    "earshot_python": "",
}
_HOME = os.path.expanduser("~/.cutroom")
# the editor's own ffmpeg, whisper, Node and Python come first for everything these scripts start
if os.path.isdir(os.path.join(_HOME, "bin")) and not os.environ.get("PATH", "").startswith(os.path.join(_HOME, "bin") + os.pathsep):
    os.environ["PATH"] = os.path.join(_HOME, "bin") + os.pathsep + os.environ.get("PATH", "")
# settings live in the private folder (they survive an update); the file next to the scripts is only the starting point
CONFIG_PATH = os.environ.get("SHORTFORM_CONFIG") or next((p for p in (os.path.join(_HOME, "config.json"), os.path.join(SKILL_DIR, "config.json")) if os.path.exists(p)), os.path.join(SKILL_DIR, "config.json"))

def _merge(base, over):
    out = dict(base)
    for k, v in (over or {}).items():
        out[k] = _merge(base[k], v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
    return out

def load():
    cfg = DEFAULTS
    if os.path.exists(CONFIG_PATH):
        try: cfg = _merge(DEFAULTS, {k: v for k, v in json.load(open(CONFIG_PATH)).items() if not k.startswith("_")})
        except (ValueError, OSError) as e: sys.exit(f"config.json is not valid JSON ({CONFIG_PATH}): {e}")
    for k in ("whisper_model_dir", "whisper_model", "giphy_key_file", "pexels_key_file", "puppeteer_root", "chrome", "earshot_python"):
        if isinstance(cfg.get(k), str): cfg[k] = os.path.expanduser(cfg[k])
    return cfg

CFG = load()

def chrome_path():
    """CHROME_PATH env, else config, else the macOS default"""
    return os.environ.get("CHROME_PATH") or CFG["chrome"]

def key_file(service):
    """path of the API key file for 'giphy' / 'pexels' (env GIPHY_KEY_FILE / PEXELS_KEY_FILE overrides)"""
    return os.environ.get(f"{service.upper()}_KEY_FILE") or CFG[f"{service}_key_file"]

def earshot_python():
    """the python of an earshot venv (EARSHOT_PYTHON env, else config), or None when it is not installed (the bank sounds are optional)"""
    p = os.environ.get("EARSHOT_PYTHON") or CFG.get("earshot_python") or ""
    return p if p and os.path.exists(p) and os.access(p, os.X_OK) else None

def vision_problem():
    """'' when the Apple Vision helpers can run here, else one line saying what is wrong and the fix"""
    if platform.system() != "Darwin":
        return "person masks need macOS (Apple Vision): behind-the-speaker layers, treatments and the framing report cannot run on this OS"
    for b in ("person_mask", "face_rects"):
        p = os.path.join(SCRIPTS, b)
        if not (os.path.exists(p) and os.access(p, os.X_OK)):
            return f"scripts/{b} is missing or not executable: run the editor's setup again"
    return ""

def check(verbose=True):
    """preflight: what will be used and what is missing -> list of problems (empty = ready)"""
    problems = []
    say = print if verbose else (lambda *a, **k: None)
    say(f"config: {CONFIG_PATH if os.path.exists(CONFIG_PATH) else '(none; built-in defaults)'}")
    say(f"brand font {CFG['brand']['font']!r} weight {CFG['brand']['weight']}, colour {CFG['brand']['color']}; captions {CFG['captions']['font']!r} {CFG['captions']['size']}px {CFG['captions']['color']}")
    if platform.system() != "Darwin": problems.append("not macOS: the person masks (Apple Vision) and the hardware encoder need a Mac")
    for tool, how in (("ffmpeg", "run the editor's setup again"), ("ffprobe", "run the editor's setup again"), ("whisper-cli", "run the editor's setup again"), ("node", "run the editor's setup again")):
        say(f"{tool}: {shutil.which(tool) or 'MISSING'}"); 
        if not shutil.which(tool): problems.append(f"{tool} missing: {how}")
    ch = chrome_path(); say(f"chrome: {ch}{'' if os.path.exists(ch) else ' MISSING'}")
    if not os.path.exists(ch): problems.append("Chrome not found: run the editor's setup again (it brings its own when the Mac has none)")
    for b in ("person_mask", "face_rects"):
        p = os.path.join(SCRIPTS, b); ok = os.path.exists(p) and os.access(p, os.X_OK); say(f"{b}: {p if ok else 'MISSING'}")
        if not ok: problems.append(f"scripts/{b} missing: run the editor's setup again")
    md = CFG["whisper_model_dir"]; say(f"whisper models: {md} -> " + ", ".join(sorted(f for f in os.listdir(md) if f.endswith('.bin'))) if os.path.isdir(md) else f"whisper models: {md} MISSING")
    if not (CFG["whisper_model"] and os.path.exists(CFG["whisper_model"])) and not any(os.path.exists(os.path.join(md, f"ggml-{m}.en.bin")) for m in ("small", "medium", "base")):
        problems.append(f"no whisper model in {md}: run the editor's setup again")
    nm = os.path.join(SCRIPTS, "node_modules", "puppeteer-core"); alt = os.path.join(CFG["puppeteer_root"] or "/nonexistent", "node_modules", "puppeteer-core")
    say(f"puppeteer-core: {nm if os.path.isdir(nm) else (alt if os.path.isdir(alt) else 'MISSING')}")
    if not (os.path.isdir(nm) or os.path.isdir(alt)): problems.append("puppeteer-core missing: run the editor's setup again")
    for s in ("giphy", "pexels"): say(f"{s} key: {key_file(s)}{'' if os.path.exists(key_file(s)) else ' (none; optional)'}")
    for t in ("yt-dlp", "higgsfield"): say(f"{t}: {shutil.which(t) or 'not installed (optional)'}")
    say(f"earshot (sound bank + listening QA): {earshot_python() or 'not installed (optional; not part of this package)'}")
    rv = CFG.get("review") or {}; eh = os.path.expanduser(rv.get("home") or (rv.get("roots") or [""])[0] or "")
    if eh: say(f"edits folder (where new edits go): {eh}" + (f", {shutil.disk_usage(eh).free / 1e9:.0f} GB free" if os.path.isdir(eh) else " (not there yet: python3 scripts/edits_home.py makes it; an external drive must be plugged in)"))
    return problems

if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] == "--check":
        probs = check()
        print("\n".join(["", "NOT READY:"] + ["  - " + p for p in probs]) if probs else "\nready")
        sys.exit(1 if probs else 0)
    v = CFG
    for part in a[0].split("."): v = v[part] if isinstance(v, dict) and part in v else sys.exit(f"no config key {a[0]}")
    print(v if not isinstance(v, (dict, list)) else json.dumps(v))
