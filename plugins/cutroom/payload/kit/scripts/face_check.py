#!/usr/bin/env python3
"""face_check.py: keep everything the kit puts on screen off the speaker's face (Nov 30 2026).

the owner, on the pixel list test: "there's a whole section where the block is hiding my face ... ideally, you would check to make
sure that that's not happening in the final edit." assemble.py runs this on every render (plan "face_check": false turns it off):

 1. face track: Apple Vision face boxes (scripts/face_rects) on the reframed PIECES, sampled 4 times a second. The pieces are
    already cut, punched in, ramped, eyeline-cropped and split-panelled, so the boxes are in output pixels with no mapping to get
    wrong. Cached per piece (work/cache/faces). B-roll cutaways and full-frame cards mark their samples "face not on screen".
 2. item boxes: the opaque part (alpha >= 44 %, so soft drop shadows do not count) of every overlay drawn in front of the speaker
    and of every caption frame, read with ffmpeg at 1/4 size (only the sampled frames are decoded).
 3. auto placement: an overlay that would touch the face box (+ margin) gets ONE static move for its whole time on screen, the
    smallest that clears the face everywhere in its window: below the lowest chin point (above the caption band, readable part
    above ~1600 of 1920 px) or above the highest head point (below the top 270 px); if it does not fit, it shrinks (not below
    `min_scale`), and if even that is too tight the captions under it move down. Caption events that would sit on the chin are
    moved down the same way. Semantic overlays (circle, arrow), glass panels, stage-filling and full-frame overlays never move.
 4. report: one `face check:` line on every render; anything still overlapping after all that is a delivery BLOCKER, listed with
    its times in <stem>.facecheck.json (assemble.py exits 3 after writing the file, so it is never shipped by accident).

stdlib only: ffmpeg does the pixel work.
"""
import json, os, subprocess, shutil

SC = 4                    # alpha is read at 1/4 size: boxes are good to 4 px
OPAQUE, SOFT = 112, 4     # alpha thresholds (0-255, after the 4x4 area average): opaque ink vs anything visible (shadows included)
NO_MOVE_TYPES = ("circle", "arrow", "glass")   # position IS the meaning (circle this, point at that) or a mask track rides along


def _run(cmd, **kw): return subprocess.run(cmd, check=True, **kw)


def _bbox(buf, w, h, table):
    """(x0, y0, x1, y1) in full-size px of the bytes above the threshold baked into `table`, or None"""
    b = buf.translate(table); x0, x1, ys = w, -1, []
    for y in range(h):
        a = b.find(b"\x01", y * w, (y + 1) * w)
        if a < 0: continue
        ys.append(y); x0 = min(x0, a - y * w); x1 = max(x1, b.rfind(b"\x01", y * w, (y + 1) * w) - y * w)
    if not ys: return None
    return (x0 * SC, ys[0] * SC, (x1 + 1) * SC, (ys[-1] + 1) * SC)


_T_OP = bytes(1 if v >= OPAQUE else 0 for v in range(256))
_T_SOFT = bytes(1 if v >= SOFT else 0 for v in range(256))


def alpha_boxes(files, W, H, tmpdir):
    """[(opaque box, soft box) or (None, None)] for each PNG in `files` (a missing file -> (None, None))"""
    out = [(None, None)] * len(files); have = [(n, p) for n, p in enumerate(files) if p and os.path.exists(p)]
    if not have: return out
    os.makedirs(tmpdir, exist_ok=True); lst = os.path.join(tmpdir, "alpha-list.txt")
    with open(lst, "w") as fh:
        for _, p in have: fh.write("file '" + p.replace("'", "'\\''") + "'\nduration 1\n")
    w, h = W // SC, H // SC
    raw = _run(["ffmpeg", "-v", "error", "-f", "concat", "-safe", "0", "-i", lst, "-vf", f"format=rgba,alphaextract,scale={w}:{h}:flags=area",
                "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True).stdout
    fs = w * h
    for m, (n, _) in enumerate(have):
        buf = raw[m * fs:(m + 1) * fs]
        if len(buf) == fs: out[n] = (_bbox(buf, w, h, _T_OP), _bbox(buf, w, h, _T_SOFT))
    return out


def face_track(pieces, seg_start, samples, W, H, cache_dir, face_bin, tmpdir):
    """pieces = [(mov path, n frames, cache key)], seg_start = first output frame of each piece, samples = output frame numbers.
    -> {output frame: (x0, y0, x1, y1) px or None}. The tail (frames after the last piece) holds the last frame."""
    need = {}   # piece index -> {frame in piece: [output frames]}
    for i in samples:
        pi = next((p for p in range(len(pieces)) if seg_start[p] <= i < seg_start[p] + pieces[p][1]), None)
        if pi is None and seg_start and i < seg_start[0]: pi = 0; j = 0       # head hold: the first frame, held before the first piece
        elif pi is None: pi = len(pieces) - 1; j = pieces[pi][1] - 1   # tail hold
        else: j = i - seg_start[pi]
        need.setdefault(pi, {}).setdefault(j, []).append(i)
    os.makedirs(cache_dir, exist_ok=True); track = {}
    for pi, js in need.items():
        mov, n, key = pieces[pi]; cf = os.path.join(cache_dir, f"{key}.json")
        known = json.load(open(cf)) if os.path.exists(cf) else {}
        todo = sorted(j for j in js if str(j) not in known)
        if todo:
            fd = os.path.join(tmpdir, "faces"); shutil.rmtree(fd, ignore_errors=True); os.makedirs(fd)
            for a in range(0, len(todo), 80):   # select= with an explicit frame list, in chunks so the expression stays small
                chunk = todo[a:a + 80]
                expr = "+".join(f"eq(n\\,{j})" for j in chunk)
                _run(["ffmpeg", "-v", "error", "-i", mov, "-vf", f"select='{expr}'", "-fps_mode", "passthrough", "-start_number", "0",
                      os.path.join(fd, f"c{a:05d}-%04d.png")])
            names = {}
            for a in range(0, len(todo), 80):
                for m, j in enumerate(todo[a:a + 80]): names[f"c{a:05d}-{m:04d}.png"] = j
            for line in _run([face_bin, fd], capture_output=True, text=True).stdout.splitlines():
                try: r = json.loads(line)
                except ValueError: continue
                if r.get("file") not in names: continue          # exFAT ._ sidecars and strays
                known[str(names[r["file"]])] = None if r.get("x") is None else [r["x"], r["y"], r["w"], r["h"]]
            for j in todo: known.setdefault(str(j), None)       # a frame Vision could not read counts as "no face"
            json.dump(known, open(cf, "w"))
            shutil.rmtree(fd, ignore_errors=True)
        for j, outs in js.items():
            v = known.get(str(j))
            box = None if v is None else (v[0] * W, v[1] * H, (v[0] + v[2]) * W, (v[1] + v[3]) * H)
            for i in outs: track[i] = box
    return track


def fill_gaps(track, samples, max_gap):
    """a sample where Vision missed the face (a blink, a turn) takes the nearest found box within max_gap frames"""
    found = [i for i in samples if track.get(i)]
    out = dict(track)
    for i in samples:
        if track.get(i) is None and found:
            near = min(found, key=lambda f: abs(f - i))
            if abs(near - i) <= max_gap: out[i] = track[near]
    return out


def with_margin(face, m, cap=64):
    """the face as a viewer sees it, plus a margin. Vision's face box runs from the eyebrows to the chin (checked on the canon
    frames, Nov 30 2026), so the top grows by 0.3 x face height to reach the top of the hair, then every side by m x face height,
    at most `cap` px (a lean-in where the face fills the frame must not grow a 150 px margin)"""
    x0, y0, x1, y1 = face; fh = y1 - y0; mm = min(m * fh, cap)
    return (x0 - mm, y0 - 0.3 * fh - mm, x1 + mm, y1 + mm)


def overlap(a, b):
    """overlap (w, h) in px of two boxes, 0 when they do not touch"""
    if not a or not b: return (0, 0)
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    return (w, h) if w > 0 and h > 0 else (0, 0)


def transform_box(b, mv):
    """box b after move mv = {"c": (cx, cy) old centre, "c2": new centre, "s": scale}"""
    if not b or not mv: return b
    (cx, cy), (nx, ny), s = mv["c"], mv["c2"], mv["s"]
    return (nx + (b[0] - cx) * s, ny + (b[1] - cy) * s, nx + (b[2] - cx) * s, ny + (b[3] - cy) * s)


def plan_move(U, faces, bands, W, H, min_scale=0.6, gap=24, prefer_scale=0.8):
    """U = the overlay's opaque union box over its window, faces = margin face boxes in that window, bands = [(floor, caption_move)]
    tried in order (floor = lowest y the overlay may reach; caption_move = what has to happen to the captions for that floor, or None).
    -> move dict {"c", "c2", "s", "how", "captions"} or None when nothing fits"""
    if not faces: return None
    chin = max(f[3] for f in faces); head = min(f[1] for f in faces)
    top_safe = 0.14 * H if H > W else 0.06 * H
    w, h = U[2] - U[0], U[3] - U[1]; cx, cy = (U[0] + U[2]) / 2, (U[1] + U[3]) / 2
    best = None
    for floor, capmove in bands:
        for name, lo, hi in (("below the chin", chin + gap, floor), ("above the head", top_safe, head - gap)):
            room = hi - lo
            if room <= 0: continue
            s = min(1.0, room / h)
            if s < min_scale: continue
            nh = h * s; top = min(max(U[1] - (h - nh) / 2, lo), hi - nh)     # as close to where it was as the band allows
            ncx = min(max(cx, w * s / 2 + 8), W - w * s / 2 - 8)
            cand = {"c": (cx, cy), "c2": (ncx, top + nh / 2), "s": round(s, 3), "how": name, "captions": capmove,
                    "dy": round(top + nh / 2 - cy)}
            # rank: a plain move > shrinking a little (>= prefer_scale) > moving the captions lower (they sit near the platform UI already)
            # > shrinking a lot; then the bigger size, then the smallest move
            full, okay = s >= 0.999, s >= prefer_scale
            tier = (0 if full else 1 if okay else 3) if capmove is None else (2 if okay else 4)
            rank = (tier, -s, abs(cand["dy"]))
            if best is None or rank < best[0]: best = (rank, cand)
    return best[1] if best else None


def pad_filter(lab_in, lab_out, V, mv, W, H):
    """ffmpeg chain that crops the soft box V of a full-frame RGBA overlay, scales it and pads it back to W x H at its new place"""
    s = mv["s"]; nb = transform_box(V, mv)
    vx0, vy0 = max(0, int(V[0])), max(0, int(V[1])); vw, vh = min(W, int(V[2])) - vx0, min(H, int(V[3])) - vy0
    sw, sh = max(2, int(round(vw * s))), max(2, int(round(vh * s)))
    px, py = int(round(min(max(nb[0], 0), W - sw))), int(round(min(max(nb[1], 0), H - sh)))
    sc = f",scale={sw}:{sh}:flags=lanczos" if s < 0.999 else ""
    return f"{lab_in}crop={vw}:{vh}:{vx0}:{vy0}{sc},pad={W}:{H}:{px}:{py}:color=black@0,format=rgba{lab_out}"
