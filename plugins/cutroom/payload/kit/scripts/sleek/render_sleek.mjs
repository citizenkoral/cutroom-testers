// render_sleek.mjs job.json                      -> renders the overlay over job.base (a video, or "black") into job.out (video only, no audio)
// render_sleek.mjs job.json --stills 1.2,4.5     -> job.outDir/stills/s_<t>.png (overlay only, transparent) for a quick look
// Frames are piped straight from Chrome into ffmpeg: nothing is written per frame. Writes <out>.sfx.json (the sound cues).
import fs from 'node:fs'; import path from 'node:path'; import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { loadPuppeteer, chromePath } from '../skillconfig.mjs';
import { startAssetServer, jobAssets } from './asset_server.mjs';
const HERE = path.dirname(fileURLToPath(import.meta.url));   // fileURLToPath, not .pathname: a folder with a space in its name stays a real path
const [jobPath, flag, list] = process.argv.slice(2);
const job = JSON.parse(fs.readFileSync(jobPath, 'utf8'));
const FPS = job.fps_num / job.fps_den;
// the page and its pictures come from a server on 127.0.0.1 that serves this folder and only the files this job names (asset_server.mjs)
const { server: srv, port } = await startAssetServer({ root: HERE, allowed: jobAssets(job) });
const tmp = job.tmp || path.join(path.dirname(job.out), 'work-sleek'); fs.mkdirSync(tmp, { recursive: true });
const browser = await loadPuppeteer().launch({ executablePath: chromePath(), headless: true,
  args: ['--font-render-hinting=none', `--user-data-dir=${tmp}/chrome`, '--disk-cache-size=1'].concat(process.env.EDITOR_DEV_CHROME_NO_SANDBOX === '1' ? ['--no-sandbox'] : []) });   // Chrome keeps its own sandbox (it ran without one here until Dec 17 2026); the switch is a development exception only, see skillconfig.mjs
const page = await browser.newPage();
await page.setViewport({ width: 1080, height: 1921, deviceScaleFactor: 1 });   // +1 transparent row: every PNG keeps its alpha channel (see stage.html)
page.on('pageerror', e => console.error('PAGE ERROR', e.message));
await page.goto(`http://127.0.0.1:${port}/stage.html`);
const info = await page.evaluate(j => window.init(j), job);
fs.writeFileSync(job.out.replace(/\.mp4$/, '') + '.sfx.json', JSON.stringify(info.sfx));
console.log(`sleek: ${info.scenes} scenes, ${info.blocks} caption blocks, ${info.sfx.length} sound cues`);

if (flag === '--stills') {
  const dir = path.join(path.dirname(job.out), 'stills'); fs.mkdirSync(dir, { recursive: true });
  for (const t of list.split(',').map(Number)) {
    await page.evaluate(t => window.render(t), t);
    await page.screenshot({ path: path.join(dir, `s_${t}.png`), omitBackground: true, clip: { x: 0, y: 0, width: 1080, height: 1920 } });
  }
} else {
  const N = job.frames;
  const base = job.base === 'black'
    ? ['-f', 'lavfi', '-i', `color=c=0x07080b:s=1080x1920:r=${job.fps_num}/${job.fps_den}`]
    : ['-i', job.base];
  const ff = spawn('ffmpeg', ['-hide_banner', '-loglevel', 'error', '-y', ...base,
    '-f', 'image2pipe', '-framerate', `${job.fps_num}/${job.fps_den}`, '-c:v', 'png', '-i', '-',
    '-filter_complex', `[0:v]scale=1080:1920,setsar=1,fps=${job.fps_num}/${job.fps_den}[b];[1:v]crop=1080:1920:0:0[o];[b][o]overlay=0:0:format=auto,format=yuv420p[v]`,
    '-map', '[v]', '-frames:v', String(N), '-an', '-c:v', 'h264_videotoolbox', '-b:v', job.bitrate || '16M', job.out], { stdio: ['pipe', 'inherit', 'inherit'] });
  const t0 = Date.now();
  for (let k = 0; k < N; k++) {
    await page.evaluate(t => window.render(t), k / FPS);
    const buf = await page.screenshot({ omitBackground: true, optimizeForSpeed: true });
    if (!ff.stdin.write(buf)) await new Promise(r => ff.stdin.once('drain', r));
    if (k % 240 === 0) console.log(`sleek frame ${k}/${N} ${((Date.now() - t0) / 1000).toFixed(0)}s`);
  }
  ff.stdin.end(); await new Promise(r => ff.on('close', r));
}
await browser.close(); srv.close();
