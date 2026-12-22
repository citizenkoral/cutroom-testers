#!/usr/bin/env python3
"""review/swap.py: change a few spoken words in a kit render, in the speaker's own voice.

A swap replaces a run of words in the camera file's sound. The new words come from, in this order:
  1. lift:  the same words said somewhere else in this recording (same mic, same room), when they exist;
  2. voice: Voicebox (the local voice-cloning app, http://127.0.0.1:17493) says the whole sentence with the new words,
            in a voice cloned from a clean stretch of THIS recording, and the new words are cut out of that take.
The patch goes over the old words at their own time (the picture stays in sync), level-matched, on room tone taken
from the same recording. Nothing leaves the computer and nothing is paid for.

A swap is a folder <review home>/swaps/<id>/ holding meta.json, the patch region (region.wav) and two previews
(preview.wav with the change, original.wav without). A render applies every queued region to a copy of the plan's
sound track and writes, next to the plan's words file: audio.<stem>.wav (plan "audio"), words.<stem>.json (plan
"words", so the captions say the new words) and fresh pause maps (the old ones describe the old sound).

CLI (for Claude, for example a Go run acting on a note that asks for different words):
  swap.py make <plan.json> <src_from> <src_to> "new words" [--mode auto|lift|voice] [--seed N] [--home DIR]
      replaces the words whose start lies in [src_from, src_to) of the camera file; prints the swap folder
  swap.py plan <plan.json> <new-plan.json> <swap-folder> [<swap-folder> ...]
      writes new-plan.json: plan.json with the swaps applied (output named after new-plan.json); render it as usual
Needs ffmpeg, whisper-cli (to find the new words in the Voicebox take), numpy, and Voicebox for the voice mode."""
import difflib, hashlib, json, os, re, shutil, subprocess, sys, tempfile, time, urllib.error, urllib.request, uuid, wave

try:
    import numpy as np
except ImportError:                                      # `python3 -I` hides the user's own packages, where numpy lives on this Mac
    import site
    sys.path.append(site.getusersitepackages())
    import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__)); SKILL = os.path.dirname(HERE); SCRIPTS = os.path.join(SKILL, "scripts")
os.environ["PATH"] = os.pathsep.join([os.path.expanduser("~/.cutroom/bin"), os.environ.get("PATH", ""), "/opt/homebrew/bin", "/usr/local/bin"])
sys.path.insert(0, SCRIPTS)
try:
    from skillconfig import CFG
except Exception:
    CFG = {}
_RC = (CFG.get("review") or {}) if isinstance(CFG, dict) else {}
_VC = _RC.get("voicebox") if isinstance(_RC.get("voicebox"), dict) else {}
VB = str(_VC.get("url", "http://127.0.0.1:17493")).rstrip("/")
VB_ENGINE, VB_SIZE = _VC.get("engine", "qwen"), _VC.get("model_size", "1.7B")
KEEP_HISTORY = bool(_VC.get("keep_history", False))     # False: each take is removed from the Voicebox app's history once copied here
SR = 48000; HOP = 0.005; WIN = 0.02
MAX_SQUEEZE = 1.22                                       # the most a patch is sped up (pitch kept) to fit before the next word
QUIET = 8.0                                              # dB over the room's floor that still counts as quiet


class SwapError(Exception):
    """a problem the person can act on; the message is shown as it is"""


def norm(w): return re.sub(r"[^a-z0-9']+", "", str(w).lower().replace("’", "'"))
def tokens(text): return [t for t in re.split(r"\s+", str(text).strip()) if t]
def now_iso(): return time.strftime("%Y-%m-%dT%H:%M:%S")


# ---------------------------------------------------------------- audio in and out
def audio_info(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=channels,start_time",
                        "-of", "json", path], capture_output=True, text=True)
    st = ((json.loads(r.stdout or "{}").get("streams")) or [{}])[0]
    try: start = float(st.get("start_time") or 0)
    except ValueError: start = 0.0
    return max(1, int(st.get("channels") or 1)), max(0.0, start)

def read(path, t0=None, dur=None, ch=1, sr=SR):
    """float32 samples (n, ch) of path from t0 for dur seconds, at sr"""
    cmd = ["ffmpeg", "-v", "error"]
    if t0 is not None: cmd += ["-ss", f"{max(0.0, t0):.6f}"]
    if dur is not None: cmd += ["-t", f"{max(0.0, dur):.6f}"]
    cmd += ["-i", path, "-vn", "-f", "f32le", "-ac", str(ch), "-ar", str(sr), "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype="<f4").reshape(-1, ch).copy()

def read_full(path, ch):
    """the whole track, starting at the file's time 0 (a track whose sound starts late is padded, so it stays in sync)"""
    x = read(path, ch=ch)
    _, start = audio_info(path)
    if start > 0.0005: x = np.concatenate([np.zeros((int(round(start * SR)), ch), np.float32), x])
    return x

def write_wav(path, x, sr=SR):
    x = np.asarray(x, np.float32)
    if x.ndim == 1: x = x[:, None]
    pcm = (np.clip(x, -1.0, 1.0) * 32767.0).round().astype("<i2")
    tmp = path + ".tmp.wav"
    with wave.open(tmp, "wb") as w:
        w.setnchannels(x.shape[1]); w.setsampwidth(2); w.setframerate(sr); w.writeframes(pcm.tobytes())
    os.replace(tmp, path)

def fit_channels(x, ch):
    if x.shape[1] == ch: return x
    m = x.mean(axis=1, keepdims=True)
    return np.repeat(m, ch, axis=1)

def atempo(x, factor, ch):
    """x played `factor` times faster, pitch kept"""
    with tempfile.TemporaryDirectory() as td:
        a, b = os.path.join(td, "a.wav"), os.path.join(td, "b.wav")
        write_wav(a, x)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", a, "-af", f"atempo={factor:.4f}", b], check=True)
        return read(b, ch=ch)


# ---------------------------------------------------------------- loudness envelope helpers (times in seconds)
def envelope(x):
    """dB of 20 ms windows every 5 ms; frame k covers [k*HOP, k*HOP + WIN)"""
    m = x.mean(axis=1) if x.ndim == 2 else x
    h, w = int(SR * HOP), int(SR * WIN)
    if len(m) < w: return np.array([-120.0])
    n = 1 + (len(m) - w) // h
    c = np.concatenate([[0.0], np.cumsum(m.astype(np.float64) ** 2)])
    idx = np.arange(n) * h
    return 10 * np.log10((c[idx + w] - c[idx]) / w + 1e-12)

def _k(t, t0): return int(round((t - t0) / HOP))
def _t(k, t0): return t0 + k * HOP + WIN / 2

def valley(env, t0, a, b):
    """the middle of the quietest window between a and b (latest one on a tie)"""
    ka, kb = max(0, _k(a, t0)), min(len(env) - 1, _k(b, t0))
    if kb < ka: return (a + b) / 2
    seg = env[ka:kb + 1]
    k = ka + int(len(seg) - 1 - np.argmin(seg[::-1]))
    return _t(k, t0)

def onset_before(env, t0, hi, lo, floor):
    """going back from hi, the first quiet moment: where the sound that is going on at hi starts"""
    kh, kl = min(len(env) - 1, _k(hi, t0)), max(0, _k(lo, t0))
    for k in range(kh, kl - 1, -1):
        if env[k] < floor + QUIET: return _t(k, t0)
    return None

def quiet_after(env, t0, a, b, floor, hold=0.06):
    """the first moment after a where it stays quiet for `hold` seconds (before b)"""
    ka, kb, need = max(0, _k(a, t0)), min(len(env) - 1, _k(b, t0)), max(1, int(hold / HOP))
    run = 0
    for k in range(ka, kb + 1):
        run = run + 1 if env[k] < floor + QUIET else 0
        if run >= need: return _t(k - need + 1, t0)
    return None

def speech_rms(x, floor):
    """loudness of the spoken part only"""
    m = x.mean(axis=1) if x.ndim == 2 else x
    env = envelope(x); h, w = int(SR * HOP), int(SR * WIN)
    loud = [k for k in range(len(env)) if env[k] > floor + 12]
    if not loud: return float(np.sqrt(np.mean(m ** 2) + 1e-12))
    e = np.concatenate([m[k * h:k * h + w] for k in loud])
    return float(np.sqrt(np.mean(e ** 2) + 1e-12))

def fades(x, fin=0.006, fout=0.02):
    x = x.copy(); n = len(x)
    a, b = min(n // 2, int(fin * SR)), min(n // 2, int(fout * SR))
    if a: x[:a] *= np.linspace(0, 1, a)[:, None]
    if b: x[-b:] *= np.linspace(1, 0, b)[:, None]
    return x


# ---------------------------------------------------------------- where words sit in the sound
def word_edges(track, ch, words, j0, j1):
    """(onset of words[j0], end of the sound of words[j1], onset of the next word or None, room floor dB)"""
    s, e = words[j0]["start"], words[j1]["end"]
    prev_end = words[j0 - 1]["end"] if j0 > 0 else None
    nxt = words[j1 + 1]["start"] if j1 + 1 < len(words) else None
    w0 = max(0.0, s - 3.0); W = read(track, w0, (max(e, nxt or e) - w0) + 3.0, ch)
    env = envelope(W); floor = float(np.percentile(env, 10))
    lo = max(s - 0.25, (prev_end - 0.03) if prev_end is not None else s - 0.25)
    a0 = onset_before(env, w0, s + 0.03, lo, floor)
    if a0 is None: a0 = valley(env, w0, lo, s + 0.03)
    lim = (nxt + 0.03) if nxt is not None else e + 0.8
    b0 = quiet_after(env, w0, max(e - 0.05, a0 + 0.05), lim, floor)
    if b0 is None: b0 = valley(env, w0, max(e - 0.05, a0 + 0.05), max(lim, e + 0.06))
    n0 = None
    if nxt is not None:
        n0 = onset_before(env, w0, nxt + 0.03, max(b0, nxt - 0.3), floor)
        if n0 is None: n0 = valley(env, w0, max(b0, nxt - 0.12), nxt + 0.03)
        n0 = max(n0, b0)
    return round(a0, 4), round(b0, 4), (round(n0, 4) if n0 is not None else None), floor

def room_tone(track, ch, near, avoid, length):
    """`length` seconds of this room's own quiet, from the quietest stretch near `near` (never from `avoid`)"""
    w0 = max(0.0, near - 10.0); W = read(track, w0, 20.0, ch)
    env = envelope(W); L = int(0.35 / HOP)
    best, bk = None, 0
    for k in range(0, max(1, len(env) - L)):
        t = _t(k, w0)
        if t < avoid[1] + 0.05 and t + 0.4 > avoid[0] - 0.05: continue
        v = float(np.mean(env[k:k + L]))
        if best is None or v < best: best, bk = v, k
    a = int(bk * HOP * SR); tone = W[a:a + int(0.4 * SR)]
    if len(tone) < int(0.1 * SR): tone = np.zeros((int(0.4 * SR), ch), np.float32)
    n = int(round(length * SR)); xf = int(0.04 * SR); step = max(1, len(tone) - xf)
    out = np.zeros((n + len(tone), ch), np.float32); ramp = np.linspace(0, 1, xf)[:, None]
    pos = 0
    while pos < n:
        piece = tone.copy()
        if pos: piece[:xf] *= ramp
        piece[-xf:] *= ramp[::-1]
        out[pos:pos + len(piece)] += piece; pos += step
    return out[:n]


# ---------------------------------------------------------------- lift: the same words said elsewhere
def find_lift(words, j0, j1, new):
    want = [norm(t) for t in new]; n = len(want)
    if not n or not all(want): return []
    hits = []
    for k in range(len(words) - n + 1):
        if k <= j1 and k + n - 1 >= j0: continue
        if [norm(words[k + i]["w"]) for i in range(n)] != want: continue
        before = words[k]["start"] - words[k - 1]["end"] if k else 1.0
        after = words[k + n]["start"] - words[k + n - 1]["end"] if k + n < len(words) else 1.0
        clean = (before >= 0.05) + (after >= 0.08)
        hits.append((-clean, abs(words[k]["start"] - words[j0]["start"]), k))
    return [k for _, _, k in sorted(hits)]


# ---------------------------------------------------------------- Voicebox
def _req(method, path, body=None, ctype="application/json", timeout=30):
    data = None
    if body is not None: data = body if isinstance(body, bytes) else json.dumps(body).encode()
    rq = urllib.request.Request(VB + path, data=data, method=method)
    if data is not None: rq.add_header("Content-Type", ctype)
    return urllib.request.urlopen(rq, timeout=timeout)

def _json(method, path, body=None, timeout=30):
    with _req(method, path, body, timeout=timeout) as r: return json.loads(r.read() or b"null")

def vb_up():
    try:
        with _req("GET", "/health", timeout=3) as r: return r.status == 200
    except Exception: return False

def vb_ensure(say=print):
    if vb_up(): return
    if sys.platform == "darwin" and os.path.exists("/Applications/Voicebox.app"):
        say("Opening Voicebox")
        subprocess.run(["open", "-g", "-a", "Voicebox"], capture_output=True)
        for _ in range(90):
            time.sleep(1)
            if vb_up(): return
    raise SwapError("Voicebox is not running. Open the Voicebox app, wait until it has started, then try again.")

def _multipart(fields, files):
    b = uuid.uuid4().hex; out = []
    for k, v in fields.items():
        out += [f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n".encode(), str(v).encode(), b"\r\n"]
    for k, (name, data, ct) in files.items():
        out += [f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"; filename=\"{name}\"\r\nContent-Type: {ct}\r\n\r\n".encode(), data, b"\r\n"]
    out.append(f"--{b}--\r\n".encode())
    return b"".join(out), f"multipart/form-data; boundary={b}"

def reference_window(words):
    """the cleanest 8 to 18 s of continuous speech: the voice Voicebox copies"""
    best = None
    for gap, least in ((0.6, 8.0), (0.9, 5.0)):
        for i in range(len(words)):
            j = i
            if words[i].get("swapped"): continue
            while j + 1 < len(words) and not words[j + 1].get("swapped") and words[j + 1]["start"] - words[j]["end"] <= gap \
                    and words[j + 1]["end"] - words[i]["start"] <= 18.0: j += 1
            span = words[j]["end"] - words[i]["start"]
            if span < least: continue
            talk = sum(max(0.0, w["end"] - w["start"]) for w in words[i:j + 1])
            score = talk / span + (0.15 if span >= 12 else 0) + (0.05 if words[i]["start"] > 2 else 0)
            if best is None or score > best[0]: best = (score, i, j)
        if best: break
    if not best: raise SwapError("This video has no stretch of steady talking long enough to copy the voice from.")
    return best[1], best[2]

def voice_profile(track, ch, words, cache_file, label, say=print):
    st = os.stat(track); key = hashlib.sha1(f"{os.path.abspath(track)}|{st.st_size}|{int(st.st_mtime)}".encode()).hexdigest()[:16]
    cache = {}
    try: cache = json.load(open(cache_file))
    except (OSError, ValueError): pass
    pid = cache.get(key)
    if pid:
        try:
            with _req("GET", f"/profiles/{pid}", timeout=10) as r:
                if r.status == 200: return pid
        except urllib.error.HTTPError: pass
    say("Copying your voice from this video (first time only)")
    i, j = reference_window(words)
    t0, t1 = max(0.0, words[i]["start"] - 0.12), words[j]["end"] + 0.2
    ref = read(track, t0, t1 - t0, 1)
    text = " ".join(w["w"] for w in words[i:j + 1])
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "reference.wav"); write_wav(p, fades(ref, 0.01, 0.05)); data = open(p, "rb").read()
    prof = _json("POST", "/profiles", {"name": f"{label} (edit kit)"[:80], "language": "en",
                                       "description": f"Made by the review page from {os.path.basename(track)} at {t0:.1f}-{t1:.1f} s, "
                                                      "to change words in that video. Safe to delete."})
    body, ct = _multipart({"reference_text": text}, {"file": ("reference.wav", data, "audio/wav")})
    with _req("POST", f"/profiles/{prof['id']}/samples", body, ctype=ct, timeout=120) as r: r.read()
    cache[key] = prof["id"]
    os.makedirs(os.path.dirname(cache_file), exist_ok=True)
    json.dump(cache, open(cache_file, "w"), indent=1)
    return prof["id"]

def vb_say(pid, text, seed, say=print):
    """a Voicebox take of `text` (wav bytes)"""
    body = {"profile_id": pid, "text": text, "language": "en", "engine": VB_ENGINE, "model_size": VB_SIZE, "seed": int(seed),
            "normalize": False, "require_downloaded": True}
    try: g = _json("POST", "/generate", body, timeout=60)
    except urllib.error.HTTPError as ex:
        msg = ex.read().decode(errors="replace")[:300]
        if ex.code == 409: raise SwapError(f"Voicebox does not have its {VB_SIZE} voice model downloaded. Download it in the Voicebox app first.")
        raise SwapError(f"Voicebox refused the request ({ex.code}): {msg}")
    gid, state, err, t_end = g["id"], g.get("status"), None, time.time() + 300
    say("Voicebox is speaking the line")
    while state not in ("completed", "failed", "error", "cancelled") and time.time() < t_end:
        try:
            with _req("GET", f"/generate/{gid}/status", timeout=60) as r:
                for line in r:
                    line = line.decode(errors="replace").strip()
                    if not line.startswith("data:"): continue
                    try: ev = json.loads(line[5:].strip())
                    except ValueError: continue
                    state, err = ev.get("status", state), ev.get("error")
                    if state in ("completed", "failed", "error", "cancelled"): break
        except Exception:
            time.sleep(1)
    if state != "completed": raise SwapError(f"Voicebox did not finish the line ({state}{': ' + str(err) if err else ''}).")
    with _req("GET", f"/audio/{gid}", timeout=60) as r: data = r.read()
    if not KEEP_HISTORY:
        try: _req("DELETE", f"/history/{gid}", timeout=10).read()
        except Exception: pass
    return data


# ---------------------------------------------------------------- whisper on a short clip
def whisper_model():
    m = (CFG.get("whisper_model") if isinstance(CFG, dict) else "") or os.environ.get("WHISPER_MODEL") or ""
    if m and os.path.exists(m): return m
    d = os.path.expanduser((CFG.get("whisper_model_dir") if isinstance(CFG, dict) else None) or "~/.whisper")
    for n in ("small", "medium", "base"):
        p = os.path.join(d, f"ggml-{n}.en.bin")
        if os.path.exists(p): return p
    raise SwapError(f"No whisper model in {d} (needed to find the new words in the Voicebox take).")

def heard(x, ch=1):
    """the words whisper hears in x: [{w, start, end}]"""
    if not shutil.which("whisper-cli"): raise SwapError("whisper-cli is missing (brew install whisper-cpp).")
    with tempfile.TemporaryDirectory() as td:
        a = os.path.join(td, "a.wav"); write_wav(a, x)
        b = os.path.join(td, "b.wav")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", a, "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", b], check=True)
        subprocess.run(["whisper-cli", "-m", whisper_model(), "-f", b, "-l", "en", "-ml", "1", "-sow", "-oj", "-of", os.path.join(td, "w")],
                       capture_output=True, check=True)
        subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "normalize_words.py"), os.path.join(td, "w.json"), td], capture_output=True, check=True)
        return json.load(open(os.path.join(td, "words.json")))


# ---------------------------------------------------------------- lining a take up with the original sentence
def _mel_bank(n_fft, sr, n_mels=40, fmin=60.0, fmax=7600.0):
    hz2mel = lambda f: 2595 * np.log10(1 + f / 700.0); mel2hz = lambda m: 700 * (10 ** (m / 2595.0) - 1)
    pts = mel2hz(np.linspace(hz2mel(fmin), hz2mel(fmax), n_mels + 2)); bins = np.floor((n_fft + 1) * pts / sr).astype(int)
    fb = np.zeros((n_mels, n_fft // 2 + 1))
    for i in range(n_mels):
        a, b, c = bins[i], bins[i + 1], bins[i + 2]
        if b > a: fb[i, a:b] = (np.arange(a, b) - a) / (b - a)
        if c > b: fb[i, b:c] = (c - np.arange(b, c)) / (c - b)
    return fb

def mfcc(x, hop=0.01):
    """13 cepstral coefficients every 10 ms (mean removed), enough to line up the same words said twice"""
    m = (x.mean(axis=1) if x.ndim == 2 else x).astype(np.float64)
    m = np.append(m[0], m[1:] - 0.97 * m[:-1])
    h, w, n_fft = int(SR * hop), int(SR * 0.025), 2048
    if len(m) < w: m = np.pad(m, (0, w - len(m)))
    n = 1 + (len(m) - w) // h
    fr = np.stack([m[k * h:k * h + w] for k in range(n)]) * np.hamming(w)
    pw = np.abs(np.fft.rfft(fr, n_fft)) ** 2
    lm = np.log(pw @ _mel_bank(n_fft, SR).T + 1e-10)
    k = np.arange(40); dct = np.cos(np.pi / 40 * (k[None, :] + 0.5) * np.arange(1, 14)[:, None])
    c = lm @ dct.T
    return c - c.mean(axis=0)

def dtw_map(A, B):
    """the cheapest path pairing frames of A with frames of B -> for each A frame, the matching B frame"""
    n, m = len(A), len(B)
    D = np.sqrt(np.maximum(0, (A ** 2).sum(1)[:, None] + (B ** 2).sum(1)[None, :] - 2 * A @ B.T))
    C = np.full((n + 1, m + 1), np.inf); C[0, 0] = 0.0
    for i in range(1, n + 1):
        row, prev = C[i], C[i - 1]
        best = np.minimum(prev[1:], prev[:-1])                 # from above / diagonal
        acc = D[i - 1] + best
        for j in range(1, m + 1):                              # from the left needs the row as it fills
            v = acc[j - 1]; left = row[j - 1] + D[i - 1, j - 1]
            row[j] = v if v < left else left
    i, j, path = n, m, []
    while i > 0 and j > 0:
        path.append((i - 1, j - 1))
        k = int(np.argmin([C[i - 1, j - 1], C[i - 1, j], C[i, j - 1]]))
        if k == 0: i, j = i - 1, j - 1
        elif k == 1: i -= 1
        else: j -= 1
    amap = np.zeros(n)
    for a, b in reversed(path): amap[a] = b
    return amap

def nearest_dip(env, t, reach=0.05):
    """the quietest point within `reach` of t"""
    return valley(env, 0.0, max(0.0, t - reach), t + reach)

# ---------------------------------------------------------------- the patch
def context(words, j0, j1, most=8):
    """the words before and after the change, inside the sentence, so Voicebox says the new words with the right tune"""
    before, k = [], j0 - 1
    while k >= 0 and len(before) < most and not re.search(r"[.?!]$", words[k]["w"]): before.insert(0, words[k]["w"]); k -= 1
    after, k = [], j1 + 1
    while k < len(words) and len(after) < most:
        after.append(words[k]["w"])
        if re.search(r"[.?!]$", words[k]["w"]): break
        k += 1
    return before, after

def cut_from_take(take, gw, nb, nn, exp):
    """(start, end) of the new words inside a Voicebox take, or None when they cannot be told apart"""
    if not gw: return None
    sm = difflib.SequenceMatcher(a=[norm(w) for w in exp], b=[norm(w["w"]) for w in gw], autojunk=False)
    m = {}
    for a, b, size in sm.get_matching_blocks():
        for i in range(size): m[a + i] = b + i
    na = len(exp) - nb - nn
    lb = [m[i] for i in range(nb) if i in m]; fa = [m[i] for i in range(nb + nn, nb + nn + na) if i in m]
    if nb and not lb and not all(i in m for i in range(nb, nb + nn)): return None
    g0 = (max(lb) + 1) if lb else (m[nb] if nb in m else 0)
    g1 = (min(fa) - 1) if fa else (m[nb + nn - 1] if (nb + nn - 1) in m else len(gw) - 1)
    if g1 < g0: return None
    got = [norm(w["w"]) for w in gw[g0:g1 + 1]]; want = [norm(w) for w in exp[nb:nb + nn]]
    fenced = (lb or not nb) and (fa or not na)          # the words around the new ones were found: trust the gap between them
    if not fenced and difflib.SequenceMatcher(a=want, b=got).ratio() < 0.5: return None
    env = envelope(take); floor = float(np.percentile(env, 10)); dur = len(take) / SR
    if g0 > 0:
        c0 = valley(env, 0.0, min(gw[g0 - 1]["end"], gw[g0]["start"]) - 0.06, gw[g0]["start"] + 0.05)
    else:
        c0 = onset_before(env, 0.0, gw[0]["start"] + 0.05, 0.0, floor)
        c0 = max(0.0, (c0 if c0 is not None else gw[0]["start"]) - 0.02)
    if g1 < len(gw) - 1:
        c1 = valley(env, 0.0, gw[g1]["end"] - 0.06, max(gw[g1]["end"], gw[g1 + 1]["start"]) + 0.06)
    else:
        q = quiet_after(env, 0.0, gw[g1]["end"] - 0.06, dur, floor)
        c1 = min(dur, (q if q is not None else dur) + 0.04)
    if c1 - c0 < 0.08: return None
    return c0, c1, [dict(w) for w in gw[g0:g1 + 1]], m

def align_cut(track, words, j0, j1, nb, na, a0, b0, n0, take):
    """(start, end, pace) of the new words inside a Voicebox take of the sentence. The take is lined up with the original
    sentence sound by sound (the words around the change are the same in both), so the original's own edges (the old
    words' onset, the next word's onset) land on the take; each lands on the nearest quiet point."""
    env = envelope(take); floor = float(np.percentile(env, 10)); dur = len(take) / SR
    loud = np.where(env > floor + 14)[0]
    if not len(loud): raise SwapError("Voicebox's take came back silent. Try another take.")
    t_on, t_off = max(0.0, _t(loud[0], 0.0) - 0.06), min(dur, _t(loud[-1], 0.0) + 0.08)
    o0 = (words[j0 - nb]["start"] - 0.08) if nb else a0 - 0.04
    o1 = (words[j1 + na]["end"] + 0.12) if na else b0 + 0.06
    O = read(track, o0, o1 - o0, 1); Tk = take[int(t_on * SR):int(t_off * SR)]
    amap = dtw_map(mfcc(O), mfcc(Tk))
    to_take = lambda t: t_on + amap[int(np.clip(round((t - o0) / 0.01), 0, len(amap) - 1))] * 0.01 + 0.0125
    c0 = nearest_dip(env, to_take(a0), 0.04) if nb else t_on + 0.02
    if na and n0 is not None:
        c1 = nearest_dip(env, to_take(n0), 0.04)
        k, run = min(len(env) - 1, _k(c1, 0.0)), 0              # leave out a pause the take put before the next word
        while k - run > _k(c0, 0.0) and env[k - run] < floor + QUIET: run += 1
        if run * HOP >= 0.08: c1 = _t(k - run, 0.0) + 0.03
    else:
        c1 = t_off
    if c1 - c0 < 0.08: raise SwapError("Could not find the new words in Voicebox's take. Try another take.")
    so = (o1 - o0) - (n0 - a0 if (na and n0 is not None) else b0 - a0)
    sg = (t_off - t_on) - (c1 - c0)
    pace = float(np.clip(so / sg, 0.85, 1.3)) if sg > 0.4 and so > 0.4 else 1.0
    return c0, c1, pace

def spread(new, t0, t1, got=None):
    """caption words for the new text across [t0, t1]: whisper's own times when it heard the same number of words"""
    if got and len(got) == len(new):
        return [{"w": w, "start": round(g["start"], 3), "end": round(max(g["end"], g["start"] + 0.05), 3)} for w, g in zip(new, got)]
    total = sum(max(2, len(w)) for w in new); out, t = [], t0
    for w in new:
        d = (t1 - t0) * max(2, len(w)) / total
        out.append({"w": w, "start": round(t, 3), "end": round(t + d, 3)}); t += d
    return out

def make(track, words, j0, j1, new_text, home, label="video", mode="auto", seed=None, say=print, voice_from=None):
    one_take = seed is not None                      # an explicit take number: just that one (the page's "Try another take")
    """make the patch that says `new_text` instead of words[j0..j1] of `track` -> meta (also saved in the swap folder)"""
    new = tokens(new_text)
    if not new: raise SwapError("Type the words to say instead.")
    if not (0 <= j0 <= j1 < len(words)): raise SwapError("Those words were not found in this video's transcript.")
    if j1 - j0 > 25 or len(new) > 25: raise SwapError("That is more than a couple of words. For a longer change, leave a note.")
    old = [w["w"] for w in words[j0:j1 + 1]]
    trail = re.search(r"[.,?!;:]+$", old[-1])
    if trail and not re.search(r"[.,?!;:]$", new[-1]): new[-1] += trail.group(0)
    ch, _ = audio_info(track)
    a0, b0, n0, floor = word_edges(track, ch, words, j0, j1)
    prev_end = None
    if j0 > 0:
        pa, pb, _, _ = word_edges(track, ch, words, j0 - 1, j0 - 1); prev_end = pb
    seed = int(seed if seed is not None else 1)
    sid = time.strftime("%y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
    folder = os.path.join(home, "swaps", sid); os.makedirs(folder, exist_ok=True)
    meta = {"id": sid, "made": now_iso(), "track": os.path.abspath(track), "track_sig": [os.path.getsize(track), int(os.path.getmtime(track))],
            "j0": j0, "j1": j1, "old": " ".join(old), "new": " ".join(new), "old_src": [a0, b0], "next_onset": n0, "mode": mode}
    orig = read(track, a0, b0 - a0, ch)
    patch, how, got, lifted = None, None, None, False
    room_end = max(b0, n0 - 0.05) if n0 is not None else b0 + 0.8
    earliest = min(a0, max(a0 - 0.35, (prev_end + 0.06) if prev_end is not None else a0 - 0.35))
    old_len, most = b0 - a0, room_end - earliest

    def fit(L0, pace):
        """(tempo factor, length) for a raw patch of L0 s: at the speaker's pace, a touch slower to fill the old words'
        time, never past the next word. factor > 1 = faster"""
        L1 = L0 * pace
        if L1 < old_len: L1 = min(old_len, L1 * 1.12)
        L1 = min(L1, most)
        f = L0 / max(0.05, L1)
        if f < 0.8: f = 0.8; L1 = L0 / f
        return f, L1

    patch, how, got, lifted, pace = None, None, None, False, 1.0
    hits = find_lift(words, j0, j1, new) if mode in ("auto", "lift") else []
    if hits:                                         # of the first few, the one that fits the gap best
        cands = []
        for r, k in enumerate(hits[:5]):
            la, lb, _, lfloor = word_edges(track, ch, words, k, k + len(new) - 1)
            f, L1 = fit(lb - la, 1.0)
            cands.append((abs(f - 1.0) + max(0.0, f - MAX_SQUEEZE) * 10, r, k, la, lb, lfloor))
        _, _, k, la, lb, lfloor = min(cands)
        patch = read(track, la, lb - la, ch); lifted = True
        got = [{"w": w["w"], "start": w["start"] - la, "end": w["end"] - la} for w in words[k:k + len(new)]]
        how = f"your own words, said at {int(la // 60)}:{la % 60:04.1f} in this video"; meta["lift_from"] = [la, lb]
        gain = speech_rms(orig, floor) / max(1e-6, speech_rms(patch, lfloor))
    elif mode == "lift":
        raise SwapError(f"You never say \"{' '.join(new)}\" anywhere else in this video. Use your voice from Voicebox instead.")
    else:
        vb_ensure(say)
        # the voice is always copied from the camera file, so a second change on a changed track reuses the same voice
        pid = voice_profile(voice_from or track, ch, words, os.path.join(home, "swaps", "voices.json"), label, say)
        meta["profile"] = pid
        seeds = [seed] if one_take else [seed, seed + 1, seed + 2]
        best, tried = None, []
        for sd in seeds:
            before, after = context(words, j0, j1)
            text = " ".join(before + new + after)
            raw = vb_say(pid, text, sd, say)
            p = os.path.join(folder, f"take-{sd}.wav"); open(p, "wb").write(raw)
            take = read(p, ch=1)
            say("Lining the take up with your sentence")
            try: c0, c1, pc = align_cut(track, words, j0, j1, len(before), len(after), a0, b0, n0, take)
            except SwapError: tried.append(sd); continue
            say("Listening to the new words")
            hw = heard(take[int(c0 * SR):int(c1 * SR)])
            ok = difflib.SequenceMatcher(a=[norm(t) for t in new], b=[norm(w["w"]) for w in hw]).ratio()
            tried.append(sd)
            f, L1 = fit(c1 - c0, pc)
            miss = (1.0 - ok) * 2 + (max(0.0, old_len - L1) / max(0.1, old_len)) + max(0.0, f - MAX_SQUEEZE) * 10 + abs(f - 1.0) * 0.3
            if best is None or miss < best[0]: best = (miss, sd, take, c0, c1, hw, pc, text, ok)
            if miss <= 0.15: break
        if best is None: raise SwapError("Voicebox's takes did not clearly say the new words. Try again, or say it differently.")
        _, sd, take, c0, c1, hw, pace, text, ok = best
        if ok < 0.5: raise SwapError("Voicebox's takes did not clearly say the new words. Try again, or say it differently.")
        patch = fit_channels(take[int(c0 * SR):int(c1 * SR)], ch)
        got = [{"w": w["w"], "start": w["start"], "end": w["end"]} for w in hw]
        how = f"Voicebox in your voice, take {sd}"; meta.update(seed=sd, said=text, takes=tried, cut=[round(c0, 3), round(c1, 3)])
        gain = speech_rms(orig, floor) / max(1e-6, speech_rms(patch, float(np.percentile(envelope(patch), 10)) if len(patch) > SR * WIN else -90.0))
    gain = float(np.clip(gain, 0.25, 4.0))
    L0 = len(patch) / SR
    tempo, L1 = fit(L0, pace)
    if tempo > MAX_SQUEEZE:
        raise SwapError(f"\"{' '.join(new)}\" takes {L0 * pace:.2f} s to say, and there is only {most:.2f} s before the next word. "
                        "Try fewer words, or leave a note so the cut can be changed.")
    patch = patch * gain
    if abs(tempo - 1.0) > 0.02:
        patch = atempo(patch, tempo, ch)
        got = [{"w": g["w"], "start": g["start"] / tempo, "end": g["end"] / tempo} for g in got]
    patch = fades(patch); L = len(patch) / SR
    start = a0 + (max(0.0, old_len - L) * 0.4)       # shorter than the old words: a little air before, the rest after
    if start + L > room_end: start = max(earliest, room_end - L)
    squeeze = tempo
    r0, r1 = min(start, a0), max(b0, start + L)
    region = room_tone(track, ch, a0, (r0, r1), r1 - r0)
    o = int(round((start - r0) * SR)); n = len(patch)
    if lifted:                                       # the lifted take carries its own room: dip the fill under it
        env1 = np.ones((n, 1), np.float32); fi, fo = int(0.006 * SR), int(0.02 * SR)
        env1[:fi, 0] = np.linspace(0, 1, fi); env1[-fo:, 0] = np.linspace(1, 0, fo)
        region[o:o + n] = region[o:o + n] * (1 - env1) + patch
    else:
        region[o:o + n] += patch
    write_wav(os.path.join(folder, "region.wav"), region)
    new_words = []
    for w in spread(new, start + (got[0]["start"] if got else 0.0), start + (got[-1]["end"] if got else L), got and [
            {"start": start + g["start"], "end": start + g["end"]} for g in got]):
        w["start"] = round(max(start, w["start"]), 3); w["end"] = round(min(start + L, max(w["end"], w["start"] + 0.05)), 3)
        new_words.append(w)
    meta.update(region=[round(r0, 4), round(r1, 4)], patch=[round(start, 4), round(start + L, 4)], how=how, gain=round(gain, 3),
                squeeze=round(squeeze, 3), pace=round(pace, 3), words=new_words, lifted=lifted, gap=round(max(0.0, old_len - L), 3))
    # previews: the change in its sentence, and the same stretch as it was
    p0 = max(0.0, r0 - 2.2); p1 = r1 + 1.8
    was = read(track, p0, p1 - p0, ch); now = apply_regions(was, p0, [meta], folder_of={sid: folder})
    write_wav(os.path.join(folder, "original.wav"), was); write_wav(os.path.join(folder, "preview.wav"), now)
    try:
        hw = heard(now); meta["heard"] = " ".join(w["w"] for w in hw if r0 - 1.0 <= p0 + w["start"] <= r1 + 0.6)
    except Exception as ex:
        meta["heard"] = None; meta["heard_error"] = str(ex)[:200]
    json.dump(meta, open(os.path.join(folder, "meta.json"), "w"), indent=1)
    return meta


# ---------------------------------------------------------------- applying swaps to a sound track
def apply_regions(x, t0, metas, folder_of):
    """x (samples starting at time t0) with every swap region written in, 10 ms crossfades at the edges"""
    x = x.copy(); ch = x.shape[1]; xf = int(0.01 * SR)
    for m in sorted(metas, key=lambda m: m["region"][0]):
        reg = fit_channels(read(os.path.join(folder_of[m["id"]], "region.wav"), ch=ch), ch)
        a = int(round((m["region"][0] - t0) * SR)); b = a + len(reg)
        if b <= 0 or a >= len(x): continue
        ra, rb = max(0, -a), len(reg) - max(0, b - len(x)); a, b = max(0, a), min(len(x), b)
        seg = reg[ra:rb].copy()
        k = min(xf, len(seg) // 2)
        if k:
            up = np.linspace(0, 1, k)[:, None]
            seg[:k] = seg[:k] * up + x[a:a + k] * (1 - up)
            seg[-k:] = seg[-k:] * up[::-1] + x[b - k:b] * (1 - up[::-1])
        x[a:b] = seg
    return x

def check_overlap(metas):
    ms = sorted(metas, key=lambda m: m["region"][0])
    for p, q in zip(ms, ms[1:]):
        if q["region"][0] < p["region"][1] + 0.02:
            raise SwapError(f"Two word changes overlap (\"{p['old']}\" and \"{q['old']}\"). Make them one change.")

PAUSE_MAPS = {"silences": (-45, 0.25), "silences_tight": (-35, 0.2)}

def _pause_map(wav16, db, d, out):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", wav16, "-af", f"silencedetect=noise={db}dB:d={d}", "-f", "null", "-"],
                       capture_output=True, text=True)
    vals = re.findall(r"silence_(start|end): ([0-9.]+)", r.stderr)
    rows, cur = [], None
    for k, v in vals:
        if k == "start": cur = v
        elif cur is not None: rows.append(f"{cur} {v}"); cur = None
    open(out, "w").write("\n".join(rows) + ("\n" if rows else ""))

def apply_to_plan(P, plan_dir, stem, metas, folder_of, say=print):
    """point plan P at a sound track, words file and pause maps with `metas` applied -> warnings. Writes the files."""
    if not metas: return []
    absp = lambda p: p if os.path.isabs(p) else os.path.normpath(os.path.join(plan_dir, p))
    rel = lambda p: os.path.relpath(p, plan_dir)
    if not P.get("words"): raise SwapError("This plan has no words file, so words cannot be changed.")
    wpath = absp(P["words"]); wdir = os.path.dirname(wpath)
    track = absp(P["audio"]) if P.get("audio") else absp(P["source"])
    warn = []
    for m in metas:
        if os.path.abspath(track) != m["track"]:
            raise SwapError(f"The change \"{m['old']}\" → \"{m['new']}\" was made on another sound track. Make it again on this version.")
    check_overlap(metas)
    ch, _ = audio_info(track)
    say("Writing the new sound track")
    full = apply_regions(read_full(track, ch), 0.0, metas, folder_of)
    apath = os.path.join(wdir, f"audio.{stem}.wav"); write_wav(apath, full)
    # words: the old ones out, the new ones in (captions, anchors and the review page's transcript read this file)
    W = json.load(open(wpath)); wrapped = isinstance(W, dict); lst = W.get("words", []) if wrapped else W
    for m in sorted(metas, key=lambda m: -m["j0"]):
        old = [norm(w["w"]) for w in lst[m["j0"]:m["j1"] + 1]]
        if old != [norm(t) for t in tokens(m["old"])]:
            raise SwapError(f"The words file changed since \"{m['old']}\" was picked. Make the change again.")
        lst[m["j0"]:m["j1"] + 1] = [dict(w, swapped=m["id"]) for w in m["words"]]
    wout = os.path.join(wdir, f"words.{stem}.json")
    json.dump(W if wrapped else lst, open(wout, "w"), indent=1)
    P["audio"], P["words"] = rel(apath), rel(wout)
    # pause maps from the new sound, with the settings the originals were made with
    with tempfile.TemporaryDirectory() as td:
        w16 = os.path.join(td, "a16.wav")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", apath, "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", w16], check=True)
        def remap(p, db, d):
            base = os.path.splitext(os.path.basename(absp(p)))[0]
            out = os.path.join(wdir, f"{base}.{stem}.txt"); _pause_map(w16, db, d, out); return rel(out)
        for key, (db, d) in PAUSE_MAPS.items():
            if P.get(key): P[key] = remap(P[key], db, d)
        tg = P.get("tighten")
        if isinstance(tg, dict) and tg.get("map"):
            mdb = re.search(r"-(\d{2})(?!\d)", os.path.basename(tg["map"]))
            tg["map"] = remap(tg["map"], -int(mdb.group(1)) if mdb else -30, 0.2)
    # a take that ended on the old words must reach the end of the new ones
    for m in metas:
        pe, oe = m["patch"][1], m["old_src"][1]
        for s in P.get("segments", []):
            if s["in"] < pe and oe - 0.25 <= s["out"] < pe + 0.02:
                s["out"] = round(pe + (0.03 if s.get("snap_out") is False or s.get("snap") is False else 0.0), 3)
            if m["patch"][0] < s["in"] <= m["old_src"][0] + 0.05 and s["in"] > m["patch"][0] - 0.3:
                s["in"] = round(m["patch"][0] - 0.02, 3)
        olds = {norm(t) for t in tokens(m["old"])}
        for lst_name in ("overlays", "broll", "sounds", "text_behind", "treatments"):
            for it in P.get(lst_name, []) or []:
                if isinstance(it, dict) and norm(it.get("on_word", "")) in olds:
                    warn.append(f"{lst_name}: an item is anchored on \"{it.get('on_word')}\", which this change replaces. Check where it lands.")
        for sc in ((P.get("sleek") or {}).get("scenes") or []):
            for k in ("on_word", "until_word"):
                if isinstance(sc, dict) and norm(sc.get(k, "")) in olds:
                    warn.append(f"sleek scene \"{sc.get('type')}\": its {k} \"{sc.get(k)}\" is one of the replaced words. Check it.")
    return warn


# ---------------------------------------------------------------- command line
def _plan_ctx(plan_path):
    P = json.load(open(plan_path)); d = os.path.dirname(os.path.abspath(plan_path))
    absp = lambda p: p if os.path.isabs(p) else os.path.normpath(os.path.join(d, p))
    track = absp(P["audio"]) if P.get("audio") else absp(P["source"])
    W = json.load(open(absp(P["words"]))); W = W.get("words", []) if isinstance(W, dict) else W
    return P, d, track, W

def main(argv):
    if len(argv) >= 5 and argv[0] == "make":
        plan, a, b, text = argv[1], float(argv[2]), float(argv[3]), argv[4]
        opt = dict(zip(argv[5::2], argv[6::2]))
        P, d, track, W = _plan_ctx(plan)
        idx = [i for i, w in enumerate(W) if a - 1e-6 <= w["start"] < b]
        if not idx: sys.exit(f"no words start between {a} and {b}")
        home = opt.get("--home") or os.path.join(os.path.dirname(d), "review")
        label = os.path.splitext(os.path.basename(plan))[0]
        src = P["source"] if os.path.isabs(P["source"]) else os.path.normpath(os.path.join(d, P["source"]))
        m = make(track, W, idx[0], idx[-1], text, home, label=label, mode=opt.get("--mode", "auto"), seed=opt.get("--seed"), voice_from=src)
        print(json.dumps({k: m[k] for k in ("id", "old", "new", "how", "region", "gain", "squeeze", "heard") if k in m}))
        print(os.path.join(home, "swaps", m["id"]))
        return
    if len(argv) >= 4 and argv[0] == "plan":
        plan, newp, folders = argv[1], argv[2], argv[3:]
        P, d, track, W = _plan_ctx(plan)
        metas = [json.load(open(os.path.join(f, "meta.json"))) for f in folders]
        stem = os.path.splitext(os.path.basename(newp))[0]
        warn = apply_to_plan(P, d, stem, metas, {m["id"]: f for m, f in zip(metas, folders)})
        odir, oname = os.path.split(P["output"]); P["output"] = os.path.join(odir, stem + os.path.splitext(oname)[1])
        P["_review"] = {"from": os.path.splitext(os.path.basename(plan))[0], "at": now_iso(),
                        "changes": [f"Change \"{m['old']}\" to \"{m['new']}\" ({m['how']})" for m in metas]}
        json.dump(P, open(newp, "w"), indent=1)
        for w in warn: print("WARN", w)
        print(newp)
        return
    sys.exit(__doc__)

if __name__ == "__main__":
    try: main(sys.argv[1:])
    except SwapError as ex: sys.exit(str(ex))
