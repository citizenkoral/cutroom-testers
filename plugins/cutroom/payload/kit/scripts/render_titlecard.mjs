// render_titlecard.mjs spec.json outdir
// The opening or closing card of a whole video (16:9), as transparent PNG frames f000001.png ... with its build baked in.
// An opening card builds on over the held first frame, holds, then leaves in reverse to show the speaker; a closing
// card builds on over the held last frame and stays. Two looks:
//   plain  dark ground, a bar and a tag in the brand colour, the title in the brand's second font
//   paper  the handmade look: cream paper, a black tab, the title in a marker face with a highlighter swipe, the
//          course name and small lines in a handwriting face, a photo cutout (scripts/paper_cutout.py) with a strip of
//          tape, and on a closing card a taped sticky note
// spec: { width, height, fps, frames, role: "open"|"close", look, off (seconds the card starts to leave, open only),
//         tag, course, title: [lines], hl: [phrases], excuse, move: [lines], move_label, photo, paper,
//         brand: {font, font2, color, card_font}, style: {paper_color, ink, soft, accent, strike, note, title_size,
//         title_file, hand, hand_file, photo_h, photo_x, photo_y, photo_rot, tape} }
// Everything is laid out on a 1920x1080 board and scaled to the frame, so 1280x720 and 3840x2160 come out the same.
import fs from 'node:fs'; import path from 'node:path'; import os from 'node:os';
import { CFG, loadPuppeteer, chromePath, launchArgs } from './skillconfig.mjs';
const [specPath, outDir] = process.argv.slice(2);
const sp = JSON.parse(fs.readFileSync(specPath, 'utf8'));
const brand = Object.assign({}, CFG.brand, sp.brand || {});
const paper = (sp.look || 'plain') === 'paper', open = (sp.role || 'open') !== 'close';
const st = Object.assign(paper
  ? { paper_color: '#F1ECE2', ink: '#1B1815', soft: '#4A4239', accent: brand.color || '#EAC11E', strike: '#F15B46', note: '#F5D552', title_size: 150, photo_h: 1290, photo_y: 214, photo_rot: 2.2, tape: true }
  : { ground: '#141414', ink: '#F7F4EC', soft: '#A8A49A', accent: brand.color || '#FFD700', strike: brand.color || '#FFD700', title_size: 132, photo_h: 1000, photo_y: 110, photo_rot: 0, tape: false }, sp.style || {});
const expand = (p) => (typeof p === 'string' && p.startsWith('~') ? path.join(os.homedir(), p.slice(1)) : p);
const esc = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const mime = (p) => ({ '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp', '.ttf': 'font/ttf', '.otf': 'font/otf', '.woff2': 'font/woff2' }[path.extname(p).toLowerCase()] || 'application/octet-stream');
const dataUri = (p) => `data:${mime(p)};base64,${fs.readFileSync(p).toString('base64')}`;   // a blank page loads no file:// pictures or fonts
const file = (p) => { const q = expand(p); return q && fs.existsSync(q) ? q : null; };

// ---- faces: the title face is a FILE (brand.card_font or style.title_file); the hand face a file or an installed family
const faces = []; let titleFam = `'${brand.font2 || brand.font || 'Helvetica Neue'}', 'Helvetica Neue', Arial, sans-serif`, titleW = brand.font2_weight || 800;
let handFam = `'${st.hand || brand.font || 'Helvetica Neue'}', 'Helvetica Neue', Arial, sans-serif`;
const labelFam = `'${st.label_font || brand.font2 || 'Helvetica Neue'}', -apple-system, 'Helvetica Neue', Arial, sans-serif`;
if (paper) {
  const tf = file(st.title_file) || file(brand.card_font);
  if (tf) { faces.push(`@font-face{font-family:'TC Title';src:url(${dataUri(tf)})}`); titleFam = `'TC Title', ${handFam}`; titleW = 400; }
  else { titleFam = handFam; titleW = 700; }
}
if (st.title_font || file(st.title_file)) {      // a look names its own title face, a family or a file
  const tf = file(st.title_file); if (tf && !paper) faces.push(`@font-face{font-family:'TC Title';src:url(${dataUri(tf)})}`);
  if (tf) titleFam = `'TC Title', ${labelFam}`; else titleFam = `'${st.title_font}', ${labelFam}`;
  titleW = tf || /marker felt/i.test(st.title_font || '') ? 400 : 800;
}
const hf = file(st.hand_file);
if (hf) { faces.push(`@font-face{font-family:'TC Hand';src:url(${dataUri(hf)});font-weight:${st.hand_weight || 700}}`); handFam = `'TC Hand', ${handFam}`; if (paper && !st.title_font && !file(st.title_file) && !file(brand.card_font)) titleFam = handFam; }

// ---- the board
const W = 1920, H = 1080, scale = sp.width / W, x0 = 120;
const photo = file(sp.photo), paperImg = file(sp.paper);
const lines = (Array.isArray(sp.title) ? sp.title : String(sp.title || '').split('\n')).filter((l) => String(l).trim());
const hl = (Array.isArray(sp.hl) ? sp.hl : sp.hl ? [sp.hl] : []).filter(Boolean);
const move = (Array.isArray(sp.move) ? sp.move : sp.move ? [sp.move] : []).filter(Boolean);
const a = 0.35, off = open && sp.off != null ? sp.off : null;
const at = (o) => esc(JSON.stringify(o));
const outs = { copy: [], late: [] };            // filled while the board is built, so the leaving order is the reverse of the arriving order
let E = '';                                     // the elements, back to front
const el = (cls, css, inn, anim, extra = '') => { E += `<div class="e ${cls}" style="${css}" data-in="${at(anim)}" ${extra}>${inn}</div>`; };
const titleHtml = (line, i) => {
  for (const ph of hl) { const k = line.indexOf(ph);
    if (k >= 0) return `${esc(line.slice(0, k))}<span class="hl" data-at="${(a + 0.85 + 0.12 * i).toFixed(3)}"><i></i><b>${esc(ph)}</b></span>${esc(line.slice(k + ph.length))}`; }
  return esc(line);
};
const tw = photo ? 990 : 1680, ts = st.title_size, pitch = Math.round(ts * (paper ? 1.0 : 1.04));
const lightGround = /^#[0-9a-f]{6}$/i.test(st.ground || '') && [1, 3, 5].reduce((q, c, n) => q + parseInt(st.ground.slice(c, c + 2), 16) * [0.299, 0.587, 0.114][n], 0) > 110;      // dark corners suit a dark card only
let ground = '';
if (paper) {
  ground = `<div class="e g" data-in="${at({ at: 0, fx: 'wipe', dur: 0.55 })}" data-role="ground" style="left:0;top:0;width:${W}px;height:${H}px;background:${st.paper_color}">` +
    (paperImg ? `<img src="${dataUri(paperImg)}" style="position:absolute;inset:0;width:100%;height:100%;object-fit:cover;opacity:${st.paper_opacity ?? 0.5};mix-blend-mode:multiply">` : '') +
    `<svg width="${W}" height="${H}" style="position:absolute;inset:0;opacity:.5;mix-blend-mode:multiply"><filter id="n"><feTurbulence type="fractalNoise" baseFrequency=".9" numOctaves="3" seed="7"/><feColorMatrix values="0 0 0 0 .45  0 0 0 0 .38  0 0 0 0 .28  0 0 0 .5 0"/></filter><rect width="${W}" height="${H}" filter="url(#n)"/></svg>` +
    `<div style="position:absolute;inset:0;box-shadow:inset 0 0 220px rgba(90,70,40,.20)"></div></div>`;
} else {
  ground = `<div class="e g" data-in="${at({ at: 0, fx: 'wipe', dur: 0.55 })}" data-role="ground" style="left:0;top:0;width:${W}px;height:${H}px;background:${st.ground}">` +
    `<div style="position:absolute;inset:0;background:radial-gradient(1500px 1000px at 50% 45%,transparent 55%,rgba(0,0,0,${lightGround ? 0.05 : 0.35}) 100%)"></div></div>` +
    `<div class="e" data-in="${at({ at: 0.3, fx: 'drop', dur: 0.5, dist: 120 })}" data-role="late" style="left:0;top:0;width:26px;height:${H}px;background:${st.accent}"></div>`;
}
// photo (behind the copy, so a long title is never hidden by it)
if (photo) {
  const ph = st.photo_h, py = st.photo_y, dims = (() => { try { const b = fs.readFileSync(photo); if (b.readUInt32BE(12) === 0x49484452) return [b.readUInt32BE(16), b.readUInt32BE(20)]; } catch {} return [3, 4]; })();
  const pw = Math.round(ph * dims[0] / dims[1]), px = st.photo_x ?? (W - pw - 64);
  E += `<img class="e" src="${dataUri(photo)}" data-role="photo" data-rot="${st.photo_rot}" data-in="${at({ at: a + 0.6, fx: 'popup', dur: 0.55, dist: H - py + 60, tilt: 6 })}" style="left:${px}px;top:${py}px;width:${pw}px;height:${ph}px;transform-origin:50% 100%;filter:drop-shadow(0 16px 26px rgba(32,36,44,.42))">`;
  if (st.tape) E += `<div class="e" data-role="tape" data-rot="-7" data-in="${at({ at: a + 1.2, fx: 'pop', dur: 0.3 })}" style="left:${px + Math.round(pw * 0.64) - 100}px;top:${py - 16}px;width:200px;height:54px;background:${st.accent};opacity:.86"></div>`;
}
// tab / tag, course name, title, excuse or move
const tag = String(sp.tag || '').trim(), course = String(sp.course || '').trim();
let y = 92;
if (tag) { el('copy', `left:${x0}px;top:${y}px;padding:17px 28px 15px;white-space:nowrap;background:${paper ? st.ink : st.accent};color:${paper ? st.paper_color : st.on_accent || '#151515'};font:800 26px/1.15 ${labelFam};letter-spacing:.22em;text-transform:uppercase`, esc(tag), { at: a, fx: 'wipe', dur: 0.35 }, paper ? 'data-rot="-1.2"' : ''); y += 82; }
if (course) { el('copy', paper ? `left:${x0 + 6}px;top:${y}px;white-space:nowrap;color:${st.soft};font:700 50px/1.2 ${handFam}` : `left:${x0}px;top:${y + 8}px;white-space:nowrap;color:${st.soft};font:700 30px/1.2 ${labelFam};letter-spacing:.2em;text-transform:uppercase`, esc(course), { at: a + 0.15, fx: 'rise', dist: 14 }, paper ? 'data-rot="-1"' : ''); y += paper ? 84 : 70; }
else y += 24;
lines.forEach((line, i) => el('copy title', `left:${x0 - 2}px;top:${y + i * pitch}px;width:${tw}px;white-space:nowrap;color:${st.ink};font:${titleW} ${ts}px/1 ${titleFam};letter-spacing:${paper ? 0 : '-.02em'}`, titleHtml(String(line), i), { at: a + 0.3 + 0.14 * i, fx: 'rise' }));
y += lines.length * pitch;
if (sp.excuse) {
  E += `<div class="e copy" id="xq" data-rot="${paper ? -0.6 : 0}" data-in="${at({ at: a + 1.1, fx: 'rise', dist: 14 })}" style="left:${x0 + 6}px;top:${y + 46}px;max-width:${tw + 60}px;color:${st.soft};font:${paper ? `700 47px/1.3 ${handFam}` : `600 38px/1.35 ${labelFam}`}"><span id="xt">${esc(sp.excuse)}</span></div>`;
  E += `<svg class="e" id="xs" data-role="strike" data-at="${(a + 1.6).toFixed(3)}" width="${W}" height="${H}" style="left:0;top:0;overflow:visible"></svg>`;
}
if (move.length) {
  const label = esc(sp.move_label || 'Your move before then');
  if (paper) {
    const nh = 150 + 74 * move.length;
    E += `<div class="e copy" data-role="note" data-rot="-2.4" data-in="${at({ at: a + 1.15, fx: 'pop', dur: 0.4 })}" style="left:${x0 + 30}px;top:${y + 60}px;width:720px;height:${nh}px;box-sizing:border-box;padding:44px 46px;background:${st.note};box-shadow:0 24px 60px rgba(32,36,44,.22)">` +
      `<div style="font:800 24px/1 ${labelFam};letter-spacing:.22em;text-transform:uppercase;color:${st.ink}">${label}</div>` +
      move.map((m) => `<div style="margin-top:${move.indexOf(m) ? 4 : 26}px;white-space:nowrap;font:700 68px/1.05 ${handFam};color:${st.ink}">${esc(m)}</div>`).join('') + `</div>`;
    E += `<div class="e" data-role="tape" data-rot="3" data-in="${at({ at: a + 1.4, fx: 'pop', dur: 0.3 })}" style="left:${x0 + 280}px;top:${y + 36}px;width:200px;height:54px;background:${st.accent};opacity:.86"></div>`;
  } else {
    E += `<div class="e copy" data-in="${at({ at: a + 1.15, fx: 'rise', dist: 14 })}" style="left:${x0}px;top:${y + 56}px;max-width:${tw}px;border-left:6px solid ${st.accent};padding:4px 0 6px 30px">` +
      `<div style="font:800 22px/1 ${labelFam};letter-spacing:.22em;text-transform:uppercase;color:${st.accent};margin-bottom:16px">${label}</div>` +
      move.map((m) => `<div style="font:600 40px/1.25 ${labelFam};color:${st.ink}">${esc(m)}</div>`).join('') + `</div>`;
  }
}
const html = `<!doctype html><html><head><meta charset="utf-8"><style>${faces.join('')}
html,body{margin:0;background:transparent;overflow:hidden}
#board{position:absolute;left:0;top:0;width:${W}px;height:${H}px;transform-origin:0 0;transform:scale(${scale});overflow:hidden}
.e{position:absolute}
.hl{position:relative;display:inline-block;white-space:nowrap}
.hl i{position:absolute;left:-.07em;right:-.07em;top:${paper ? '.46em' : '.86em'};bottom:${paper ? '.04em' : '.02em'};background:${st.accent};transform-origin:0 50%;z-index:0}
.hl b{position:relative;font-weight:inherit;z-index:1}
</style></head><body><div id="board">${ground}${E}</div></body></html>`;

const puppeteer = loadPuppeteer(); const chrome = chromePath();
fs.mkdirSync(outDir, { recursive: true });
const browser = await puppeteer.launch({ executablePath: chrome, headless: true, args: [...launchArgs, '--allow-file-access-from-files'] });
const page = await browser.newPage(); await page.setViewport({ width: sp.width, height: sp.height, deviceScaleFactor: 1 });
await page.setContent(html, { waitUntil: 'load' });
await page.evaluate(() => document.fonts.ready);
// the build, as a function of time, inside the page: setT(t) puts every element where it is at t seconds
const settle = await page.evaluate((off, seedStrike, strikeColor) => {
  const clamp = (v) => Math.max(0, Math.min(1, v)), out3 = (p) => 1 - Math.pow(1 - p, 3);
  const back = (p) => { const c1 = 1.70158, c3 = c1 + 1; return 1 + c3 * Math.pow(p - 1, 3) + c1 * Math.pow(p - 1, 2); };
  const els = [...document.querySelectorAll('.e')].map((n) => ({ n, in: n.dataset.in ? JSON.parse(n.dataset.in) : null, rot: Number(n.dataset.rot || 0), role: n.dataset.role || (n.classList.contains('copy') ? 'copy' : '') }));
  // leaving, in reverse: note and strike fade first, the copy wipes away last line first, the photo sinks, the ground goes last
  if (off != null) {
    const copy = els.filter((e) => e.role === 'copy' || e.role === 'note').reverse();
    copy.forEach((e, i) => { e.out = { at: off + 0.04 * i, fx: 'wipel', dur: 0.3 }; });
    for (const e of els) {
      if (e.role === 'tape') e.out = { at: off, fx: 'fade', dur: 0.15 };
      if (e.role === 'strike') e.out = { at: off - 0.04, fx: 'fade', dur: 0.2 };
      if (e.role === 'photo') e.out = { at: off + 0.06, fx: 'popup', dur: 0.4, dist: e.in.dist, tilt: -6 };
      if (e.role === 'late') e.out = { at: off + 0.2, fx: 'fade', dur: 0.3 };
      if (e.role === 'ground') e.out = { at: off + 0.42, fx: 'wipel', dur: 0.45 };
    }
  }
  // the strike: one wobbly hand stroke through each line of the excuse, drawn on after the words land
  const xs = document.getElementById('xs'), xt = document.getElementById('xt'); let strokes = [];
  if (xs && xt) {
    const board = document.getElementById('board').getBoundingClientRect(), k = board.width / 1920;
    let s = seedStrike; const rnd = () => { s = (s * 16807) % 2147483647; return s / 2147483647; }, j = (v) => (rnd() - 0.5) * 2 * v;
    const rects = [...xt.getClientRects()].map((r) => ({ x: (r.left - board.left) / k, y: (r.top - board.top) / k, w: r.width / k, h: r.height / k }));
    rects.forEach((r, i) => {
      const yy = r.y + r.h * 0.54, xa = r.x - 10, xb = r.x + r.w + 10, n = 7, P = [];
      for (let q = 0; q <= n; q++) P.push([xa + (xb - xa) * q / n + j(2), yy + j(5) - (q / n - 0.5) * 6]);
      let d = `M${P[0][0].toFixed(1)} ${P[0][1].toFixed(1)}`;
      for (let q = 0; q < P.length - 1; q++) { const p0 = P[Math.max(0, q - 1)], p1 = P[q], p2 = P[q + 1], p3 = P[Math.min(P.length - 1, q + 2)];
        d += ` C${(p1[0] + (p2[0] - p0[0]) / 6).toFixed(1)} ${(p1[1] + (p2[1] - p0[1]) / 6).toFixed(1)} ${(p2[0] - (p3[0] - p1[0]) / 6).toFixed(1)} ${(p2[1] - (p3[1] - p1[1]) / 6).toFixed(1)} ${p2[0].toFixed(1)} ${p2[1].toFixed(1)}`; }
      const p = document.createElementNS('http://www.w3.org/2000/svg', 'path'); p.setAttribute('d', d); p.setAttribute('fill', 'none'); p.setAttribute('stroke', strikeColor);
      p.setAttribute('stroke-width', 9); p.setAttribute('stroke-linecap', 'round'); xs.appendChild(p); strokes.push({ p, L: p.getTotalLength(), at: Number(xs.dataset.at) + 0.3 * i });
    });
  }
  const marks = [...document.querySelectorAll('.hl')].map((n) => ({ bar: n.querySelector('i'), at: Number(n.dataset.at) }));
  const fx = (kind, p, o) => {
    const s = { op: 1, tx: 0, ty: 0, sc: 1, clip: 'none', rz: 0 };
    if (kind === 'fade') s.op = p; else if (kind === 'rise') { s.op = p; s.ty = (1 - p) * (o.dist ?? 24); } else if (kind === 'drop') { s.op = p; s.ty = -(1 - p) * (o.dist ?? 24); }
    else if (kind === 'wipe') s.clip = `inset(-40% ${((1 - p) * 102).toFixed(3)}% -40% -4%)`; else if (kind === 'wipel') s.clip = `inset(-40% -4% -40% ${((1 - p) * 102).toFixed(3)}%)`;
    else if (kind === 'pop') { s.op = p; s.sc = 0.96 + 0.04 * p; }
    else if (kind === 'popup') { s.ty = p <= 1 ? (1 - p) * (o.dist ?? 720) : -(p - 1) * 260; s.rz = (1 - p) * (o.tilt ?? 5); }
    return s;
  };
  window.setT = (t) => {
    for (const e of els) {
      let s = { op: 1, tx: 0, ty: 0, sc: 1, clip: 'none', rz: 0 }, hidden = false;
      if (e.in) { const raw = (t - e.in.at) / (e.in.dur ?? 0.45); if (raw <= 0) hidden = true; else s = fx(e.in.fx, e.in.fx === 'popup' ? back(clamp(raw)) : out3(clamp(raw)), e.in); }
      if (e.out && t >= e.out.at) { const p = 1 - out3(clamp((t - e.out.at) / e.out.dur)); if (p <= 0) hidden = true; else s = fx(e.out.fx, p, e.out); }
      const base = e.role === 'tape' || e.role === 'strike' ? Number(e.n.style.opacity || 1) : 1;
      if (e.n.dataset.o === undefined) e.n.dataset.o = e.n.style.opacity || '1';
      e.n.style.visibility = hidden ? 'hidden' : 'visible'; e.n.style.opacity = String(Number(e.n.dataset.o) * s.op);
      e.n.style.transform = `translate(${s.tx.toFixed(2)}px,${s.ty.toFixed(2)}px) rotate(${(e.rot + s.rz).toFixed(3)}deg) scale(${s.sc.toFixed(4)})`; e.n.style.clipPath = s.clip;
    }
    for (const m of marks) m.bar.style.transform = `scaleX(${out3(clamp((t - m.at) / 0.42)).toFixed(4)})`;
    for (const k of strokes) { const p = out3(clamp((t - k.at) / 0.45)); k.p.style.strokeDasharray = `${k.L + 1} ${k.L + 1}`; k.p.style.strokeDashoffset = ((k.L + 1) * (1 - p)).toFixed(2); }
  };
  // when the build is finished (every arrival, mark and stroke), and when the first thing starts to leave
  const ends = els.filter((e) => e.in).map((e) => e.in.at + (e.in.dur ?? 0.45)).concat(marks.map((m) => m.at + 0.42), strokes.map((k) => k.at + 0.45));
  const firstOut = Math.min(...els.filter((e) => e.out).map((e) => e.out.at), Infinity);
  return { built: Math.max(...ends, 0), firstOut: Number.isFinite(firstOut) ? firstOut : null };
}, off, 11, st.strike);
let shots = 0, held = null;
for (let i = 0; i < sp.frames; i++) {
  const t = i / sp.fps, png = path.join(outDir, `f${String(i + 1).padStart(6, '0')}.png`);
  const still = t > settle.built + 1 / sp.fps && (settle.firstOut == null || t < settle.firstOut - 0.05);     // nothing moves: one picture, linked
  if (still && held) { try { fs.linkSync(held, png); } catch { fs.copyFileSync(held, png); } continue; }
  await page.evaluate((tt) => window.setT(tt), t);
  await page.screenshot({ path: png, omitBackground: true }); shots++;
  held = still ? png : null;
}
await browser.close();
console.log(`title card frames: ${sp.frames} (${shots} drawn, ${sp.frames - shots} held) -> ${outDir}; built by ${settle.built.toFixed(2)}s` + (settle.firstOut != null ? `, leaves from ${settle.firstOut.toFixed(2)}s` : ''));
