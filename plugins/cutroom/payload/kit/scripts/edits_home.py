#!/usr/bin/env python3
"""edits_home.py [--set FOLDER]: the one folder every edit lives in (config.json "review": {"home": ...}).

  python3 scripts/edits_home.py                              show it, make it (and its Inbox) if missing, say how much room it has
  python3 scripts/edits_home.py --set ~/Movies/Edits         on this Mac (the default; iCloud never syncs the Movies folder)
  python3 scripts/edits_home.py --set "/Volumes/My Drive/Edits"   on an external drive (it must be plugged in whenever you edit)

The review page copies dropped footage to <home>/<date>-<name>/raw/ and looks in <home> for finished edits; footage put in
<home>/Inbox/ by hand shows up there too. Python 3.9+ standard library only."""
import json, os, shutil, sys

SCRIPTS = os.path.dirname(os.path.abspath(__file__)); SKILL = os.path.dirname(SCRIPTS)
CONFIG = os.environ.get("SHORTFORM_CONFIG") or os.path.join(SKILL, "config.json")
DEFAULT = "~/Movies/Edits"
LOW_GB = 20          # a 10-minute 4K phone clip is 2 to 4 GB, and an edit needs about three times its footage while it is being made

def tilde(p):
    home = os.path.expanduser("~")
    return "~" + p[len(home):] if p == home or p.startswith(home + os.sep) else p

def load():
    try:
        with open(CONFIG) as f: return json.load(f)
    except OSError: return {}
    except ValueError as e: sys.exit(f"config.json is not valid JSON ({CONFIG}): {e}")

def current(cfg):
    rv = cfg.get("review") or {}
    return rv.get("home") or (rv.get("roots") or [None])[0] or DEFAULT

def risky(path):
    """a plain sentence when the folder sits somewhere that causes trouble, else ''"""
    home = os.path.expanduser("~"); p = os.path.realpath(path)
    if "Mobile Documents" in p or "CloudStorage" in p:
        return "That folder is inside a cloud drive. Cloud drives upload large videos and can swap them for placeholders, which breaks an edit. Pick a folder that is not synced."
    for name in ("Desktop", "Documents"):
        d = os.path.join(home, name)
        if p == d or p.startswith(d + os.sep):
            return f"Heads up: if iCloud's \"Desktop & Documents\" is on, everything in {name} is uploaded and big videos can be swapped for placeholders. Movies is the safer place."
    return ""

def report(path):
    ok = os.path.isdir(path) and os.access(path, os.W_OK)
    if not ok:
        print(f"edits folder: {path}  NOT THERE" + ("" if os.path.isdir(os.path.dirname(path.rstrip('/'))) else "  (is its drive plugged in?)"))
        return False
    free = shutil.disk_usage(path).free / 1e9
    print(f"edits folder: {path}  ({free:.0f} GB free)")
    print(f"  drop footage on the review page, or put it in {os.path.join(path, 'Inbox')}")
    if free < LOW_GB: print(f"  LOW ON ROOM: under {LOW_GB} GB free. One edit of a 10-minute 4K clip needs about 10 GB while it is being made.")
    warn = risky(path)
    if warn: print("  " + warn)
    return True

def make(path):
    parent = os.path.dirname(path.rstrip("/")) or "/"
    if not os.path.isdir(parent):
        sys.exit(f"{parent} is not there. For an external drive, plug it in first; the folder is never made on a drive that is missing.")
    os.makedirs(os.path.join(path, "Inbox"), exist_ok=True)

def main():
    a = sys.argv[1:]; cfg = load()
    if a and a[0] in ("-h", "--help"): print(__doc__); return
    if a and a[0] == "--set":
        if len(a) < 2: sys.exit("give the folder: edits_home.py --set ~/Movies/Edits")
        path = os.path.abspath(os.path.expanduser(a[1]))
        warn = risky(path)
        if warn.startswith("That folder is inside a cloud drive"): sys.exit(warn)
        make(path)
        rv = cfg.setdefault("review", {}); shown = tilde(path)
        rv["home"] = shown
        roots = rv.setdefault("roots", [])
        if not any(os.path.abspath(os.path.expanduser(r)) == path for r in roots): roots.insert(0, shown)
        rv.setdefault("port", 4177)
        tmp = CONFIG + ".tmp"
        with open(tmp, "w") as f: json.dump(cfg, f, indent=2); f.write("\n")
        os.replace(tmp, CONFIG)
        print(f"saved in {CONFIG}. Restart the review page if it is open.")
        sys.exit(0 if report(path) else 1)
    path = os.path.abspath(os.path.expanduser(current(cfg)))
    if os.path.isdir(os.path.dirname(path.rstrip("/")) or "/"):
        try: os.makedirs(os.path.join(path, "Inbox"), exist_ok=True)
        except OSError: pass
    sys.exit(0 if report(path) else 1)

if __name__ == "__main__":
    main()
