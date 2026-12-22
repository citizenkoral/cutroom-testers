// skillconfig.mjs: shared by render_captions / render_overlay / render_text. Reads <skill>/config.json (SHORTFORM_CONFIG
// overrides the path) over the built-in defaults, finds puppeteer-core and Google Chrome. Keep in step with skillconfig.py.
import fs from 'node:fs'; import os from 'node:os'; import path from 'node:path'; import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
// fileURLToPath, not URL.pathname: pathname leaves a space as %20, and a folder with a space in its name then stops being a real path
export const SCRIPTS = path.dirname(fileURLToPath(import.meta.url)); export const SKILL_DIR = path.dirname(SCRIPTS);
const DEFAULTS = {
  brand: { font: 'Helvetica Neue', weight: 800, color: '#FFD700', cta_font: 'Helvetica Neue', font2: 'Helvetica Neue', font2_weight: 800 },
  captions: { font: 'Helvetica Neue', size: 84, color: '#FFD700', png: { weight: 800, stroke: 0 } },
  chrome: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  whisper_model_dir: '~/.cutroom/models', whisper_model: '',
  giphy_key_file: '~/.cutroom/keys/giphy-key', pexels_key_file: '~/.cutroom/keys/pexels-key',
  puppeteer_root: '~/.cutroom/runtime/puppeteer',
};
const expand = (p) => (typeof p === 'string' && p.startsWith('~') ? path.join(os.homedir(), p.slice(1)) : p);
const merge = (a, b) => { const o = { ...a }; for (const [k, v] of Object.entries(b || {})) { if (k.startsWith('_')) continue; o[k] = v && typeof v === 'object' && !Array.isArray(v) && a[k] && typeof a[k] === 'object' ? merge(a[k], v) : v; } return o; };
const _HOME = path.join(os.homedir(), '.cutroom');
export const CONFIG_PATH = process.env.SHORTFORM_CONFIG || [path.join(_HOME, 'config.json'), path.join(SKILL_DIR, 'config.json')].find((p) => fs.existsSync(p)) || path.join(SKILL_DIR, 'config.json');
export const CFG = (() => {
  let c = DEFAULTS;
  if (fs.existsSync(CONFIG_PATH)) { try { c = merge(DEFAULTS, JSON.parse(fs.readFileSync(CONFIG_PATH, 'utf8'))); } catch (e) { console.error(`config.json is not valid JSON (${CONFIG_PATH}): ${e.message}`); process.exit(2); } }
  for (const k of ['chrome', 'whisper_model_dir', 'whisper_model', 'giphy_key_file', 'pexels_key_file', 'puppeteer_root']) c[k] = expand(c[k]);
  return c;
})();
export function chromePath() {
  const p = process.env.CHROME_PATH || CFG.chrome;
  if (!fs.existsSync(p)) { console.error(`Chrome not found at ${p}: run the editor's setup again (it brings its own when the Mac has none)`); process.exit(3); }
  return p;
}
export function loadPuppeteer() {
  // scripts/node_modules first (npm install in scripts/), then PUPPETEER_ROOT, then config.json puppeteer_root
  const roots = [SCRIPTS, process.env.PUPPETEER_ROOT, CFG.puppeteer_root].filter(Boolean);
  for (const r of roots) { try { return createRequire(path.join(r, 'package.json'))('puppeteer-core'); } catch {} }
  console.error(`puppeteer-core not found (looked in ${roots.map(r => path.join(r, 'node_modules')).join(', ')}). Run the editor's setup again.`); process.exit(3);
}
// Chrome keeps its own sandbox. Inside an editing run (which is itself sandboxed, and macOS refuses a sandbox inside a
// sandbox) Chrome is not started at all: the drawing is done by the review page, outside the run (scripts/draw.py).
// EDITOR_DEV_CHROME_NO_SANDBOX=1 is a development-testing exception only (config review.go.dev_chrome_no_sandbox, off
// by default, never for a customer): it lets Chrome start inside the run without its own sandbox.
export const launchArgs = ['--hide-scrollbars', '--force-device-scale-factor=1'].concat(process.env.EDITOR_DEV_CHROME_NO_SANDBOX === '1' ? ['--no-sandbox'] : []);
