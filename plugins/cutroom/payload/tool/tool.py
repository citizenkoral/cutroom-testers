#!/usr/bin/env python3
"""Cutting Room: the second half of setup, check my setup, the page, update.

Runs on the editor's own Python (never the Mac's) and uses the standard library only.
Everything a person can read is one plain sentence; details and tracebacks go to the log.

  tool.py setup-worker        (started by setup.sh, writes its lines to logs/setup.out)
  tool.py check [--full]      test each piece; --full also makes a one-minute test video
  tool.py open [--no-browser] start the page if it is not running, then open it
  tool.py stop                stop the page
  tool.py status              where things stand, in a few lines
"""
import base64, errno, hashlib, json, os, plistlib, re, shutil, socket, subprocess, sys, tempfile, threading, time, traceback
import urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor

TOOL = os.path.dirname(os.path.abspath(__file__)); PAYLOAD = os.path.dirname(TOOL)
PRODUCT = json.load(open(os.path.join(PAYLOAD, "product.json")))
ID, TITLE, VERSION = PRODUCT["id"], PRODUCT["title"], PRODUCT["version"]; ENVP = ID.upper()


def env(name, default=""):
    return os.environ.get(f"{ENVP}_{name}", default)


BASE = os.path.abspath(os.path.expanduser(env("HOME") or f"~/.{ID}"))
BIN = os.path.join(BASE, "bin"); RUNTIME = os.path.join(BASE, "runtime"); MODELS = os.path.join(BASE, "models")
PY = os.path.join(RUNTIME, "python", "bin", "python3"); NODE = os.path.join(RUNTIME, "node", "bin", "node")
PUPPETEER = os.path.join(RUNTIME, "puppeteer")
CACHE = env("CACHE_DIR") or os.path.join(BASE, "cache"); KEEP_CACHE = bool(env("CACHE_DIR"))
LOGS = os.path.join(BASE, "logs"); OUT = os.path.join(LOGS, "setup.out"); LOG = os.path.join(LOGS, "setup.log")
STATE = os.path.join(BASE, "state.json"); APP = os.path.join(BASE, "app"); CURRENT = os.path.join(APP, "current")
CONFIG = os.path.join(BASE, "config.json"); PORTFILE = os.path.join(BASE, "port")
MANIFEST = json.load(open(os.path.join(PAYLOAD, "manifest.json")))
UA = "curl/8 (video-editor-setup)"                      # a generic client name; nothing about the person or the Mac is sent
SYSTEM_CHROME = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                 os.path.expanduser("~/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")]
WORKER = False                                           # True while this is the background half of setup


class Stop(Exception):
    """a plain sentence for the person. permanent: running setup again will not help until something outside changes"""
    def __init__(self, msg, permanent=False):
        super().__init__(msg); self.permanent = permanent


def say(line=""):
    if WORKER:
        with open(OUT, "a") as f: f.write(line + "\n")
    else:
        print(line, flush=True)


def log(*a):
    try:
        os.makedirs(LOGS, exist_ok=True)
        with open(LOG, "a") as f: f.write(time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a) + "\n")
    except OSError: pass


def run(cmd, timeout=600, **kw):
    """a command's (code, output); never raises for a missing program or a timeout"""
    try:
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", timeout=timeout, stdin=subprocess.DEVNULL, **kw)
        return r.returncode, r.stdout or ""
    except FileNotFoundError: return 127, f"not found: {cmd[0]}"
    except PermissionError: return 126, f"cannot be run: {cmd[0]}"
    except subprocess.TimeoutExpired as e: return 124, (e.stdout or "") if isinstance(e.stdout, str) else "timed out"
    except OSError as e: return 125, str(e)


def load_json(path, default=None):
    try:
        with open(path) as f: return json.load(f)
    except (OSError, ValueError): return default


def write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w") as f: json.dump(data, f, indent=1); f.write("\n")
    os.replace(tmp, path)


def write_text(path, text, mode=0o644):
    tmp = path + ".tmp"
    with open(tmp, "w") as f: f.write(text)
    os.chmod(tmp, mode); os.replace(tmp, path)


def free_mb(path=None):
    p = path or BASE
    while p and not os.path.exists(p): p = os.path.dirname(p)
    try: return shutil.disk_usage(p or "/").free // (1024 * 1024)
    except OSError: return None


def mb(n): return max(1, round(n / 1e6))


def nice_gb(mbs): return f"{mbs / 1024:.1f} GB" if mbs >= 1024 else f"{mbs} MB"


def tilde(p):
    h = os.path.expanduser("~")
    return "~" + p[len(h):] if p == h or p.startswith(h + os.sep) else p


def rmtree(p):
    if os.path.islink(p) or os.path.isfile(p):
        try: os.remove(p)
        except OSError: pass
    elif os.path.isdir(p): shutil.rmtree(p, ignore_errors=True)


def full_disk():
    f = free_mb()
    return f is not None and f < 150


SPACE = "The Mac ran out of space. Free up some space (emptying the Trash is a good start)."


def quarantined(path):
    """True when macOS has put its 'downloaded, not checked' mark on the file (it will then refuse to run it, or ask first)"""
    return os.path.exists(path) and run(["/usr/bin/xattr", "-p", "com.apple.quarantine", path], timeout=20)[0] == 0


def blocked_by_macos(name, path, code=None, out=""):
    """one plain sentence when macOS itself is keeping one of the editor's programs from running, else None"""
    if quarantined(path):
        return (f"macOS has marked one of the editor's programs ({name}) as a download it has not checked, so it will not run. Run setup again: it puts a fresh copy in place. "
                "If check still says this afterwards, open System Settings, Privacy & Security, find the line about it near the bottom and choose Allow Anyway.")
    if code in (-9, 137, 126) or "Operation not permitted" in out or "Killed" in out:
        return (f"macOS stopped one of the editor's programs as it started ({name}). Open System Settings, Privacy & Security, look near the bottom for a line about it and choose Allow Anyway, "
                "then check again. If nothing is listed there, run setup again.")
    return None

# ================================================================================================ downloads

def curl_stop(code, what):
    if code in (5, 6, 7): return Stop("This Mac does not seem to be online, or something is blocking downloads. Connect to the internet.")
    if code == 23: return Stop(SPACE)
    if code == 28: return Stop(f"A download stalled ({what}). The connection may be too slow or dropping out right now.")
    if code == 22: return Stop(f"One download address no longer works ({what}). This copy of {TITLE} needs updating; setup cannot finish until then.", permanent=True)
    if code in (35, 51, 58, 59, 60, 77, 83, 90, 91):
        return Stop("A secure connection could not be made. Check that the Mac's date and time are right; a work or school network may also be blocking downloads.")
    return Stop(f"A download failed ({what}, curl code {code}). Check the internet connection.")


def checksum_ok(path, f):
    try:
        if f.get("sha256"):
            h = hashlib.sha256()
        elif f.get("sha512"):
            h = hashlib.sha512()
        else:
            return False
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""): h.update(chunk)
        return h.hexdigest() == f["sha256"] if f.get("sha256") else base64.b64encode(h.digest()).decode() == f["sha512"]
    except OSError:
        return False


def fetch(f, what):
    """the file, downloaded (or picked up half-done) and checked against its pinned checksum -> its path in the cache"""
    os.makedirs(CACHE, exist_ok=True)
    dest = os.path.join(CACHE, f["name"]); part = dest + ".part"
    if os.path.exists(dest):
        if checksum_ok(dest, f): return dest
        os.remove(dest)
    base = ["/usr/bin/curl", "-fL", "-sS", "-A", UA, "--retry", "2", "--retry-delay", "2", "--connect-timeout", "20", "--speed-limit", "2000", "--speed-time", "60"]
    for attempt in (1, 2):
        if os.path.exists(part) and f.get("size") and os.path.getsize(part) >= f["size"]:
            code = 0                                      # all of it is already here from an earlier run
        else:
            code, out = run(base + ["-C", "-", "-o", part, f["url"]], timeout=6 * 3600)
            if code in (33, 36):                          # this server cannot carry on a half-done file: start it again
                rmtree(part); code, out = run(base + ["-o", part, f["url"]], timeout=6 * 3600)
            if code: log("curl", code, f["url"], out.strip()[-300:])
            if code and "returned error: 4" in out: code = 22      # newer curl reports a missing file as 56, older as 22
            if code and "returned error: 5" in out: code = 1000
        if code:
            if code == 23 or full_disk(): raise Stop(SPACE)
            if code == 1000: raise Stop(f"One download server is having trouble right now ({what}). Try again in a little while.")
            raise curl_stop(code, what)
        if checksum_ok(part, f):
            os.replace(part, dest); return dest
        log("checksum mismatch", f["name"], "attempt", attempt); rmtree(part)
    raise Stop(f"A download did not arrive intact ({what}). That is usually a hiccup in the connection.")


def with_progress(f, what, fn):
    """run fn while a second thread says how far a big download has got"""
    if not f.get("size") or f["size"] < 60e6: return fn()
    part = os.path.join(CACHE, f["name"] + ".part"); stop = threading.Event()

    def tick():
        last = -1
        while not stop.wait(20):
            try: got = os.path.getsize(part)
            except OSError: continue
            if got != last and got < f["size"]: say(f"        {mb(got)} of {mb(f['size'])} MB"); last = got
    t = threading.Thread(target=tick, daemon=True); t.start()
    try: return fn()
    finally: stop.set()


def done_with(path):
    if not KEEP_CACHE: rmtree(path)


def unpack(cmd, what):
    code, out = run(cmd, timeout=1800)
    if code:
        log("unpack failed", cmd, out[-600:])
        if full_disk() or "No space left" in out: raise Stop(SPACE)
        raise Stop(f"{what} could not be unpacked.")

# ================================================================================================ setup steps

def state(): return load_json(STATE, {}) or {}


def step_key(step):
    """changes only when what the step installs changes: its files' checksums, its version, the transcriber program itself"""
    pins = [[f["name"], f.get("sha256") or f.get("sha512")] for f in step.get("files", [])] + [step.get("version")]
    if step["kind"] == "whisper": pins.append(MANIFEST["payload_files"].get("vendor/whisper-cli", {}).get("sha256"))
    return hashlib.sha256(json.dumps(pins).encode()).hexdigest()[:16]


def mark(step_id, key, **extra):
    s = state(); s.setdefault("steps", {})[step_id] = key; s.update(extra); write_json(STATE, s)


def step_pylibs(step):
    wheels = []
    for f in step["files"]: wheels.append(with_progress(f, f["title"], lambda f=f: fetch(f, f["title"])))
    code, out = run([PY, "-I", "-m", "pip", "install", "--no-index", "--no-deps", "--disable-pip-version-check", "--no-warn-script-location",
                     "--no-input", "--quiet"] + wheels, timeout=1200)
    if code:
        log("pip failed", out[-1500:])
        if full_disk() or "No space left" in out: raise Stop(SPACE)
        raise Stop("The Python libraries could not be installed.")
    code, out = run([PY, "-I", "-c", "import numpy, PIL, scipy.ndimage, cv2"], timeout=120)
    if code: log("import failed", out[-800:]); raise Stop("The Python libraries were installed but do not load on this Mac.")
    for w in wheels: done_with(w)


def step_node(step):
    f = step["files"][0]; arc = with_progress(f, "Node", lambda: fetch(f, "Node"))
    new = os.path.join(RUNTIME, "node.new"); rmtree(new); os.makedirs(new)
    unpack(["/usr/bin/tar", "-xf", arc, "-C", new, "--strip-components=1"], "Node")
    rmtree(os.path.join(RUNTIME, "node")); os.replace(new, os.path.join(RUNTIME, "node"))
    code, out = run([NODE, "--version"], timeout=60)
    if code: log("node failed", out); raise Stop("Node was unpacked but does not start on this Mac.")
    done_with(arc)


def step_puppeteer(step):
    files = step["files"]
    with ThreadPoolExecutor(max_workers=6) as pool:
        paths = list(pool.map(lambda f: fetch(f, "the Chrome driver"), files))
    new = PUPPETEER + ".new"; rmtree(new); os.makedirs(new)
    for f, arc in zip(files, paths):
        dest = os.path.join(new, f["path"]); os.makedirs(dest, exist_ok=True)
        unpack(["/usr/bin/tar", "-xzf", arc, "-C", dest, "--strip-components=1"], "The Chrome driver")
    shutil.copyfile(os.path.join(PAYLOAD, "kit", "scripts", "package.json"), os.path.join(new, "package.json"))
    rmtree(PUPPETEER); os.replace(new, PUPPETEER)
    code, out = run([NODE, "-e", "require(process.argv[1] + '/node_modules/puppeteer-core')", PUPPETEER], timeout=120)
    if code: log("puppeteer failed", out[-800:]); raise Stop("The Chrome driver was unpacked but does not load.")
    for arc in paths: done_with(arc)


def step_ffmpeg(step):
    os.makedirs(BIN, exist_ok=True)
    for f in step["files"]:
        arc = with_progress(f, f["bin"], lambda f=f: fetch(f, f["bin"]))
        tmp = tempfile.mkdtemp(prefix="unzip-", dir=RUNTIME)
        try:
            unpack(["/usr/bin/unzip", "-o", "-q", arc, "-d", tmp], f["bin"])
            src = next((os.path.join(d, n) for d, _, names in os.walk(tmp) for n in names if n == f["bin"]), None)
            if not src: raise Stop(f"The {f['bin']} download did not contain the program.")
            dst = os.path.join(BIN, f["bin"]); shutil.copyfile(src, dst + ".new"); os.chmod(dst + ".new", 0o755); os.replace(dst + ".new", dst)
        finally:
            rmtree(tmp)
        code, out = run([os.path.join(BIN, f["bin"]), "-version"], timeout=60)
        if code: log(f["bin"], "failed", out[-600:]); raise Stop(f"{f['bin']} was unpacked but does not start on this Mac.")
        done_with(arc)


def step_whisper(step):
    os.makedirs(BIN, exist_ok=True)
    src = os.path.join(PAYLOAD, "vendor", "whisper-cli"); dst = os.path.join(BIN, "whisper-cli")
    if not os.path.exists(src): raise Stop(f"{TITLE}'s own files are incomplete (the transcriber is missing). Reinstall the plugin.", permanent=True)
    shutil.copyfile(src, dst + ".new"); os.chmod(dst + ".new", 0o755); os.replace(dst + ".new", dst)
    code, out = run([dst, "--help"], timeout=60)
    if code: log("whisper failed", code, out[-600:]); raise Stop(blocked_by_macos("the transcriber", dst, code, out) or "The transcriber does not start on this Mac.")


def step_models(step):
    os.makedirs(MODELS, exist_ok=True)
    for f in step["files"]:
        dst = os.path.join(MODELS, f["dest"])
        if os.path.exists(dst) and os.path.getsize(dst) == f["size"]: continue
        arc = with_progress(f, f["title"], lambda f=f: fetch(f, f["title"]))
        if KEEP_CACHE: shutil.copyfile(arc, dst + ".new"); os.replace(dst + ".new", dst)
        else: shutil.move(arc, dst)


def system_chrome():
    if env("NO_SYSTEM_CHROME"): return None
    return next((p for p in SYSTEM_CHROME if os.path.exists(p) and os.access(p, os.X_OK)), None)


def own_chrome():
    root = os.path.join(BASE, "chrome")
    for d, dirs, names in os.walk(root):
        if d.endswith(os.path.join("Contents", "MacOS")):
            for n in names:
                p = os.path.join(d, n)
                if "Chrome" in n and "Helper" not in n and os.access(p, os.X_OK): return p
        if d.count(os.sep) - root.count(os.sep) > 6: dirs[:] = []
    return None


def step_chrome(step):
    """-> (path, own). The Mac's own Google Chrome when there is one; otherwise Google's Chrome for Testing in the private folder"""
    p = system_chrome()
    if p: return p, False
    p = own_chrome()
    if p and state().get("steps", {}).get("chrome") == step_key(step): return p, True
    f = step["files"][0]; arc = with_progress(f, "Chrome", lambda: fetch(f, "Chrome"))
    new = os.path.join(BASE, "chrome.new"); rmtree(new); os.makedirs(new)
    unpack(["/usr/bin/ditto", "-x", "-k", arc, new], "Chrome")
    rmtree(os.path.join(BASE, "chrome")); os.replace(new, os.path.join(BASE, "chrome"))
    p = own_chrome()
    if not p: raise Stop("The Chrome download did not contain the program.")
    code, out = run([p, "--version"], timeout=60)
    if code: log("chrome failed", out[-600:]); raise Stop("Chrome was unpacked but does not start on this Mac.")
    done_with(arc)
    return p, True


def payload_problem():
    """the first of the editor's own files that is missing or changed, or None"""
    for rel, meta in MANIFEST["payload_files"].items():
        p = os.path.join(PAYLOAD, rel)
        if not os.path.exists(p): return rel
        if not checksum_ok(p, {"sha256": meta["sha256"]}): return rel
    return None


def app_name(): return f"{VERSION}-{MANIFEST['payload_sha'][:8]}"


def app_current():
    try: return os.path.basename(os.readlink(CURRENT))
    except OSError: return None


# ------------------------------------------------------------------------------- what the person made or changed
# An update replaces the editor's own files, and removing the editor deletes them. Anything the person (or Claude, for
# them) changed or added in there is copied out first. Their own graphics belong in the My Graphics folder, which sits in
# their Library beside their videos: nothing in this program ever writes over or deletes a file there.
GRAPHICS_NOTE = f"""My Graphics

This folder is yours. {TITLE} never changes or deletes anything in it, and updates leave it alone.

Ask Claude for a graphic of your own (a lesson intro, a chart, a lower third) and ask it to keep it here. Each one gets
its own folder. To use it again, say its name: "open this lesson with my course intro".

A folder called "Saved ..." holds editor files that had been changed on this Mac. An update or a removal put your copies
there first. If you made a graphic that way, ask Claude to turn it into one of your own graphics.
"""


def graphics_home():
    """the person's own graphics folder: in their Library, or in the usual Edits folder when theirs cannot be reached"""
    r = (load_json(CONFIG, {}) or {}).get("review") or {}
    home = os.path.expanduser(str(r.get("home") or "~/Movies/Edits")); lib = os.path.expanduser(str(r.get("library") or os.path.join(home, "Library")))
    err = None
    for d in dict.fromkeys((lib, os.path.expanduser("~/Movies/Edits/Library"))):
        g = os.path.join(d, "My Graphics"); about = os.path.join(g, "About this folder.txt")
        try:
            os.makedirs(g, exist_ok=True)
            if not os.path.exists(about): write_text(about, GRAPHICS_NOTE)
            if os.access(g, os.W_OK): return g
        except OSError as e: err = e
    raise err or PermissionError("My Graphics cannot be written")


def changed_files(folder):
    """files in one installed copy of the editor that are not as they were installed -> [path inside it]"""
    known = (load_json(os.path.join(folder, "manifest.json"), {}) or {}).get("payload_files")
    if not known: return []
    out = []
    for d, ds, fs in os.walk(folder):
        ds[:] = [x for x in ds if x != "__pycache__" and not x.startswith(".") and os.path.relpath(os.path.join(d, x), folder) != os.path.join("kit", "sfx", "bank")]
        for n in fs:
            p = os.path.join(d, n); rel = os.path.relpath(p, folder)
            if rel == "manifest.json" or n.startswith(".") or n.endswith(".pyc") or os.path.islink(p): continue
            if rel not in known or not checksum_ok(p, {"sha256": known[rel]["sha256"]}): out.append(rel)
    return sorted(out)


def keep_changes(folder):
    """copy what the person changed in this installed copy into My Graphics, before the copy goes -> True when it is safe to delete it"""
    if os.path.islink(folder) or not os.path.isdir(folder): return True
    files = []
    try:
        files = changed_files(folder)
        if not files: return True
        g = graphics_home(); base = os.path.join(g, f"Saved {time.strftime('%Y-%m-%d')} from version {os.path.basename(folder).split('-')[0]}"); dest = base; n = 2
        while os.path.exists(dest): dest = f"{base} ({n})"; n += 1
        for rel in files:
            out = os.path.join(dest, rel); os.makedirs(os.path.dirname(out), exist_ok=True); shutil.copyfile(os.path.join(folder, rel), out)
            if os.path.getsize(out) != os.path.getsize(os.path.join(folder, rel)): raise OSError(f"{rel} was not copied whole")
        log("kept", len(files), "changed file(s) in", dest, files[:20])
        say(f"{len(files)} of the editor's own files had been changed or added on this Mac. Your copies are saved in {tilde(dest)}.")
        return True
    except OSError as e:
        log("could not keep changed files", folder, files[:20], e); return False


def install_app():
    bad = payload_problem()
    if bad:
        log("payload problem", bad)
        raise Stop(f"{TITLE}'s own files look incomplete or changed ({bad}). Reinstall the plugin, then run setup again.", permanent=True)
    os.makedirs(APP, exist_ok=True)
    name = app_name(); dst = os.path.join(APP, name); new = dst + ".new"; rmtree(new)
    for rel, meta in MANIFEST["payload_files"].items():
        out = os.path.join(new, rel); os.makedirs(os.path.dirname(out), exist_ok=True)
        shutil.copyfile(os.path.join(PAYLOAD, rel), out); os.chmod(out, meta.get("mode", 0o644))
    for extra in ("manifest.json",):
        shutil.copyfile(os.path.join(PAYLOAD, extra), os.path.join(new, extra))
    if os.path.realpath(PAYLOAD) != os.path.realpath(dst):
        if not keep_changes(dst):
            rmtree(new); raise Stop(f"Some of the editor's files were changed on this Mac, and there was no way to save them in {tilde(os.path.expanduser('~/Movies/Edits/Library'))}. Check that the folder can be written to and that the Mac has free space.")
        rmtree(dst); os.replace(new, dst)
    else:
        rmtree(new)                                       # this IS the installed copy running: nothing to replace
    link = CURRENT + ".new"; rmtree(link); os.symlink(name, link); os.replace(link, CURRENT)


def page_version():
    try: return open(os.path.join(BASE, "page.version")).read().strip()
    except OSError: return ""


def prune_apps():
    """older copies of the editor's files go, except one a running page is still using"""
    keep = {app_current(), "current"}
    port = current_port(); p = ping(port)
    if p and ours(p): keep.add(page_version())
    for other in os.listdir(APP):
        if other in keep: continue
        if other.endswith(".new") or keep_changes(os.path.join(APP, other)): rmtree(os.path.join(APP, other))
        else: say(f"The older copy of the editor's files was left in place, because your changes in it could not be saved: {tilde(os.path.join(APP, other))}")


def refresh_page():
    """after the editor's files were replaced: a running page moves to them now if it is idle -> a sentence to say, or None"""
    port = current_port(); p = ping(port)
    if not (p and ours(p)) or page_version() == app_current(): prune_apps(); return None
    if busy(port): return "An edit is running, so the page stays on the previous version until it finishes. Open the editor again afterwards to switch."
    stop_page(); start_page()
    for _ in range(80):
        p = ping(port)
        if p and ours(p): break
        time.sleep(0.25)
    prune_apps()
    return "The page was restarted on the new version." if p and ours(p) else 'The page was stopped for the update. Say "open the editor" to start it again.'


def default_config(chrome):
    cfg = load_json(os.path.join(PAYLOAD, "kit", "settings.default.json"), {}) or {}
    cfg["chrome"] = chrome
    port = env("PORT")
    if port.isdigit(): cfg.setdefault("review", {})["port"] = int(port)
    return cfg


def write_settings(chrome):
    """config.json (kept if it is there: only missing keys are added and a dead Chrome path is replaced), env.sh, the shims"""
    cur = load_json(CONFIG)
    if not isinstance(cur, dict):
        if os.path.exists(CONFIG): os.replace(CONFIG, CONFIG + ".unreadable")     # never throw the person's file away
        cur = default_config(chrome)
    else:
        d = default_config(chrome)
        for k, v in d.items():
            if k not in cur: cur[k] = v
            elif isinstance(v, dict) and isinstance(cur[k], dict):
                for k2, v2 in v.items(): cur[k].setdefault(k2, v2)
        if not (isinstance(cur.get("chrome"), str) and os.path.exists(os.path.expanduser(cur["chrome"]))): cur["chrome"] = chrome
    write_json(CONFIG, cur)
    os.makedirs(BIN, exist_ok=True); os.makedirs(os.path.join(BASE, "keys"), exist_ok=True)
    write_text(os.path.join(BASE, "env.sh"),
               f"# {TITLE}: puts the editor's own tools first, for the editor's own scripts and for `{ID} run`. Claude's other commands read session.sh instead.\n"
               f'case "$PATH" in "{BIN}:"*) ;; *) PATH="{BIN}:$PATH" ;; esac\nexport PATH\n')
    for name, target in (("python3", os.path.join("..", "runtime", "python", "bin", "python3")), ("node", os.path.join("..", "runtime", "node", "bin", "node"))):
        link = os.path.join(BIN, name); rmtree(link); os.symlink(target, link)
    # one folder per tool, each holding only that tool: lets a session be given exactly the tools this Mac lacks, and no others
    for name in SESSION_TOOLS:
        d = os.path.join(BASE, "only", name); os.makedirs(d, exist_ok=True)
        link = os.path.join(d, name); rmtree(link); os.symlink(os.path.join("..", "..", "bin", name), link)
    rv0 = cur.get("review") or {}
    write_text(os.path.join(BASE, "session.sh"), SESSION_SH.replace("@BASE@", BASE).replace("@EDITS@", os.path.expanduser(str(rv0.get("home") or "~/Movies/Edits"))).replace("@TITLE@", TITLE).replace("@ENVP@", ENVP))
    write_text(os.path.join(BIN, ID), f'#!/bin/sh\n# {TITLE}: the one command that runs the editor on this Mac.\nexec /bin/sh "{CURRENT}/tool/launcher.sh" "$@"\n', 0o755)
    home = os.path.expanduser("~")
    write_text(os.path.join(BIN, f"{ID}-page"),
               "#!/bin/sh\n"
               f"# {TITLE}'s page. macOS starts it (a background item), so it keeps running when Claude is closed.\n"
               f'export HOME="{home}" LANG=en_US.UTF-8 PYTHONUNBUFFERED=1\n'
               f'D="{BASE}"\n'
               'PATH="/usr/bin:/bin:/usr/sbin:/sbin"; . "$D/env.sh"\n'
               f'PORT="$(cat "$D/port" 2>/dev/null)"; [ -n "$PORT" ] || PORT={PRODUCT["port"]}\n'
               'readlink "$D/app/current" > "$D/page.version" 2>/dev/null; echo $$ > "$D/page.pid"\n'
               'cd "$D/app/current/kit/review" || exit 1\n'
               'exec "$D/runtime/python/bin/python3" server.py --no-open --port "$PORT"\n', 0o755)
    write_text(os.path.join(BASE, "READ ME.txt"),
               f"This folder belongs to {TITLE}, the video editor that runs inside Claude.\n\n"
               "It holds the editor's own tools (Python, Node, ffmpeg, the speech model) and your settings (config.json).\n"
               "Your videos are not here: they are in your Edits folder (Movies > Edits unless you changed it).\n\n"
               f"To remove it, ask Claude to remove {TITLE}; that deletes this folder and nothing else of yours.\n")
    rv = cur.get("review") or {}
    write_text(os.path.join(BASE, "edits-home.txt"), os.path.expanduser(str(rv.get("home") or "~/Movies/Edits")) + "\n")


SESSION_TOOLS = ("python3", "node", "ffmpeg", "ffprobe", "whisper-cli")

# Read before each command Claude runs in a session where the plugin is on (the session hook adds one line that reads it).
SESSION_SH = r'''# @TITLE@: read before each command Claude runs, in sessions where the plugin is on.
# It never changes which python3, node or ffmpeg a person's own work gets:
#   - a tool this Mac does NOT have is supplied from the editor's folder (nothing of the person's is replaced). Apple's
#     python3 stand-in, the one that only offers to install the developer tools, counts as not having python3.
#   - a tool this Mac DOES have stays in charge of everything, except commands that touch the editor's own folder or the
#     Edits folder: those get the editor's copy, because the editor's scripts are tested against it.
# A file named no-session-path in the editor's folder switches all of this off. Removing the editor removes this file,
# and the line that reads it then does nothing.
[ -n "${_cr_session:-}" ] && return 0 2>/dev/null
_cr_session=1
_cr_d="@BASE@"; _cr_e="@EDITS@"
[ -f "$_cr_d/no-session-path" ] && return 0 2>/dev/null
for _cr_t in python3 node ffmpeg ffprobe whisper-cli; do
  _cr_p="$(command -v "$_cr_t" 2>/dev/null)"
  case "$_cr_p" in
    "$_cr_d"/*) continue ;;
    /usr/bin/python3) { [ -z "${@ENVP@_TEST_NO_DEVTOOLS:-}" ] && /usr/bin/xcode-select -p >/dev/null 2>&1; } || _cr_p="" ;;
    /*) ;;
    "") ;;
    *) continue ;;
  esac
  if [ -z "$_cr_p" ]; then
    PATH="$_cr_d/only/$_cr_t:$PATH"
  elif [ -n "${ZSH_VERSION:-}${BASH_VERSION:-}" ]; then
    eval "$_cr_t() { case \" \$PWD \$* \" in *\"$_cr_d\"*|*\"$_cr_e\"*) \"$_cr_d/bin/$_cr_t\" \"\$@\" ;; *) command $_cr_t \"\$@\" ;; esac; }" 2>/dev/null
  fi
done
export PATH
unset _cr_t _cr_p
'''

STEP_FN = {"pylibs": step_pylibs, "node": step_node, "puppeteer": step_puppeteer, "ffmpeg": step_ffmpeg, "whisper": step_whisper, "models": step_models}


def step_done(step):
    if state().get("steps", {}).get(step["id"]) != step_key(step): return False
    k = step["kind"]
    if k == "pylibs": return os.path.exists(PY)
    if k == "node": return os.path.exists(NODE)
    if k == "puppeteer": return os.path.isdir(os.path.join(PUPPETEER, "node_modules", "puppeteer-core"))
    if k == "ffmpeg": return all(os.path.exists(os.path.join(BIN, f["bin"])) and not quarantined(os.path.join(BIN, f["bin"])) for f in step["files"])
    if k == "whisper": return os.path.exists(os.path.join(BIN, "whisper-cli")) and not quarantined(os.path.join(BIN, "whisper-cli"))
    if k == "models": return all(os.path.exists(os.path.join(MODELS, f["dest"])) and os.path.getsize(os.path.join(MODELS, f["dest"])) == f["size"] for f in step["files"])
    return False


def left_to_download(step):
    if step["kind"] == "chrome": return 0 if (system_chrome() or own_chrome()) else sum(f.get("size", 0) for f in step["files"])
    if step["kind"] in ("app", "bootstrap", "whisper") or step_done(step): return 0
    total = 0
    for f in step.get("files", []):
        if step["kind"] == "models" and os.path.exists(os.path.join(MODELS, f["dest"])): continue
        have = os.path.join(CACHE, f["name"])
        got = os.path.getsize(have) if os.path.exists(have) else (os.path.getsize(have + ".part") if os.path.exists(have + ".part") else 0)
        total += max(0, f.get("size", 0) - got)
    return total


def clear_leftovers():
    """half-unpacked folders from a step that did not finish: never needed again, and on a full disk they hold the room the status file needs"""
    for d in (RUNTIME, BASE, APP):
        try: names = os.listdir(d)
        except OSError: continue
        for n in names:
            if n.endswith(".new") or n.startswith("unzip-"): rmtree(os.path.join(d, n))


def set_status(path, word):
    try: write_text(path, word + "\n")
    except OSError: pass


def setup_worker():
    global WORKER
    WORKER = True
    os.makedirs(LOGS, exist_ok=True)
    steps = MANIFEST["steps"]; n = len(steps); status = os.path.join(BASE, "setup.status"); pidf = os.path.join(BASE, "setup.pid")
    t0 = time.time()
    try:
        todo = [s for s in steps if s["kind"] != "bootstrap"]
        dl = sum(left_to_download(s) for s in todo)
        pending = [s for s in todo if s["kind"] in ("app",) or (s["kind"] == "chrome" and not (system_chrome() or own_chrome())) or (s["kind"] not in ("chrome", "app") and not step_done(s))]
        need = sum(s.get("disk_mb", 0) for s in pending) + (max([left_to_download(s) for s in todo] + [0]) // 1000000 if not KEEP_CACHE else 0) + 300
        f = free_mb()
        if dl > 5e6:
            say(f"Still to download: about {mb(dl)} MB. Free space needed: about {nice_gb(need)}" + (f"; this Mac has {nice_gb(f)} free." if f is not None else "."))
        if f is not None and f < need and not env("TEST_SKIP_SPACE_CHECK"):
            raise Stop(f"There is not enough free space. Setup needs about {nice_gb(need)} and this Mac has {nice_gb(f)} free. Free up some space (emptying the Trash is a good start).")
        chrome = None
        for i, step in enumerate(steps, 1):
            if step["kind"] == "bootstrap":                                          # done by setup.sh before this program could exist
                fresh = os.path.join(RUNTIME, "python.fresh")
                if os.path.exists(fresh): rmtree(fresh)                              # setup.sh has just said so itself
                else: say(f"Step {i} of {n}: {step['title']} (already here)")
                continue
            size = left_to_download(step); head = f"Step {i} of {n}: {step['title']}"
            if step["kind"] == "chrome":
                p = system_chrome()
                if p:
                    say(f"{head} (using the Google Chrome already on this Mac)"); chrome = p; mark("chrome", "system", chrome={"path": p, "own": False}); continue
                have = own_chrome()
                if have and state().get("steps", {}).get("chrome") == step_key(step):
                    say(f"{head} (already here, the editor's own copy)"); chrome = have; continue
                say(head + (f" ({mb(size)} MB; this Mac has no Google Chrome, so the editor brings its own)" if size else " (the editor's own copy)"))
                chrome, own = step_chrome(step); mark("chrome", step_key(step), chrome={"path": chrome, "own": own}); say("        done"); continue
            if step["kind"] == "app":
                say(head); install_app(); write_settings(chrome or (state().get("chrome") or {}).get("path") or SYSTEM_CHROME[0])
                mark("app", app_name(), app=app_name(), version=VERSION); say("        done")
                note = refresh_page()
                if note: say("        " + note)
                continue
            if step_done(step):
                say(f"{head} (already here)"); continue
            say(head + (f" ({mb(size)} MB)" if size > 2e6 else " (comes inside the plugin, nothing to download)" if step["kind"] == "whisper" else ""))
            STEP_FN[step["kind"]](step); mark(step["id"], step_key(step)); say("        done")
        if not KEEP_CACHE: rmtree(CACHE)
        say("Checking that everything works...")
        problems = check(quiet=True)
        took = time.time() - t0
        log(f"setup finished in {took:.0f} s with {len(problems)} problem(s)")
        if problems:
            for p in problems: say("  " + p)
            say(f"Setup finished, but {len(problems)} thing{'s' if len(problems) != 1 else ''} above still need{'s' if len(problems) == 1 else ''} attention.")
        else:
            say(f"All set. {TITLE} is ready on this Mac.")
            say('Next: say "open the editor" to see your videos.')
        set_status(status, "done")
    except Stop as e:
        clear_leftovers(); log("stopped:", e)
        say(f"Setup stopped: {e}")
        if not e.permanent: say("Nothing is broken. When that is sorted, run setup again: it picks up where it stopped.")
        set_status(status, "stopped")
    except BaseException as e:                              # noqa: a person must never see a traceback
        clear_leftovers(); log("unexpected:", traceback.format_exc())
        try:
            if isinstance(e, OSError) and e.errno == errno.ENOSPC or full_disk():
                say(f"Setup stopped: {SPACE}"); say("Nothing is broken. When that is sorted, run setup again: it picks up where it stopped.")
            else:
                say(f"Setup stopped because of a problem it did not expect. Running setup again is safe and often enough. (Details: {tilde(LOG)})")
        except OSError: pass
        set_status(status, "stopped")
    finally:
        rmtree(pidf)

# ================================================================================================ check my setup

def claude_cli():
    """Claude's own program: the installed command, else the copy the Claude app keeps (the page looks in the same places)"""
    extra = [os.path.expanduser("~/.local/bin"), "/opt/homebrew/bin", "/usr/local/bin"]
    got = shutil.which("claude", path=os.pathsep.join([os.environ.get("PATH", "")] + extra))
    if got: return got
    base = os.path.expanduser("~/Library/Application Support/Claude/claude-code"); found = []
    for d, ds, fs in os.walk(base):
        if d[len(base):].count(os.sep) >= 5: ds[:] = []
        if d.endswith("claude.app/Contents/MacOS") and os.access(os.path.join(d, "claude"), os.X_OK): found.append(os.path.join(d, "claude"))
    return max(found, key=lambda p: [int(x) for x in re.findall(r"\d+", os.path.relpath(p, base).split(os.sep)[0])], default=None)


def claude_signed_in(c):
    code, out = run([c, "auth", "status"], timeout=30)
    try: return json.loads(out[out.index("{"):out.rindex("}") + 1]).get("loggedIn") is not False
    except ValueError: return True


def kit_dir(): return os.path.join(CURRENT, "kit")


def check(quiet=False, full=False):
    """test each piece -> the list of problem sentences (empty = all good). quiet: say nothing, just return them"""
    problems, notes = [], []
    rerun = "Run setup again."

    def ok(text):
        if not quiet: say(f"  ok    {text}")

    def bad(text):
        problems.append(text)
        if not quiet: say(f"  FIX   {text}")

    def note(text):
        notes.append(text)
        if not quiet: say(f"  note  {text}")

    if not quiet: say(f"Checking {TITLE} on this Mac...")
    # the Mac
    code, osv = run(["/usr/bin/sw_vers", "-productVersion"], timeout=20); osv = osv.strip()
    code, arm = run(["/usr/sbin/sysctl", "-n", "hw.optional.arm64"], timeout=20)
    if arm.strip() != "1": bad("This Mac has an Intel chip. The editor needs Apple silicon (M1 or newer).")
    else: ok(f"This Mac: Apple silicon, macOS {osv}")
    # python + libraries
    code, out = run([PY, "-I", "-c", "import numpy, PIL, scipy.ndimage, cv2, sys; print(sys.version.split()[0])"], timeout=120)
    if code: log("check python", out[-600:]); bad(f"Python or one of its libraries does not load. {rerun}")
    else: ok(f"Python {out.strip()} and its libraries")
    # node + driver
    pre = blocked_by_macos("Node", NODE)
    code, out = (1, "") if pre else run([NODE, "-e", "require(process.argv[1] + '/node_modules/puppeteer-core'); console.log(process.version)", PUPPETEER], timeout=120)
    if code: log("check node", out[-600:]); bad(pre or blocked_by_macos("Node", NODE, code, out) or f"Node or the Chrome driver does not load. {rerun}")
    else: ok(f"Node {out.strip().lstrip('v')} and the Chrome driver")
    # chrome really drawing something
    cfg = load_json(CONFIG) if os.path.exists(CONFIG) else None
    chrome = os.path.expanduser((cfg or {}).get("chrome") or "")
    if cfg is None:
        bad(f"The settings file is missing or cannot be read ({tilde(CONFIG)}). {rerun}")
    elif not chrome or not os.path.exists(chrome):
        bad(f"Chrome is not where the editor expects it. {rerun} It will bring its own if the Mac has none.")
    else:
        shot = os.path.join(tempfile.gettempdir(), f"{ID}-check-{os.getpid()}.png")
        code, out = run([NODE, os.path.join(TOOL, "chrome_probe.mjs"), PUPPETEER, chrome, shot], timeout=120)
        good = code == 0 and os.path.exists(shot) and os.path.getsize(shot) > 200
        rmtree(shot)
        if good: ok("Chrome draws captions (" + ("the Google Chrome on this Mac" if not chrome.startswith(BASE) else "the editor's own copy") + ")")
        else: log("check chrome", out[-800:]); bad("Chrome could not draw a test picture. Quit and reopen Google Chrome once, then check again; if that does not help, run setup again.")
    # ffmpeg
    ff, fp = os.path.join(BIN, "ffmpeg"), os.path.join(BIN, "ffprobe")
    pre = blocked_by_macos("ffmpeg", ff) or blocked_by_macos("ffprobe", fp)        # looked for first, so nothing is started that macOS would refuse
    code, out = (1, "") if pre else run([ff, "-hide_banner", "-encoders"], timeout=60)
    missing = [e for e in ("libx264", "h264_videotoolbox", "libvpx-vp9", " aac ") if e not in out]
    code2, out2 = (1, "") if pre else run([fp, "-version"], timeout=60)
    if code or code2:
        log("check ffmpeg", out[-300:], out2[-300:])
        bad(pre or blocked_by_macos("ffmpeg", ff, code, out) or blocked_by_macos("ffprobe", fp, code2, out2) or f"ffmpeg does not start. {rerun}")
    elif missing: bad(f"This ffmpeg lacks something the editor uses ({', '.join(m.strip() for m in missing)}). {rerun}")
    else:
        tmp = os.path.join(tempfile.gettempdir(), f"{ID}-check-{os.getpid()}.mp4")
        code, out = run([os.path.join(BIN, "ffmpeg"), "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30", "-t", "1", "-c:v", "libx264", "-pix_fmt", "yuv420p", tmp], timeout=120)
        good = code == 0 and os.path.exists(tmp) and os.path.getsize(tmp) > 1000; rmtree(tmp)
        if good: ok("ffmpeg " + (out2.split()[2].split("-")[0] if len(out2.split()) > 2 else "") + " makes video")
        else: log("check encode", out[-600:]); bad(f"ffmpeg starts but could not make a one-second test video. {rerun}")
    # whisper + model, on a real spoken sentence
    model = next((s for s in MANIFEST["steps"] if s["kind"] == "models"), {"files": []})
    lost = [f["title"] for f in model["files"] if not (os.path.exists(os.path.join(MODELS, f["dest"])) and os.path.getsize(os.path.join(MODELS, f["dest"])) == f["size"])]
    wp = os.path.join(BIN, "whisper-cli"); pre = blocked_by_macos("the transcriber", wp)
    if lost: bad(f"The speech model is missing or incomplete. {rerun}")
    elif pre: bad(pre)
    else:
        d = tempfile.mkdtemp(prefix=f"{ID}-check-")
        try:
            a = os.path.join(d, "s.aiff"); w = os.path.join(d, "s.wav")
            c1, o1 = run(["/usr/bin/say", "-o", a, "Testing the editor, one two three."], timeout=60)
            c2, o2 = run([os.path.join(BIN, "ffmpeg"), "-y", "-v", "error", "-i", a, "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", w], timeout=60)
            c3, o3 = run([os.path.join(BIN, "whisper-cli"), "-m", os.path.join(MODELS, model["files"][0]["dest"]), "-f", w, "-l", "en", "-nt", "-np"], timeout=300)
            heard = o3.lower()
            if c1 or c2: note("The Mac's own voice could not make a test sentence, so the transcriber was not tried.")
            elif c3 or "test" not in heard: log("check whisper", c3, o3[-800:]); bad(blocked_by_macos("the transcriber", wp, c3, o3) or f"The transcriber did not understand a test sentence. {rerun}")
            else: ok("The transcriber understands speech")
        finally:
            rmtree(d)
    # vision helpers
    lostv, oldv, blockedv = [], [], []
    for b in ("person_mask", "face_rects", "subject_mask"):
        p = os.path.join(kit_dir(), "scripts", b)
        if not (os.path.exists(p) and os.access(p, os.X_OK)): lostv.append(b); continue
        pre = blocked_by_macos(b, p)                      # looked for first, so nothing is started that macOS would refuse
        if pre: blockedv.append(pre); continue
        code, out = run([p], timeout=30)
        if "built for macOS" in out or "dyld" in out: (oldv if b == "subject_mask" else lostv).append(b)
        elif code in (-9, 137, 126): blockedv.append(blocked_by_macos(b, p, code, out))
        elif code in (127, 125): lostv.append(b)
    if blockedv: bad(blockedv[0])
    elif lostv: bad(f"The Apple Vision helpers do not start ({', '.join(lostv)}). {rerun}")
    elif oldv: note("Paper cutouts need macOS 14 or newer, so that one effect is off on this Mac. Everything else works.")
    else: ok("Apple Vision helpers (person masks, face boxes, cutouts)")
    # the editor's own files
    cur = app_current(); changed = None
    if not cur: bad(f"The editor's own files are not in place. {rerun}")
    else:
        for rel, meta in MANIFEST["payload_files"].items():
            p = os.path.join(CURRENT, rel)
            if not os.path.exists(p) or not checksum_ok(p, {"sha256": meta["sha256"]}): changed = rel; break
        if cur != app_name() or changed: bad("The editor's own files are from another version or were changed. Run setup again to refresh them.")
        else: ok(f"The editor's own files (version {VERSION})")
    # settings + edits folder
    if cfg is not None:
        rv = cfg.get("review") or {}; home = os.path.expanduser(str(rv.get("home") or "~/Movies/Edits"))
        parent = home
        while parent and not os.path.exists(parent): parent = os.path.dirname(parent)
        f = free_mb(home)
        if not os.path.isdir(home) and not os.access(parent or "/", os.W_OK): bad(f"The Edits folder ({tilde(home)}) is not there and cannot be made. If it is on an external drive, plug the drive in.")
        elif f is not None and f < 5000: note(f"The Edits folder ({tilde(home)}) has only {nice_gb(f)} free. A long video can need several GB.")
        else: ok(f"Edits folder: {tilde(home)}" + (f" ({nice_gb(f)} free)" if f is not None else "") + ("" if os.path.isdir(home) else ", made the first time the page opens"))
    # the page
    port = current_port(); p = ping(port)
    if p and ours(p): ok(f"The page is running: http://127.0.0.1:{port}/")
    else: note('The page is not running right now. Say "open the editor" to start it.')
    # whose tools a person's other work in Claude gets
    own, supplied = [], []
    for t in SESSION_TOOLS:
        w = shutil.which(t)
        real = bool(w) and not w.startswith(BASE + os.sep) and not os.path.realpath(w).startswith(os.path.realpath(BASE) + os.sep)
        if real and w == "/usr/bin/python3" and (env("TEST_NO_DEVTOOLS") or run(["/usr/bin/xcode-select", "-p"], timeout=20)[0] != 0): real = False
        (own if real else supplied).append(t)
    if os.path.exists(os.path.join(BASE, "no-session-path")): note("The editor's tools are switched off for Claude's other commands (the file no-session-path is there). Editing uses them all the same.")
    elif not own: ok("This Mac has no Python, Node or ffmpeg of its own, so Claude borrows the editor's")
    elif not supplied: ok(f"This Mac's own tools ({', '.join(own)}) stay in charge of your other work in Claude; the editor's copies are used only for editing")
    else: ok(f"This Mac's own tools ({', '.join(own)}) stay in charge of your other work in Claude; the editor lends Claude what the Mac lacks ({', '.join(supplied)})")
    # claude's command line
    c = claude_cli()
    if c and not claude_signed_in(c):
        note("The page is not connected to Claude yet. The first time you press Start the edit or Make the changes, it asks you to sign in once in your browser. After that its buttons start Claude by themselves.")
    elif c:
        code, out = run([c, "--version"], timeout=30)
        ok("The page can start Claude by itself" + (f" ({out.split()[0]})" if code == 0 and out.split() else ""))
    else:
        note("Claude's own program was not found, so the page's Start the edit and Make the changes buttons open the Claude app with the request typed in, and you press Return there. "
             "Opening the Claude app's Code tab once usually puts it in place.")
    if full and not problems:
        say("Making a one-minute test video (a minute or two)...")
        err = smoke()
        if err: bad(err)
        else: ok("A test video was cut, captioned and rendered from start to finish")
    if not quiet:
        say("")
        if problems: say(f"{len(problems)} thing{'s' if len(problems) != 1 else ''} to fix (marked FIX above).")
        else: say("Everything the editor needs is in place." + (" See the notes above." if notes else ""))
    return problems


def smoke(where=None):
    """the kit's own end-to-end test on a made-up clip -> None, or one sentence about what failed"""
    d = where or os.path.join(BASE, "smoke"); rmtree(d) if not where else None
    # no PATH help from here on purpose: the kit's own scripts must find the editor's tools by themselves
    code, out = run(["/bin/bash", os.path.join(kit_dir(), "scripts", "smoke_test.sh"), d], timeout=1800)
    log("smoke test", code, out[-3000:])
    try:
        with open(os.path.join(LOGS, "smoke.log"), "w") as f: f.write(out)
    except OSError: pass
    if code or "SMOKE TEST PASSED" not in out:
        return f"The test video could not be made. The last lines of what happened are in {tilde(os.path.join(LOGS, 'smoke.log'))}."
    return None

# ================================================================================================ the page

def label():
    """the background item's name; anything but letters, digits, dots and dashes would confuse launchctl"""
    return "".join(c if c.isalnum() or c in ".-" else "-" for c in (env("AGENT_LABEL") or PRODUCT["agent_label"]))


def plist_path(): return os.path.join(os.path.expanduser("~/Library/LaunchAgents"), label() + ".plist")


def domain(): return f"gui/{os.getuid()}"


def current_port():
    try: return int(open(PORTFILE).read().strip())
    except (OSError, ValueError): pass
    cfg = load_json(CONFIG, {}) or {}
    try: return int((cfg.get("review") or {}).get("port") or PRODUCT["port"])
    except (TypeError, ValueError): return PRODUCT["port"]


def ping(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=2) as r: return json.load(r)
    except Exception: return None


def ours(p):
    return isinstance(p, dict) and p.get("app") == "shortform-review" and os.path.realpath(str(p.get("skill") or "")).startswith(os.path.realpath(BASE) + os.sep)


def port_free(port):
    s = socket.socket()
    try: s.settimeout(1); return s.connect_ex(("127.0.0.1", port)) != 0
    finally: s.close()


def busy(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/job", timeout=3) as r: j = json.load(r)
        q = j.get("queue")
        return any(isinstance(j.get(k), dict) and j[k].get("state") == "running" for k in ("job", "go")) or bool(isinstance(q, dict) and q.get("waiting"))
    except Exception: return False


def agent_loaded():
    return run(["/bin/launchctl", "print", f"{domain()}/{label()}"], timeout=20)[0] == 0


def stop_page(quiet=True):
    was = False
    if agent_loaded():
        was = True
        run(["/bin/launchctl", "bootout", f"{domain()}/{label()}"], timeout=30)
        if agent_loaded(): run(["/bin/launchctl", "bootout", domain(), plist_path()], timeout=30)
        if agent_loaded(): run(["/bin/launchctl", "remove", label()], timeout=30)
    try:                                                   # whatever started it, the page wrote its own process number
        pid = int(open(os.path.join(BASE, "page.pid")).read().strip()); os.kill(pid, 15); was = True
    except (OSError, ValueError): pass
    rmtree(os.path.join(BASE, "page.pid"))
    port = current_port()
    for _ in range(40):
        if port_free(port): break
        time.sleep(0.25)
    if not quiet: say("The page was stopped." if was else "The page was not running.")
    return was


def start_page():
    """start it under macOS's own launcher (survives Claude closing, comes back after a restart); if that is refused, start it on its own"""
    script = os.path.join(BIN, f"{ID}-page"); os.makedirs(LOGS, exist_ok=True)
    how = None
    if not env("NO_AGENT"):
        pl = plist_path()
        try:
            os.makedirs(os.path.dirname(pl), exist_ok=True)
            data = {"Label": label(), "ProgramArguments": [script], "RunAtLoad": True, "KeepAlive": {"SuccessfulExit": False}, "ThrottleInterval": 10,
                    "ProcessType": "Interactive", "StandardOutPath": os.path.join(LOGS, "page.log"), "StandardErrorPath": os.path.join(LOGS, "page.log")}
            with open(pl + ".tmp", "wb") as f: plistlib.dump(data, f)
            os.replace(pl + ".tmp", pl)
            write_text(os.path.join(BASE, "agent.txt"), f"{label()}\n{pl}\n")
            if agent_loaded(): run(["/bin/launchctl", "bootout", f"{domain()}/{label()}"], timeout=30); time.sleep(0.5)
            code, out = run(["/bin/launchctl", "bootstrap", domain(), pl], timeout=30)
            if code == 0: how = "agent"
            else: log("launchctl bootstrap failed", code, out.strip()); rmtree(pl)
        except OSError as e:
            log("agent not possible", e)
    if not how:
        lf = open(os.path.join(LOGS, "page.log"), "a")
        subprocess.Popen([script], stdin=subprocess.DEVNULL, stdout=lf, stderr=subprocess.STDOUT, start_new_session=True); how = "own"
    return how


def open_page(browser=True):
    if not (os.path.exists(STATE) and app_current() and os.path.exists(PY)):
        raise Stop(f'{TITLE} is not set up on this Mac yet. Say "set up the editor" first.')
    if app_current() != app_name() and os.path.realpath(PAYLOAD) != os.path.realpath(CURRENT):
        if payload_problem() is None:                     # the plugin was updated: refresh the installed copy (no downloads)
            install_app(); write_settings((state().get("chrome") or {}).get("path") or SYSTEM_CHROME[0]); mark("app", app_name(), app=app_name(), version=VERSION)
    port = current_port(); p = ping(port); how = None
    if p and ours(p):
        if page_version() != app_current():
            if busy(port): say("An edit is running, so the page stays on the previous version until it finishes. Open the editor again afterwards to switch.")
            else: stop_page(); p = None
    if not (p and ours(p)):
        if p or not port_free(port):                      # something else has that port: take the next free one
            port = next((q for q in range(port + 1, port + 20) if port_free(q)), None)
            if not port: raise Stop("The page could not find a free port to run on. Restart the Mac and try again.")
            say("The page has a new address, because another program is using the old one. If you kept the editor in your Dock, take that icon out and save the page again: Guide, Keep it in your Dock.")
        write_text(PORTFILE, f"{port}\n")
        how = start_page()
        for _ in range(80):
            p = ping(port)
            if p and ours(p): break
            time.sleep(0.25)
        else:
            tail = ""
            try: tail = open(os.path.join(LOGS, "page.log")).read()[-600:]
            except OSError: pass
            log("page did not start", tail)
            raise Stop(f"The page did not start. Run check to see what is wrong. (Details: {tilde(os.path.join(LOGS, 'page.log'))})")
    prune_apps()
    try: graphics_home()                                   # the person's own graphics folder is there from the first visit
    except OSError as e: log("no My Graphics folder", e)
    url = f"http://127.0.0.1:{port}/"
    link = None
    try:                                                   # a link file in the Edits folder: the way back in without Claude
        cfg = load_json(CONFIG, {}) or {}; home = os.path.expanduser(str((cfg.get("review") or {}).get("home") or "~/Movies/Edits"))
        if not os.path.isdir(home) and home.startswith(os.path.expanduser("~") + os.sep):
            os.makedirs(os.path.join(home, "Inbox"), exist_ok=True)   # inside the home folder it is always safe to make (the page itself never makes a folder on a drive that is not plugged in)
        if os.path.isdir(home):
            link = os.path.join(home, "Open the editor.webloc")
            with open(link, "wb") as f: plistlib.dump({"URL": url}, f)
            write_text(os.path.join(BASE, "outside-files.txt"), link + "\n")
    except OSError: link = None
    if browser: run(["/usr/bin/open", url], timeout=30)
    say(f"The editor is open: {url}" if browser else f"The editor's page is running: {url}")
    if how == "own": say("It will keep running until the Mac restarts. After a restart, open the editor again from Claude.")
    else: say("It keeps running when Claude is closed." + (f' To come back later, open "Open the editor" in {tilde(os.path.dirname(link))}.' if link else f" To come back later, open {url} in your browser."))
    say('To keep it in your Dock like any other app: open the page\'s Guide and choose "Keep it in your Dock".')
    return url


def status():
    s = state(); cur = app_current()
    if not (os.path.exists(STATE) and cur):
        running = os.path.exists(os.path.join(BASE, "setup.pid"))
        say(f"{TITLE} is not set up on this Mac yet" + (" (setup is running now)." if running else ". Say \"set up the editor\" to start.")); return
    say(f"{TITLE} {s.get('version', '?')} is set up in {tilde(BASE)}.")
    if cur != app_name() and os.path.realpath(PAYLOAD) != os.path.realpath(CURRENT): say(f"The plugin is now version {VERSION}; run setup once to bring this Mac up to it.")
    port = current_port(); p = ping(port)
    say(f"The page is running: http://127.0.0.1:{port}/" if p and ours(p) else "The page is not running.")
    ch = (s.get("chrome") or {})
    say("Chrome: " + ("the editor's own copy" if ch.get("own") else "the Google Chrome on this Mac"))
    code, out = run(["/usr/bin/du", "-sh", BASE], timeout=60)
    if code == 0 and out.split(): say(f"Space used: {out.split()[0]}")


def main():
    a = sys.argv[1:]; cmd = a[0] if a else "status"
    if cmd == "setup-worker": return setup_worker()
    try:
        if cmd == "check":
            if not os.path.exists(STATE):
                say(f'{TITLE} is not set up on this Mac yet. Say "set up the editor" first.'); sys.exit(2)
            sys.exit(1 if check(full="--full" in a) else 0)
        elif cmd == "open": open_page(browser="--no-browser" not in a)
        elif cmd == "stop": stop_page(quiet=False)
        elif cmd == "status": status()
        elif cmd == "keep":                                # remove runs this first: 4 = something the person changed could not be saved
            sys.exit(0 if all([keep_changes(os.path.join(APP, n)) for n in sorted(os.listdir(APP)) if n != "current" and not n.endswith(".new")] if os.path.isdir(APP) else []) else 4)
        elif cmd == "smoke":
            err = smoke(a[1] if len(a) > 1 else None); say(err or "The test video was made."); sys.exit(1 if err else 0)
        else:
            say(f"{TITLE}: setup, check, open, stop, status, update, remove."); sys.exit(2)
    except Stop as e:
        say(str(e)); sys.exit(1)
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception:
        log("unexpected:", traceback.format_exc())
        say(f"Something went wrong that {TITLE} did not expect. Details are in {tilde(LOG)}."); sys.exit(1)


if __name__ == "__main__":
    main()
