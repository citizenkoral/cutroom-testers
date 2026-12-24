// render_scene.mjs spec.json outdir
// One "scene" (the drawing inside a Move) as transparent PNG frames f000001.png ... A scene is html and css with ordinary
// css animations; every frame sets their clock to that frame's moment, so what is drawn never depends on how fast this
// Mac is. Nothing in a scene can run or fetch anything: no scripts, no files, no internet (the page's own rules refuse it).
// spec: { width, height, fps, frames, html, css, vars: {accent, ink, font}, words: [{w, f, l}], pictures: {name: path} }
// In the html: split="words" | "letters" wraps each in <span class="w"> / <span class="l"> with --i (its place) and, for words, --at (when it is said) and --next (when the word after it is);
//   a letter (and the space before a word, .sp) also has --t, the moment it is typed (a word's letters follow each other as the word is said); --room is 1 when there is time left after the last letter, else 0.
//   id="card" on an element writes where it ends up to layout.json, so captions can sit above it.
//   fit on an element shrinks its type until it fits its box. In the css: --accent --ink --font --dur --u (1% of the shorter side) --W --H --N (how many were split).
import fs from 'node:fs'; import path from 'node:path';
import { loadPuppeteer, chromePath, launchArgs } from './skillconfig.mjs';
const [specPath, outDir] = process.argv.slice(2), sp = JSON.parse(fs.readFileSync(specPath, 'utf8')); fs.mkdirSync(outDir, { recursive: true });
const v = sp.vars || {}, col = (x, d) => (/^#[0-9a-f]{6}$/i.test(x || '') ? x : d), font = String(v.font || 'Helvetica Neue').replace(/[^\w .-]+/g, '');
let body = String(sp.html || '');
for (const [k, p] of Object.entries(sp.pictures || {})) {
  const ext = path.extname(p).slice(1).toLowerCase(), mime = { jpg: 'jpeg', jpeg: 'jpeg', png: 'png', webp: 'webp', gif: 'gif' }[ext]; if (!mime) { console.error(`the picture ${path.basename(p)} is not a kind a Move can show`); process.exit(1); }
  body = body.split(`{${k}}`).join(`data:image/${mime};base64,${fs.readFileSync(p).toString('base64')}`);
}
const u = Math.min(sp.width, sp.height) / 100, dur = sp.frames / sp.fps;
const page$ = `<!doctype html><html><head><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:"><style>
html,body{margin:0;background:transparent;overflow:hidden}#scene-root{position:absolute;left:0;top:0;width:${sp.width}px;height:${sp.height}px;overflow:hidden;--accent:${col(v.accent, '#FFD700')};--ink:${col(v.ink, '#141414')};--font:'${font}','Helvetica Neue',sans-serif;--dur:${dur}s;--room:${sp.room === 0 ? 0 : 1};--u:${u}px;--W:${sp.width}px;--H:${sp.height}px;font-family:var(--font);color:#fff}
:where(#scene-root *){box-sizing:border-box}:where(#scene-root) :where(h1,h2,h3,p,ul,ol){margin:0;padding:0;font-weight:inherit;font-size:inherit}:where(#scene-root) :where(ul,ol){list-style:none}.w,.l{display:inline-block}.w{white-space:pre}
${String(sp.css || '')}</style></head><body><div id="scene-root">${body}</div></body></html>`;
const browser = await loadPuppeteer().launch({ executablePath: chromePath(), headless: true, args: launchArgs });
let shots = 0;
try {
  const page = await browser.newPage(); await page.setViewport({ width: sp.width, height: sp.height, deviceScaleFactor: 1 });
  await page.setRequestInterception(true); page.on('request', (r) => { const x = r.url(); x.startsWith('data:') || x === 'about:blank' ? r.continue() : r.abort(); });
  await page.setContent(page$); await page.evaluate(() => document.fonts.ready);
  const { low: small, box } = await page.evaluate((words, fps, dur) => {
    const S = document.getElementById('scene-root'); let wi = 0, low = 1;
    for (const el of S.querySelectorAll('[split]')) {
      const by = el.getAttribute('split'), walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT), ts = []; while (walk.nextNode()) ts.push(walk.currentNode); let n = 0;
      for (const t of ts) {
        const f = document.createDocumentFragment();
        for (const tok of t.data.split(/(\s+)/)) {
          if (!tok) continue; if (/^\s+$/.test(tok)) { if (by !== 'letters') { f.append(' '); continue; } const sp = document.createElement('span'), nx = words[wi]; sp.className = 'sp'; sp.textContent = ' '; sp.style.setProperty('--t', (nx && nx.l ? nx.l[0] / fps - 0.004 : wi * 0.3) + 's'); f.append(sp); continue; }
          const w = document.createElement('span'); w.className = 'w'; const said = words[wi++]; w.style.setProperty('--at', (said ? said.f / fps : (wi - 1) * 0.3) + 's'); { const nx = words[wi]; w.style.setProperty('--next', said && nx ? nx.f / fps + 's' : said ? 'var(--dur)' : wi * 0.3 + 's'); }
          if (by === 'letters') { let q = 0; for (const c of tok) { const l = document.createElement('span'), at = said && said.l ? said.l[Math.min(q, said.l.length - 1)] / fps - 0.004 : (wi - 1) * 0.3 + q * 0.036; q++; l.className = 'l'; l.textContent = c; l.style.setProperty('--i', n++); l.style.setProperty('--t', at + 's'); w.append(l); } } else { w.textContent = tok; w.style.setProperty('--i', n++); }
          f.append(w);
        }
        t.replaceWith(f);
      }
      el.style.setProperty('--N', n);
    }
    window.A = document.getAnimations({ subtree: true }); for (const a of A) a.pause();
    for (const el of S.querySelectorAll('[fit]')) {      // measured with nothing moving
      const an = A.filter((a) => a.effect && el.contains(a.effect.target)); an.forEach((a) => { a.currentTime = 1e7; });
      const over = () => el.scrollWidth > el.clientWidth + 1 || el.scrollHeight > el.clientHeight + 1, z0 = parseFloat(getComputedStyle(el).fontSize); let z = z0; while (over() && z > z0 * 0.2) { z *= 0.96; el.style.fontSize = z + 'px'; }
      low = Math.min(low, over() ? 0 : z / z0);
    }
    const card = document.getElementById('card'); let box = null;
    if (card) { A.forEach((a) => { a.currentTime = Math.max(0, dur * 1000 - 600); }); const r = card.getBoundingClientRect(); box = { left: r.left, top: r.top, right: r.right, bottom: r.bottom }; }
    return { low, box };
  }, sp.words || [], sp.fps, dur);
  if (box) fs.writeFileSync(path.join(path.dirname(outDir), 'layout.json'), JSON.stringify(box));
  if (small === 0) console.log('WARN scene: the words do not fit; use fewer');
  const seen = new Map();
  for (let i = 0; i < sp.frames; i++) {
    const png = path.join(outDir, `f${String(i + 1).padStart(6, '0')}.png`);
    const key = await page.evaluate((ms) => A.map((a) => { a.currentTime = ms; const c = a.effect.getComputedTiming(); return `${c.progress}/${c.currentIteration}`; }).join('|'), i / sp.fps * 1000);
    if (seen.has(key)) { try { fs.linkSync(seen.get(key), png); } catch { fs.copyFileSync(seen.get(key), png); } continue; }
    await page.screenshot({ path: png, omitBackground: true }); seen.set(key, png); shots++;
  }
} finally { await browser.close(); }
console.log(`scene frames: ${sp.frames} (${shots} drawn)`);
