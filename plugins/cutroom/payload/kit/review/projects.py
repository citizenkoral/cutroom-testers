"""Projects: one folder for a whole course, series or campaign, sorted for the person.

    <Edits folder>/<project name>/
        project.json              the project's name, its standing instructions, and what is known about each file
        Videos/<video>/raw/       one folder per recording: each is an edit of its own, exactly like a video dropped alone
        Voice recordings/         sound with talking in it (a separate microphone)
        B-roll/                   picture with no talking in it
        Music/                    sound with no talking in it
        Photos and logos/
        Scripts and documents/

Everything a person has goes in at once; the page works out what each file is. A picture or a document is known by its
kind. A video or a sound file is LISTENED to: about a minute of it is transcribed on this computer, and whether there is
talking in it decides the shelf. A folder that was already named "Music" or "B-roll" decides for the files inside it.
The person can move any file to another shelf, and a file they moved is never moved again by the page.

These are plain folders. A file put in one of them in Finder is picked up, and one left loose in the project's own
folder is sorted like a dropped one. Nothing here is ever deleted: a file taken out goes to the Trash (server.py).
"""
import array, hashlib, json, os, re, shutil, subprocess, tempfile, threading, time

MARK = "project.json"; KIND = "editor-project"
SHELVES = [("videos", "Videos", "Recordings with talking in them. Each one becomes a video of its own."),
           ("voice", "Voice recordings", "Sound from a separate microphone, matched to the video it belongs to."),
           ("broll", "B-roll", "Clips to cut away to, in any video of this project."),
           ("music", "Music", "Tracks to put under the videos of this project."),
           ("photos", "Photos and logos", "Pictures to show in any video of this project."),
           ("docs", "Scripts and documents", "Scripts, outlines and guidelines the editor should read.")]
FOLDER = {s[0]: s[1] for s in SHELVES}
VIDEO = (".mp4", ".mov", ".m4v", ".mxf", ".mts", ".m2ts", ".avi", ".mkv", ".webm")
AUDIO = (".wav", ".mp3", ".m4a", ".aac", ".aif", ".aiff")
IMAGE = (".jpg", ".jpeg", ".png", ".heic", ".heif", ".gif", ".webp", ".tif", ".tiff", ".bmp", ".svg", ".psd", ".ai", ".eps")
DOCS = (".pdf", ".txt", ".md", ".rtf", ".docx", ".srt", ".vtt", ".ttf", ".otf")
TAKES = VIDEO + AUDIO + IMAGE + DOCS
SHORT = 15.0              # a recording shorter than this is probably a test or a false start: it is kept, and not started with the rest
SAMPLE = 60               # seconds listened to
WORDS = 6                 # this many words in the sample is talking; fewer is a cough, a name on a sign read by the model, or nothing
LOCK = threading.RLock()
# what a folder in a dropped folder can be called and still be understood
HINTS = [("music", r"music|songs?|tracks?|soundtrack|score"), ("broll", r"b[-_ ]?rolls?|cutaways?|inserts?|stock"),
         ("voice", r"voice|audio|mics?|microphones?|sound|vo|voice[-_ ]?overs?"), ("photos", r"photos?|pictures?|images?|stills?|logos?|graphics?|art"),
         ("docs", r"scripts?|docs?|documents?|notes|outlines?|brand|guidelines?"), ("videos", r"videos?|footage|raw|recordings?|a[-_ ]?rolls?|lessons?|talking[-_ ]?heads?")]


# ---------------------------------------------------------------- the project's own file
def is_project(d):
    try:
        with open(os.path.join(d, MARK)) as f: j = json.load(f)
        return isinstance(j, dict) and j.get("kind") == KIND
    except (OSError, ValueError): return False

def load(d):
    try:
        with open(os.path.join(d, MARK)) as f: j = json.load(f)
    except (OSError, ValueError): j = {}
    if not isinstance(j, dict): j = {}
    j.setdefault("kind", KIND); j.setdefault("name", os.path.basename(d.rstrip("/")))
    j["files"] = {k: v for k, v in j["files"].items() if isinstance(v, dict)} if isinstance(j.get("files"), dict) else {}
    return j

def save(d, j):
    """whole file or nothing"""
    p = os.path.join(d, MARK); tmp = f"{p}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(tmp, "w") as f: json.dump(j, f, indent=1); f.flush()
    os.replace(tmp, p)

def pid(d): return hashlib.sha1((os.path.realpath(d) + "|project").encode()).hexdigest()[:10]

def line(v, n=200): return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()[:n]

def folder_name(name):
    """the person's own words, made safe for a folder: "Video with Soul: the course" -> "Video with Soul- the course" """
    s = re.sub(r"[\x00-\x1f/:*?\"<>|\\]+", "-", line(name, 80)).strip(" .-")
    return s or "Project"

def create(home, name):
    base = folder_name(name); d, k = os.path.join(home, base), 1
    while os.path.exists(d): k += 1; d = os.path.join(home, f"{base} {k}")
    os.makedirs(d)
    for s in SHELVES: os.makedirs(os.path.join(d, s[1]))
    open(os.path.join(d, ".review-new"), "w").close()                      # made by the page: listed whatever it is called ("homework")
    save(d, {"kind": KIND, "name": line(name, 80) or "Project", "made": time.strftime("%Y-%m-%dT%H:%M:%S"), "brief": "", "style": "", "brand": "", "files": {}})
    return d


# ---------------------------------------------------------------- where a file goes
def kind_of(name):
    ext = os.path.splitext(name)[1].lower()
    return "video" if ext in VIDEO else "audio" if ext in AUDIO else "image" if ext in IMAGE else "doc" if ext in DOCS else None

def hint_of(folder):
    """the shelf a folder's name asks for, or None ("02 - B Roll" -> broll)"""
    for part in reversed([p for p in re.split(r"[/\\]", str(folder or "")) if p.strip()]):
        t = re.sub(r"^[\d\s._-]+", "", part).strip().lower()
        for sid, pat in HINTS:
            if re.fullmatch(pat, t): return sid
    return None

def allowed(name, shelf):
    """can this kind of file sit on that shelf?"""
    k = kind_of(name)
    return {"video": ("videos", "broll"), "audio": ("voice", "music", "videos"), "image": ("photos",), "doc": ("docs",)}.get(k, ()).__contains__(shelf)

def first_shelf(name, hint=None):
    """-> (shelf, decided). A video or sound file with no hint gets a place to wait and is listened to."""
    k = kind_of(name)
    if k == "image": return "photos", True
    if k == "doc": return "docs", True
    if hint and allowed(name, hint): return hint, True
    if k == "audio" and hint == "videos": return "voice", True
    return ("videos" if k == "video" else "music"), False

def stem_slug(name): return re.sub(r"[^A-Za-z0-9_]+", "-", os.path.splitext(os.path.basename(name))[0]).strip("-").lower()[:60] or "video"

def free(d, name):
    root, ext = os.path.splitext(name); p, k = name, 1
    while os.path.lexists(os.path.join(d, p)): k += 1; p = f"{root} {k}{ext}"
    return p

def _put(d, src, name, shelf):
    """move one file onto a shelf -> its key ("Music/song.mp3"; a video's key is its folder, "Videos/lesson-1")"""
    base = os.path.join(d, FOLDER[shelf]); os.makedirs(base, exist_ok=True)
    if shelf == "videos":
        s = stem_slug(name); f, k = s, 1
        while os.path.exists(os.path.join(base, f)): k += 1; f = f"{s}-{k}"
        os.makedirs(os.path.join(base, f, "raw")); open(os.path.join(base, f, ".review-new"), "w").close()
        os.rename(src, os.path.join(base, f, "raw", name))
        return f"{FOLDER[shelf]}/{f}"
    n = free(base, name); os.rename(src, os.path.join(base, n))
    return f"{FOLDER[shelf]}/{n}"

def shelf_of(key): return next((s for s, f in FOLDER.items() if key.startswith(f + "/")), None)

def media_of(d, key):
    """the file a key stands for (a video folder: its first recording), or None; never a path that leaves the project"""
    p = os.path.realpath(os.path.join(d, key))
    if not p.startswith(os.path.realpath(d) + os.sep): return None
    if shelf_of(key) == "videos":
        raw = os.path.join(p, "raw")
        try: names = sorted(x for x in os.listdir(raw) if not x.startswith(".") and kind_of(x) in ("video", "audio"))
        except OSError: return None
        return os.path.join(raw, names[0]) if names else None
    return p if os.path.isfile(p) else None

def started(d, key):
    """has anything been made from this video yet? Its folder then holds work that must stay where it is."""
    f = os.path.join(d, key)
    return shelf_of(key) == "videos" and (any(os.path.isdir(os.path.join(f, x)) for x in ("plans", "out", "work")) or os.path.exists(os.path.join(f, "made.txt")))

def add(d, src, name, hint=None):
    """one new file, already on this drive at src -> its key"""
    if not kind_of(name): raise ValueError(f"{name} is not a kind of file a project takes. It takes video, sound, pictures and documents.")
    shelf, sure = first_shelf(name, hint)
    with LOCK:
        key = _put(d, src, name, shelf); j = load(d)
        j["files"][key] = {"by": "folder" if hint and sure and kind_of(name) in ("video", "audio") else "kind" if sure else "", "name": name}
        save(d, j)
    return key

def move(d, key, shelf, by="you"):
    """put a file on another shelf -> its new key"""
    with LOCK:
        src = media_of(d, key); j = load(d); rec = j["files"].get(key, {})
        if not src: raise ValueError("That file is no longer in the project.")
        if shelf not in FOLDER: raise ValueError("There is no such shelf.")
        if shelf_of(key) == shelf:
            rec["by"] = by; j["files"][key] = rec; save(d, j); return key
        name = os.path.basename(src)
        if not allowed(name, shelf): raise ValueError(f"{name} cannot go in {FOLDER[shelf]}.")
        if started(d, key): raise ValueError("This video already has an edit, so its recording stays where it is.")
        new = _put(d, src, name, shelf)
        if shelf_of(key) == "videos": _drop_folder(os.path.join(d, key))
        j["files"].pop(key, None); rec.update(by=by, name=name); j["files"][new] = rec; save(d, j)
    return new

def _drop_folder(f):
    """the folder a recording has just left: only what the page itself put there goes, and only when nothing else is in it"""
    for x in (".review-new",):
        try: os.remove(os.path.join(f, x))
        except OSError: pass
    for base, dirs, names in os.walk(f, topdown=False):
        for n in names:
            if n.startswith("._") or n == ".DS_Store":
                try: os.remove(os.path.join(base, n))
                except OSError: pass
        try: os.rmdir(base)
        except OSError: pass


# ---------------------------------------------------------------- listening
def _tool(name): return shutil.which(name)

def duration(path):
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path], capture_output=True, text=True, timeout=60)
        return round(float(r.stdout.strip().splitlines()[0]), 2)
    except (OSError, ValueError, IndexError, subprocess.SubprocessError): return 0.0

def clean_words(t):
    """what was said, without the model's own labels for sounds: [Music], (wind blowing), ♪ la la ♪"""
    t = re.sub(r"\[[^\]]*\]|\([^)]*\)|♪[^♪]*♪?|\*[^*]*\*", " ", t)
    return re.sub(r"\s+", " ", t).strip()

def quiet_share(wav):
    """how much of the sound is pauses: people stop for breath, a music track does not -> 0..1, or None"""
    try:
        with open(wav, "rb") as f: f.seek(44); a = array.array("h"); b = f.read(); a.frombytes(b[:len(b) // 2 * 2])
    except (OSError, ValueError): return None
    n = 800; lev = []                                            # 50 ms at 16 kHz
    for i in range(0, len(a) - n, n):
        w = a[i:i + n:8]; lev.append(sum(x * x for x in w) / len(w))
    if len(lev) < 20: return None
    top = sorted(lev)[int(len(lev) * 0.95)]
    return 0.0 if top <= 0 else sum(1 for x in lev if x < top * 0.002) / len(lev)      # 27 dB under the loud parts

def listen(path, model=None, vad=None):
    """-> {"dur", "words", "heard", "sound", "quiet"}; words None when this computer cannot transcribe (nothing is guessed then)"""
    out = {"dur": duration(path), "words": None, "heard": "", "sound": False, "quiet": None}
    tmp = tempfile.mkdtemp(prefix="listen-")
    try:
        starts = [0.0] + ([max(SAMPLE, out["dur"] / 2)] if out["dur"] > SAMPLE * 2 else [])      # a slow start (setting up, walking on) is not a silent video
        for k, at in enumerate(starts):
            wav = os.path.join(tmp, f"s{k}.wav")
            r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{at:g}", "-t", str(SAMPLE), "-i", path, "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", wav],
                               capture_output=True, timeout=300)
            if r.returncode or not os.path.exists(wav) or os.path.getsize(wav) < 16000: out["words"] = out["words"] or 0; continue      # no sound track
            out["sound"] = True
            if out["quiet"] is None: out["quiet"] = quiet_share(wav)
            exe = _tool("whisper-cli")
            if not exe or not model or not os.path.isfile(model): return out
            cmd = [exe, "-m", model, "-f", wav, "-l", "en", "-nt", "-np", "-t", str(max(2, (os.cpu_count() or 4) // 2))]
            if vad and os.path.isfile(vad): cmd += ["--vad", "-vm", vad]
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
            if r.returncode: return out
            said = clean_words(r.stdout); n = len(said.split())
            out["words"] = max(out["words"] or 0, n)
            if n > len(out["heard"].split()): out["heard"] = said[:160]
            if n >= WORDS: break
    except (OSError, subprocess.SubprocessError): pass
    finally: shutil.rmtree(tmp, ignore_errors=True)
    return out

def judge(name, got):
    """what a listened-to file is -> its shelf, or None when that cannot be told"""
    k = kind_of(name); need = min(WORDS, max(2, (got["dur"] or 99) / 3))       # "This is a test" in three seconds is talking too
    if got["words"] is None: return None
    if k == "video": return "videos" if got["words"] >= need else "broll"
    if got["words"] < need: return "music"
    if re.search(r"\b(music|song|track|instrumental|beat|theme)\b", re.sub(r"[_-]+", " ", name.lower())): return "music"
    pace = got["words"] / max(1.0, min(SAMPLE, got["dur"] or SAMPLE)) * 60
    return "voice" if got["quiet"] is None or got["quiet"] >= 0.06 or pace >= 90 else "music"      # a song has words, no breaths, and fewer words than talking (wind or a crowd fills the breaths too)


# ---------------------------------------------------------------- the sorter: one file at a time, in the background
class Sorter:
    def __init__(self, model=None, vad=None, changed=None):
        self.model, self.vad, self.changed = model, vad, changed or (lambda: None)
        self.q, self.now, self.th, self.tried = [], None, None, set()
    def want(self, d, key):
        with LOCK:
            if (d, key) in self.q or self.now == (d, key) or (d, key) in self.tried: return
            self.q.append((d, key))
            if self.th is None or not self.th.is_alive():
                self.th = threading.Thread(target=self._run, daemon=True); self.th.start()
    def left(self, d): return sum(1 for x in self.q if x[0] == d) + (1 if self.now and self.now[0] == d else 0)
    def _run(self):
        while True:
            with LOCK:
                if not self.q: self.th = None; return
                self.now = self.q.pop(0)
            d, key = self.now
            try: self.one(d, key)
            except Exception: self.tried.add((d, key))              # a file that cannot be read stays where it is
            self.now = None; self.changed()
    def one(self, d, key):
        p = media_of(d, key)
        if not p: return
        got = listen(p, self.model, self.vad)
        with LOCK:
            j = load(d); rec = j["files"].setdefault(key, {})
            rec.update(dur=got["dur"], heard=got["heard"], listened=got["words"] is not None); rec.setdefault("name", os.path.basename(p))
            save(d, j)
            if got["words"] is None: self.tried.add((d, key)); return       # no speech model here: not asked again until the page restarts
            to = judge(os.path.basename(p), got)
            if to and not rec.get("by") and to != shelf_of(key) and not started(d, key) and media_of(d, key): move(d, key, to, by="sound")
            elif not rec.get("by"): rec["by"] = "sound"; j["files"][key] = rec; save(d, j)


# ---------------------------------------------------------------- reading a project
SEEN = {}                 # loose files and their size when last looked at: a file still being copied is left alone

def _settled(p):
    try: st = os.stat(p)
    except OSError: return False
    was = SEEN.get(p); SEEN[p] = st.st_size
    return st.st_size > 0 and was == st.st_size and time.time() - st.st_mtime > 3

def tidy(d):
    """pick up what was put in the folders by hand (in Finder) -> how many files were taken in. Files still being copied wait."""
    n = 0
    with LOCK:
        try: loose = [x for x in sorted(os.listdir(d)) if not x.startswith(".") and x != MARK and kind_of(x) and os.path.isfile(os.path.join(d, x))]
        except OSError: return 0
        for x in loose:
            p = os.path.join(d, x)
            if _settled(p):
                try: add(d, p, x); n += 1; SEEN.pop(p, None)
                except (OSError, ValueError): pass
        vd = os.path.join(d, FOLDER["videos"])
        try: loose = [x for x in sorted(os.listdir(vd)) if not x.startswith(".") and os.path.isfile(os.path.join(vd, x)) and kind_of(x) in ("video", "audio")]
        except OSError: loose = []
        try: shells = [x for x in os.listdir(vd) if os.path.isdir(os.path.join(vd, x)) and not x.startswith(".") and not os.path.isdir(os.path.join(vd, x, "raw"))]
        except OSError: shells = []
        for x in shells:                                              # a still being made while its clip moved to another shelf brings the folder back, with only that still in it
            f = os.path.join(vd, x); held = [os.path.relpath(os.path.join(b, n), f) for b, _, ns in os.walk(f) for n in ns if not n.startswith("._") and n != ".DS_Store"]
            if held and all(h.startswith(os.path.join("review", "cache") + os.sep) for h in held): shutil.rmtree(f, ignore_errors=True)
        for x in loose:
            p = os.path.join(vd, x)
            if _settled(p):
                try: add(d, p, x, "videos"); n += 1; SEEN.pop(p, None)
                except (OSError, ValueError): pass
    return n

def natural(s): return [(0, int(x), "") if x.isdigit() else (1, 0, x) for x in re.split(r"(\d+)", s.lower()) if x]

def files(d):
    """every file, by shelf -> {shelf: [records in order]}"""
    j = load(d); out = {s[0]: [] for s in SHELVES}
    for sid, folder, _ in SHELVES:
        base = os.path.join(d, folder)
        if sid == "videos":
            try: keys = [f"{folder}/{x}" for x in os.listdir(base) if not x.startswith(".") and os.path.isdir(os.path.join(base, x))]
            except OSError: keys = []
        else:
            keys = []
            for b, dirs, names in os.walk(base):
                dirs[:] = [x for x in dirs if not x.startswith(".")]
                keys += [f"{folder}/" + os.path.relpath(os.path.join(b, x), base).replace(os.sep, "/") for x in names if not x.startswith(".") and not x.endswith(".part") and kind_of(x)]
        for k in keys:
            p = media_of(d, k)
            if not p: continue
            rec = j["files"].get(k, {}); name = rec.get("name") or os.path.basename(p)
            try: size = os.path.getsize(p)
            except OSError: continue
            out[sid].append({"key": k, "name": name, "path": p, "size": size, "kind": kind_of(p), "title": rec.get("title", ""), "note": rec.get("note", ""), "heard": rec.get("heard", ""),
                             "dur": rec.get("dur", 0), "by": rec.get("by", ""), "listened": bool(rec.get("listened")), "short": bool(0 < (rec.get("dur") or 0) < SHORT)})
        out[sid].sort(key=lambda f: (natural(f["name"]), f["key"]))      # by file name, so giving a video a title never moves it
    return out

def to_hear(d, fs):
    """files nobody has listened to yet (a video always is: its first words tell the person which one it is)"""
    return [f["key"] for f in fs["videos"] + fs["voice"] + fs["broll"] + fs["music"]
            if not f["listened"] and f["kind"] in ("video", "audio") and (not f["by"] or shelf_of(f["key"]) in ("videos", "voice"))]

def prompt(d, folder):
    """what one video's edit is told about the project it belongs to"""
    j = load(d); fs = files(d); me = os.path.realpath(folder); mine = lambda f: os.path.realpath(os.path.join(d, f["key"])) == me
    vids = [f for f in fs["videos"] if not f["short"]]                    # test takes are not counted as lessons
    if not any(mine(f) for f in vids): vids = fs["videos"]
    here = next((i for i, f in enumerate(vids) if mine(f)), None)
    nm = lambda f: f["title"] or f["name"]
    L = [f"This video belongs to my project \"{j['name']}\" ({d})."]
    if here is not None and len(vids) > 1:
        L.append(f"It is video {here + 1} of {len(vids)}" + (f", titled \"{nm(vids[here])}\"" if vids[here]["title"] else "")
                 + (f"; the next one is \"{nm(vids[here + 1])}\"" if here + 1 < len(vids) and vids[here + 1]["title"] else "") + ".")
        L.append("Make it look and sound like the finished ones in the same project: read the newest plan in the Videos folders beside this one before you choose anything, and match its look, captions, sound and cards.")
    if j.get("brief"): L.append(f"For every video in the project: {line(j['brief'], 2000)}")
    some = False
    for sid, what in (("docs", "Read these first when they are about this video"), ("voice", "Sound from a separate microphone; if one was recorded with this video (its length and words match), use it in place of the camera's sound"),
                      ("broll", "B-roll for any video of the project"), ("music", "Music for the project"), ("photos", "Photos and logos")):
        if not fs[sid]: continue
        some = True; rows = [f"\"{f['key']}\"" + (f" ({f['note']})" if f["note"] else "") for f in fs[sid][:40]]
        L.append(f"{what}: " + ", ".join(rows) + (f" and {len(fs[sid]) - 40} more in {FOLDER[sid]}" if len(fs[sid]) > 40 else "") + ".")
    if some: L.append(f"Those are inside {d}. Use them before anything from my library or stock, say in your summary what you used, and never move, rename, change or delete them.")
    return " ".join(L) + " "
