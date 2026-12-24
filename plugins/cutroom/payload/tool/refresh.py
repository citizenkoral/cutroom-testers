#!/usr/bin/env python3
"""Cutting Room: the first half of an update. Asks Claude to look for a newer version of this plugin and install it, then hands
over to the newest version's own launcher, which brings this Mac's copy in line.

  refresh.py <payload>      always ends by starting `launcher.sh update --here`, whatever happened before that

Claude keeps a list of versions per address and only looks at that list: without a refresh it calls an old version the latest.
The two commands are Claude's own (plugin marketplace update, plugin update). The Claude app does not put `claude` on the
PATH, but it tells the programs it starts where its copy is (CLAUDE_CODE_EXECPATH)."""
import glob, json, os, re, shutil, subprocess, sys, time

ID, TITLE, ENVP = "cutroom", "Cutting Room", "CUTROOM"
PAYLOAD = os.path.abspath(sys.argv[1]); HOME_DIR = os.environ.get(ENVP + "_HOME") or os.path.expanduser("~/." + ID)
BY_HAND = f"To get it by hand: in the Claude app, open Customize, then Plugins, find {TITLE} there, and press Update."
T0 = time.time()

def say(t): print(t, flush=True)
def log(t):
    try:
        with open(os.path.join(HOME_DIR, "logs", "refresh.log"), "a") as f: f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + t.rstrip() + "\n")
    except OSError: pass
def version(payload):
    try: return json.load(open(os.path.join(payload, "product.json")))["version"]
    except (OSError, ValueError, KeyError): return ""
def num(v): return tuple(int(x) for x in re.findall(r"\d+", v)[:3])

def installed():
    """where Claude keeps this plugin -> (address name, its entry in Claude's list), or None when it did not come from an address"""
    root = os.path.dirname(PAYLOAD); m = re.match(r"(.*/plugins)/cache/([^/]+)/" + re.escape(ID) + r"/[^/]+$", root)
    if not m: return None
    try: rows = json.load(open(m[1] + "/installed_plugins.json"))["plugins"].get(f"{ID}@{m[2]}") or []
    except (OSError, ValueError, KeyError, AttributeError): return None
    if not isinstance(rows, list) or not rows: return None
    here = os.path.realpath(os.getcwd())
    mine = [r for r in rows if os.path.realpath(r.get("installPath", "")) == os.path.realpath(root)]
    near = [r for r in rows if r.get("projectPath") and (here + "/").startswith(os.path.realpath(r["projectPath"]) + "/")]
    return m[2], (near or mine or [r for r in rows if r.get("scope") == "user"] or rows)[0]

def claude():
    """Claude's own program: the one running this session, one on the PATH, or the newest the Claude app keeps"""
    apps = glob.glob(os.path.expanduser("~/Library/Application Support/Claude/claude-code/*/*/claude.app/Contents/MacOS/claude")) \
         + glob.glob(os.path.expanduser("~/Library/Application Support/Claude/claude-code/*/claude.app/Contents/MacOS/claude"))
    apps.sort(key=lambda p: num(p.split("/claude-code/")[1].split("/")[0]), reverse=True)
    for p in [os.environ.get("CLAUDE_CODE_EXECPATH"), shutil.which("claude")] + apps:
        if p and os.path.isfile(p) and os.access(p, os.X_OK) and os.path.basename(p).startswith("claude"): return p

def has_git():
    """Claude fetches the list with git. Apple's stand-in for git opens a "install developer tools" window when there is none: never start it then."""
    g = shutil.which("git")
    if g != "/usr/bin/git": return bool(g)
    return subprocess.run(["/usr/bin/xcode-select", "-p"], stdin=subprocess.DEVNULL, capture_output=True).returncode == 0

def ask(prog, cwd, *a):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")          # never stop to ask for a password
    try: r = subprocess.run([prog, "plugin", *a], stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=100, env=env, cwd=cwd)
    except subprocess.TimeoutExpired: log(f"{' '.join(a)}: no answer in 100 s"); return False
    log(f"{' '.join(a)}: {r.returncode} {(r.stdout + r.stderr)[-1500:]}"); return r.returncode == 0

def news(payload, have):
    """what changed since the version on this Mac, from the new version's own notes"""
    try: text = open(os.path.join(os.path.dirname(payload), "CHANGELOG.md")).read()
    except OSError: return
    parts = [p for p in re.split(r"(?m)^(?=## \d)", text)[1:] if num(have) < num(p.split("(")[0])]
    if have and parts: say(f"\nWhat is new since {have}:\n\n" + "\n".join(p.strip() + "\n" for p in parts))

def look():
    """-> the payload to go on with"""
    got = installed(); was = version(PAYLOAD)
    if not got:
        say(f"This copy of {TITLE} was not installed from an address, so there is nowhere to look for a newer one. A newer version comes the way this one did."); return PAYLOAD
    address, entry = got; prog = claude(); why = ""
    if not prog: why = "Claude's own program was not found on this Mac."
    elif not has_git(): why = "Claude fetches updates with Apple's developer tools, and this Mac does not have them."
    if not why:
        say(f"Looking for a newer version of {TITLE}...")
        scope = entry.get("scope") or "user"; cwd = entry.get("projectPath"); cwd = cwd if cwd and os.path.isdir(cwd) else None
        if not ask(prog, cwd, "marketplace", "update", address): why = "The list of versions could not be refreshed. This Mac may be offline, or something may be blocking github.com."
        elif not ask(prog, cwd, "update", f"{ID}@{address}", "--scope", scope): why = "Claude could not install the newest version."
    now = installed(); p = os.path.join(now[1].get("installPath", ""), "payload") if now else PAYLOAD
    if not os.path.isfile(os.path.join(p, "tool", "launcher.sh")): p = PAYLOAD
    v = version(p)
    if why: say(f"Could not check for a newer version. {why}\n{BY_HAND}\nCarrying on with {v}, the version Claude has now.")
    elif v != was: say(f"Claude now has {TITLE} {v} (this chat started with {was}).")
    else: say(f"{v} is the newest version.")
    return p

go = PAYLOAD
try:
    os.makedirs(os.path.join(HOME_DIR, "logs"), exist_ok=True); go = look()
    try: have = os.readlink(os.path.join(HOME_DIR, "app", "current")).split("/")[-1].split("-")[0]
    except OSError: have = ""
    news(go, have)
except Exception as ex:                                     # whatever goes wrong here must not cost the person the second half
    log(f"stopped: {ex!r}"); say(f"Could not check for a newer version. {BY_HAND}\nCarrying on with the version Claude has now.")
# Claude gives one command ten minutes: what was used here comes off the time setup may watch
os.environ.setdefault(ENVP + "_WAIT", str(max(120, 540 - int(time.time() - T0))))
os.execv("/bin/sh", ["/bin/sh", os.path.join(go, "tool", "launcher.sh"), "update", "--here"])
