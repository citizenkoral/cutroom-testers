// asset_server.mjs: the small web server the sleek renderer's own Chrome loads its page and pictures from.
//
// It used to listen on every network interface and hand out ANY file on the Mac to whoever asked for /f/<absolute path>,
// for as long as a render ran. Now:
//   - it listens on 127.0.0.1 only, and answers only requests addressed to 127.0.0.1 or localhost (a page elsewhere that
//     points a hostname at this machine is refused);
//   - /f/<absolute path> serves a file only if the render job itself names that exact file;
//   - every other path is served from the renderer's own folder, and cannot climb out of it.
import http from 'node:http'; import fs from 'node:fs'; import path from 'node:path';

const TYPES = { '.html': 'text/html', '.json': 'application/json', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp', '.svg': 'image/svg+xml', '.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css' };

// every "/f/<absolute path>" string anywhere in the job: the files this one render may read
export function jobAssets(job) {
  const out = new Set();
  const walk = o => { if (Array.isArray(o)) o.forEach(walk); else if (o && typeof o === 'object') Object.values(o).forEach(walk); else if (typeof o === 'string' && o.startsWith('/f/')) out.add(path.resolve(o.slice(2))); };
  walk(job); return out;
}

export function startAssetServer({ root, allowed = new Set() }) {
  const base = path.resolve(root);
  const srv = http.createServer((q, r) => {
    const deny = (code) => { r.writeHead(code); r.end(); };
    const host = String(q.headers.host || '').replace(/:\d+$/, '');
    if (host !== '127.0.0.1' && host !== 'localhost') return deny(403);
    if (q.method !== 'GET' && q.method !== 'HEAD') return deny(405);
    let u; try { u = decodeURIComponent(q.url.split('?')[0]); } catch { return deny(400); }
    if (u.includes('\0')) return deny(400);
    let f;
    if (u.startsWith('/f/')) { f = path.resolve(u.slice(2)); if (!allowed.has(f)) return deny(403); }
    else { f = path.resolve(base, '.' + path.posix.normalize('/' + u)); if (f !== base && !f.startsWith(base + path.sep)) return deny(403); }
    let st; try { st = fs.statSync(f); } catch { return deny(404); }
    if (!st.isFile()) return deny(404);
    r.writeHead(200, { 'content-type': TYPES[path.extname(f).toLowerCase()] || 'application/octet-stream', 'x-content-type-options': 'nosniff' });
    if (q.method === 'HEAD') return r.end();
    fs.createReadStream(f).pipe(r);
  });
  return new Promise((resolve, reject) => { srv.once('error', reject); srv.listen(0, '127.0.0.1', () => resolve({ server: srv, port: srv.address().port, address: srv.address().address })); });
}
