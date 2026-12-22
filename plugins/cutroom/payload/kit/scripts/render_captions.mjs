// render_captions.mjs events.json outdir style.json
// Renders one transparent PNG per caption event with headless Chrome (puppeteer-core), plus an ffconcat list
// (outdir/list.txt) so ffmpeg can overlay the whole caption track as ONE input. Works without libass.
// style.box = true draws each caption inside a rounded box (the mono-word preset: dark; the coral-box preset: solid #F15B46,
// boxText = the text colour inside the box, boxShadow = a CSS box-shadow, boxTilt = degrees, alternating sign per caption);
// an event may carry "mb" to override marginBottom for that event (assemble.py uses it to sit captions on the split line while split is active).
// style.boil = {drawings: 3, fps: 4, px: 2.5, freq: 0.04, octaves: 2} draws every caption `drawings` times through an SVG
// feTurbulence + feDisplacementMap filter (one noise seed per drawing, up to `px` displacement) -> cap-NNNN-dK.png; assemble.py
// cycles the drawings `fps` times a second (the hand-lettered "boil", Nov 30 2026). Without boil the files are cap-NNNN.png.
import fs from 'node:fs'; import crypto from 'node:crypto';
import path from 'node:path';
import { CFG, loadPuppeteer, chromePath, launchArgs } from './skillconfig.mjs';

const [eventsPath, outDir, stylePath, cacheDir, mode] = process.argv.slice(2);   // mode "fresh": draw everything again, over what the cache holds
if (!stylePath) { console.error('usage: render_captions.mjs events.json outdir style.json'); process.exit(2); }
const events = JSON.parse(fs.readFileSync(eventsPath, 'utf8'));
const st = Object.assign({ width: 1080, height: 1920, font: CFG.captions.font, size: CFG.captions.size, color: CFG.captions.color, text: '#FFFFFF',
  stroke: CFG.captions.png.stroke, marginBottom: 560, upper: true, weight: CFG.captions.png.weight, lineHeight: 1.1, maxWidth: 0.86, shadow: true, letterSpacing: '0',
  box: false, boxBg: 'rgba(8,8,8,0.92)', boxPad: '10px 18px', boxRadius: 6, boxText: null, boxShadow: 'none', boxTilt: 0, boil: null }, JSON.parse(fs.readFileSync(stylePath, 'utf8')));
const boil = st.boil ? Object.assign({ drawings: 3, fps: 4, px: 2.5, freq: 0.04, octaves: 2, seed: 3 }, st.boil === true ? {} : st.boil) : null;
const DRAWINGS = boil ? Math.max(1, Math.round(boil.drawings)) : 1;

// puppeteer-core from scripts/node_modules (npm install here), Chrome from CHROME_PATH / config.json: see skillconfig.mjs
const puppeteer = loadPuppeteer(); const chrome = chromePath();

fs.mkdirSync(outDir, { recursive: true });
const browser = await puppeteer.launch({ executablePath: chrome, headless: true, args: launchArgs });
const page = await browser.newPage();
await page.setViewport({ width: st.width, height: st.height, deviceScaleFactor: 1 });
const esc = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;');
const shadow = st.shadow ? 'text-shadow:0 2px 6px rgba(0,0,0,.65),0 6px 28px rgba(0,0,0,.45);' : '';
// boil: one filter per drawing. feDisplacementMap moves a pixel by scale*(noise-0.5), so scale = 2*px caps the move at px.
// The filter region is padded so a displaced edge (and the box, when there is one) is never clipped.
const boilDefs = boil ? `<svg width="0" height="0" style="position:absolute">${Array.from({ length: DRAWINGS }, (_, k) =>
  `<filter id="boil${k}" x="-4%" y="-25%" width="108%" height="150%" color-interpolation-filters="sRGB">` +
  `<feTurbulence type="fractalNoise" baseFrequency="${boil.freq}" numOctaves="${boil.octaves}" seed="${boil.seed + k * 17}" result="n"/>` +
  `<feDisplacementMap in="SourceGraphic" in2="n" scale="${2 * boil.px}" xChannelSelector="R" yChannelSelector="G"/></filter>`).join('')}</svg>` : '';
await page.setContent(`<!doctype html><html><head><style>
  html,body{margin:0;background:transparent;width:${st.width}px;height:${st.height}px;overflow:hidden}
  #cap{position:absolute;left:0;right:0;bottom:${st.marginBottom}px;text-align:center;padding:0 ${Math.round(st.width*(1-st.maxWidth)/2)}px;
       font-family:'${st.font}',Arial,sans-serif;font-weight:${st.weight};font-size:${st.size}px;line-height:${st.lineHeight};
       color:${st.text};text-transform:${st.upper ? 'uppercase' : 'none'};letter-spacing:${st.letterSpacing};
       -webkit-text-stroke:${st.stroke}px #000;paint-order:stroke fill;${shadow}}
  #cap b{font-weight:inherit;color:${st.color};-webkit-text-stroke:${st.stroke}px #000;paint-order:stroke fill}
  #cap .box{display:inline-block;background:${st.boxBg};padding:${st.boxPad};border-radius:${st.boxRadius}px;box-shadow:${st.boxShadow};${st.boxText ? `color:${st.boxText};` : ''}}
  ${String(st.letterSpacing).trim().startsWith('-') ? `#cap .box::after{content:'';margin-right:calc(-1 * ${st.letterSpacing})}` : ''}   /* negative spacing also eats the space after the last letter: give it back so the box padding stays even */
</style></head><body>${boilDefs}<div id="cap"></div></body></html>`);
await page.evaluate(() => document.fonts.ready);

// one Chrome shot per DISTINCT caption (text + highlight + margin + style + drawing), cached in cacheDir across runs; the per-event
// files are hard links, so a retime that leaves the words alone renders nothing
if (cacheDir) fs.mkdirSync(cacheDir, { recursive: true });
// The cache key also carries THIS FILE and the font as Chrome actually resolved it (Dec 18 2026). Before, a change to how
// captions are drawn, or a brand font installed after the first render, never reached a caption already in the cache:
// the same text and style gave the same key, so the old picture was linked in again, even with --no-cache.
const drawnBy = crypto.createHash('sha1').update(fs.readFileSync(new URL(import.meta.url))).digest('hex').slice(0, 12);
const fontAs = await page.evaluate((font, weight) => {
  const c = document.createElement('canvas').getContext('2d'), probe = 'Hamburgefonstiv 0123 Rag';
  c.font = `${weight} 100px '${font}', Arial`; const w = c.measureText(probe).width;
  return w.toFixed(2) + (document.fonts.check(`${weight} 100px '${font}'`) ? ':found' : ':fallback');
}, st.font, st.weight);
const styleKey = JSON.stringify(st) + drawnBy + fontAs, fresh = mode === 'fresh'; let rendered = 0;
const link = (from, to) => { try { fs.unlinkSync(to); } catch {} try { fs.linkSync(from, to); } catch { fs.copyFileSync(from, to); } };
async function shot(html, mb, file, k = -1) {
  const key = cacheDir ? path.join(cacheDir, crypto.createHash('sha1').update(styleKey).update(String(mb)).update(String(k)).update(html).digest('hex') + '.png') : null;
  if (key && !fresh && fs.existsSync(key)) { link(key, file); return; }
  await page.evaluate((h, m, f) => { const c = document.getElementById('cap'); c.innerHTML = h; c.style.bottom = m + 'px'; c.style.filter = f; },
    html, mb, k >= 0 ? `url(#boil${k})` : 'none');
  await page.screenshot({ path: key || file, omitBackground: true }); rendered++;
  if (key) link(key, file);
}
const blank = path.join(outDir, 'blank.png'); await shot('', st.marginBottom, blank);   // transparent blank for gaps

const list = ['ffconcat version 1.0'];
let t = 0; const add = (file, dur) => { if (dur > 0.0005) list.push(`file '${path.basename(file)}'`, `duration ${dur.toFixed(3)}`); };
let i = 0; let shown = 0;
for (const e of events) {
  let html = e.words.map((w, j) => (j === e.active ? `<b>${esc(w)}</b>` : esc(w))).join(' ');
  if (st.box) {
    // tilt alternates per caption GROUP (a new pair), not per highlight step, so the box holds still while the highlight walks
    if (i === 0 || e.words.join(' ') !== events[i - 1].words.join(' ')) shown++;
    const tilt = st.boxTilt ? `transform:rotate(${(shown % 2 ? 1 : -1) * st.boxTilt}deg);` : '';
    html = `<span class="box" style="${tilt}">${html}</span>`;
  }
  const stem = path.join(outDir, `cap-${String(i++).padStart(4, '0')}`);
  if (boil) { for (let k = 0; k < DRAWINGS; k++) await shot(html, e.mb ?? st.marginBottom, `${stem}-d${k}.png`, k); }
  else await shot(html, e.mb ?? st.marginBottom, `${stem}.png`);
  if (e.start > t) add(blank, e.start - t);
  add(boil ? `${stem}-d0.png` : `${stem}.png`, e.end - Math.max(e.start, t)); t = Math.max(t, e.end);   // never let an overlap push the timeline late
}
add(blank, 1.0); list.push(`file 'blank.png'`);   // tail + repeated last entry so the concat demuxer honors the last duration
fs.writeFileSync(path.join(outDir, 'list.txt'), list.join('\n') + '\n');
await browser.close();
const total = i * DRAWINGS + 1;
console.log(`captions: ${i} events${boil ? ` x ${DRAWINGS} boil drawings` : ''}, ${rendered} drawn in Chrome, ${total - rendered} from cache -> ${outDir}`);
