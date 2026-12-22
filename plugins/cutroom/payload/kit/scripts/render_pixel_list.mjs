// render_pixel_list.mjs spec.json card.png boxes.json
// The sharp numbered-list card for the pixel_list overlay (Nov 30 2026): a full-frame transparent PNG with the card on it, plus
// the pixel box of every item's TEXT (numbers excluded) so pixel_list.py can mosaic exactly those lines with ffmpeg.
// spec: {width, height, title, items: [..], style: {look, w, x, y, bg, radius, shadow, padding, gap, titleFont, titleSize, titleColor,
//        titleWeight, titleCaps, titleLs, font, weight, size, color, ls, numFont, numSize, numWeight, numColor, lower, sentence}}
//        x/y = card CENTRE as a fraction of the frame
// Dec 1 2026: the card's font was changed to the cleaner one used in the course videos:
// the default card is now Inter, the clean face of the course editorial look (course-lesson-edit/editorial/scenes.html): a red caps
// kicker title (Inter 800, tracked like the course labels), red Inter 800 numbers, dark Inter 700 lines in sentence case.
// style.look "hand" brings back the Nov 30 handwriting card (marker title/numbers, handwriting lines, lowercase).
import fs from 'node:fs';
import { CFG, loadPuppeteer, chromePath, launchArgs } from './skillconfig.mjs';

const [specPath, outPng, outBoxes] = process.argv.slice(2);
if (!outBoxes) { console.error('usage: render_pixel_list.mjs spec.json card.png boxes.json'); process.exit(2); }
const sp = JSON.parse(fs.readFileSync(specPath, 'utf8'));
const W = sp.width || 1080, H = sp.height || 1920;
const card = CFG.brand.font;   // packaged copy: the list card uses the brand font (the kit's own copy switches to its owner's marker font here)
const base = { w: Math.round(W * 0.84), x: 0.5, y: 0.62, bg: '#FBF7EE', radius: 26, shadow: '0 18px 44px rgba(0,0,0,.38)', titleColor: '#F15B46',
  color: '#1C2435', numColor: '#F15B46' };
const LOOKS = {
  clean: { padding: '36px 48px 42px', gap: 14, titleFont: 'Inter', titleSize: 30, titleWeight: 800, titleCaps: true, titleLs: '0.14em',
           font: 'Inter', weight: 700, size: 48, ls: '-0.015em', numFont: 'Inter', numSize: 48, numWeight: 800, lower: false, sentence: true },
  hand:  { padding: '34px 46px 40px', gap: 12, titleFont: card, titleSize: 58, titleWeight: 400, titleCaps: false, titleLs: 'normal',
           font: CFG.brand.font, weight: 700, size: 54, ls: 'normal', numFont: card, numSize: 58, numWeight: 400, lower: true, sentence: false } };
const look = (sp.style || {}).look === 'hand' ? 'hand' : 'clean';
const st = Object.assign({}, base, LOOKS[look], sp.style || {});
const cased = (s) => { s = String(s); if (st.lower) s = s.toLowerCase(); return st.sentence ? s.charAt(0).toUpperCase() + s.slice(1) : s; };
const items = (sp.items || []).map(cased);
const title = sp.title ?? `${items.length} things i'll cover`;
const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;');

const puppeteer = loadPuppeteer();
const browser = await puppeteer.launch({ executablePath: chromePath(), headless: true, args: launchArgs });
const page = await browser.newPage();
await page.setViewport({ width: W, height: H, deviceScaleFactor: 1 });
await page.setContent(`<!doctype html><html><head><style>
  html,body{margin:0;background:transparent;width:${W}px;height:${H}px;overflow:hidden}
  #card{position:absolute;width:${st.w}px;box-sizing:border-box;background:${st.bg};border-radius:${st.radius}px;box-shadow:${st.shadow};padding:${st.padding}}
  .title{font-family:'${st.titleFont}',Arial,sans-serif;font-weight:${st.titleWeight};font-size:${st.titleSize}px;color:${st.titleColor};line-height:1.1;letter-spacing:${st.titleLs};text-transform:${st.titleCaps ? 'uppercase' : 'none'};margin:0 0 ${Math.round(st.gap * 1.6)}px}
  .row{display:flex;align-items:baseline;gap:22px;margin-top:${st.gap}px}
  .num{font-family:'${st.numFont}',Arial,sans-serif;font-weight:${st.numWeight};font-variant-numeric:tabular-nums;font-size:${st.numSize}px;color:${st.numColor};line-height:1.1;min-width:${Math.round(st.numSize * 0.7)}px;text-align:right;flex:none}
  .txt{font-family:'${st.font}',Arial,sans-serif;font-weight:${st.weight};font-size:${st.size}px;color:${st.color};letter-spacing:${st.ls};line-height:1.15;flex:1}
</style></head><body><div id="card">${title ? `<div class="title">${esc(title)}</div>` : ''}${items.map((s, i) =>
  `<div class="row"><div class="num">${i + 1}</div><div class="txt"><span>${esc(s)}</span></div></div>`).join('')}</div></body></html>`);
await page.evaluate(() => document.fonts.ready);
// place the card: centre at (x, y) of the frame, kept out of the top 270 px (Instagram's tabs) and on screen
const boxes = await page.evaluate((W, H, x, y) => {
  const c = document.getElementById('card'); const r = c.getBoundingClientRect();
  const left = Math.round(Math.max(0, Math.min(W - r.width, x * W - r.width / 2)));
  const top = Math.round(Math.max(270, Math.min(H - r.height, y * H - r.height / 2)));
  c.style.left = left + 'px'; c.style.top = top + 'px';
  const cr = c.getBoundingClientRect();
  // the text's own ink box (the span), not the flex cell: a short line stays short under the mosaic, so its length still shows
  return { card: { x: cr.left, y: cr.top, w: cr.width, h: cr.height },
           items: [...document.querySelectorAll('.txt span')].map((s) => { const b = s.getBoundingClientRect(); return { x: b.left, y: b.top, w: b.width, h: b.height }; }) };
}, W, H, st.x, st.y);
await page.screenshot({ path: outPng, omitBackground: true });
fs.writeFileSync(outBoxes, JSON.stringify(boxes));
await browser.close();
