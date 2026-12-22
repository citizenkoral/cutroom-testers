// render_overlay.mjs spec.json outdir
// Renders one overlay as transparent PNG frames with its entrance/exit animation baked in, using Chrome.
// Free overlays (on top of the speaker): mini reel / image / GIF / text chip / arrow, and the callout pack: counter (number
// counts up, optional label = stat tile), highlight (pull-quote, words light up as said), lower (lower third), chapter (title card), circle (hand-drawn ring).
// Stage overlays (spec.box = {w,h}, placed by assemble.py in the stage above the speaker): video (archive/stock, frames
// pre-scaled to cover the box), screen (recording fitted inside the box), chart (bar/line from numbers), card (title +
// list), logos (row of PNGs), and the full-frame endcard. Each stage type animates its own content (bars grow, lines
// draw, list items and logos stagger in); the outer anim is a hard cut by default.
// spec: { width, height, fps, frames, type, framesDir | file | files | text | title | items | chart | logo | sub,
//         box: {w,h}, style: { w, h, x, y, rotate, radius, shadow, bezel, fit, font, size, color, bg, padding, mono }, anim: { in, out, inFrames, outFrames } }
import fs from 'node:fs'; import crypto from 'node:crypto'; import path from 'node:path';
import { CFG, loadPuppeteer, chromePath, launchArgs } from './skillconfig.mjs';
const [specPath, outDir] = process.argv.slice(2);
const sp = JSON.parse(fs.readFileSync(specPath, 'utf8'));
const brand = Object.assign({}, CFG.brand, sp.brand || {});   // brand font / colour / weight: config.json, overridden by the plan's "brand"
const st = Object.assign({ w: 380, x: 0.78, y: 0.62, rotate: 4, radius: 28, shadow: true, bezel: true, font: brand.font, size: 60, color: brand.color, bg: 'rgba(20,20,20,0.92)', padding: '10px 26px', weight: brand.weight,
  mono: brand.font2 ? `'${brand.font2}'` : 'Menlo', sans: brand.font2 ? `'${brand.font2}', -apple-system, 'Helvetica Neue', Arial, sans-serif` : "-apple-system, 'Helvetica Neue', Arial, sans-serif",
  track: brand.font2 ? '.06em' : '.12em', weight2: brand.font2_weight || 700, text: '#FFFFFF', muted: '#9a9a9a', dim: '#3a3a3a', fit: 'cover' }, sp.style || {});
// Two fonts per video (Oct 29 2026): brand.font (handwriting) for anything that reads as a note, and brand.font2 for labels,
// kickers, quotes and chips. st.mono / st.sans both resolve to font2 so no third face sneaks in; st.track is the small-label tracking.
const an = Object.assign({ in: 'pop', out: 'pop', inFrames: 6, outFrames: 5 }, sp.anim || {});
const box = sp.box || null;
const puppeteer = loadPuppeteer(); const chrome = chromePath();
fs.mkdirSync(outDir, { recursive: true });
const browser = await puppeteer.launch({ executablePath: chrome, headless: true, args: [...launchArgs, '--allow-file-access-from-files'] });
const page = await browser.newPage(); await page.setViewport({ width: sp.width, height: sp.height, deviceScaleFactor: 1 });
const clamp = (v) => Math.max(0, Math.min(1, v));
const ease = (p) => 1 - Math.pow(1 - p, 3);                       // ease-out cubic
const overshoot = (p) => 1 + 0.18 * Math.sin(Math.PI * Math.min(1, p)) * (1 - p); // tiny bounce
const ICONS = {   // pictogram glyphs for type "pictos": stroke figures in currentColor, h = rendered height
  hiker: (h) => `<svg viewBox="0 0 64 80" height="${h}" style="display:block;overflow:visible"><g fill="none" stroke="currentColor" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"><circle cx="30" cy="11" r="8" fill="currentColor" stroke="none"/><rect x="33" y="21" width="15" height="24" rx="5" fill="currentColor" stroke="none"/><path d="M30 20 L28 46 M28 46 L16 73 M28 46 L41 71 M29 27 L14 39 M29 27 L44 37 M13 34 L10 75"/></g></svg>`,
  backpack: (h) => `<svg viewBox="0 0 64 80" height="${h}" style="display:block;overflow:visible"><g fill="currentColor"><path d="M10 26 a22 16 0 0 1 44 0 v42 a8 8 0 0 1 -8 8 h-28 a8 8 0 0 1 -8 -8z"/><path d="M24 12 a8 8 0 0 1 16 0 v3 h-5 v-3 a3 3 0 0 0 -6 0 v3 h-5z"/><path d="M4 40 h6 v26 h-6 a4 4 0 0 1 -4 -4 v-18 a4 4 0 0 1 4 -4z M54 40 h6 a4 4 0 0 1 4 4 v18 a4 4 0 0 1 -4 4 h-6z"/></g><g fill="none" stroke="#1b1b1b" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" opacity=".6"><path d="M12 40 h40"/><rect x="18" y="48" width="28" height="22" rx="5"/><path d="M26 59 h12"/></g></svg>`,
  person: (h) => `<svg viewBox="0 0 64 80" height="${h}" style="display:block"><g fill="currentColor"><circle cx="32" cy="12" r="10"/><path d="M14 36 a18 14 0 0 1 36 0 v22 h-8 v20 h-8 v-20 h-4 v20 h-8 v-20 h-8 z"/></g></svg>`,
  star: (h) => `<svg viewBox="0 0 64 64" height="${h}" style="display:block"><path fill="currentColor" d="M32 4 l8.5 18.6 20.3 2.2 -15.1 13.8 4.2 20 -17.9 -10.2 -17.9 10.2 4.2 -20 -15.1 -13.8 20.3 -2.2z"/></svg>`,
  heart: (h) => `<svg viewBox="0 0 64 64" height="${h}" style="display:block"><path fill="currentColor" d="M32 58 C10 42 2 32 2 20 A14 14 0 0 1 32 14 A14 14 0 0 1 62 20 C62 32 54 42 32 58z"/></svg>`,
  check: (h) => `<svg viewBox="0 0 64 64" height="${h}" style="display:block"><path d="M10 34 L26 50 L56 14" fill="none" stroke="currentColor" stroke-width="9" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
  dot: (h) => `<svg viewBox="0 0 64 64" height="${h}" style="display:block"><circle cx="32" cy="32" r="22" fill="currentColor"/></svg>`,
};
function pose(i) {                                                   // scale, opacity, dx, rotateY for frame i
  const n = sp.frames; let s = 1, o = 1, dx = 0, dy = 0, ry = 0; const dist = an.dist || 900;   // slide-up/down travel in px (off-canvas by default)
  if (an.in !== 'cut' && an.in !== 'none' && i < an.inFrames) { const p = ease((i + 1) / an.inFrames); if (an.in === 'pop') { s = 0.6 + 0.4 * p; s *= overshoot(p); o = Math.min(1, p * 1.6); }
    if (an.in === 'slide-left') { dx = -(1 - p) * 500; o = p; } if (an.in === 'slide-right') { dx = (1 - p) * 500; o = p; } if (an.in === 'fade') o = p;
    if (an.in === 'slide-up') dy = (1 - p) * dist; if (an.in === 'slide-down') dy = -(1 - p) * dist;   // from below / from above, no fade (a cutout rising into frame)
    if (an.in === 'pop-up') { const r = (i + 1) / an.inFrames, c1 = 1.45, q = 1 + (c1 + 1) * Math.pow(r - 1, 3) + c1 * Math.pow(r - 1, 2);
      dy = q <= 1 ? (1 - q) * dist : -(q - 1) * (an.over || 260); }   // paper cutout (Dec 10 2026): rises, overshoots ~20 px, settles; inFrames ~14. A bottom-anchored cutout needs ~30 px below the frame
    if (an.in === 'orbit') { ry = -95 * (1 - p); o = Math.min(1, p * 1.4); s = 0.9 + 0.1 * p; } }   // swings in around its vertical axis
  if (an.out !== 'cut' && an.out !== 'none' && i >= n - an.outFrames) { const p = (n - i) / an.outFrames; if (an.out === 'pop') { s = p > 0.85 ? 1 + 0.5 * (1 - p) : 0.15 + 0.85 * Math.pow(p / 0.85, 1.6); o = p < 0.25 ? p / 0.25 : 1; }   // pop OUT (the owner, Nov 4 2026): a small anticipation bulge, then a decisive shrink while solid; only the last frame or two fade if (an.out === 'fade') o = p;
    if (an.out === 'orbit') { ry = 95 * (1 - p); o = p; }
    if (an.out === 'slide-down') dy = (1 - p) * dist; if (an.out === 'slide-up') dy = -(1 - p) * dist; }
  if (an.spin) ry += 360 * i / (an.spinFrames || 72);                 // keeps turning (one turn per spinFrames)
  return { s, o, dx, dy, ry };
}
const reelFrames = (sp.type === 'video' || sp.type === 'screen') ? fs.readdirSync(sp.framesDir).filter(f => f.endsWith('.png') && !f.startsWith('._')).sort() : [];
const bezelCss = st.bezel ? `border:10px solid #111;box-shadow:0 0 0 2px #2a2a2a${st.shadow ? ',0 30px 60px rgba(0,0,0,.55)' : ''};` : (st.shadow ? ((sp.type === 'image' && String(sp.file || '').toLowerCase().endsWith('.png')) ? 'filter:drop-shadow(0 22px 36px rgba(0,0,0,.5));' : 'box-shadow:0 30px 60px rgba(0,0,0,.55);') : '');   // a transparent PNG (cutout) gets a shape shadow, not a box
const dataUri = (p) => 'data:image/' + (p.toLowerCase().endsWith('.png') ? 'png' : 'jpeg') + ';base64,' + fs.readFileSync(p).toString('base64');
const imgCache = new Map(); const img = (p) => { if (!imgCache.has(p)) imgCache.set(p, dataUri(p)); return imgCache.get(p); };
const blinkOn = (i) => Math.floor(i / (st.blinkFrames || 6)) % 2 === 0;
const esc = (s) => String(s ?? '').replace(/&(?!amp;|lt;|gt;)/g, '&amp;').replace(/<(?!br\s*\/?>|\/?b>|\/?i>|\/?span[^>]*>)/g, '&lt;');
const fmtNum = (v, c) => `${c.prefix || ''}${Number.isInteger(v) ? v : (+v).toFixed(1)}${c.suffix || ''}`;
const stageWrap = (innerHtml, extra = '') => `<div style="position:relative;width:${box.w}px;height:${box.h}px;background:${st.bg};overflow:hidden;box-sizing:border-box;${extra}">${innerHtml}</div>`;
let drawProg = 1;
const inner = (i) => {   // frames are embedded as data URIs: Chrome will not load file:// images into a blank page
  const srcImg = (sp.type === 'video' || sp.type === 'screen') ? img(path.join(sp.framesDir, reelFrames[Math.min(i, reelFrames.length - 1)])) : sp.type === 'image' ? img(sp.file) : null;
  if (srcImg && box && sp.type === 'screen')   // user-supplied screen recording fitted inside the stage, like a window
    return stageWrap(`<img src="${srcImg}" style="position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);max-width:${st.fit === 'cover' ? '100%' : '94%'};max-height:${st.fit === 'cover' ? '100%' : '90%'};object-fit:${st.fit};border-radius:${st.radius || 14}px;box-shadow:0 24px 60px rgba(0,0,0,.6)">`);
  if (srcImg && box)   // archive / stock / image filling the stage (frames were pre-scaled to cover or fit the box)
    return stageWrap(`<img src="${srcImg}" style="position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);width:${st.fit === 'contain' ? 'auto' : '100%'};height:${st.fit === 'contain' ? '100%' : '100%'};object-fit:${st.fit}">`);
  if (srcImg && st.fill === 'blur')   // full-screen cutaway: blurred, darkened copy fills the frame behind the media
    return `<div style="position:relative;width:${sp.width}px;height:${sp.height}px;overflow:hidden;background:#000">
      <img src="${srcImg}" style="position:absolute;left:-10%;top:-10%;width:120%;height:120%;object-fit:cover;filter:blur(42px) brightness(.55)">
      <img src="${srcImg}" style="position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);width:${st.w}px;border-radius:${st.radius}px"></div>`;
  if (srcImg) return `<img src="${srcImg}" style="display:block;width:${st.w}px;${st.h ? `height:${st.h}px;object-fit:${st.fit || 'cover'}` : ''}">`;
  if (sp.type === 'arrow') {           // hand-style curved arrow, wiggles; points up by default, rotate it to aim
    const wig = st.rotate + 6 * Math.sin(i / 2.5); const sz = st.w || 140;
    return `<svg width="${sz}" height="${sz}" viewBox="0 0 100 100" style="display:block;transform:rotate(${wig}deg);filter:drop-shadow(0 6px 10px rgba(0,0,0,.5))">
      <path d="M22 90 C 26 55, 48 34, 76 14" stroke="${st.color}" stroke-width="9" fill="none" stroke-linecap="round"/>
      <path d="M54 14 L78 12 L74 36" stroke="${st.color}" stroke-width="9" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
  }
  const pad = st.pad ?? Math.round(box ? Math.min(box.w, box.h) * 0.075 : 60);
  const titleHtml = (t, size = 56) => t ? `<div style="font-family:'${st.font}',Arial,sans-serif;font-weight:${st.weight};font-size:${size}px;line-height:1.1;color:${st.text}">${esc(t)}</div>` : '';
  const subHtml = (t) => t ? `<div style="font-family:${st.mono},monospace;font-size:26px;letter-spacing:.04em;color:${st.muted};margin-top:10px">${esc(t)}</div>` : '';
  if (sp.type === 'chart') {           // bar / line chart from numbers in the plan; bars grow in, the line draws on
    const c = Object.assign({ kind: 'bar', labels: [], values: [], highlight: null, title: '', sub: '' }, sp.chart || {});
    const vals = c.values.map(Number); const vmax = Math.max(...vals, 1e-9); const vmin = Math.min(...vals, 0);
    const head = `<div style="margin-bottom:28px">${titleHtml(c.title || sp.title)}${subHtml(c.sub || sp.sub)}</div>`;
    const areaH = box.h - 2 * pad - (c.title || sp.title ? 90 : 0) - (c.sub || sp.sub ? 40 : 0);
    if (c.kind === 'line') {
      const w = box.w - 2 * pad, h = areaH - 70, n = vals.length;
      const px = (j) => (n > 1 ? j / (n - 1) : 0.5) * (w - 40) + 20; const py = (v) => h - 20 - ((v - vmin) / (vmax - vmin || 1)) * (h - 60);
      const d = vals.map((v, j) => `${j ? 'L' : 'M'}${px(j).toFixed(1)} ${py(v).toFixed(1)}`).join(' ');
      const last = n - 1; const dot = drawProg >= 0.999 ? `<circle cx="${px(last)}" cy="${py(vals[last])}" r="11" fill="${st.color}"/>` : '';
      const labs = c.labels.length ? `<div style="display:flex;justify-content:space-between;font-family:${st.mono},monospace;font-size:24px;color:${st.muted};letter-spacing:.04em;margin-top:8px"><span>${esc(c.labels[0])}</span><span>${esc(c.labels[c.labels.length - 1])}</span></div>` : '';
      const vlab = `<div style="position:absolute;right:${pad}px;top:${pad + (c.title || sp.title ? 90 : 0) + (c.sub || sp.sub ? 40 : 0)}px;font-family:${st.mono},monospace;font-size:34px;color:${st.color};opacity:${drawProg >= 0.999 ? 1 : 0}">${fmtNum(vals[last], c)}</div>`;
      return stageWrap(`<div style="padding:${pad}px">${head}<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" style="display:block;overflow:visible">
        <path id="ln" d="${d}" stroke="${st.color}" stroke-width="8" fill="none" stroke-linecap="round" stroke-linejoin="round"/>${dot}</svg>${labs}</div>${vlab}`);
    }
    const n = vals.length, gap = Math.round(Math.min(60, (box.w - 2 * pad) / n * 0.25)); const barMax = areaH - 110; const hi = c.highlight ?? vals.indexOf(Math.max(...vals));
    const bars = vals.map((v, j) => { const g = ease(clamp((i - j * 3) / 14)); const bh = Math.max(6, (v / vmax) * barMax * g);
      return `<div style="flex:1;display:flex;flex-direction:column;align-items:center;justify-content:flex-end;height:${areaH}px">
        <div style="font-family:${st.mono},monospace;font-size:34px;font-weight:${st.weight2};color:${j === hi ? st.color : st.text};opacity:${g};margin-bottom:12px">${fmtNum(v, c)}</div>
        <div style="width:100%;height:${bh.toFixed(1)}px;background:${j === hi ? st.color : st.dim};border-radius:8px 8px 4px 4px"></div>
        <div style="font-family:${st.mono},monospace;font-size:24px;letter-spacing:.04em;color:${st.muted};margin-top:14px;height:30px">${esc(c.labels[j] ?? '')}</div></div>`; }).join('');
    return stageWrap(`<div style="padding:${pad}px">${head}<div style="display:flex;gap:${gap}px;align-items:flex-end">${bars}</div></div>`);
  }
  if (sp.type === 'card') {            // title + list; items stagger in (4 frames apart)
    const items = (sp.items || []).map((t, j) => { const p = ease(clamp((i - 3 - j * 4) / 8));
      return `<li style="list-style:none;display:flex;align-items:flex-start;gap:22px;margin:0 0 ${Math.round(st.itemGap ?? 26)}px;opacity:${p};transform:translateY(${((1 - p) * 24).toFixed(1)}px)">
        <span style="flex:none;width:22px;height:22px;margin-top:${Math.round((st.itemSize || 44) * 0.45)}px;background:${st.color};border-radius:4px"></span>
        <span style="font-family:${st.sans};font-weight:${st.weight2};font-size:${st.itemSize || 44}px;line-height:1.25;color:${st.text}">${esc(t)}</span></li>`; }).join('');
    return stageWrap(`<div style="padding:${pad}px">${titleHtml(sp.title, st.size > 60 ? st.size : 60)}${subHtml(sp.sub)}<ul style="margin:${sp.title ? 36 : 0}px 0 0;padding:0">${items}</ul></div>`);
  }
  if (sp.type === 'logos') {           // a row of uploaded PNGs, popping in 3 frames apart
    const files = sp.files || []; const maxH = st.logoH || Math.round(box.h * 0.14); const maxW = Math.round((box.w - 2 * pad) / Math.max(1, files.length) - 40);
    const cells = files.map((p, j) => { const q = ease(clamp((i - j * 3) / 6)); const lab = (sp.labels || [])[j];
      return `<div style="display:flex;flex-direction:column;align-items:center;gap:18px;opacity:${q};transform:scale(${(0.6 + 0.4 * q * overshoot(q)).toFixed(3)})">
        <img src="${img(p)}" style="max-height:${maxH}px;max-width:${maxW}px;object-fit:contain">${lab ? `<div style="font-family:${st.mono},monospace;font-size:24px;color:${st.muted};letter-spacing:.04em">${esc(lab)}</div>` : ''}</div>`; }).join('');
    return stageWrap(`<div style="position:absolute;inset:0;padding:${pad}px;display:flex;flex-direction:column;justify-content:center;align-items:center;gap:48px">${titleHtml(sp.title, 52)}<div style="display:flex;justify-content:center;align-items:center;gap:${st.gap || 70}px;width:100%">${cells}</div></div>`);
  }
  if (sp.type === 'endcard') {         // full frame: optional logo, big text, small sub line
    const logo = sp.logo ? `<img src="${img(sp.logo)}" style="max-width:${st.logoW || 300}px;max-height:${st.logoH || 200}px;object-fit:contain;margin-bottom:44px">` : '';
    return stageWrap(`<div style="position:absolute;inset:0;display:flex;flex-direction:column;justify-content:center;align-items:center;text-align:center;padding:0 ${pad}px">${logo}
      <div style="font-family:'${st.font}',Arial,sans-serif;font-weight:${st.weight};font-size:${st.size > 60 ? st.size : 84}px;line-height:1.15;color:${st.color}">${esc(sp.text)}</div>${sp.sub ? `<div style="font-family:${st.mono},monospace;font-size:30px;letter-spacing:.06em;color:${st.muted};margin-top:34px">${esc(sp.sub)}</div>` : ''}</div>`);
  }
  if (sp.type === 'glass') {           // frosted-glass text chip; maskMode draws the panel solid white so ffmpeg can blur the video under it
    const mk = !!sp._maskMode;
    return `<div style="font-family:'${st.font}',Arial,sans-serif;font-weight:${st.weight};font-size:${st.size}px;color:${mk ? 'transparent' : st.color};padding:${st.padding};border-radius:${st.radius}px;white-space:nowrap;line-height:1.2;
      background:${mk ? '#fff' : 'linear-gradient(135deg,rgba(255,255,255,.30),rgba(255,255,255,.10))'};${mk ? '' : 'border:1.5px solid rgba(255,255,255,.55);box-shadow:0 22px 50px rgba(0,0,0,.45),inset 0 1px 0 rgba(255,255,255,.65);text-shadow:0 2px 10px rgba(0,0,0,.35);'}">${sp.text}</div>`;
  }
  if (sp.type === 'ticklist') {        // sticky-note checklist: items tick in one by one, the latest one highlighted
    const items = sp.items || []; const every = st.tickEvery || 6; const start = st.tickStart ?? 4; const sz = st.itemSize || 34;
    const done = Math.max(0, Math.min(items.length, Math.floor((i - start) / every) + 1));
    const rows = items.map((t, j) => { const on = j < done; const cur = on && j === done - 1;
      return `<div style="display:flex;align-items:flex-start;gap:14px;margin:0 0 ${st.gap ?? 10}px;opacity:${on ? 1 : 0.5}">
        <span style="flex:none;width:${Math.round(sz * 0.7)}px;height:${Math.round(sz * 0.7)}px;margin-top:${Math.round(sz * 0.12)}px;border:3px solid ${on ? '#1b1b1b' : '#8a8378'};border-radius:6px;display:inline-flex;align-items:center;justify-content:center;font-family:${st.mono},monospace;font-weight:${st.weight2};font-size:${Math.round(sz * 0.62)}px;line-height:1;color:#1b1b1b;align-self:flex-start">${on ? '&#10003;' : ''}</span>
        <span style="font-family:'${st.itemFont || st.font}',Arial,sans-serif;font-weight:${st.weight};font-size:${sz}px;line-height:1.15;color:#1b1b1b;${cur ? `background:${st.color};box-shadow:0 0 0 5px ${st.color};border-radius:3px` : ''}">${esc(t)}</span></div>`; }).join('');
    return `<div style="position:relative;width:${st.w}px;box-sizing:border-box;background:${st.paper || '#f1ead9'};padding:${st.padding === '10px 26px' ? '44px 30px 26px' : st.padding};border-radius:6px;box-shadow:0 22px 50px rgba(0,0,0,.45)">
      <div style="position:absolute;left:50%;top:-14px;width:150px;height:30px;transform:translateX(-50%) rotate(-2deg);background:rgba(240,222,170,.8);box-shadow:0 2px 6px rgba(0,0,0,.2)"></div>
      ${sp.sub ? `<div style="font-family:${st.mono},monospace;font-weight:${st.weight2};font-size:${Math.round(sz * 0.5)}px;letter-spacing:${st.track};color:#8a8378;margin-bottom:14px;text-transform:${st.caps ? 'uppercase' : 'none'}">${esc(sp.sub)}</div>` : ''}
      ${sp.title ? `<div style="font-family:'${st.font}',Arial,sans-serif;font-weight:${st.weight};font-size:${Math.round(sz * 1.25)}px;color:#1b1b1b;margin-bottom:14px">${esc(sp.title)}</div>` : ''}${rows}</div>`;
  }
  if (sp.type === 'magazine') {        // full-frame cover chrome: masthead, cover lines ("kicker|line"), issue line, barcode, white border
    const part = st.part || 'all'; const bw = st.border ?? 16;
    const mast = part !== 'lines' ? `<div style="position:absolute;left:0;right:0;top:${st.mastTop ?? 80}px;text-align:center;font-family:${st.mastFont || "'Anton','Impact','Arial Black',sans-serif"};font-weight:900;font-size:${st.mastSize || 250}px;line-height:.9;letter-spacing:.02em;color:${st.color};text-transform:uppercase;text-shadow:0 8px 30px rgba(0,0,0,.45)">${esc(sp.title)}</div>` : '';
    const lines = part !== 'masthead' ? (sp.items || []).map((t, j) => { const side = j % 2 ? 'right' : 'left'; const top = (st.linesTop ?? 620) + Math.floor(j / 2) * (st.lineGap ?? 330);
      const parts = String(t).split('|'); const kicker = parts.length > 1 ? parts[0] : ''; const body = parts.length > 1 ? parts.slice(1).join('|') : parts[0]; const p = ease(clamp((i - 6 - j * 5) / 8));
      return `<div style="position:absolute;${side}:${bw + 44}px;top:${top}px;max-width:${st.lineW || 400}px;text-align:${side};opacity:${p};transform:translateY(${((1 - p) * 20).toFixed(1)}px)">
        ${kicker ? `<div style="font-family:${st.mono},monospace;font-size:24px;letter-spacing:.14em;color:${st.color};text-transform:uppercase;margin-bottom:8px">${esc(kicker)}</div>` : ''}
        <div style="font-family:${st.sans};font-weight:${st.weight2};font-size:${st.lineSize || 46}px;line-height:1.05;color:#fff;text-shadow:0 3px 16px rgba(0,0,0,.7)">${esc(body)}</div></div>`; }).join('') : '';
    const issue = part !== 'masthead' && sp.sub ? `<div style="position:absolute;left:${bw + 44}px;bottom:${bw + 64}px;font-family:${st.mono},monospace;font-size:26px;letter-spacing:.12em;color:#fff;text-transform:uppercase;text-shadow:0 2px 10px rgba(0,0,0,.7)">${esc(sp.sub)}</div>` : '';
    const bars = part !== 'masthead' ? `<div style="position:absolute;right:${bw + 44}px;bottom:${bw + 54}px;width:170px;height:78px;background:repeating-linear-gradient(90deg,#000 0 3px,#fff 3px 6px,#000 6px 7px,#fff 7px 11px);border:6px solid #fff"></div>` : '';
    const border = part !== 'masthead' ? `<div style="position:absolute;inset:0;border:${bw}px solid #fff;box-sizing:border-box"></div>` : '';
    return `<div style="position:relative;width:${sp.width}px;height:${sp.height}px">${border}${mast}${lines}${issue}${bars}</div>`;
  }
  if (sp.type === 'newswall') {        // a wall of headline clippings popping in one after another ({headline, source, date} or plain strings)
    const items = sp.items || []; const cw = st.cardW || 360; const every = st.stagger || 5;   // st.w is the full frame here; cards have their own width
    const spots = st.spots || [[0.22, 0.14, -6], [0.78, 0.12, 5], [0.5, 0.08, -2], [0.16, 0.36, 4], [0.84, 0.34, -5], [0.5, 0.25, 3], [0.2, 0.58, -4], [0.8, 0.58, 6], [0.5, 0.44, -3], [0.34, 0.72, 2], [0.68, 0.74, -6], [0.5, 0.62, 4]];
    const cards = items.map((it, j) => { const o = typeof it === 'string' ? { headline: it } : it; const [x, y, r] = spots[j % spots.length]; const p = ease(clamp((i - j * every) / 6)); if (p <= 0) return '';
      return `<div style="position:absolute;left:${x * sp.width}px;top:${y * sp.height}px;width:${cw}px;box-sizing:border-box;transform:translate(-50%,-50%) rotate(${r}deg) scale(${(0.7 + 0.3 * p * overshoot(p)).toFixed(3)});opacity:${p};background:#f7f4ec;padding:20px 24px 18px;box-shadow:0 18px 40px rgba(0,0,0,.5)">
        <div style="font-family:${st.mono},monospace;font-size:19px;letter-spacing:.12em;color:#7a746a;text-transform:uppercase;border-bottom:2px solid #1b1b1b;padding-bottom:8px;margin-bottom:12px;display:flex;justify-content:space-between"><span>${esc(o.source || 'NEWS')}</span><span>${esc(o.date || '')}</span></div>
        <div style="font-family:${st.serif || "Georgia,'Times New Roman',serif"};font-weight:700;font-size:${st.headlineSize || 40}px;line-height:1.08;color:#111">${esc(o.headline)}</div></div>`; }).join('');
    return `<div style="position:relative;width:${sp.width}px;height:${sp.height}px">${cards}</div>`;
  }
  // ---- callout pack (Oct 28 2026): counter / highlight / lower / chapter / circle. Free overlays; same style/anim keys as a chip.
  const fmtBig = (v, c) => { const d = c.decimals ?? 0; const [a, b] = (+v).toFixed(d).split('.'); return `${c.prefix || ''}${a.replace(/\B(?=(\d{3})+(?!\d))/g, c.sep ?? ',')}${b ? '.' + b : ''}${c.suffix || ''}`; };
  if (sp.type === 'counter') {         // a number counting up (or down) to its value, with an optional small label under it (= a stat tile)
    const to = +sp.value, from = +(sp.from ?? 0); const cf = st.countFrames || 22; const start = st.countStart ?? 3;
    const p = ease(clamp((i - start) / cf)); const land = clamp((i - start - cf) / 5);   // lands, then a small bump that settles over 5 frames
    const decimals = sp.decimals ?? (String(to).includes('.') ? String(to).split('.')[1].length : 0);
    const num = fmtBig(from + (to - from) * p, { prefix: sp.prefix, suffix: sp.suffix, decimals, sep: st.sep });
    const bump = i >= start + cf ? 1 + 0.07 * (1 - land) : 1; const bare = st.bg === 'none';
    const ico = st.icon && ICONS[st.icon] ? `<div style="display:inline-block;vertical-align:bottom;margin-right:${Math.round(st.size * 0.18)}px;color:${st.color};transform:scale(${(0.22 + 0.78 * p).toFixed(3)},${(0.8 + 0.2 * p).toFixed(3)});transform-origin:50% 100%;filter:drop-shadow(0 4px 12px rgba(0,0,0,.55))">${ICONS[st.icon](st.iconSize || Math.round(st.size * 1.05))}</div>` : '';
    const label = sp.label ? `<div style="font-family:${st.mono},monospace;font-size:${st.labelSize || Math.round(st.size * 0.26)}px;font-weight:${st.weight2};letter-spacing:${st.track};text-transform:${st.caps ? 'uppercase' : 'none'};color:${bare ? st.text : st.muted};margin-top:${Math.round(st.size * 0.12)}px;${bare ? 'text-shadow:0 2px 10px rgba(0,0,0,.6);' : ''}">${esc(sp.label)}</div>` : '';
    return `<div style="display:inline-block;text-align:${st.align || 'center'};${bare ? '' : `background:${st.bg};padding:${st.padding};border-radius:${st.radius}px;box-shadow:0 14px 34px rgba(0,0,0,.5);`}">
      <div style="display:flex;align-items:flex-end;justify-content:${st.align === 'left' ? 'flex-start' : 'center'}">${ico}<div style="font-family:'${st.numFont || st.font}',Arial,sans-serif;font-weight:${st.weight};font-size:${st.size}px;line-height:1;color:${st.color};font-variant-numeric:tabular-nums;white-space:nowrap;transform:scale(${bump.toFixed(3)});${bare ? 'text-shadow:0 4px 18px rgba(0,0,0,.6);' : ''}">${num}</div></div>${label}</div>`;
  }
  if (sp.type === 'highlight') {       // a pull-quote whose words light up as they are said (sp.words = [{w, f}], f = frame the word lands)
    const mode = st.mode || 'marker'; const words = sp.words || []; const lastF = words.length ? Math.max(...words.map((o) => o.f)) : 0;
    if (mode === 'quote') {            // editorial: font2 condensed caps, a short brand rule above, words rise in as they are said; sp.sub = attribution
      const rule = ease(clamp(i / 8)); const spans = words.map((o) => { const p = ease(clamp((i - o.f) / 5));
        return `<span style="display:inline-block;margin:0 .22em .02em 0;opacity:${p.toFixed(2)};transform:translateY(${((1 - p) * 14).toFixed(1)}px)">${esc(o.w)}</span>`; }).join('');
      const qf = st.quoteFont || (brand.font2 ? `'${brand.font2} Cond','${brand.font2}'` : st.sans);
      return `<div style="width:${st.w}px;text-align:${st.align || 'left'}"><div style="height:5px;width:${Math.round(rule * (st.ruleW || 110))}px;background:${st.color};margin:0 ${st.align === 'center' ? 'auto' : 0} 16px;border-radius:3px"></div>
        <div style="font-family:${qf},sans-serif;font-weight:${st.weight2};font-size:${st.size}px;line-height:1.0;letter-spacing:.01em;text-transform:${st.caps ? 'uppercase' : 'none'};color:${st.text};text-shadow:0 3px 14px rgba(0,0,0,.6)">${spans}</div>
        ${sp.sub ? `<div style="font-family:${st.mono},sans-serif;font-weight:${st.weight2};font-size:${Math.round(st.size * 0.3)}px;letter-spacing:${st.track};text-transform:${st.caps ? 'uppercase' : 'none'};color:${st.color};margin-top:12px;opacity:${ease(clamp((i - lastF - 2) / 6)).toFixed(2)}">${esc(sp.sub)}</div>` : ''}</div>`;
    }
    if (mode === 'note') {             // margin note: handwriting, then a hand-drawn underline that draws on once the last word has landed
      const spans = words.map((o) => { const p = ease(clamp((i - o.f) / 5));
        return `<span style="display:inline-block;margin:0 .22em .02em 0;opacity:${(0.35 + 0.65 * p).toFixed(2)};transform:translateY(${((1 - p) * 8).toFixed(1)}px)">${esc(o.w)}</span>`; }).join('');
      const d = 'M 4 16 C 90 8, 170 26, 250 15 S 360 10, 394 14';   // one wobbly pen stroke, stretched to the note's width
      return `<div style="position:relative;display:inline-block;max-width:${st.w}px;font-family:'${st.font}',Arial,sans-serif;font-weight:${st.weight};font-size:${st.size}px;line-height:1.15;color:${st.text};text-align:${st.align || 'left'};text-shadow:0 3px 14px rgba(0,0,0,.6);padding-bottom:26px">${spans}
        <svg width="100%" height="26" viewBox="0 0 400 26" preserveAspectRatio="none" style="position:absolute;left:0;bottom:0;overflow:visible;filter:drop-shadow(0 4px 8px rgba(0,0,0,.5))"><path id="ln" d="${d}" stroke="${st.color}" stroke-width="${st.stroke || 7}" fill="none" stroke-linecap="round"/></svg></div>`;
    }
    const spans = words.map((o, j) => { const nxt = words[j + 1] ? words[j + 1].f : o.f + 14; const dur = Math.max(4, Math.min(18, nxt - o.f)); const p = clamp((i - o.f) / dur); const lit = p > 0.35;
      const mark = mode === 'color' ? '' : `<span style="position:absolute;left:0;${mode === 'marker' ? 'top:8%;bottom:2%' : 'bottom:-2px;height:7px'};width:${(p * 100).toFixed(1)}%;background:${st.color};opacity:${st.markOpacity ?? 0.92};border-radius:4px;transform:rotate(-1deg)"></span>`;
      return `<span style="position:relative;display:inline-block;padding:0 .08em;margin:0 .06em .08em 0;opacity:${(0.5 + 0.5 * p).toFixed(2)}">${mark}<span style="position:relative;color:${mode === 'marker' && lit ? (st.markText || st.text) : (mode === 'color' && lit ? st.color : st.text)}">${esc(o.w)}</span></span>`; }).join(' ');
    return `<div style="width:${st.w}px;font-family:'${st.font}',Arial,sans-serif;font-weight:${st.weight};font-size:${st.size}px;line-height:1.2;color:${st.text};text-align:${st.align || 'left'};text-shadow:0 3px 14px rgba(0,0,0,.6)">${spans}</div>`;
  }
  if (sp.type === 'pictos') {          // a count drawn as little icons that land one by one (12 pilgrims = 12 hikers), label under; st.icon = hiker|person|star|heart|check|dot or an image path
    const n = Math.max(0, Math.round(+sp.value || 0)); const every = st.everyFrames || 3; const start = st.start ?? 2; const sz = st.iconSize || 64; const per = st.perRow || Math.min(n || 1, 6);
    const src = /\.(png|svg|jpe?g|webp)$/i.test(st.icon || '') ? img(st.icon) : null; const icon = ICONS[st.icon || 'person'] || ICONS.person; const bare = st.bg === 'none';
    const cells = Array.from({ length: n }, (_, j) => { const q = clamp((i - start - j * every) / 6); const p = q <= 0 ? 0 : overshoot(q);
      return `<div style="width:${sz}px;height:${Math.round(sz * 1.25)}px;display:flex;align-items:flex-end;justify-content:center;transform:scale(${p.toFixed(3)});opacity:${clamp(q * 2).toFixed(2)};color:${st.color};filter:drop-shadow(0 4px 10px rgba(0,0,0,.55))">${src ? `<img src="${src}" style="height:100%;width:auto">` : icon(Math.round(sz * 1.25))}</div>`; }).join('');
    const label = sp.label ? `<div style="font-family:${st.mono},sans-serif;font-weight:${st.weight2};font-size:${st.labelSize || Math.round(sz * 0.42)}px;letter-spacing:${st.track};text-transform:${st.caps ? 'uppercase' : 'none'};color:${bare ? st.text : st.muted};margin-top:${Math.round(sz * 0.2)}px;${bare ? 'text-shadow:0 2px 10px rgba(0,0,0,.6);' : ''}">${esc(sp.label)}</div>` : '';
    return `<div style="display:inline-block;text-align:${st.align || 'left'};${bare ? '' : `background:${st.bg};padding:${st.padding};border-radius:${st.radius}px;box-shadow:0 14px 34px rgba(0,0,0,.5);`}">
      <div style="display:flex;flex-wrap:wrap;width:${per * (sz + (st.gapX ?? 10))}px;gap:${st.gapY ?? 8}px ${st.gapX ?? 10}px;align-items:flex-end">${cells}</div>${label}</div>`;
  }
  if (sp.type === 'lower') {           // lower third: brand bar grows, name then role slide up inside a dark panel
    const bar = ease(clamp((i - 1) / 8)), t1 = ease(clamp((i - 4) / 8)), t2 = ease(clamp((i - 8) / 8));
    return `<div style="display:flex;align-items:stretch;gap:20px;width:${st.w}px;box-sizing:border-box">
      <div style="flex:none;width:${st.barW || 12}px;background:${st.color};border-radius:3px;transform:scaleY(${bar.toFixed(3)});transform-origin:bottom"></div>
      <div style="flex:1;background:${st.bg};padding:${st.padding};border-radius:${st.radius}px;box-shadow:0 14px 34px rgba(0,0,0,.5);overflow:hidden">
        <div style="font-family:'${st.font}',Arial,sans-serif;font-weight:${st.weight};font-size:${st.size}px;line-height:1.1;color:${st.text};opacity:${t1.toFixed(2)};transform:translateY(${((1 - t1) * 18).toFixed(1)}px)">${esc(sp.title || sp.text)}</div>
        ${sp.sub ? `<div style="font-family:${st.mono},monospace;font-size:${Math.round(st.size * 0.4)}px;font-weight:${st.weight2};letter-spacing:${st.track};text-transform:${st.caps ? 'uppercase' : 'none'};color:${st.color};margin-top:8px;opacity:${t2.toFixed(2)};transform:translateY(${((1 - t2) * 14).toFixed(1)}px)">${esc(sp.sub)}</div>` : ''}</div></div>`;
  }
  if (sp.type === 'chapter') {         // chapter card: kicker ("chapter 02"), a rule that draws across, the title; st.wash dims the whole frame under it
    const ln = ease(clamp((i - 2) / 12)), t1 = ease(clamp((i - 6) / 10));
    const card = `<div style="width:${st.w}px;text-align:${st.align || 'left'}">
      ${sp.sub ? `<div style="font-family:${st.mono},monospace;font-size:${st.kickerSize || 30}px;font-weight:${st.weight2};letter-spacing:${st.track};text-transform:uppercase;color:${st.color};opacity:${t1.toFixed(2)}">${esc(sp.sub)}</div>` : ''}
      <div style="height:6px;width:${(ln * 100).toFixed(1)}%;background:${st.color};margin:${sp.sub ? 18 : 0}px ${st.align === 'center' ? 'auto' : 0} 22px;border-radius:3px"></div>
      <div style="font-family:'${st.font}',Arial,sans-serif;font-weight:${st.weight};font-size:${st.size}px;line-height:1.05;color:${st.text};opacity:${t1.toFixed(2)};transform:translateY(${((1 - t1) * 24).toFixed(1)}px);text-shadow:0 4px 18px rgba(0,0,0,.6)">${esc(sp.title || sp.text)}</div></div>`;
    if (st.wash) return `<div style="position:relative;width:${sp.width}px;height:${sp.height}px;background:rgba(0,0,0,${st.wash});display:flex;align-items:${st.cardY == null ? 'center' : 'flex-start'};justify-content:center;box-sizing:border-box;padding-top:${st.cardY == null ? 0 : Math.round(st.cardY * sp.height)}px">${card}</div>`;   // cardY: top of the card as a frame fraction
    return card;
  }
  if (sp.type === 'circle') {          // hand-drawn ring that draws on around something (aim with x/y, size with w/h), then breathes
    const w = st.w || 320, h = st.h || 220, sw = st.stroke || 9; const rx = w / 2 - sw, ry = h / 2 - sw, cx = w / 2, cy = h / 2; const wig = st.rotate + 1.5 * Math.sin(i / 3);
    const d = `M ${cx + rx} ${cy} A ${rx} ${ry} 0 1 1 ${cx - rx} ${cy} A ${rx * 1.02} ${ry * 1.04} 0 1 1 ${(cx + rx * 0.97).toFixed(1)} ${(cy - ry * 0.2).toFixed(1)}`;   // overshoots the start like a pen
    return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" style="display:block;overflow:visible;transform:rotate(${wig.toFixed(2)}deg);filter:drop-shadow(0 6px 10px rgba(0,0,0,.5))"><path id="ln" d="${d}" stroke="${st.color}" stroke-width="${sw}" fill="none" stroke-linecap="round"/></svg>`;
  }
  const txt = st.flash ? sp.text.replace(/([↓↑→←]+)/g, `<span style="opacity:${blinkOn(i) ? 1 : 0.15}">$1</span>`) : sp.text;
  if (sp.type === 'text') return `<div style="font-family:'${st.font}',Arial,sans-serif;font-weight:${st.weight};font-size:${st.size}px;color:${st.color};background:${st.bg};padding:${st.padding};border-radius:${st.radius}px;white-space:nowrap;line-height:1.2;${st.shadow ? 'box-shadow:0 14px 34px rgba(0,0,0,.5);' : ''}">${txt}</div>`;
  return '';
};
const plain = ['text', 'arrow', 'glass', 'ticklist', 'magazine', 'newswall', 'counter', 'highlight', 'lower', 'chapter', 'circle', 'pictos'].includes(sp.type) || st.fill === 'blur' || !!box;
await page.setContent(`<!doctype html><html><body style="margin:0;background:transparent;width:${sp.width}px;height:${sp.height}px;overflow:hidden">
<div id="o" style="position:absolute;left:${st.x * 100}%;top:${st.y * 100}%;transform-origin:center;${plain ? '' : (sp.type === 'image' && String(sp.file || '').toLowerCase().endsWith('.png') && !st.bezel) ? bezelCss : `border-radius:${st.radius}px;overflow:hidden;${bezelCss}`}"></div></body></html>`);
await page.evaluate(() => document.fonts.ready);
const memo = new Map(); let shots = 0;   // identical frames (a held image, a chip between blinks) are hard links, not screenshots
const maskDir = sp.type === 'glass' ? `${outDir}-mask` : null; if (maskDir) fs.mkdirSync(maskDir, { recursive: true });
async function draw(html, tr, o, prog, outPng) {
  const key = crypto.createHash('sha1').update(html).update(tr).update(String(o)).update(html.includes('id="ln"') ? String(prog) : '').digest('hex');
  if (memo.has(key)) { try { fs.linkSync(memo.get(key), outPng); } catch { fs.copyFileSync(memo.get(key), outPng); } return; }   // exFAT: no hard links
  await page.evaluate((h, tr, op, prog) => { const o = document.getElementById('o'); o.innerHTML = h; o.style.transform = tr; o.style.opacity = op;
    const ln = document.getElementById('ln'); if (ln) { const L = ln.getTotalLength(); ln.style.strokeDasharray = L; ln.style.strokeDashoffset = L * (1 - prog); } }, html, tr, String(o), prog);
  await page.screenshot({ path: outPng, omitBackground: true }); memo.set(key, outPng); shots++;
}
if (sp.type === 'highlight' && st.mode === 'note' && (sp.words || []).length) { st.drawStart = st.drawStart ?? Math.max(...sp.words.map((o) => o.f)) + 2; st.drawFrames = st.drawFrames || 12; }
for (let i = 0; i < sp.frames; i++) {
  const { s, o, dx, dy, ry } = pose(i); drawProg = ease(clamp((i - (st.drawStart || 0)) / (st.drawFrames || 20)));
  const tr = `translate(-50%,-50%) translate(${dx}px,${dy}px) ${ry ? `perspective(1400px) rotateY(${ry.toFixed(2)}deg) ` : ''}rotate(${st.rotate}deg) scale(${s})`;
  const name = `f${String(i + 1).padStart(6, '0')}.png`;
  sp._maskMode = false; await draw(inner(i), tr, o, drawProg, path.join(outDir, name));
  if (maskDir) { sp._maskMode = true; await draw(inner(i), tr, o, drawProg, path.join(maskDir, name)); }
}
await browser.close(); console.log(`overlay frames: ${sp.frames} (${shots} rendered, ${sp.frames * (maskDir ? 2 : 1) - shots} linked) -> ${outDir}`);
