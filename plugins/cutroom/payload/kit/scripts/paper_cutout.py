#!/usr/bin/env python3
"""paper_cutout.py <photo> <out.png> [options]  ->  the subject as a paper cutout: a transparent PNG with a white,
scissor-cut paper border around the person or object (the owner, Dec 10 2026: "a cutout of me, but around me is a paper
outline. It looks like it was cut by scissors... pop up from the bottom of the screen"). Local, no credits.

Mask: a PNG that already has transparency is used as is; otherwise Apple Vision lifts the subject (scripts/subject_mask:
people, pets, products, any object; --subject person uses scripts/person_mask, sometimes cleaner hair on a busy background).
The border is the subject grown by --edge px, then cut as short straight snips with a little wobble (scissors, not a
perfect outline), small gaps (an arm on a hip) filled, warm white with a faint paper grain. Where the subject runs off
the photo's edge (a person cut at the waist) the cutout stays flush on that side, so it can bleed off the frame.

options:
  --edge PX       border width in output px (default 1.5% of the long side, min 10)
  --rough F       how hand-cut the border looks, 0 = a clean offset line, 1 = default, 2 = sloppy
  --subject any|person   which Vision model makes the mask (default any)
  --gray          the subject in grayscale (editorial collage look), the paper stays white
  --shadow        bake a soft drop shadow into the PNG (both edit kits can draw their own: leave off for those)
  --paper HEX     border colour (default #FBF9F4, the course kit's card paper)
  --max PX        long side of the output (default 1600)
  --seed N        the snip pattern (default 7); change it for a different cut of the same photo
"""
import argparse, os, subprocess, sys, tempfile
import numpy as np
import cv2
from PIL import Image
from scipy import ndimage

HERE = os.path.dirname(os.path.abspath(__file__))


def vision_mask(path, subject):
    tool = os.path.join(HERE, 'person_mask' if subject == 'person' else 'subject_mask')
    if not os.access(tool, os.X_OK):
        sys.exit(f'paper_cutout: {tool} missing: run scripts/build_vision.sh')
    tmp = tempfile.mkdtemp(prefix='pcut-')
    # both helpers want a real image file; hand them a PNG copy so HEIC/WebP etc. work too
    os.makedirs(os.path.join(tmp, 'src')); src = os.path.join(tmp, 'src', 'in.png'); Image.open(path).convert('RGB').save(src)
    if subject == 'person':
        subprocess.run([tool, src, os.path.join(tmp, 'm')], check=True, stdout=subprocess.DEVNULL); out = os.path.join(tmp, 'm', 'in.png')
    else:
        out = os.path.join(tmp, 'mask.png')
        r = subprocess.run([tool, src, out], capture_output=True, text=True)
        if r.returncode != 0: sys.exit(f'paper_cutout: {r.stdout.strip() or r.stderr.strip()}')
    return np.asarray(Image.open(out).convert('L'), np.float32) / 255


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('src'); ap.add_argument('out')
    ap.add_argument('--edge', type=float); ap.add_argument('--rough', type=float, default=1.0)
    ap.add_argument('--subject', choices=('any', 'person'), default='any')
    ap.add_argument('--gray', action='store_true'); ap.add_argument('--shadow', action='store_true')
    ap.add_argument('--paper', default='#FBF9F4'); ap.add_argument('--max', type=int, default=1600)
    ap.add_argument('--seed', type=int, default=7)
    a = ap.parse_args()

    im = Image.open(a.src)
    rgba = np.asarray(im.convert('RGBA'), np.float32) / 255
    has_alpha = im.mode in ('RGBA', 'LA', 'PA') and (rgba[..., 3] < 0.98).mean() > 0.02
    m = rgba[..., 3] if has_alpha else vision_mask(a.src, a.subject)
    # photo check (the owner, Dec 10 2026: a person cutout only works on a clean photo; a camera or a mic around him read as 'weird').
    # Compare the any-subject mask with the person mask: subject pixels far outside the body = props; body pixels the subject mask
    # dropped = a prop in front split the body.
    checks = []
    if not has_alpha and a.subject == 'any':
        pm = vision_mask(a.src, 'person')
        if pm.shape != m.shape: pm = np.asarray(Image.fromarray((pm * 255).astype(np.uint8)).resize(m.shape[::-1], Image.LANCZOS), np.float32) / 255
        P_, S_ = pm > 0.5, m > 0.5
        if P_.mean() > 0.03:   # a person is in the photo (Dec 10 measures: headshot 0% / 0%, mic photo 12% extra, camera photo 26% of the body lost)
            extra = (S_ & ~ndimage.binary_dilation(P_, iterations=8)).sum() / P_.sum()
            lost = (P_ & ~S_).sum() / P_.sum()
            if extra > 0.05: checks.append(f'objects around the person ({100 * extra:.0f}% of the cutout is not him: a mic, a stand, a camera); these rarely look right, pick a cleaner photo')
            if lost > 0.08: checks.append(f'the cut drops {100 * lost:.0f}% of the body (something in front of him split it); these rarely look right, pick a cleaner photo')
    if m.shape != rgba.shape[:2]: m = np.asarray(Image.fromarray((m * 255).astype(np.uint8)).resize(rgba.shape[1::-1], Image.LANCZOS), np.float32) / 255

    # keep the subject's own pieces (drop specks the model calls foreground)
    lab, n = ndimage.label(m > 0.5)
    if n == 0: sys.exit('paper_cutout: no subject found in the photo')
    sizes = ndimage.sum(np.ones_like(m), lab, range(1, n + 1)); keep = np.isin(lab, 1 + np.flatnonzero(sizes >= 0.01 * sizes.max()))
    m = np.where(ndimage.binary_dilation(keep, iterations=3), m, 0)

    # work at the output size
    H0, W0 = m.shape; k = min(1.0, a.max / max(H0, W0))
    if k < 1:
        size = (round(W0 * k), round(H0 * k))
        rgba = np.asarray(Image.fromarray((rgba * 255).astype(np.uint8)).resize(size, Image.LANCZOS), np.float32) / 255
        m = np.asarray(Image.fromarray((m * 255).astype(np.uint8)).resize(size, Image.LANCZOS), np.float32) / 255
    H, W = m.shape
    edge = a.edge or max(10.0, 0.015 * max(H, W))
    hard = m > 0.5

    # sides where the subject runs off the photo stay flush (no paper past them)
    band = max(2, int(0.004 * max(H, W)))
    flush = {'top': hard[:band].mean() > 0.01, 'bottom': hard[-band:].mean() > 0.01,
             'left': hard[:, :band].mean() > 0.01, 'right': hard[:, -band:].mean() > 0.01}
    pad = int(edge * 2 + 12)
    P = {s: (0 if flush[s] else pad) for s in flush}
    Hp, Wp = H + P['top'] + P['bottom'], W + P['left'] + P['right']
    def put(x, fill=0):
        out = np.full((Hp, Wp) + x.shape[2:], fill, x.dtype); out[P['top']:P['top'] + H, P['left']:P['left'] + W] = x; return out
    hard_p, soft_p = put(hard), put(m)

    # paper: grow the subject by `edge`, fill small gaps, then cut it as straight snips with a little wobble
    grown = ndimage.distance_transform_edt(~hard_p) <= edge
    holes = ndimage.binary_fill_holes(grown) & ~grown
    hl, hn = ndimage.label(holes)
    if hn:
        hs = ndimage.sum(np.ones_like(hl), hl, range(1, hn + 1))
        grown |= np.isin(hl, 1 + np.flatnonzero(hs < (edge * 7) ** 2))
    rng = np.random.default_rng(a.seed)
    ss = 4   # supersample so the snipped polygon edge is clean
    cnts, _ = cv2.findContours(grown.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    big = np.zeros((Hp * ss, Wp * ss), np.uint8)
    for c in cnts:
        if cv2.contourArea(c) < (edge * 3) ** 2: continue
        snip = cv2.approxPolyDP(c, max(1.0, edge * 0.28 * max(a.rough, 0.15)), True).reshape(-1, 2).astype(np.float32)
        snip += rng.uniform(-1, 1, snip.shape) * edge * 0.16 * a.rough
        cv2.fillPoly(big, [np.round(snip * ss).astype(np.int32)], 255, lineType=cv2.LINE_AA)
    paper = np.asarray(Image.fromarray(big).resize((Wp, Hp), Image.LANCZOS), np.float32) / 255
    # never let a snip cut into the subject or leave the border thinner than ~40% of `edge`
    paper = np.maximum(paper, (ndimage.distance_transform_edt(~hard_p) <= edge * 0.4).astype(np.float32))
    for s in ('top', 'bottom', 'left', 'right'):   # flush sides: square the paper off at the photo edge
        if flush[s]:
            sl = {'top': (slice(0, 2), slice(None)), 'bottom': (slice(-2, None), slice(None)),
                  'left': (slice(None), slice(0, 2)), 'right': (slice(None), slice(-2, None))}[s]
            paper[sl] = np.maximum(paper[sl], grown[sl].astype(np.float32))

    # warm white with a faint grain
    pc = np.array([int(a.paper.lstrip('#')[i:i + 2], 16) for i in (0, 2, 4)], np.float32) / 255
    grain = ndimage.gaussian_filter(rng.normal(0, 1, (Hp, Wp)).astype(np.float32), 1.2) * 0.035 \
        + ndimage.gaussian_filter(rng.normal(0, 1, (Hp, Wp)).astype(np.float32), 9) * 0.05
    paper_rgb = np.clip(pc[None, None, :] * (1 + grain[..., None]), 0, 1)

    subj = put(rgba[..., :3])
    if a.gray:
        g = subj @ np.array([0.299, 0.587, 0.114], np.float32); subj = np.repeat(g[..., None], 3, 2)
    sa = np.clip(ndimage.gaussian_filter(soft_p, 0.6), 0, 1)[..., None]
    rgb = subj * sa + paper_rgb * (1 - sa)
    alpha = np.maximum(paper, sa[..., 0])

    if a.shadow:   # soft shadow below and slightly right, drawn under the paper
        sh = ndimage.gaussian_filter(np.roll(np.roll(alpha, int(edge * 0.8), 0), int(edge * 0.3), 1), edge * 1.1) * 0.38
        out_a = alpha + sh * (1 - alpha)
        rgb = np.where(out_a[..., None] > 0, rgb * (alpha / np.maximum(out_a, 1e-6))[..., None], 0)
        alpha = out_a

    # crop to the paper (flush sides were never padded)
    ys, xs = np.nonzero(alpha > 0.01)
    y0, y1, x0, x1 = max(0, ys.min() - 2), min(Hp, ys.max() + 3), max(0, xs.min() - 2), min(Wp, xs.max() + 3)
    out = np.dstack([rgb, alpha])[y0:y1, x0:x1]
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    Image.fromarray((np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8), 'RGBA').save(a.out)
    fl = [s for s in flush if flush[s]]
    side = [x for x in ('left', 'right', 'top') if flush[x]]
    if side: checks.append(f"the subject runs off the photo's {'/'.join(side)} edge, so the cutout has a straight cut there; best when only the bottom is cropped")
    print(f"{a.out} {out.shape[1]}x{out.shape[0]} edge {edge:.0f}px, mask {'from the PNG' if has_alpha else 'Vision ' + a.subject}"
          + (f", flush {'/'.join(fl)}" if fl else ''))
    for c in checks: print('check: ' + c)


if __name__ == '__main__':
    main()
