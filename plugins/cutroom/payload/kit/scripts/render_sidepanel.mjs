// render_sidepanel.mjs spec.json outdir
// The words of a side panel on a wide video, as transparent PNG frames f000001.png ... The paper under them and the
// speaker moving over are done by assemble.py; this draws only the type, so a point can appear as it is said and be
// struck out as it is dealt with. The list is laid out complete from the first frame: nothing moves when a point lands.
// spec: { width, height, fps, frames, x, w (the panel, on a 1920x1080 board), start (seconds before anything appears), off (seconds everything leaves, or null),
//         kicker, title: [lines], hl: [phrases], items: [{text, tag, at, strike}], numbered, note: {text: [lines], label, at},
//         style: {ink, soft, accent, strike, note, note_ink, mark, title_font, title_file, hand, hand_file, label_font, title_case, size} }
import fs from 'node:fs'; import path from 'node:path'; import os from 'node:os';
import { CFG, loadPuppeteer, chromePath, launchArgs } from './skillconfig.mjs';
const [specPath, outDir] = process.argv.slice(2);
const sp = JSON.parse(fs.readFileSync(specPath, 'utf8')), brand = Object.assign({}, CFG.brand, sp.brand || {});
const st = Object.assign({ ink: '#F6F4EE', soft: '#A9ADB2', accent: brand.color || '#FFD700', strike: '#E2452F', note: '#F5D552', size: 1 }, sp.style || {});
const esc = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const file = (p) => { if (typeof p !== 'string' || !p) return null; const q = p.startsWith('~') ? path.join(os.homedir(), p.slice(1)) : p; return fs.existsSync(q) ? q : null; };
const uri = (p) => `data:font/${path.extname(p).slice(1).toLowerCase()};base64,${fs.readFileSync(p).toString('base64')}`;
const faces = [], fam = (name, f, alias) => { const q = file(f); if (q) { faces.push(`@font-face{font-family:'${alias}';src:url(${uri(q)})}`); return `'${alias}','Helvetica Neue',sans-serif`; } return `'${name || brand.font2 || 'Helvetica Neue'}','Helvetica Neue',sans-serif`; };
const T = fam(st.title_font, st.title_file, 'SP Title'), HAND = fam(st.hand || brand.font, st.hand_file, 'SP Hand'), L = fam(st.label_font);
const hand = /marker|hand|noteworthy|chalk/i.test(String(st.title_font || st.title_file || '')), tw = st.title_file || /marker felt/i.test(st.title_font || '') ? 400 : 800;
const W = 1920, H = 1080, lines = (Array.isArray(sp.title) ? sp.title : [sp.title]).filter((x) => String(x || '').trim()), items = (sp.items || []).filter((x) => x && String(x.text || '').trim()), hl = [].concat(sp.hl || []).filter(Boolean);
const s0 = sp.start || 0, at = (t, fx, dur, dist) => esc(JSON.stringify({ at: t, fx, dur, dist })), up = st.title_case === 'upper' ? 'text-transform:uppercase;' : '';
const mark = (line, t) => { for (const ph of hl) { const k = line.indexOf(ph); if (k >= 0) return `${esc(line.slice(0, k))}<span class="hl" data-at="${t}"><i></i><b>${esc(ph)}</b></span>${esc(line.slice(k + ph.length))}`; } return esc(line); };
let B = '';
if (sp.kicker) B += `<div class="e" data-in="${at(s0, 'wipe', 0.4)}" style="font:800 23px/1.3 ${L};letter-spacing:.2em;text-transform:uppercase;color:${st.accent};margin-bottom:calc(20px*var(--k))">${esc(sp.kicker)}</div>`;
lines.forEach((l, i) => { B += `<div class="e" data-in="${at(s0 + 0.08 + 0.1 * i, 'wipe', 0.45)}" style="font:${tw} calc(${hand ? 84 : 78}px*var(--k))/1.06 ${T};${hand ? '' : 'letter-spacing:-.015em;'}${up}color:${st.ink}">${mark(String(l), (s0 + 0.55 + 0.1 * i).toFixed(3))}</div>`; });
if (items.length) {
  B += `<div style="height:calc(${lines.length ? 40 : 12}px*var(--k))"></div>`;
  items.forEach((it, i) => {
    B += `<div class="e item" data-i="${i}" data-in="${at(it.at ?? s0 + 0.5 + 0.25 * i, 'rise', 0.4, 16)}" style="display:flex;gap:26px;align-items:baseline;margin-bottom:calc(30px*var(--k))">` +
      (sp.numbered ? `<div style="flex:none;font:800 24px/1 ${L};color:${st.accent};letter-spacing:.04em">${String(i + 1).padStart(2, '0')}</div>` : '') +
      `<div style="min-width:0">` + (it.tag ? `<div class="tag" style="font:800 19px/1.5 ${L};letter-spacing:.18em;text-transform:uppercase;color:${st.soft}">${esc(it.tag)}</div>` : '') +
      `<div class="tx" ${it.strike != null ? `data-strike="${it.strike}"` : ''} style="display:inline;font:700 calc(43px*var(--k))/1.28 ${st.item_font === 'hand' ? HAND : L};color:${st.ink}">${esc(it.text)}</div></div></div>`;
  });
}
if (sp.note && [].concat(sp.note.text || []).join('')) {
  const nt = [].concat(sp.note.text);
  B += `<div class="e" data-rot="-1.6" data-in="${at(sp.note.at ?? s0 + 1, 'pop', 0.35)}" style="align-self:flex-start;max-width:92%;margin-top:calc(26px*var(--k));padding:26px 34px 24px;background:${st.note};box-shadow:0 14px 30px rgba(0,0,0,.28)">` +
    (sp.note.label ? `<div style="font:800 18px/1.4 ${L};letter-spacing:.18em;text-transform:uppercase;color:${st.note_ink || '#1B1815'};margin-bottom:8px">${esc(sp.note.label)}</div>` : '') +
    nt.map((n) => `<div style="font:700 calc(50px*var(--k))/1.12 ${HAND};color:${st.note_ink || '#1B1815'}">${esc(n)}</div>`).join('') + `</div>`;
}
const pad = 84, html = `<!doctype html><html><head><meta charset="utf-8"><style>${faces.join('')}
html,body{margin:0;background:transparent;overflow:hidden}#board{position:absolute;left:0;top:0;width:${W}px;height:${H}px;transform-origin:0 0;transform:scale(${sp.width / W})}
#p{--k:${st.size};position:absolute;left:${sp.x + pad}px;top:0;width:${sp.w - pad * 2}px;height:${H}px;display:flex;flex-direction:column;justify-content:center;box-sizing:border-box;padding:70px 0}
.hl{position:relative;display:inline-block;white-space:nowrap}.hl i{position:absolute;left:-.07em;right:-.07em;top:${hand ? '.42em' : '.62em'};bottom:0;background:${st.mark || '#EAC11E'};opacity:${hand ? 1 : 0.9};transform-origin:0 50%}.hl b{position:relative;font-weight:inherit}
svg{position:absolute;left:0;top:0;overflow:visible}</style></head><body><div id="board"><div id="p">${B}</div><svg id="xs" width="${W}" height="${H}"></svg></div></body></html>`;
fs.mkdirSync(outDir, { recursive: true });
const browser = await loadPuppeteer().launch({ executablePath: chromePath(), headless: true, args: [...launchArgs] });
const page = await browser.newPage(); await page.setViewport({ width: sp.width, height: sp.height, deviceScaleFactor: 1 });
await page.setContent(html, { waitUntil: 'load' }); await page.evaluate(() => document.fonts.ready);
const got = await page.evaluate((off, color) => {
  const clamp = (v) => Math.max(0, Math.min(1, v)), o3 = (p) => 1 - Math.pow(1 - p, 3), P = document.getElementById('p');
  // too much for the panel: everything shrinks together until it fits, and what still does not is said out loud
  let k = Number(getComputedStyle(P).getPropertyValue('--k')) || 1; const wide = () => [...P.querySelectorAll('.e')].some((e) => e.scrollWidth > P.clientWidth + 2);
  while ((P.scrollHeight > 1081 || wide()) && k > 0.58) { k -= 0.03; P.style.setProperty('--k', k.toFixed(2)); }
  const els = [...document.querySelectorAll('.e')].map((n) => ({ n, a: JSON.parse(n.dataset.in), rot: Number(n.dataset.rot || 0) })), board = document.getElementById('board').getBoundingClientRect(), sc = board.width / 1920;
  let seed = 11; const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; }, j = (v) => (rnd() - 0.5) * 2 * v, strokes = [];
  for (const x of document.querySelectorAll('[data-strike]')) [...x.getClientRects()].forEach((r, i) => {
    const xa = (r.left - board.left) / sc - 10, xb = (r.right - board.left) / sc + 12, y = (r.top - board.top + r.height * 0.54) / sc, n = 6; let d = '';
    const pt = Array.from({ length: n + 1 }, (_, q) => [xa + (xb - xa) * q / n + j(2), y + j(4) - (q / n - 0.5) * 6]);
    pt.forEach((p, q) => { if (!q) { d = `M${p[0].toFixed(1)} ${p[1].toFixed(1)}`; return; } const a = pt[q - 1], m = [(a[0] + p[0]) / 2, (a[1] + p[1]) / 2]; d += ` Q${a[0].toFixed(1)} ${a[1].toFixed(1)} ${m[0].toFixed(1)} ${m[1].toFixed(1)}`; if (q === n) d += ` L${p[0].toFixed(1)} ${p[1].toFixed(1)}`; });
    const p = document.createElementNS('http://www.w3.org/2000/svg', 'path'); for (const [q, v] of Object.entries({ d, fill: 'none', stroke: color, 'stroke-width': 7, 'stroke-linecap': 'round' })) p.setAttribute(q, v);
    document.getElementById('xs').appendChild(p); strokes.push({ p, L: p.getTotalLength(), at: Number(x.dataset.strike) + 0.25 * i });
  });
  const marks = [...document.querySelectorAll('.hl')].map((n) => ({ i: n.querySelector('i'), at: Number(n.dataset.at) }));
  const times = []; for (const e of els) times.push([e.a.at, e.a.at + e.a.dur]); for (const s of strokes) times.push([s.at, s.at + 0.4]); for (const m of marks) times.push([m.at, m.at + 0.4]); if (off != null) times.push([off, off + 0.25]);
  window.setT = (t) => {
    const gone = off != null ? clamp((t - off) / 0.22) : 0; document.getElementById('board').style.opacity = String(1 - gone);
    for (const e of els) { const raw = (t - e.a.at) / e.a.dur, p = o3(clamp(raw)); e.n.style.visibility = raw <= 0 ? 'hidden' : 'visible'; let tr = `rotate(${e.rot}deg)`;
      if (e.a.fx === 'wipe') e.n.style.clipPath = p >= 1 ? 'none' : `inset(-30% ${((1 - p) * 102).toFixed(2)}% -30% -4%)`; else { e.n.style.opacity = String(p); tr = (e.a.fx === 'rise' ? `translateY(${((1 - p) * (e.a.dist || 16)).toFixed(2)}px) ` : `scale(${(0.94 + 0.06 * p).toFixed(4)}) `) + tr; }
      e.n.style.transform = tr; }
    for (const s of strokes) { const p = o3(clamp((t - s.at) / 0.4)); s.p.style.visibility = p > 0 ? 'visible' : 'hidden'; s.p.style.strokeDasharray = `${s.L + 1} ${s.L + 1}`; s.p.style.strokeDashoffset = ((s.L + 1) * (1 - p)).toFixed(2); }
    for (const m of marks) m.i.style.transform = `scaleX(${o3(clamp((t - m.at) / 0.4)).toFixed(4)})`;
  };
  return { times, k, over: P.scrollHeight > 1081 || wide() };
}, sp.off ?? null, st.strike);
let shots = 0, held = null; const moving = (t) => got.times.some(([a, b]) => t >= a - 1 / sp.fps && t <= b + 1 / sp.fps);
for (let i = 0; i < sp.frames; i++) {
  const t = i / sp.fps, png = path.join(outDir, `f${String(i + 1).padStart(6, '0')}.png`);
  if (!moving(t) && held) { try { fs.linkSync(held, png); } catch { fs.copyFileSync(held, png); } continue; }
  await page.evaluate((x) => window.setT(x), t); await page.screenshot({ path: png, omitBackground: true }); shots++; held = moving(t) ? null : png;
}
await browser.close();
console.log(`side panel frames: ${sp.frames} (${shots} drawn, ${sp.frames - shots} held), type at ${Math.round(got.k * 100)} %` + (got.over ? '\nWARN side panel: the words do not fit the panel; use fewer or shorter points' : ''));
