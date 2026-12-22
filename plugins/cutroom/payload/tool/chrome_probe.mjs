// chrome_probe.mjs <puppeteer root> <chrome program> <out.png>
// Check my setup: can this Chrome, driven the way the editor drives it, draw a picture? Exit 0 and a PNG = yes.
import { createRequire } from 'node:module'; import path from 'node:path'; import fs from 'node:fs';
const [root, chrome, out] = process.argv.slice(2);
const puppeteer = createRequire(path.join(root, 'package.json'))('puppeteer-core');
const browser = await puppeteer.launch({ executablePath: chrome, headless: true, args: ['--hide-scrollbars', '--force-device-scale-factor=1'] });
try {
  const page = await browser.newPage(); await page.setViewport({ width: 320, height: 120 });
  await page.setContent('<body style="margin:0;background:transparent"><div style="font:700 48px Helvetica Neue;color:#FFD700">it works</div></body>');
  await page.screenshot({ path: out, omitBackground: true });
} finally { await browser.close(); }
if (!fs.existsSync(out)) process.exit(1);
