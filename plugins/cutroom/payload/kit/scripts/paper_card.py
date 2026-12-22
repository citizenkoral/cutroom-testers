#!/usr/bin/env python3
"""Full-frame paper TEXT CARD for a reel: a paper-boil background + a paper piece carrying a line of text, rendered as a
short 9:16 clip you drop into a plan as `broll` (a hard-cut cutaway instead of a photo or video).

  python3 scripts/paper_card.py --bg kraft --piece notebook-scrap --text "the greatest growth happens together" \
          --dur 3.6 --reveal write --out assets/card-growth.mp4

Backgrounds (`--bg`): legal-pad | black-grid | blue-graph | kraft   (the 16:9 4K loops in backgrounds/paper; all but the
legal pad are rotated to portrait so the full 4K is used, the legal pad is centre-cropped so its lines stay horizontal).
Pieces (`--piece`): index-card (a headline) | notebook-scrap (a sentence) | sticky-note (1-2 words) | masking-tape | none.
masking-tape stacks one strip per wrapped line (up to `--strips`, default 3), so a sentence on tape reads as big as on a card.
The text is drawn ONTO the piece first (brand.card_font from config.json, else Permanent Marker; upper case, auto-sized to the piece's text_box) and
the piece is then jittered (paper boil), so the words move with the paper. Needs Pillow + numpy + ffmpeg with libvpx-vp9.
Reveal (`--reveal`): none (the words are there on the cut) | type (letters appear one by one, typewriter) |
write (each line wipes on left to right with a soft edge, as if a marker is writing it). `--reveal-dur` seconds for the
whole text (default from the letter count), `--reveal-start` seconds of blank paper before the ink starts (0.15).
Give a revealed card `--dur` = reveal-start + reveal-dur + at least 1.5 s of hold so the finished line can be read.
Options: --font <ttf>, --color #1b1b1b, --rotate deg (tilt, default per piece), --w fraction of the frame width the piece
takes (default per piece; > 1 runs off both edges, used for tape), --y centre fraction (0.5), --fps 30, --seed N,
--size px to force the type size, --no-upper to keep the case as typed, --still for a static card (no boil).
"""
import argparse, json, math, os, random, shutil, subprocess, sys, tempfile
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageChops, ImageEnhance

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
def paper_dir():
    try:
        import skillconfig; d = skillconfig.load().get("paper_dir")
        if d: return os.path.expanduser(d)
    except Exception: pass
    for cand in [os.path.join(HERE, "..", "backgrounds"), os.path.join(HERE, "..", "..", "..", "..", "shortform-edit", "backgrounds")]:
        if os.path.isdir(os.path.join(cand, "pieces")): return os.path.abspath(cand)
    sys.exit("paper backgrounds not found: set \"paper_dir\" in config.json to the folder holding paper/ and pieces/")

PIECE_DEFAULTS = {  # width as a fraction of the frame, tilt in degrees
    "index-card": (0.86, -2.5), "notebook-scrap": (0.88, 2.0), "sticky-note": (0.62, -3.5), "masking-tape": (1.08, -1.5)}
LH = 1.18   # line height as a multiple of the type size

ap = argparse.ArgumentParser()
ap.add_argument("--bg", default="kraft", choices=["legal-pad", "black-grid", "blue-graph", "kraft"])
ap.add_argument("--piece", default="notebook-scrap", choices=list(PIECE_DEFAULTS) + ["none"])
ap.add_argument("--text", default="")
ap.add_argument("--dur", type=float, default=3.5)
ap.add_argument("--out", required=True)
ap.add_argument("--font", default=None); ap.add_argument("--color", default="#1b1b1b"); ap.add_argument("--size", type=int, default=None)
ap.add_argument("--rotate", type=float, default=None); ap.add_argument("--w", type=float, default=None); ap.add_argument("--y", type=float, default=0.5)
ap.add_argument("--fps", type=int, default=30); ap.add_argument("--seed", type=int, default=11)
ap.add_argument("--width", type=int, default=1080); ap.add_argument("--height", type=int, default=1920)
ap.add_argument("--no-upper", action="store_true"); ap.add_argument("--still", action="store_true", help="no paper boil (static card)")
ap.add_argument("--reveal", default="none", choices=["none", "type", "write"])
ap.add_argument("--reveal-dur", type=float, default=None, help="seconds the ink takes to appear (default from the letter count)")
ap.add_argument("--reveal-start", type=float, default=0.15, help="seconds of blank paper before the ink starts")
ap.add_argument("--strips", type=int, default=3, help="masking-tape: max strips (one per line)")
ap.add_argument("--line-at", default=None, help="comma list: seconds into the card when each LINE starts to appear (sync lines to words); overrides reveal-start/-dur")
a = ap.parse_args()

P = paper_dir(); W, H = a.width, a.height
bg = os.path.join(P, "paper", f"paper-{'still' if a.still else 'boil'}-{a.bg}-4k.{'png' if a.still else 'mp4'}")
if not os.path.exists(bg): sys.exit(f"missing background {bg}")
def card_font():
    """brand.card_font (a .ttf/.otf path) from config.json, else the pack's Permanent Marker"""
    try:
        import skillconfig; f = (skillconfig.load().get("brand") or {}).get("card_font")
        if f and os.path.exists(os.path.expanduser(f)): return os.path.expanduser(f)
    except Exception: pass
    return os.path.join(P, "pieces", "fonts", "PermanentMarker-Regular.ttf")
font_path = a.font or card_font()
tmp = tempfile.mkdtemp(); piece_in = None; canvas = None; rng = random.Random(a.seed)

def wrap(f, paras, maxw):
    """greedy wrap; paras = list of word lists (a '|' in --text forces a break between them)"""
    lines = []
    for words in paras:
        cur = []
        for w in words:
            t = " ".join(cur + [w]); bb = f.getbbox(t)
            if bb[2] - bb[0] <= maxw or not cur: cur.append(w)
            else: lines.append(" ".join(cur)); cur = [w]
        if cur: lines.append(" ".join(cur))
    return lines
def fits(f, lines, maxw): return all(f.getbbox(l)[2] - f.getbbox(l)[0] <= maxw for l in lines)
def fit_block(paras, bw, bh, max_lines=None):
    """largest size whose wrapped block fits the box (and max_lines)"""
    lo, hi = 24, int(bh)
    while lo < hi:
        mid = (lo + hi + 1) // 2; f = ImageFont.truetype(font_path, mid); lines = wrap(f, paras, bw * 0.96)
        ok = len(lines) * mid * LH <= bh * 0.94 and fits(f, lines, bw * 0.96) and (max_lines is None or len(lines) <= max_lines)
        if ok: lo = mid
        else: hi = mid - 1
    return lo

def draw_lines(paper, f, size, lines, box):
    """draw the lines centred in box onto a transparent ink layer; returns (ink, chars) with chars = [(x0,x1,y0,y1), ...] in reading order"""
    x0, y0, x1, y1 = box; bw, bh = x1 - x0, y1 - y0; lh = size * LH; th = len(lines) * lh
    ink = Image.new("RGBA", paper.size, (0, 0, 0, 0)); d = ImageDraw.Draw(ink); chars = []
    y = y0 + (bh - th) / 2
    for l in lines:
        bb = f.getbbox(l); tw = bb[2] - bb[0]
        x = x0 + (bw - tw) / 2 - bb[0] + rng.uniform(-size * 0.02, size * 0.02)
        ty = y - bb[1] + (lh - size) / 2 + rng.uniform(-size * 0.015, size * 0.015)
        d.text((x, ty), l, font=f, fill=a.color)
        pad = size * 0.08; line_chars = []
        for i, ch in enumerate(l):
            if ch == " ": continue
            cx0 = x + f.getlength(l[:i]); cx1 = x + f.getlength(l[:i + 1])
            line_chars.append((cx0 - pad, cx1 + pad, y - size * 0.1, y + lh + size * 0.1))
        chars.append(line_chars); y += lh
    ink = ink.filter(ImageFilter.GaussianBlur(max(0.6, size / 220)))   # marker softness
    return ink, chars

sheets = []   # each: paper (RGBA), ink (RGBA), lines (list of char-box lists), tilt, pos (x, y) in the canvas
if a.piece != "none":
    meta = json.load(open(os.path.join(P, "pieces", "pieces.json")))[a.piece]
    base = Image.open(os.path.join(P, "pieces", meta["file"])).convert("RGBA")
    box = meta["text_box"]; bx0, by0, bx1, by1 = box; bw, bh = bx1 - bx0, by1 - by0
    text = a.text if a.no_upper else a.text.upper(); paras = [p.split() for p in text.split("|") if p.split()]; words = [w for p in paras for w in p]
    tilt = a.rotate if a.rotate is not None else PIECE_DEFAULTS[a.piece][1]
    if words and a.piece == "masking-tape":        # one strip per line, each as tall as the tape allows
        size = a.size or int(bh * 0.94 / LH)
        while True:
            f = ImageFont.truetype(font_path, size); lines = wrap(f, paras, bw * 0.96)
            if (len(lines) <= a.strips and fits(f, lines, bw * 0.96)) or size <= 24 or a.size: break
            size -= 4
        for i, l in enumerate(lines):
            ink, chars = draw_lines(base, f, size, [l], box)
            sheets.append(dict(paper=base, ink=ink, lines=chars, tilt=tilt * (1 if i % 2 == 0 else -0.8) + rng.uniform(-0.4, 0.4), pos=None))
        print(f"text: {len(lines)} tape strip(s) at {size}px: " + " / ".join(lines))
    else:
        if words:
            size = a.size or fit_block(paras, bw, bh, max_lines=(len(a.line_at.split(",")) if a.line_at else None)); f = ImageFont.truetype(font_path, size); lines = wrap(f, paras, bw * 0.96)   # --line-at pins the line count
            ink, chars = draw_lines(base, f, size, lines, box)
            print(f"text: {len(lines)} line(s) at {size}px: " + " / ".join(lines))
        else: ink, chars = Image.new("RGBA", base.size, (0, 0, 0, 0)), []
        sheets.append(dict(paper=base, ink=ink, lines=chars, tilt=tilt, pos=None))

    # canvas layout: rotated sheets stacked (strips) or the one rotated sheet
    for s in sheets:
        s["rot_paper"] = s["paper"].rotate(s["tilt"], resample=Image.BICUBIC, expand=True) if s["tilt"] else s["paper"]
    if len(sheets) == 1:
        sheets[0]["pos"] = (0, 0); canvas_size = sheets[0]["rot_paper"].size
    else:
        sw, sh = sheets[0]["rot_paper"].size; margin = int(sw * 0.05); step = int(sh * 0.86)
        canvas_size = (sw + 2 * margin, step * (len(sheets) - 1) + sh)
        for i, s in enumerate(sheets):
            s["pos"] = (margin + int(rng.uniform(-margin, margin)), i * step)
    frac = a.w if a.w is not None else PIECE_DEFAULTS[a.piece][0]
    pw = int(round(W * frac)); pw += pw % 2

    def compose(masks=None):
        """canvas with each sheet's ink (optionally masked per sheet, 'L' arrays in sheet coords) on its paper, rotated, placed"""
        cv = Image.new("RGBA", canvas_size, (0, 0, 0, 0))
        for k, s in enumerate(sheets):
            ink = s["ink"]
            if masks is not None:
                arr = np.array(ink); arr[..., 3] = (arr[..., 3].astype(np.float32) * masks[k]).astype(np.uint8); ink = Image.fromarray(arr, "RGBA")
            comp = Image.alpha_composite(s["paper"], ink)
            if s["tilt"]: comp = comp.rotate(s["tilt"], resample=Image.BICUBIC, expand=True)
            cv.alpha_composite(comp, dest=s["pos"])
        return cv

    if a.still or a.reveal == "none":
        piece_png = os.path.join(tmp, "piece.png"); compose().save(piece_png, compress_level=1)
        if a.still: piece_in = ["-loop", "1", "-i", piece_png]
        else:
            piece_webm = os.path.join(tmp, "piece.webm")
            subprocess.run([sys.executable, os.path.join(P, "pieces", "paper_jitter.py"), piece_png, piece_webm,
                            "--seconds", str(max(a.dur + 0.5, 1.0)), "--fps", str(a.fps), "--hold", "4", "--seed", str(a.seed + 100)], check=True)
            piece_in = ["-stream_loop", "-1", "-c:v", "libvpx-vp9", "-i", piece_webm]
    else:
        # ---- revealed ink: frame loop = (mask for time t) -> compose -> paper-boil pose -> PNG -> WebM
        all_chars = [(k, li, ci) for k, s in enumerate(sheets) for li, line in enumerate(s["lines"]) for ci in range(len(line))]
        n = len(all_chars)
        rdur = a.reveal_dur if a.reveal_dur is not None else (min(1.6, max(0.7, 0.045 * n)) if a.reveal == "type" else min(2.0, max(0.9, 0.075 * n)))
        t0 = a.reveal_start; line_keys = [(k, li) for k, s in enumerate(sheets) for li in range(len(s["lines"]))]
        spans = {}
        if a.line_at:                    # explicit start per line: each line writes until the next one starts (the last gets its own share)
            starts = [float(x) for x in a.line_at.split(",")]
            if len(starts) != len(line_keys): sys.exit(f"--line-at has {len(starts)} times but the text wrapped to {len(line_keys)} lines (force breaks with | in --text)")
            for i, key in enumerate(line_keys):
                nl = len(sheets[key[0]]["lines"][key[1]])
                end = starts[i + 1] - 0.08 if i + 1 < len(starts) else starts[i] + max(0.5, min(1.5, 0.075 * nl))
                spans[key] = (starts[i], max(starts[i] + 0.25, end))
            t0 = min(starts)
        else:                            # each line gets a share of rdur by its letter count
            cursor = t0
            for key in line_keys:
                share = rdur * len(sheets[key[0]]["lines"][key[1]]) / max(1, n); spans[key] = (cursor, cursor + share); cursor += share
        if a.reveal == "type":          # letters land through each line's span with a little human unevenness
            jr = random.Random(a.seed + 7); times = []
            for key in line_keys:
                ls, le = spans[key]; nl = len(sheets[key[0]]["lines"][key[1]]); step = (le - ls) / max(1, nl)
                times += [ls + max(0.0, i * step + jr.uniform(-0.3, 0.3) * step) for i in range(nl)]
        def masks_at(t):
            out = []
            for k, s in enumerate(sheets):
                h, w = s["paper"].size[1], s["paper"].size[0]; m = np.zeros((h, w), np.float32)
                for li, line in enumerate(s["lines"]):
                    if not line: continue
                    ly0 = int(max(0, min(c[2] for c in line))); ly1 = int(min(h, max(c[3] for c in line)))
                    if a.reveal == "type":
                        for ci, (x0, x1, y0, y1) in enumerate(line):
                            idx = all_chars.index((k, li, ci))
                            if t >= times[idx]: m[ly0:ly1, int(max(0, x0)):int(min(w, x1))] = 1.0
                    else:
                        ls, le = spans[(k, li)]; lx0 = min(c[0] for c in line); lx1 = max(c[1] for c in line)
                        if t >= le: m[ly0:ly1, int(max(0, lx0)):int(min(w, lx1))] = 1.0
                        elif t > ls:
                            feather = max(8.0, (ly1 - ly0) * 0.3)
                            wx = lx0 + (lx1 - lx0 + feather) * (t - ls) / (le - ls)
                            xs = np.arange(w, dtype=np.float32)
                            m[ly0:ly1, :] = np.clip((wx - xs) / feather, 0, 1)[None, :]
                out.append(m)
            return out
        # paper-boil poses (same recipe as paper_jitter.py: a few shifted/rotated/re-grained poses held a few frames each)
        cw, ch = canvas_size; L = max(cw, ch); shift = 6 * L / 2400; rot = 0.45; hold = 4; poses_n = 6
        pr = random.Random(a.seed + 100)
        poses = [(pr.uniform(-shift, shift), pr.uniform(-shift, shift), math.radians(pr.uniform(-rot, rot)), 1 + pr.uniform(-0.012, 0.012)) for _ in range(poses_n)]
        total = int(math.ceil((a.dur + 0.5) * a.fps)); holds = max(2, round(total / hold))
        while True:
            seq = []
            for _ in range(holds): seq.append(pr.choice([p for p in range(poses_n) if not seq or p != seq[-1]]))
            if seq[-1] != seq[0] and len(set(seq)) == poses_n: break
        def posed(cv, p):
            tx, ty, th, bright = poses[p]; c, sn = math.cos(th), math.sin(th); cx, cy = cw / 2, ch / 2; ox, oy = cx + tx, cy + ty
            im = cv.transform((cw, ch), Image.AFFINE, (c, sn, cx - c * ox - sn * oy, -sn, c, cy + sn * ox - c * oy), resample=Image.BICUBIC)
            al = im.getchannel("A"); rgb = ImageEnhance.Brightness(im.convert("RGB")).enhance(bright)
            nz = Image.effect_noise((cw, ch), 4).filter(ImageFilter.GaussianBlur(0.7)); rgb = ImageChops.add(rgb, Image.merge("RGB", (nz, nz, nz)), 1.0, -128)
            rgb.putalpha(al); return rgb
        done_at = max(e for _, e in spans.values()); cache = {}; fidx = 0
        for fi in range(total):
            t = fi / a.fps; p = seq[min(fi // hold, len(seq) - 1)]
            if t >= done_at + 1.0 / a.fps and p in cache: fr = cache[p]
            else:
                fr = posed(compose(None if t >= done_at + 1.0 / a.fps else masks_at(t)), p)
                if t >= done_at + 1.0 / a.fps: cache[p] = fr
            fr.save(f"{tmp}/f{fi:04d}.png", compress_level=1); fidx += 1
        piece_webm = os.path.join(tmp, "piece.webm")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(a.fps), "-i", f"{tmp}/f%04d.png", "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p",
                        "-crf", "26", "-b:v", "0", "-row-mt", "1", "-deadline", "good", "-cpu-used", "2", "-auto-alt-ref", "0", piece_webm], check=True)
        piece_in = ["-stream_loop", "-1", "-c:v", "libvpx-vp9", "-i", piece_webm]
        print(f"reveal {a.reveal}: {n} letters, ink {t0:.2f}-{done_at:.2f} s, hold {a.dur - done_at:.2f} s" + (" (SHORT: give it more --dur)" if a.dur - done_at < 1.2 else ""))

bgf = "transpose=1" if a.bg != "legal-pad" else f"crop=ih*{W}/{H}:ih"
chain = [f"[0:v]{bgf},scale={W}:{H},setsar=1,fps={a.fps}[bg]"]
if piece_in:
    chain.append(f"[1:v]scale={pw}:-2[p]"); chain.append(f"[bg][p]overlay=(W-w)/2:{a.y}*H-h/2:format=auto,format=yuv420p[v]")
else: chain.append("[bg]format=yuv420p[v]")
cmd = ["ffmpeg", "-y", "-loglevel", "error"] + (["-loop", "1"] if a.still else ["-stream_loop", "-1"]) + ["-i", bg] \
      + (piece_in or []) + ["-filter_complex", ";".join(chain), "-map", "[v]", "-t", f"{a.dur + 2.0 / a.fps:.3f}",   # two spare frames past --dur so an inclusive cut never runs out of card
      "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p", "-movflags", "+faststart", a.out]
subprocess.run(cmd, check=True)
shutil.rmtree(tmp, ignore_errors=True)
print(f"{a.out}: {a.dur:.2f}s {W}x{H} {a.bg} + {a.piece}" + (f" x{len(sheets)}" if len(sheets) > 1 else ""))
