// render_text.mjs "<text>" out.png '{"width":1080,"height":1920,"font":"My Brand Font","size":340,"color":"#EAC11E","rotate":-6,"y":0.42,"scale":1}'
// (font / color / weight default to the brand block in config.json)
// render_text.mjs jobs.json        jobs: [{ "text", "out", "style" }, ...] rendered in ONE Chrome (assemble.py batches every pose it needs)
// One transparent PNG per job of a big display word (for behind-the-person text). Chrome via puppeteer-core, like captions.
import fs from 'node:fs'; import path from 'node:path';
import { CFG, loadPuppeteer, chromePath, launchArgs } from './skillconfig.mjs';
const [a0, out, styleJson] = process.argv.slice(2);
const jobs = a0.endsWith('.json') ? JSON.parse(fs.readFileSync(a0, 'utf8')) : [{ text: a0, out, style: JSON.parse(styleJson || '{}') }];
const puppeteer = loadPuppeteer(); const chrome = chromePath();
const browser = await puppeteer.launch({ executablePath: chrome, headless: true, args: launchArgs });
const page = await browser.newPage();
for (const job of jobs) {
  const st = Object.assign({ width: 1080, height: 1920, font: CFG.brand.font, size: 340, color: CFG.brand.color, weight: CFG.brand.weight, rotate: -6, y: 0.42, scale: 1, opacity: 1, upper: true, letterSpacing: '0.02em' }, job.style || {});
  await page.setViewport({ width: st.width, height: st.height, deviceScaleFactor: 1 });
  await page.setContent(`<!doctype html><html><body style="margin:0;background:transparent;width:${st.width}px;height:${st.height}px;overflow:hidden">
<div style="position:absolute;left:50%;top:${st.y * 100}%;transform:translate(-50%,-50%) rotate(${st.rotate}deg) scale(${st.scale});white-space:nowrap;
 font-family:'${st.font}',Arial,sans-serif;font-weight:${st.weight};font-size:${st.size}px;color:${st.color};opacity:${st.opacity};letter-spacing:${st.letterSpacing};
 text-transform:${st.upper ? 'uppercase' : 'none'};line-height:1">${String(job.text ?? '').replace(/</g, '&lt;')}</div></body></html>`);
  await page.evaluate(() => document.fonts.ready);
  fs.mkdirSync(path.dirname(job.out), { recursive: true });
  await page.screenshot({ path: job.out, omitBackground: true });
}
await browser.close(); console.log(`wrote ${jobs.length} text PNG(s)`);
