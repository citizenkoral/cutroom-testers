'use strict';
/* The review page. One screen: edits on the left, the render in the middle, notes / transcript / changes on the right,
   the plan drawn as tracks along the bottom. Everything it shows comes from review/server.py. */

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
function h(tag, attrs, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === 'class') n.className = v;
    else if (k === 'text') n.textContent = v;
    else if (k.startsWith('on')) n.addEventListener(k.slice(2), v);
    else if (k === 'style') Object.assign(n.style, v);
    else if (k === 'data') Object.assign(n.dataset, v);
    else n.setAttribute(k, v === true ? '' : v);
  }
  for (const kid of kids.flat(3)) { if (kid == null || kid === false) continue; n.append(kid.nodeType ? kid : document.createTextNode(kid)); }
  return n;
}
const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
const tc = (t, d = 1) => { t = Math.max(0, t || 0); const m = Math.floor(t / 60), s = t - m * 60; return m + ':' + (s < 10 ? '0' : '') + s.toFixed(d); };
const secs = t => (t >= 10 ? t.toFixed(0) : t.toFixed(1)) + ' s';
const clip = (s, n) => (s.length > n ? s.slice(0, n - 1).trimEnd() + '…' : s);
async function api(path, body) {
  const r = await fetch(path, body ? { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Review': '1' }, body: JSON.stringify(body) } : undefined);
  const j = await r.json().catch(() => ({ error: 'The page could not read the answer.' }));
  if (!r.ok) { const err = new Error(j.error || r.statusText); err.canForce = !!j.can_force; throw err; }
  return j;
}

const V = $('#v');
const S = { edits: [], roots: [], edit: null, stem: null, T: null, R: null, sel: null, tab: 'notes', nfilter: 'open', zoom: 1,
  wsel: null, range: null, about: null, changes: [], job: null, curW: -1, filter: '', sent: null, poll: null, jmap: {},
  other: null, go: null, goHidden: null, pin: null, pinHist: [], repin: null, pinMode: false, caps: [], lead: 2, home: null, spot: null, fpx: 0, makes: [], queue: { waiting: [], skipped: [] }, queueSeen: false, series: {}, seen: null, answering: null, canGo: true };
let PAGE = 'Review';      // what the page calls itself; config review.title renames it (a product that ships it under its own name)
function setPageName(t) {
  t = (t || '').trim() || 'Review'; if (t === PAGE) return;
  const was = PAGE; PAGE = t;
  if (document.title === was) document.title = t;
  const b = $('.brand'); if (b) b.textContent = t;
  if ($('#title').textContent === was) $('#title').textContent = t;
}

/* ------------------------------------------------------------------ loading */
async function loadEdits(fresh) {
  const j = await api('/api/edits' + (fresh ? '?fresh=1' : ''));
  S.edits = j.edits; S.roots = j.roots; S.scanning = j.scanning; S.caps = j.caps || []; S.brands = j.brands || []; S.styles = j.styles || []; S.models = j.go_models || []; S.modelDefault = j.go_model || ''; S.olderDays = j.older_days || 7; S.home = j.home || null; S.lead = j.lead > 0 ? j.lead : 2; S.makes = j.makes || []; S.series = j.series || {}; S.projects = j.projects || []; S.viewDefault = j.view || 'full'; S.canGo = j.can_go !== false; S.canConnect = j.can_go === false && !!j.can_connect; setPageName(j.title); loadSeen(); setJob(j.job); setGo(j.go); setQueue(j.queue);
  $('#pinbtn').hidden = !S.caps.includes('pins'); $('#newedit').hidden = !S.caps.includes('new'); $('#addfiles').hidden = !S.caps.includes('files'); $('#libbtn').hidden = $('#homelib').hidden = !S.caps.includes('library'); $('#projbtn').hidden = $('#homeproj').hidden = $('#wproj').hidden = !S.caps.includes('projects'); applyViewClass(); renderWelcome();
  renderSide();
  // still looking (a drive that is asleep, or macOS asking for permission): check again shortly
  clearTimeout(S.rescan);
  if (j.scanning) S.rescan = setTimeout(() => loadEdits().then(() => { if (!S.edit && S.edits.length && !simple()) openEdit((S.edits.find(e => e.kind === 'plan') || S.edits[0]).id); }).catch(() => {}), 4000);
}
async function openEdit(id, stem, at, opts = {}) {
  const e = S.edits.find(x => x.id === id); if (!e) return;
  stem = e.versions.some(v => v.stem === stem) ? stem : e.versions[e.kind === 'new' ? 0 : e.versions.length - 1].stem;      // footage opens on its first clip, an edit on its newest version
  let T, R;
  try { [T, R] = await Promise.all([api(`/api/timeline?edit=${id}&v=${encodeURIComponent(stem)}`), api(`/api/review?edit=${id}`)]); }
  catch (err) { return toast(err.message); }
  if (id !== S.edit) { S.other = null; S.answering = null; S.askOpen = undefined; S.noteOpen = null; } else if (S.stem && stem !== S.stem) S.other = S.stem;
  if (!opts.keepSpot) S.spot = null;
  around = null;
  if (R.recovered && S.recoveredAt !== R.recovered.at) { S.recoveredAt = R.recovered.at; toast('The notes file for this video was damaged. The last good copy was put back, and the damaged file was kept beside it.'); }
  S.edit = id; S.stem = stem; S.T = T; S.R = R; S.sel = null; S.pin = null; S.pinHist = []; S.repin = null; setPinMode(false); pinsKey = null; S.wsel = null; S.range = null; S.about = null; S.curW = -1; S.sent = null;
  S.changes = (R.pending && R.pending[stem]) || [];
  S.jmap = {};
  (T.joins || []).forEach((j, i) => { const k = T.words.findIndex(w => w.s >= j.e - 0.002); (S.jmap[k < 0 ? T.words.length : k] ||= []).push(i); });
  history.replaceState(null, '', '#' + id + '/' + encodeURIComponent(stem));
  showScreen('video');
  if (stem === lastStem(e)) markSeen(e);
  $('#banner').hidden = true;
  V.src = T.video + '?m=' + Math.round(T.mtime);
  V.defaultPlaybackRate = V.playbackRate = +$('#speed .on').dataset.rate || 1;
  V.addEventListener('loadedmetadata', () => { if (at != null) seek(at); if (opts.play) V.play().catch(() => {}); }, { once: true });
  S.swap = null; stopSwapAudio();
  if (S.tab === 'changes' && !T.editable && !T.swappable && !T.report && !T.warnings.length) S.tab = 'notes';
  syncEdit(); renderAll();
  if (S.wantPack === id) { S.wantPack = null; openPack(); }
}
function renderAll() { renderTop(); renderTimeline(); renderSelection(); renderTabs(); renderCtx(); renderTray(); }
const enc = encodeURIComponent;
const curEdit = () => S.edits.find(x => x.id === S.edit);
const vlabel = stem => ((curEdit() || { versions: [] }).versions.find(v => v.stem === stem) || { label: stem }).label;
/* What changed between two versions, read from their words. Two uses: a play button starts before the change near its
   note (the owner, Dec 22 2026: a note 4 s after a cut clip played v8 from after the clip), and a video with captions but no
   cut list gets its times carried across (they used to stay the same number, so everything after a cut was off). */
const WT = {}, WA = {};
function wordTimes(T) {                                            // a caption line carries several words: its time is shared out between them
  const out = [];
  for (const x of (T && T.words) || []) {
    if (x.s == null || x.e == null) continue;                      // s and e are times in the finished video
    const ws = String(x.w || '').toLowerCase().replace(/[\u2018\u2019]/g, "'").split(/[^\p{L}\p{N}']+/u).filter(Boolean), d = (x.e - x.s) / (ws.length || 1);
    ws.forEach((w, i) => out.push({ w, a: x.s + d * i, b: x.s + d * (i + 1) }));
  }
  return out;
}
function alignWords(A, B) {                                        // -> [[word of A, word of B]] in order, or null when the two do not follow each other
  const N = 4, at = new Map(), key = (L, i) => L.slice(i, i + N).map(x => x.w).join(' '), pairs = [];
  for (let j = 0; j + N <= B.length; j++) { const k = key(B, j); if (at.has(k)) at.get(k).push(j); else at.set(k, [j]); }
  let i = 0, j = 0;
  while (i < A.length && j < B.length) {
    if (A[i].w === B[j].w) { pairs.push([A[i++], B[j++]]); continue; }
    let best = null;                                               // the nearest place where four words in a row agree again
    for (let x = i; x + N <= A.length && x - i < 600 && !(best && x - i >= best[2]); x++) {
      const y = (at.get(key(A, x)) || []).find(q => q >= j); if (y == null || y - j > 600) continue;
      const c = x - i + y - j; if (!best || c < best[2]) best = [x, y, c];
    }
    if (!best) break;
    i = best[0]; j = best[1];
  }
  return pairs.length >= 0.6 * Math.min(A.length, B.length) && pairs.length > 3 ? pairs : null;
}
async function wordPairs(from, to) {
  const k = `${S.edit}|${from}|${to}`; if (k in WA) return WA[k];
  const get = v => WT[S.edit + '|' + v] || (WT[S.edit + '|' + v] = api(`/api/timeline?edit=${S.edit}&v=${enc(v)}`).then(T => ({ w: wordTimes(T), cuts: !!(T.pieces || []).length })));
  try { const [a, b] = await Promise.all([get(from), get(to)]); WA[k] = { pairs: alignWords(a.w, b.w), cuts: a.cuts && b.cuts }; } catch (e) { delete WT[S.edit + '|' + from]; delete WT[S.edit + '|' + to]; return { pairs: null, cuts: true }; }
  return WA[k];
}
function mapByWords(P, t) {
  let k = -1; while (k + 1 < P.length && P[k + 1][0].a <= t) k++;
  if (k < 0) return Math.min(t, P[0][1].a);
  const nx = P[k + 1], v = P[k][1].a + (t - P[k][0].a); return nx ? Math.min(v, nx[1].a) : v;
}
function changeNear(P, t) {                                        // the changed stretch closest to t, up to 8 s before it or 2 s after -> its start in each version
  let best = null;
  for (let k = -1; k + 1 < P.length; k++) {
    const p = k < 0 ? [{ b: 0 }, { b: 0 }] : P[k], q = P[k + 1], a0 = p[0].b, a1 = Math.max(a0, q[0].a), b0 = p[1].b;
    if (a0 > t + 2) break;
    if (a1 < t - 8 || Math.abs((q[0].a - a0) - (q[1].a - b0)) < 0.5) continue;
    const far = t < a0 ? a0 - t : t > a1 ? t - a1 : 0; if (!best || far <= best.far) best = { far, from: a0, to: b0 };
  }
  return best;
}
async function mapTime(from, to, t) {
  if (from !== to) { const m = await wordPairs(from, to); if (m.pairs && !m.cuts) return mapByWords(m.pairs, t); }
  try { return (await api(`/api/map?edit=${S.edit}&from=${enc(from)}&to=${enc(to)}&t=${(+t).toFixed(3)}`)).t; } catch (e) { return t; }
}
// Where a note or question written on ANOTHER version sits in the version on screen (the owner, Dec 15 2026: clicking a v2
// time while reviewing v4 threw him back into v2, and the list was in no order). Looked up once per spot and kept; the
// list redraws once when the answers are in. here() is null only while that lookup is still out.
const HERE = {}; let hereTm = 0;
function here(x) {
  if (x.t == null) return null; if (x.v === S.stem) return x.t;
  const k = `${S.edit}|${x.v}|${S.stem}|${(+x.t).toFixed(3)}`; if (k in HERE) return HERE[k];
  HERE[k] = null; const ed = S.edit;
  mapTime(x.v, S.stem, x.t).then(t => { HERE[k] = t; clearTimeout(hereTm); hereTm = setTimeout(() => { if (S.edit !== ed) return; if (S.tab === 'notes') renderTabBody(); renderTimeline(); }, 80); });
  return null;
}
// "This round" = what the version on screen was made from: notes written on the version just before it (the ones its
// run answered) plus any written on it. Older rounds fold away in Done and leave no marks (the owner, Dec 15 2026: reviewing
// v4 he was reading fifteen finished notes from v2 and v3 to find the two that v4 was about).
const prevStem = () => { const e = curEdit(), vs = e ? e.versions : [], i = vs.findIndex(v => v.stem === S.stem); return i > 0 ? vs[i - 1].stem : null; };
const inRound = n => n.v === S.stem || n.v === prevStem();
const hereOr = x => { const t = here(x); return t == null ? x.t : t; };
const byHere = (a, b) => (a.t == null) - (b.t == null) || hereOr(a) - hereOr(b);      // by time in the version on screen; anything with no time goes last
async function goHere(x) { seek(x.v === S.stem ? x.t : await mapTime(x.v, S.stem, x.t)); }
const hereLabel = x => { const t = here(x); return x.v === S.stem || t != null ? tc(hereOr(x)) : vlabel(x.v) + '  ' + tc(x.t); };
const hereTitle = x => x.v === S.stem ? 'Click to go to this moment.' : `Written on ${vlabel(x.v)} at ${tc(x.t)}. The time shown, and the click, are this same moment in ${vlabel(S.stem)}, the version you are watching.`;
// the same moment in another version (cuts can differ, so the server maps it through the camera file's time)
async function switchVersion(stem, fromStem, t) {
  if (!S.T) return;
  const playing = !V.paused && fromStem == null;
  fromStem = fromStem || S.stem; t = t == null ? (V.currentTime || 0) : t;
  const at = await mapTime(fromStem, stem, t);
  if (stem === S.stem) return seek(at);
  await openEdit(S.edit, stem, at, { play: playing });
}
function otherVersion() {
  const e = curEdit(); if (!e || e.versions.length < 2) return null;
  if (S.other && S.other !== S.stem && e.versions.some(v => v.stem === S.other)) return S.other;
  const i = e.versions.findIndex(v => v.stem === S.stem);
  return (e.versions[i - 1] || e.versions[i + 1]).stem;
}
/* Playing an edit in context. Anything that plays "this spot" starts lead() seconds before it, so the cut is seen
   coming instead of the picture landing right on it. A spot played from a note (or from a change) is remembered: while
   it is still playing, F plays the same passage in the other version, from its own lead-in, so two versions of one
   edit can be heard back to back. Paused, F stays what it was: the same frame in the other version. */
const lead = () => S.lead || 2;
let around = null;      // "play around": {back, end} while a passage plays that ends by parking the playhead again
function playAround(t, post = 2) {
  if (!S.T) return;
  t = t == null ? (V.currentTime || 0) : t; around = null;
  seek(Math.max(0, t - lead()));
  around = { back: t, end: Math.min(S.T.duration || 1e9, t + post) };
  V.play().catch(() => {});
}
async function playSpot(stem, fromStem, t, partner) {
  const at = stem === fromStem ? t : await mapTime(fromStem, stem, t);
  const twin = stem === fromStem ? partner : stem, m = twin && twin !== fromStem ? await wordPairs(fromStem, twin) : null, near = m && m.pairs ? changeNear(m.pairs, t) : null;
  S.spot = { from: fromStem, t, times: { [fromStem]: t, [stem]: at }, change: near ? { [fromStem]: near.from, [twin]: near.to } : {} };
  const start = spotStart(stem);
  if (stem !== S.stem) await openEdit(S.edit, stem, start, { play: true, keepSpot: true });
  else { around = null; seek(start); V.play().catch(() => {}); }
  if (partner && partner !== S.stem && S.other !== partner) { S.other = partner; renderTop(); }      // F and Flip now go to the version this spot is compared with
}
// where a spot starts playing: before the note, or before what changed near it when that comes first
function spotStart(stem) { const a = S.spot.times[stem], c = S.spot.change[stem]; return Math.max(0, (c == null ? a : Math.min(a, c)) - lead()); }
function spotLive() {
  const a = S.spot && S.spot.times[S.stem], t = V.currentTime || 0;
  return a != null && t > spotStart(S.stem) - 1 && t < a + 15;
}
async function flip() {
  const o = otherVersion(); if (!o) return;
  if (!V.paused && spotLive()) {
    const sp = S.spot; if (sp.times[o] == null) sp.times[o] = await mapTime(sp.from, o, sp.t);
    return openEdit(S.edit, o, spotStart(o), { play: true, keepSpot: true });
  }
  switchVersion(o);
}
const lk = (text, title, fn) => h('span', { class: 'lk', text, title, onclick: fn });

/* ------------------------------------------------------------------ sidebar + top bar */
// Where an edit stands. Open notes: needs fixing. Newest version approved: approved. Otherwise it waits for a look,
// unless nobody ever reviewed it here and nothing new was rendered for a while (older).
const STATES = [['new', 'New footage', () => 'Footage waiting for its first edit'],
  ['review', 'To review', () => 'The newest version is waiting for you: approve it or leave notes'],
  ['fix', 'Needs fixing', () => 'Open notes that are not in a version yet'],
  ['done', 'Approved', () => 'You approved the newest version'],
  ['old', 'Older', () => `Never reviewed here, and nothing new in ${S.olderDays || 7} days`]];
const KINDS = [['new', 'New footage'], ['plan', 'Edits'], ['lesson', 'Lessons'], ['video', 'Other videos']];
const hasStatus = () => S.caps.includes('status');
const groupBy = () => (hasStatus() && localStorage.getItem('review.groupBy') !== 'kind' ? 'status' : 'kind');
const shutGroups = () => { try { return JSON.parse(localStorage.getItem('review.shut')) || { old: true }; } catch (e) { return { old: true }; } };
function stateOf(e) {
  if (e.kind === 'new') return 'new';
  if (e.open) return 'fix';
  if (e.ok) return 'done';
  return e.touched || Date.now() / 1000 - e.mtime < (S.olderDays || 7) * 86400 ? 'review' : 'old';
}
const working = e => !!((S.go && S.go.state === 'running' && S.go.edit === e.id) || (S.job && S.job.state === 'running' && S.job.edit === e.id));
let workWas = '';
function sideWork() {      // the list shows which edit a new version is being made for; redraw only when that changes
  const k = [S.go, S.job].map(j => (j && j.state === 'running' ? j.edit : '')).join('|') + '|' + S.queue.waiting.map(q => q.edit).join(',')
    + (simple() && S.go && S.go.state === 'running' ? '|' + Math.floor((S.go.elapsed || 0) / 60) : '');      // the simple list says "4 min so far": redraw when the minute turns
  if (k !== workWas) { workWas = k; renderSide(); }
}
function editTip(e, st) {
  const last = e.versions[e.versions.length - 1].label, days = Math.floor((Date.now() / 1000 - e.mtime) / 86400);
  if (st === 'new') return working(e) ? 'Claude is making the first edit now.' : queued(e) ? 'In line: its first edit starts when Claude finishes the one before it.' : 'Footage waiting for its first edit. Open it and press Start.';
  if (working(e)) return 'A new version is being made now.';
  const asked = e.asks ? ` Your editor has ${e.asks === 1 ? 'a question' : e.asks + ' questions'} for you, on the Notes tab.` : '';
  if (st === 'fix') return `${e.open} open ${e.open === 1 ? 'note' : 'notes'}. Go, on the Notes tab, has Claude fix ${e.open === 1 ? 'it' : 'them'}.` + asked;
  if (st === 'done') return `You approved ${last}.`;
  if (st === 'review') return `${last} is waiting for you: approve it or leave notes.` + (e.ok_v ? ` You approved ${e.ok_v} before it.` : '') + asked;
  return `Not reviewed here. Made ${days} days ago.`;
}
// the row for the open edit follows what was just read or changed (notes, approval), without asking for the whole list again
function syncEdit() {
  const e = curEdit();
  if (e && S.R) {
    const ap = S.R.approved || {}, okv = [...e.versions].reverse().find(v => ap[v.stem]);
    e.open = S.R.notes.filter(n => n.status !== 'done').length; e.asks = asksOpen().length;
    e.ok = !!ap[e.versions[e.versions.length - 1].stem]; e.ok_v = okv ? okv.label : null;
    e.touched = !!(S.R.notes.length || Object.keys(ap).length || (S.R.history || []).length || S.R.made);
  }
  renderSide();
}
/* The list reads as projects, not file names. Rows that share a project sit under one small heading: "vbf-10-client-experience"
   and its siblings become VBF > "10 Client experience"; "canon-1109 · follow" and "canon-1109 · soundtrack" become
   canon-1109 > follow, soundtrack. A project needs two rows in a group to earn a heading; a row on its own keeps its full
   name. The heading for a slug comes from config review.series when the server sends it ({"vbf": "Video Business Foundations"}). */
const APOS = { youre: "you're", whats: "what's", dont: "don't", cant: "can't", wont: "won't", isnt: "isn't", doesnt: "doesn't", didnt: "didn't", arent: "aren't",
  thats: "that's", heres: "here's", theres: "there's", ive: "I've", youll: "you'll", youve: "you've", im: "I'm" };
const pretty = t => { t = t.replace(/[-_]+/g, ' ').trim().split(' ').map(w => APOS[w.toLowerCase()] || w).join(' '); return t.charAt(0).toUpperCase() + t.slice(1); };
function nameParts(name) {
  let m;
  if ((m = name.match(/^(.+?)\s+[·/]\s+(.+)$/))) return { key: m[1], item: m[2] };                                                  // "canon-1109 · follow", "folder / file"
  if ((m = name.match(/^([a-z][a-z0-9]*(?:-[a-z][a-z0-9]*)*?)-(\d{1,3}[a-z]?)-(.+)$/i))) return { key: m[1], no: m[2], item: pretty(m[3]), slug: true };   // "vbf-10-client-experience"
  if ((m = name.match(/^(.+?)-(\d{1,3}[a-z]?)$/i))) return { key: m[1], no: m[2], item: '', slug: true };                                // "10k-proposal-lesson-03"
  return null;
}
// a video in a project goes by the project's name and its own title; its place in the project is its place in the list
const partsOf = e => (e._p !== undefined ? e._p : (e._p = e.proj ? { key: 'project ' + e.proj.id, head: e.proj.name, item: e.proj.title, at: e.proj.order } : nameParts(e.name)));
const seriesHead = p => p.head || (S.series && S.series[p.key.toLowerCase()]) || (!p.slug ? p.key : /^[a-z]{1,4}$/i.test(p.key) ? p.key.toUpperCase() : pretty(p.key));
const nameOrder = (a, b) => a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: 'base' });
function bySeries(list) {
  const P = new Map(list.map(e => [e, partsOf(e)])), count = {};
  for (const p of P.values()) if (p) count[p.key.toLowerCase()] = (count[p.key.toLowerCase()] || 0) + 1;
  for (const e of list) { const k = e.name.toLowerCase(); if (!P.get(e) && count[k]) { P.set(e, { key: e.name, item: e.name }); count[k]++; } }      // "new-look-sampler" beside "new-look-sampler / phone"
  const sets = new Map(), loose = [];
  for (const e of list) {
    const p = P.get(e), k = p && p.key.toLowerCase();
    if (!p || count[k] < 2) { loose.push(e); continue; }
    if (!sets.has(k)) sets.set(k, { key: k, head: '', rows: [], at: 0 });
    const s = sets.get(k); s.rows.push({ e, p }); s.at = Math.max(s.at, e.mtime || 0); if (!s.head || p.slug) s.head = seriesHead(p);
  }
  const out = [...sets.values()].sort((a, b) => b.at - a.at);      // the project worked on most recently comes first
  out.forEach(s => s.rows.sort((a, b) => (a.p.at != null && b.p.at != null ? a.p.at - b.p.at : 0) || nameOrder(a.e, b.e)));
  return { sets: out, loose };
}
/* "new" marks a version this browser has not opened yet. The first time the page runs in a browser, anything rendered more
   than a day ago counts as already seen, so the mark starts out on what was just made. */
const lastStem = e => e.versions[e.versions.length - 1].stem;
const saveSeen = () => { try { localStorage.setItem('review.seen', JSON.stringify(S.seen)); } catch (err) { /* a private window: the marks last until the page closes */ } };
function loadSeen() {
  if (S.seen) return;
  try { const m = JSON.parse(localStorage.getItem('review.seen')); if (m && typeof m === 'object') { S.seen = m; return; } } catch (err) { /* start over */ }
  if (!S.edits.some(e => e.kind !== 'new')) return;      // nothing to go by yet: decide when the first list arrives
  const now = Date.now() / 1000; S.seen = {};
  for (const e of S.edits) if (e.kind !== 'new' && now - e.mtime > 86400) S.seen[e.id] = lastStem(e);
  saveSeen();
}
const unseen = e => !!S.seen && e.kind !== 'new' && S.seen[e.id] !== lastStem(e) && Date.now() / 1000 - e.mtime < (S.olderDays || 7) * 86400;
function markSeen(e) { if (!S.seen || !e || e.kind === 'new' || S.seen[e.id] === lastStem(e)) return; S.seen[e.id] = lastStem(e); saveSeen(); }
const norm = t => t.toLowerCase().replace(/[-_·/\s]+/g, ' ').trim();
const shutSeries = () => { try { return JSON.parse(localStorage.getItem('review.shutSeries')) || {}; } catch (err) { return {}; } };
function editRow(e, p, inset) {
  const last = e.versions[e.versions.length - 1], st = hasStatus() ? stateOf(e) : '', fresh = unseen(e);
  const lp = !p && (partsOf(e) || {}).slug ? partsOf(e) : null;      // a numbered row with no sibling in this group still reads as "VBF 10  Client experience"
  const no = p ? (p.no && p.item ? p.no : '') : lp && lp.item ? seriesHead(lp) + ' ' + lp.no : '';
  const nm = p ? p.item || p.no : lp ? lp.item || seriesHead(lp) + ' ' + lp.no : e.name;
  return h('div', { class: 'edit' + (st ? ' st-' + st : '') + (e.id === S.edit ? ' on' : '') + (inset ? ' in' : '') + (fresh ? ' unseen' : ''),
    title: st ? e.name + '\n' + editTip(e, st) : e.name, onclick: () => openEdit(e.id) },
    st ? h('span', { class: 'mk' }) : null,
    no ? h('span', { class: 'no', text: no }) : null, h('span', { class: 'nm', text: nm }),
    e.asks && cap('asks') ? h('span', { class: 'qs', title: `Your editor has ${e.asks === 1 ? 'a question' : e.asks + ' questions'} for you`, text: '?' }) : null,
    st && working(e) ? h('span', { class: 'wk', text: 'working' }) : queued(e) ? h('span', { class: 'wk', text: 'in line' }) : fresh ? h('span', { class: 'wk', text: 'new' }) : null,
    h('span', { class: 'ver', text: /^v\d+$/.test(last.label) ? last.label : '' }),
    h('span', { class: 'cnt', text: e.open ? String(e.open) : st === 'done' ? '✓' : '' }));
}
function renderSide() {
  const box = $('#edits'), y = box.scrollTop; box.innerHTML = '';
  const f = norm(S.filter), by = groupBy(), shut = shutGroups(), shutS = shutSeries();
  if (simple()) { renderHome(); return sideTail(by); }      // the simple view has no side list: its list is the home screen
  const hay = e => { const p = partsOf(e); return norm(e.name + ' ' + (p ? seriesHead(p) : '')); };
  const groups = by === 'status' ? STATES.map(([k, name, tip]) => [k, name, S.edits.filter(e => stateOf(e) === k), tip()])
    : KINDS.map(([k, name]) => [k, name, S.edits.filter(e => e.kind === k), '']);
  for (const [key, name, list, tip] of groups) {
    const shown = list.filter(e => !f || hay(e).includes(f));
    if (!shown.length) continue;
    // by status the order is steady (by name, so lessons read 00, 01, 02): a row only moves when its status changes
    if (by === 'status' && key !== 'old') shown.sort(nameOrder);
    const closed = !f && !!shut[key], fresh = shown.filter(unseen).length;      // a filter looks inside closed groups too
    box.append(h('div', { class: 'group' + (closed ? ' shut' : ''), title: tip || null, onclick: ev => {
      ev.stopPropagation(); if (S.filter) return;
      const s = shutGroups(); s[key] = !s[key]; localStorage.setItem('review.shut', JSON.stringify(s)); renderSide();
    } }, h('span', { class: 'car' }), h('span', { text: name }),
      key === 'new' && cap('queue') && shown.filter(e => e.kind === 'new' && !working(e) && !queued(e)).length > 1
        ? h('span', { class: 'gact', title: 'Have Claude make the first edit of each one, one after another', text: 'Start all', onclick: ev => { ev.stopPropagation(); startAll(); } }) : null,
      fresh ? h('span', { class: 'gnew', title: 'Not opened yet in this browser', text: fresh + ' new' }) : null,
      h('span', { class: 'n', text: String(shown.length) })));
    if (closed) continue;
    const { sets, loose } = key === 'new' ? (() => {      // waiting footage keeps its names, except where a project gives it a place
      const pj = shown.filter(e => e.proj), one = {}; for (const e of pj) (one[e.proj.id] = one[e.proj.id] || []).push(e);
      return { sets: Object.values(one).map(es => ({ key: 'project ' + es[0].proj.id, head: es[0].proj.name, rows: es.sort((a, b) => a.proj.order - b.proj.order).map(e => ({ e, p: partsOf(e) })) })), loose: shown.filter(e => !e.proj) };
    })() : bySeries(shown);
    const head = (sk, label, rows) => {      // a project heading inside the group; it closes and opens on its own
      const isShut = !f && !!shutS[sk], n = rows.filter(unseen).length;
      box.append(h('div', { class: 'series' + (isShut ? ' shut' : ''), title: label, onclick: ev => {
        ev.stopPropagation(); if (S.filter) return;
        const s = shutSeries(); if (s[sk]) delete s[sk]; else s[sk] = 1; localStorage.setItem('review.shutSeries', JSON.stringify(s)); renderSide();
      } }, h('span', { class: 'car' }), h('span', { class: 'sn', text: label }), isShut && n ? h('span', { class: 'gnew', text: n + ' new' }) : null,
        rows[0].proj && sk.includes('/project ') ? h('span', { class: 'gact', text: 'Open', title: 'Its recordings, b-roll, music, photos and scripts', onclick: ev => { ev.stopPropagation(); openProject(rows[0].proj.id); } }) : null, h('span', { class: 'n', text: String(rows.length) })));
      return !isShut;
    };
    for (const s of sets) if (head(key + '/' + s.key, s.head, s.rows.map(r => r.e))) for (const r of s.rows) box.append(editRow(r.e, r.p, true));
    if (sets.length && loose.length) { if (head(key + '/~', 'Other', loose)) for (const e of loose) box.append(editRow(e, null, true)); }
    else for (const e of loose) box.append(editRow(e, null, false));
  }
  for (const p of S.projects.filter(p => !p.videos && !f)) box.append(h('div', { class: 'series', title: p.name, onclick: () => openProject(p.id) }, h('span', { class: 'sn', text: p.name }), h('span', { class: 'gact', text: 'Open' })));      // a project with nothing to edit in it yet
  if (!box.children.length) box.append(h('div', { class: 'empty', text: S.edits.length ? 'Nothing matches that filter.' : S.scanning ? 'Looking for your edits…'
    : cap('new') ? 'Nothing here yet. Drag a video onto this page to start your first edit.' : 'No renders found.' }));
  box.scrollTop = y;
  sideTail(by);
}
function sideTail(by) {
  const gb = $('#groupby'); gb.hidden = !hasStatus() || simple(); gb.querySelectorAll('button').forEach(b => b.classList.toggle('on', b.dataset.g === by));
  $('#filter').hidden = simple() && !S.filter && S.edits.length <= 12;      // a short list needs no search box
  // the folders are named only when one of them is the problem (a drive that is not connected, macOS still asking); Refresh's tip lists them
  const short = x => x.path.replace(/^\/Users\/[^/]+/, '~'), r = $('#roots'), off = S.roots.filter(x => !x.ok || x.waiting); r.innerHTML = ''; r.hidden = !off.length;
  for (const x of off) r.append(h('div', { class: 'off', title: x.path, text: (!x.ok ? 'Not connected: ' : 'Waiting for macOS to allow: ') + short(x) }));
  $('#refresh').title = 'Look again now. The list also updates by itself.' + (S.roots.length ? '\nLooking in:\n' + S.roots.map(short).join('\n') : '');
}
function renderTop() {
  const T = S.T, e = S.edits.find(x => x.id === S.edit);
  $('#title').textContent = simple() ? niceName(e || { name: T.name }) : T.name; $('#title').title = T.name;
  const vs = $('#versions'); vs.innerHTML = '';
  if (e && e.versions.length > 1) {      // one button that names the version on screen; the others are in its menu
    const i = e.versions.findIndex(v => v.stem === S.stem), n = e.versions.length;
    vs.append(h('button', { id: 'verbtn', title: `${S.stem}${madeBy(S.stem, '  ·  made by Claude on ')}\nVersion ${i + 1} of ${n}${i === n - 1 ? ', the newest' : ''}. Click for the others.`, onclick: ev => versionMenu(ev.currentTarget) },
      h('span', { text: simple() ? cap1(vnice(S.stem)) : vlabel(S.stem) }), h('span', { class: 'of' + (i === n - 1 ? '' : ' old'), text: i === n - 1 ? 'newest' : simple() ? 'older' : 'older version' }), h('i', { class: 'dd' })));
  }
  const fl = $('#flip'), o = T.footage ? null : otherVersion();
  fl.hidden = !o; if (o) { fl.textContent = simple() ? `Compare with ${vnice(o)}` : `Flip to ${vlabel(o)}`; fl.title = `The same moment in ${vlabel(o)}, and back again (F). While a spot from a note is playing, F plays that spot again in ${vlabel(o)}.`; }
  const ap = $('#approve'), on = !!(S.R.approved && S.R.approved[S.stem]);
  ap.hidden = !!T.footage;
  ap.textContent = on ? 'Approved' : 'Approve ' + T.label; ap.className = on ? 'on' : '';
  $('#packbtn').hidden = !cap('pack') || !!T.footage || !on;
  $('#prevcut').disabled = $('#nextcut').disabled = !(T.joins || []).some(j => j.kind !== 'pause');
  renderStatus(); renderSimpleBar();
}
function renderStatus() {
  const st = $('#status'), T = S.T, j = S.job; st.innerHTML = '';
  if (j && j.state === 'running') return st.append(h('span', { class: 'run', text: `Rendering ${j.stem}  ${tc(j.elapsed, 0)}` }), h('span', { text: j.last ? '  ' + clip(j.last, 60) : '' }));
  if (S.go && S.go.state === 'running') return st.append(h('span', { class: 'run', text: simple() ? `Your editor is working on ${niceName(S.edits.find(x => x.id === S.go.edit) || { name: S.go.name })}` : `Claude is working on ${S.go.name}  ${tc(S.go.elapsed, 0)}` }),
    h('span', { text: S.queue.waiting.length + noteLine().length ? `  \u00B7  ${S.queue.waiting.length + noteLine().length} in line` : '' }));
  if (j && j.state === 'failed') st.append(h('span', { class: 'bad', text: `Render of ${j.stem} failed. ` }));
  if (!T) return;
  const d = new Date(T.mtime * 1000);
  if (simple()) return st.append(`${T.footage ? 'Your recording  \u00B7  ' : ''}${long(T.duration)} long  \u00B7  ${T.footage ? 'added' : 'made'} ${d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })}`);
  st.append(`${T.footage ? 'Raw footage  ·  ' : ''}${T.width}×${T.height}  ·  ${tc(T.duration, 0)}  ·  ${T.footage ? 'added' : 'rendered'} ${d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })}, ${d.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })}`);
}

/* ------------------------------------------------------------------ timeline */
const selKey = s => (s ? s.kind + ':' + s.id : '');
function laneCount(items) {
  const ends = [];
  [...items].sort((a, b) => a.e0 - b.e0).forEach(it => { let l = ends.findIndex(x => x <= it.e0 + 1e-3); if (l < 0) { l = ends.length; ends.push(0); } ends[l] = it.e1; it._lane = l; });
  return Math.max(1, ends.length);
}
function pending(pred) { return S.changes.find(pred); }
function renderTimeline() {
  const T = S.T, D = T.duration || 1, heads = $('#tl-heads'), inner = $('#tl-inner');
  heads.innerHTML = ''; inner.innerHTML = ''; inner.style.width = (S.zoom * 100) + '%';
  const pct = t => (clamp(t, 0, D) / D * 100) + '%';
  const W = $('#tl-scroll').clientWidth * S.zoom || 1000;
  S.fpx = W / D / fps();      // how wide one frame is at this zoom
  // ruler
  heads.append(h('div', { class: 'hrow zoomrow r-ruler' },
    h('button', { class: 'quiet', text: 'Fit', title: 'Show the whole video', onclick: () => setZoom(1) }),
    h('button', { class: 'quiet', text: '−', title: 'Zoom out', onclick: () => setZoom(S.zoom / 1.6) }),
    h('button', { class: 'quiet', text: '+', title: 'Zoom in', onclick: () => setZoom(S.zoom * 1.6) })));
  const ruler = h('div', { class: 'trk ruler r-ruler' });
  if (S.fpx >= 4) Object.assign(ruler.style, { backgroundImage: 'linear-gradient(to right, #3a3f47 1px, transparent 1px)', backgroundSize: S.fpx + 'px 5px', backgroundRepeat: 'repeat-x', backgroundPosition: '0 100%' });   // one tick per frame
  const step = [0.25, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600].find(s => s / D * W >= 64 && D / s <= 4000) || 600;
  for (let t = 0; t <= D; t += step) {
    ruler.append(h('div', { class: 'tick', style: { left: pct(t) } }, h('span', { text: tc(t, step < 0.5 ? 2 : step < 1 ? 1 : 0) })));
    if (t + step / 2 <= D) ruler.append(h('div', { class: 'tick minor', style: { left: pct(t + step / 2) } }));
  }
  for (const n of S.R.notes.filter(n => n.v === S.stem)) {
    if (n.t1 != null) ruler.append(h('div', { class: 'nrange', style: { left: pct(n.t), width: ((n.t1 - n.t) / D * 100) + '%' } }));
    ruler.append(h('div', { class: 'nmark' + (n.status === 'done' ? ' done' : ''), title: n.text, style: { left: pct(n.t) }, data: { note: n.id } }));
  }
  const pv = prevStem();      // green marks: the spots this version changed, from the notes on the version before it
  for (const n of S.R.notes.filter(n => pv && n.v === pv && n.status === 'done')) {
    const t = here(n); if (t != null) ruler.append(h('div', { class: 'nmark fixed', title: 'Changed in this version: ' + clip(n.reply || n.text || '', 140), style: { left: pct(t) }, data: { note: n.id } }));
  }
  inner.append(ruler);
  if (!T.tracks) {
    heads.append(h('div', { class: 'hrow r-takes' }, 'Sound'));
    const trk = h('div', { class: 'trk takes r-takes' }, h('img', { class: 'wave', src: `/api/wave?edit=${S.edit}&v=${encodeURIComponent(S.stem)}`, onerror: ev => ev.target.remove() }));
    inner.append(trk, h('div', { id: 'playhead' })); updateTime(true); return;
  }
  // takes + cuts
  heads.append(h('div', { class: 'hrow r-takes' }, 'Cuts', h('small', { text: 'red = removed' })));
  const takes = h('div', { class: 'trk takes r-takes' }, h('img', { class: 'wave', src: `/api/wave?edit=${S.edit}&v=${encodeURIComponent(S.stem)}`, onerror: ev => ev.target.remove() }));
  let last = -1;
  for (const p of T.pieces) {
    const cls = ['piece']; if (p.take % 2) cls.push('alt'); if (p.layout === 'split') cls.push('split');
    if (pending(c => c.op === 'cut_take' && c.take === p.take)) cls.push('pend');
    if (pending(c => c.op === 'zoom' && c.take === p.take)) cls.push('pendz');
    takes.append(h('div', { class: cls.join(' '), style: { left: pct(p.e0), width: ((p.e1 - p.e0) / D * 100) + '%' }, data: { sel: 'take:' + p.take } },
      p.take !== last ? h('span', { text: String(p.take + 1) }) : null));
    last = p.take;
  }
  for (const c of S.changes.filter(c => c.op === 'cut_words')) {
    const a = T.words[c.w0], b = T.words[c.w1]; if (!a || !b) continue;
    takes.append(h('div', { class: 'cutrange', style: { left: pct(a.s), width: ((b.e - a.s) / D * 100) + '%' } }));
  }
  T.joins.forEach((j, i) => {
    const back = j.kind === 'cut' && pending(c => c.op === 'restore' && c.a === j.a);
    takes.append(h('div', { class: `join ${j.kind}${back ? ' back' : ''}`, style: { left: pct(j.e) }, data: { sel: 'join:' + i },
      title: j.kind === 'pause' ? `${secs(j.gap)} pause tightened` : j.kind === 'jump' ? 'The next take comes from earlier in the recording' : `${secs(j.gap)} removed` }));
  });
  inner.append(takes);
  // graphics + b-roll
  for (const [name, sub, items, cls] of [['Graphics', 'on screen', T.graphics, ''], ['B-roll', 'cutaways', T.broll, ' broll']]) {
    const n = laneCount(items), hgt = n * 20 + 6;
    heads.append(h('div', { class: 'hrow', style: { height: hgt + 'px' } }, name, n === 1 ? h('small', { text: sub }) : null));
    const trk = h('div', { class: 'trk', style: { height: hgt + 'px' } });
    for (const g of items) {
      const gone = pending(c => c.op === 'remove' && c.list === g.list && c.idx === g.idx);
      trk.append(h('div', { class: 'clip' + cls + (gone ? ' pend' : ''), title: `${g.label}  ${tc(g.e0)} to ${tc(g.e1)}`, text: g.label,
        style: { left: pct(g.e0), width: ((g.e1 - g.e0) / D * 100) + '%', top: (3 + g._lane * 20) + 'px' }, data: { sel: `${g.list}:${g.idx}` } }));
    }
    inner.append(trk);
  }
  // sounds
  heads.append(h('div', { class: 'hrow r-snd' }, 'Sounds'));
  const snd = h('div', { class: 'trk r-snd' });
  if (T.music) snd.append(h('div', { class: 'music', title: 'Music bed: ' + T.music.label }));
  T.sounds.forEach((s, i) => {
    const gone = s.ref && pending(c => (c.op === 'mute' && c.list === s.ref.list && c.idx === s.ref.idx && (c.sub ?? null) === (s.ref.sub ?? null)) || (c.op === 'remove' && c.list === s.ref.list && c.idx === s.ref.idx));
    snd.append(h('div', { class: 'stick' + (gone ? ' pend' : ''), title: `${s.label}  ${tc(s.e)}`, style: { left: pct(s.e) }, data: { sel: 'sound:' + i } }));
  });
  inner.append(snd, h('div', { id: 'playhead' }));
  markSel(); updateTime(true);
}
function markSel() {
  const k = selKey(S.sel);
  $$('#tl-inner [data-sel]').forEach(n => n.classList.toggle('sel', n.dataset.sel === k));
  $$('.jx').forEach(n => n.classList.toggle('on', n.dataset.sel === k));
}
function setZoom(z) {
  const sc = $('#tl-scroll'), D = S.T.duration || 1, before = S.zoom;
  const cw = sc.clientWidth || 1000;      // as deep as one frame about 12 px wide, within what a browser will lay out
  S.zoom = clamp(z, 1, clamp(D * fps() * 12 / cw, 4, Math.max(4, 300000 / cw))); if (S.zoom === before) return;
  renderTimeline();
  sc.scrollLeft = V.currentTime / D * sc.scrollWidth - sc.clientWidth / 2;
}
$('#tl-inner').addEventListener('mousedown', ev => {
  if (ev.button || !S.T) return;
  const inner = $('#tl-inner'), D = S.T.duration || 1;
  const raw = e => clamp((e.clientX - inner.getBoundingClientRect().left) / inner.getBoundingClientRect().width, 0, 1) * D;
  const at = e => (S.fpx >= 3 ? (Math.floor(raw(e) * fps()) + 0.5) / fps() : raw(e));      // zoomed in to frames: land on whole frames
  const nm = ev.target.closest('.nmark');
  if (nm) { const n = S.R.notes.find(x => x.id === nm.dataset.note); if (n) { seek(hereOr(n)); showNote(n); } return; }
  const it = ev.target.closest('[data-sel]');
  if (it) {
    const [kind, id] = it.dataset.sel.split(':'); select({ kind, id: +id });
    if (kind === 'join') return seek(Math.max(0, S.T.joins[+id].e - lead()));
    if (kind === 'sound') return seek(Math.max(0, S.T.sounds[+id].e - 0.3));
  } else if (!ev.target.closest('.ruler')) select(null);
  seek(at(ev));
  const mv = e => seek(at(e)), up = () => { removeEventListener('mousemove', mv); removeEventListener('mouseup', up); };
  addEventListener('mousemove', mv); addEventListener('mouseup', up);
});
$('#tl-scroll').addEventListener('wheel', ev => { if (ev.metaKey || ev.ctrlKey) { ev.preventDefault(); setZoom(S.zoom * (ev.deltaY < 0 ? 1.25 : 0.8)); } }, { passive: false });

/* ------------------------------------------------------------------ playback */
function seek(t) { if (!isFinite(t)) return; around = null; V.currentTime = clamp(t, 0, (S.T && S.T.duration) || V.duration || 0); updateTime(true); }
const fps = () => (S.T && S.T.fps) || 30;
const frameOf = t => Math.floor((t || 0) * fps() + 1e-3);
function stepFrame(d) {            // one frame at a time; the seek lands mid-frame so the picture is that frame for certain
  if (!S.T) return;
  if (!V.paused) V.pause();
  const n = Math.max(1, Math.round((S.T.duration || 0) * fps()));
  seek((clamp(frameOf(V.currentTime) + d, 0, n - 1) + 0.5) / fps());
  const sc = $('#tl-scroll'), x = V.currentTime / (S.T.duration || 1) * sc.scrollWidth;
  if (S.zoom > 1 && (x < sc.scrollLeft + 20 || x > sc.scrollLeft + sc.clientWidth - 20)) sc.scrollLeft = x - sc.clientWidth / 2;
}
function wordAt(t) {
  const ws = S.T.words; let lo = 0, hi = ws.length - 1, k = -1;
  while (lo <= hi) { const m = (lo + hi) >> 1; if (ws[m].s <= t + 0.02) { k = m; lo = m + 1; } else hi = m - 1; }
  return k;
}
let lastCtx = 0;
function updateTime(force) {
  if (!S.T) return;
  const t = V.currentTime || 0, D = S.T.duration || 1, ph = $('#playhead');
  if (around && (t >= around.end || V.ended)) { const a = around; around = null; V.pause(); return seek(a.back); }      // the passage is over: park where it was asked from
  if (ph) {            // zoomed in to frames, the playhead is as wide as the frame it is on
    const wide = S.fpx >= 3; ph.classList.toggle('fr', wide);
    ph.style.left = ((wide ? frameOf(t) / fps() : t) / D * 100) + '%'; ph.style.width = wide ? S.fpx + 'px' : '';
  }
  $('#tcode b').textContent = tc(t); $('#tcode span').textContent = ' / ' + tc(D, 0); $('#fno').textContent = 'frame ' + frameOf(t);
  const sf = $('#seekfill'); if (sf) sf.style.width = clamp(t / D, 0, 1) * 100 + '%';
  const sc = $('#tl-scroll');
  if (S.zoom > 1 && !V.paused) { const x = t / D * sc.scrollWidth; if (x < sc.scrollLeft + 30 || x > sc.scrollLeft + sc.clientWidth - 60) sc.scrollLeft = x - 80; }
  const k = wordAt(t);
  if (k !== S.curW) {
    S.curW = k;
    if (S.tab === 'transcript') {
      $$('#tabbody .now').forEach(n => n.classList.remove('now'));
      const n = $(`#tabbody [data-i="${k}"]`);
      if (n) { n.classList.add('now'); if (!V.paused) n.scrollIntoView({ block: 'nearest' }); }
    }
  }
  renderPins();
  const now = performance.now();
  if (force || now - lastCtx > 200) { lastCtx = now; renderCtx(); }
}
function loop() { updateTime(); if (!V.paused) requestAnimationFrame(loop); }
V.addEventListener('play', () => { $('#play').textContent = 'Pause'; loop(); });
V.addEventListener('pause', () => { $('#play').textContent = 'Play'; updateTime(true); });
V.addEventListener('ended', () => updateTime(true));
V.addEventListener('seeked', () => updateTime(true));
let retried = 0;
V.addEventListener('error', async () => {
  if (!V.getAttribute('src') || !S.T) return;
  if (Date.now() - retried > 15000) {            // once: the page's server may have been restarted under it
    retried = Date.now(); const t = V.currentTime || 0;
    try { await api(`/api/timeline?edit=${S.edit}&v=${encodeURIComponent(S.stem)}`); V.src = S.T.video + '?m=' + Math.round(S.T.mtime) + '&r=' + retried; V.addEventListener('loadedmetadata', () => seek(t), { once: true }); return; } catch (e) { /* fall through */ }
  }
  const b = $('#banner'); b.hidden = false;
  b.textContent = S.T.footage ? `This browser cannot play this camera file, so there is no picture here. The edit will still work: press ${simple() ? 'Start the edit' : 'Start'}. To watch it first, use ${simple() ? 'Show the file' : 'Show in Finder'} and open it in QuickTime.`
    : 'This video could not be played. Check that its drive is connected: ' + S.T.path;
});
V.addEventListener('loadeddata', () => { $('#banner').hidden = true; });
const toggle = () => { around = null; return V.paused ? V.play() : V.pause(); };
$('#play').onclick = toggle;
V.onclick = ev => ((S.pinMode || ev.altKey) && S.caps.includes('pins') ? dropPin(ev) : toggle());
$('#back').onclick = () => seek(V.currentTime - 5);
$('#fwd').onclick = () => seek(V.currentTime + 5);
$('#around').onclick = () => playAround();
// One frame at a time is on the Left and Right arrows (and the comma and period keys). Every key the page answers to is
// listed in one place, so nothing has to be found by hovering.
const KEYS = [['Space', 'Play or pause'], ['←  →', 'One frame back or forward'], ['Shift + ←  →', 'One second back or forward'],
  ['↑  ↓', 'The cut before or after this one, played from 2 seconds ahead of it'], ['/', 'Play around this frame: 2 seconds before it to 2 seconds after'],
  ['F', 'The same moment in the other version, and back'], ['N', 'Write a note'], ['+  −', 'Zoom the timeline in or out'],
  ['Option-click', 'Point at a spot on the picture'], ['Esc', 'Close, or let go of what is selected'], ['?', 'This list']];
function showKeys() {
  modal(h('div', { class: 'mt', text: 'Keyboard shortcuts' }),
    h('div', { class: 'keys' }, KEYS.map(([k, what]) => [h('b', { text: k }), h('span', { text: what })])),
    h('div', { class: 'macts' }, h('button', { class: 'primary', text: 'Done', onclick: closeModal })));
}
$('#keys').onclick = showKeys;
$('#speed').onclick = ev => { const b = ev.target.closest('button'); if (!b) return; $$('#speed button').forEach(x => x.classList.toggle('on', x === b)); V.defaultPlaybackRate = V.playbackRate = +b.dataset.rate; };
function jumpCut(dir) {
  // the cut the playhead is heading for sits lead() ahead of it; play each one from its lead-in
  const p = (V.currentTime || 0) + lead(), es = (S.T.joins || []).filter(j => j.kind !== 'pause').map(j => j.e);
  const to = dir > 0 ? es.find(e => e > p + 0.1) : [...es].reverse().find(e => e < p - 0.5);
  if (to != null) { seek(Math.max(0, to - lead())); V.play().catch(() => {}); }
}
$('#prevcut').onclick = () => jumpCut(-1); $('#nextcut').onclick = () => jumpCut(1);
addEventListener('keydown', ev => {
  const typing = /^(TEXTAREA|INPUT)$/.test(document.activeElement.tagName);
  if (!$('#modal').hidden) { if (ev.key === 'Escape' && !up) closeModal(); return; }
  if (ev.key === 'Escape' && closeMenu()) return;
  if ((ev.metaKey || ev.ctrlKey) && !ev.shiftKey && !ev.altKey && ev.key.toLowerCase() === 'f' && S.tab === 'transcript' && $('#txfind') && document.activeElement.id !== 'txfind') { ev.preventDefault(); $('#txfind').focus(); $('#txfind').select(); return; }      // Cmd+F on the Transcript tab goes to its own find box; pressed again there, the browser's find opens
  if (ev.key === 'Escape' && S.pinMode) { S.repin = null; setPinMode(false); return; }
  if ((ev.metaKey || ev.ctrlKey) && !ev.shiftKey && !ev.altKey && ev.key.toLowerCase() === 'z' && S.pinHist.length) {
    const a = document.activeElement, inText = /^(TEXTAREA|INPUT)$/.test(a.tagName) && !(a.id === 'note' && !a.value);
    if (!inText) { ev.preventDefault(); undoPin(); return; }                    // while words are being typed, Cmd+Z stays the text undo
  }
  if (ev.key === 'Escape') { document.activeElement.blur(); if (S.wsel) { S.wsel = null; S.range = null; renderTabBody(); renderCtx(); } else select(null); return; }
  if (typing || ev.metaKey || ev.ctrlKey || ev.altKey || !S.T) return;
  const map = { ' ': toggle, ArrowLeft: () => (ev.shiftKey ? seek(V.currentTime - 1) : stepFrame(-1)), ArrowRight: () => (ev.shiftKey ? seek(V.currentTime + 1) : stepFrame(1)),
    ArrowUp: () => jumpCut(-1), ArrowDown: () => jumpCut(1), ',': () => stepFrame(-1), '.': () => stepFrame(1), '/': () => playAround(),
    '=': () => setZoom(S.zoom * 1.6), '+': () => setZoom(S.zoom * 1.6), '-': () => setZoom(S.zoom / 1.6),
    n: () => $('#note').focus(), N: () => $('#note').focus(), f: flip, F: flip, '?': showKeys };
  if (map[ev.key]) { ev.preventDefault(); map[ev.key](); }
});

/* ------------------------------------------------------------------ pointing at a spot on the picture */
function contentRect() {            // where the picture itself sits inside the viewer (the video box can be letterboxed)
  const vw = V.videoWidth, vh = V.videoHeight; if (!vw || !vh) return null;
  const er = V.getBoundingClientRect(), pr = $('#viewer').getBoundingClientRect(), k = Math.min(er.width / vw, er.height / vh);
  return { left: er.left - pr.left + (er.width - vw * k) / 2, top: er.top - pr.top + (er.height - vh * k) / 2, width: vw * k, height: vh * k };
}
let pinsKey = null;
function renderPins() {
  if (!S.T || !S.R) return;
  const t = V.currentTime || 0, r = contentRect(); if (!r) return;
  const near = S.R.notes.filter(n => n.pin && n.v === S.stem && Math.abs(t - n.t) <= 0.6);
  const key = [near.map(n => n.id + n.status + n.pin.x + ':' + n.pin.y).join(','), S.pin ? S.pin.x + ':' + S.pin.y : '', Math.round(r.left), Math.round(r.top), Math.round(r.width)].join('|');
  if (key === pinsKey) return; pinsKey = key;
  const box = $('#pins'); box.innerHTML = '';
  Object.assign(box.style, { left: r.left + 'px', top: r.top + 'px', width: r.width + 'px', height: r.height + 'px' });
  for (const n of near) box.append(h('div', { class: 'pin' + (n.status === 'done' ? ' done' : ''), style: { left: n.pin.x * 100 + '%', top: n.pin.y * 100 + '%' } }));
  if (S.pin) box.append(h('div', { class: 'pin new', style: { left: S.pin.x * 100 + '%', top: S.pin.y * 100 + '%' } }));
}
function setPinMode(on) { S.pinMode = on; if (!on) S.repin = null; document.body.classList.toggle('pinmode', on); $('#pinbtn').classList.toggle('on', on); pinButtons(); }
function pinButtons() {
  $('#pinbtn').textContent = S.pinMode ? 'Cancel' : S.pin ? 'Move the spot' : 'Point at a spot';
  $('#pinundo').hidden = !S.pinHist.length || S.pinMode; $('#pinbtn').classList.toggle('has', !!S.pin);
}
// the spot for the note being written: every change remembers what was there, so Undo (or Cmd+Z) steps back
function setPin(p) { S.pinHist.push(S.pin); S.pin = p; setPinMode(false); renderPins(); renderCtx(); }
function undoPin() {
  if (!S.pinHist.length) return false;
  S.pin = S.pinHist.pop(); setPinMode(false); renderPins(); renderCtx();
  toast(S.pin ? 'Back to the spot before.' : 'Spot taken off.'); return true;
}
function dropPin(ev) {
  const r = contentRect(), pr = $('#viewer').getBoundingClientRect(); if (!r) return;
  const x = (ev.clientX - pr.left - r.left) / r.width, y = (ev.clientY - pr.top - r.top) / r.height;
  if (x < 0 || x > 1 || y < 0 || y > 1) return;
  V.pause(); const pin = { x: +x.toFixed(4), y: +y.toFixed(4) };
  if (S.repin) { const id = S.repin; setPinMode(false); return repinNote(id, pin); }
  setPin(pin); $('#note').focus();
}
/* a saved note's spot: move it, take it off, or put back what was there */
const pinLocked = () => !!(S.go && S.go.state === 'running' && S.go.edit === S.edit);
async function movePin(n) {
  if (n.v !== S.stem) await openEdit(S.edit, n.v, n.t); else seek(n.t);
  V.pause(); setPinMode(true); S.repin = n.id; toast('Click the new spot on the video. Esc cancels.');
}
async function repinNote(id, pin) {
  const n = S.R.notes.find(x => x.id === id); if (!n) return;
  if (Math.abs((V.currentTime || 0) - n.t) > 0.05) await new Promise(res => { V.addEventListener('seeked', res, { once: true }); seek(n.t); setTimeout(res, 1500); });
  try {
    S.R = await api('/api/note', { edit: S.edit, op: 'pin', id, pin });
    const still = pinStill(pin); if (still) S.R = await api('/api/pin', { edit: S.edit, id, jpeg: still });
    toast('Spot moved. Undo is on the note.');
  } catch (err) { toast(err.message); }
  pinsKey = null; renderPins(); renderTabs();
}
async function pinOp(n, op) {
  try { S.R = await api('/api/note', { edit: S.edit, op, id: n.id }); } catch (err) { return toast(err.message); }
  pinsKey = null; renderPins(); renderTabs();
  toast(op === 'unpin' ? 'Spot taken off. Undo is on the note.' : 'Put back the way it was.');
}
function pinStill(pin) {            // this frame with the spot circled, for Claude to look at
  try {
    const vw = V.videoWidth, vh = V.videoHeight, k = Math.min(1, 1280 / Math.max(vw, vh)), c = document.createElement('canvas');
    c.width = Math.round(vw * k); c.height = Math.round(vh * k);
    const g = c.getContext('2d'); g.drawImage(V, 0, 0, c.width, c.height);
    const x = pin.x * c.width, y = pin.y * c.height, rad = Math.max(16, Math.max(c.width, c.height) * 0.028);
    g.lineWidth = Math.max(4, c.width / 220); g.strokeStyle = '#ff2a2a'; g.beginPath(); g.arc(x, y, rad, 0, 6.2832); g.stroke();
    g.lineWidth = 2; g.strokeStyle = '#ffffff'; g.beginPath(); g.arc(x, y, rad + 5, 0, 6.2832); g.stroke();
    return c.toDataURL('image/jpeg', 0.86);
  } catch (e) { return null; }
}
$('#pinbtn').onclick = () => { setPinMode(!S.pinMode); if (S.pinMode) { V.pause(); toast(S.pin ? 'Click the new spot on the video. Esc cancels.' : 'Click the exact spot on the video. Esc cancels.'); } };
$('#pinundo').onclick = () => { undoPin(); $('#note').focus(); };

/* ------------------------------------------------------------------ changes (queued for the next version) */
const ckey = c => c.op + ':' + (c.op === 'remove' ? c.list + c.idx : c.op === 'mute' ? c.list + c.idx + '.' + (c.sub ?? '') : (c.op === 'cut_words' || c.op === 'swap_words') ? c.w0 + '-' + c.w1 : c.op === 'restore' ? c.a : c.take);
function toggleChange(c) {
  const i = S.changes.findIndex(x => ckey(x) === ckey(c));
  if (i >= 0) S.changes.splice(i, 1); else S.changes.push(c);
  saveChanges();
}
function setTakeZoom(take, z) {
  S.changes = S.changes.filter(c => !(c.op === 'zoom' && c.take === take.i));
  if (Math.abs(z - take.zoom) > 1e-3) S.changes.push({ op: 'zoom', take: take.i, zoom: z, t: take.e0, label: `Take ${take.i + 1} at ${tc(take.e0)}: punch-in ${take.zoom} → ${z}` });
  saveChanges();
}
async function saveChanges() {
  renderTimeline(); renderSelection(); renderTabs();
  try { S.R = await api('/api/pending', { edit: S.edit, v: S.stem, changes: S.changes }); } catch (err) { toast(err.message); }
}
function nextLabel() {
  const e = S.edits.find(x => x.id === S.edit), n = Math.max(1, ...e.versions.map(v => +(v.label.match(/^v(\d+)$/) || [0, 0])[1]));
  return 'v' + (n + 1);
}
async function startRender() {
  try { const j = await api('/api/render', { edit: S.edit, v: S.stem }); S.R = j.review; S.changes = []; setJob(j.job); renderTimeline(); renderSelection(); renderTabs(); }
  catch (err) { toast(err.message); }
}
function setJob(j) {
  const was = S.job; S.job = j;
  ensurePoll(); sideWork();
  if (was && was.state === 'running' && j && j.id === was.id && j.state !== 'running') {
    if (j.state === 'done' && j.quick) loadEdits(true).then(async () => {      // made from notes: land on the notes, where each one says what changed and has its Undo
      if (j.edit === S.edit) { S.tab = 'notes'; S.nfilter = 'done'; await openEdit(j.edit, j.stem); }
      toast('Done. Each note says what changed. Not what you wanted? Press Undo on the note.');
    });
    else if (j.state === 'done') loadEdits(true).then(() => { toast(`${j.stem} is ready.`); if (j.edit === S.edit) { S.tab = 'changes'; openEdit(j.edit, j.stem); } });
    else {
      toast(j.restored ? `The render of ${j.stem} failed. Your changes are back in the queue. The log is under Changes.` : `The render of ${j.stem} failed. The log is under Changes.`);
      S.tab = 'changes';
      if (j.restored && j.edit === S.edit) openEdit(S.edit, S.stem, V.currentTime, { keepSpot: true }); else renderTabs();
    }
  }
  if (S.T) { renderStatus(); if (S.tab === 'changes' && j && j.state === 'running') renderTabBody(); }
}

function ensurePoll() {
  const need = (S.job && S.job.state === 'running') || (S.go && S.go.state === 'running') || S.queue.waiting.length > 0;
  if (need && !S.poll) S.poll = setInterval(async () => { try { const j = await api('/api/job'); setJob(j.job); setGo(j.go); setQueue(j.queue); } catch (e) { /* server restarting */ } }, 1500);
  if (!need && S.poll) { clearInterval(S.poll); S.poll = null; }
}

/* ------------------------------------------------------------------ Go: Claude applies the open notes */
const goModel = () => { const ids = (S.models || []).map(m => m.id), m = localStorage.getItem('review.goModel'); return m != null && ids.includes(m) ? m : ids.includes(S.modelDefault) ? S.modelDefault : ''; };
const goModelName = () => ((S.models || []).find(m => m.id === goModel()) || { label: 'Claude default' }).label;
const madeBy = (stem, lead) => { const m = S.R && S.R.made && S.R.made[stem]; return m && m.model ? lead + m.model : ''; };
function goTitle() {
  if (S.canGo === false) return S.canConnect ? 'Asks you to sign in to Claude once, then starts by itself from then on.' : 'Opens the Claude app with the request typed in. You press Return there.';
  if (S.T && !S.T.footage && goBusy()) return inNoteLine(S.edit) ? `In line. It starts when ${ed()} finishes the one before it. Keep this page open.` : `${Ed()} is busy with another one. This puts yours in line: it starts when that one finishes. Keep this page open.`;
  return (S.T && S.T.footage ? 'Claude makes the first edit from this footage.' : 'Claude applies the open notes and makes the next version.') + ` Runs on: ${goModelName()}. You can keep this page open or come back later.`;
}
const briefKey = () => 'review.brief.' + S.edit;
function goReady() {
  if (S.T && S.T.footage) { const e = curEdit(); return !!e && !queued(e) && !working(e) && (!goBusy() || cap('queue')); }      // while Claude is busy, footage can still join the line
  if (!S.R.notes.some(n => n.status !== 'done')) return false;
  if (!goBusy()) return true;
  const e = curEdit();      // Claude is busy: these changes can wait in line, unless this is the edit being made or it is in line already
  return !(e && working(e)) && !inNoteLine(S.edit);
}
const startWord = () => { const e = curEdit(); return e && queued(e) ? 'In line' : goBusy() && cap('queue') && !(e && working(e)) ? 'Queue' : 'Start'; };
const goWord = () => (!goBusy() ? 'Go' : inNoteLine(S.edit) ? 'In line' : curEdit() && working(curEdit()) ? 'Go' : 'Queue');
function closeMenu() { const m = $('.menu'); if (!m) return false; m.remove(); removeEventListener('mousedown', menuAway, true); return true; }
function menuAway(ev) { if (!ev.target.closest('.menu, #gomodel, #verbtn, #morebtn, .bpick')) closeMenu(); }
function versionMenu(btn) {
  if (closeMenu()) return;
  const e = curEdit(); if (!e) return;
  const r = btn.getBoundingClientRect(), ap = (S.R && S.R.approved) || {}, last = e.versions.length - 1;
  const m = h('div', { class: 'menu' }, h('div', { class: 'mh', text: 'Versions, newest first' }),
    e.versions.map((v, i) => [v, i]).reverse().map(([v, i]) => {
      const notes = S.R.notes.filter(n => n.v === v.stem && n.status !== 'done').length;
      const bits = [i === last ? 'newest' : '', ap[v.stem] ? 'approved' : '', notes ? `${notes} open ${notes === 1 ? 'note' : 'notes'}` : '', madeBy(v.stem, 'made on ')].filter(Boolean);
      return h('div', { class: 'mi' + (v.stem === S.stem ? ' on' : ''), title: v.stem, onclick: () => { closeMenu(); switchVersion(v.stem); } },
        h('span', { class: 'ck', text: v.stem === S.stem ? '\u2713' : '' }), h('span', { text: simple() ? cap1(vnice(v.stem)) : v.label }), bits.length ? h('span', { class: 'mnote', text: bits.join('  \u00B7  ') }) : null);
    }));
  document.body.append(m);
  m.style.top = Math.round(r.bottom + 4) + 'px'; m.style.left = Math.max(8, Math.round(Math.min(r.left, innerWidth - m.offsetWidth - 8))) + 'px';
  addEventListener('mousedown', menuAway, true);
}
function modelMenu(btn) {
  if (closeMenu()) return;
  const cur = goModel(), r = btn.getBoundingClientRect();
  const m = h('div', { class: 'menu' }, h('div', { class: 'mh', text: 'Go runs on' }),
    S.models.map(x => h('div', { class: 'mi' + (x.id === cur ? ' on' : ''), onclick: () => {
      localStorage.setItem('review.goModel', x.id); closeMenu();
      const b = $('#gobtn'); if (b) b.title = goTitle();
      btn.title = `Which Claude model does the work. Now: ${goModelName()}`;
      toast(x.id ? `Go will run on ${x.label}.` : 'Go will run on whatever your Claude Code is set to.');
    } }, h('span', { class: 'ck', text: x.id === cur ? '\u2713' : '' }), h('span', { text: x.label }), h('span', { class: 'mnote', text: x.hint }))));
  document.body.append(m);
  m.style.top = Math.round(r.bottom + 4) + 'px'; m.style.left = Math.max(8, Math.round(r.right - m.offsetWidth)) + 'px';
  addEventListener('mousedown', menuAway, true);
}
// A Mac can have the Claude app and no Claude command-line program, and then nothing here can start a run. The buttons
// still do the useful thing: save what was asked and hand over the one line to paste into the Claude app.
const NO_CLAUDE = /\(claude\) was not found/;      // what a server from before can_go says when it looks and finds none
async function sayInClaude() {
  let j;
  try { j = await api('/api/send', { edit: S.edit, brief: (($('#brief') || {}).value ?? localStorage.getItem(briefKey()) ?? '').trim(), make: S.T.footage && cap('makes') ? makeFor(curEdit()) : null }); }
  catch (err) { return toast(err.message); }
  const foot = !!S.T.footage; S.R = { ...S.R, ...j.review }; S.sent = simple() ? null : j.prompt;
  await pasteBox(j.prompt, foot ? 'the edit' : 'the changes', foot ? 'the first cut shows up here by itself.' : 'the new version shows up here by itself.', startGo);
  renderTabs(); if (foot) loadEdits(true);
}
async function pasteBox(line, what, then, retry) {      // the one step a person does by hand on a Mac whose page cannot start Claude
  let copied = false; try { await navigator.clipboard.writeText(line); copied = true; } catch (e) { /* the box holds it, selected */ }
  const ta = h('textarea', { class: 'fview', id: 'sayline', rows: '4', readonly: true }); ta.value = line;
  modal(h('div', { class: 'mt', text: 'One step in the Claude app' }),
    h('div', { class: 'mnote', text: `Press Open in Claude. The Claude app opens with this already typed in. Press Return there to start ${what}.` }),
    ta,
    h('div', { class: 'mnote', id: 'saynote', text: `When Claude says it is done, ${then}` }),
    h('div', { class: 'mnote dimx', text: 'If the app does not open, start a new chat in its Code tab and ' + (copied ? 'press Cmd+V. The line is already copied.' : 'paste this line there.') }),
    h('div', { class: 'macts' },
      S.canConnect && retry ? h('button', { id: 'signinstead', text: 'Sign in once instead', onclick: () => connectBox(retry, null) }) : null,
      h('button', { text: copied ? 'Copy again' : 'Copy', onclick: () => navigator.clipboard.writeText(line).then(() => toast('Copied.')).catch(() => { ta.focus(); ta.select(); toast('Press Cmd+C to copy it.'); }) }),
      h('button', { text: 'Done', onclick: closeModal }),
      h('button', { class: 'primary', id: 'openclaude', text: 'Open in Claude', onclick: () => openInClaude(line) })));
  if (!copied) { ta.focus(); ta.select(); }
}
const openInClaude = line => api('/api/claude', { op: 'open', line }).then(() => toast('The Claude app is opening. Press Return there to start.')).catch(err => toast(err.message));
// Claude is on this Mac but this page is not signed in to it: one sign-in in the browser, and from then on every button starts Claude itself.
// retry: what the person had just pressed, done again once it works. byHand: the way through the Claude app.
function withClaude(retry, byHand) { return S.canConnect && localStorage.getItem('review.byhand') !== '1' ? connectBox(retry, byHand) : byHand(); }
function connectBox(retry, byHand) {
  let live = true;
  const note = h('div', { class: 'mnote', id: 'signnote' }), acts = h('div', { class: 'macts' });
  const show = (text, ...btns) => { note.textContent = text; acts.replaceChildren(...btns.filter(Boolean)); };
  const not = () => byHand ? h('button', { id: 'signnot', text: 'Use the Claude app instead', onclick: () => { live = false; localStorage.setItem('review.byhand', '1'); closeModal(); byHand(); } }) : h('button', { text: 'Not now', onclick: () => { live = false; closeModal(); } });
  const ask = word => h('button', { class: 'primary', id: 'signin', text: word, onclick: go });
  const failed = text => show(text, not(), ask('Try again'));
  async function go() {
    show('Waiting for you in the browser. Approve it on the page that just opened, then come back here.', h('button', { id: 'signstop', text: 'Cancel', onclick: () => { live = false; api('/api/claude', { op: 'cancel' }).catch(() => {}); closeModal(); } }));
    try {
      let g = await api('/api/claude', { op: 'signin' });
      while (live && g.state === 'waiting') { await new Promise(r => setTimeout(r, 1200)); if ($('#signnote') !== note) live = false; else g = await api('/api/claude'); }
      if (!live) return;
      if (g.state !== 'in' || !g.can_go) return failed(g.error || 'The sign-in did not finish. Try again.');
      S.canGo = true; S.canConnect = false; localStorage.removeItem('review.byhand'); closeModal(); toast('Connected. This page can start Claude by itself now.'); retry();
    } catch (err) { if (live) failed(err.message); }
  }
  show('Your browser opens Claude\u2019s own sign-in page. Approve it there and come back. Your edits use the Claude plan you already have.', not(), ask('Sign in'));
  modal(h('div', { class: 'mt', text: 'Connect this page to Claude, one time' }),
    h('div', { class: 'mnote', text: 'After this, the buttons here start your editor by themselves. No more going over to the Claude app.' }), note, acts);
}
async function startGo() {
  closeMenu();
  if (S.canGo === false && S.T.footage) return withClaude(startGo, sayInClaude);      // a first edit needs the editor. Notes may not: the page tries them itself first, and says so if they do
  askToNotify();
  try {
    const foot = S.T.footage, was = S.edit, body = { edit: S.edit, model: goModel() };
    if (!foot && goBusy()) return lineUpNotes();                // Claude is on another edit: these changes wait their turn (the page keeps that line)
    if (foot) { body.brief = (($('#brief') || {}).value ?? localStorage.getItem(briefKey()) ?? '').trim(); if (cap('makes')) body.make = makeFor(curEdit()); }
    if (foot && cap('styles') && !(S.R && S.R.style) && styleFor(curEdit())) S.R = { ...S.R, ...(await api('/api/style', { op: 'pick', edit: S.edit, id: styleFor(curEdit()) })) };
    if (foot && goBusy() && cap('queue')) {                    // Claude is on another edit: this one waits its turn
      const q = await api('/api/queue', { items: [{ edit: S.edit, make: body.make, brief: body.brief }], model: body.model });
      localStorage.removeItem(briefKey()); setGo(q.go); setQueue(q.queue); renderTabs();
      return toast(`In line. It starts when ${ed()} finishes the one before it.`);
    }
    const j = await api('/api/go', body);
    S.goHidden = null; S.sent = null; dropNoteLine(was);
    if (foot) localStorage.removeItem(briefKey());
    if (j.go && j.go.edit !== was) { S.go = j.go; await loadEdits(true); await openEdit(j.go.edit); return; }      // footage from the Inbox now has a folder of its own
    S.R = { ...S.R, ...j.review }; setGo(j.go); renderTabs();
    if (j.quick) { setJob(j.job); toast(j.quick.lesson ? `These lesson changes need no AI run. Rendering ${j.job.stem} now. A lesson takes several minutes.` : `These are quick changes, so no AI run is needed. Rendering ${j.job.stem} now.`); }      // the page made the next version itself
  } catch (err) { if (NO_CLAUDE.test(err.message)) { S.canGo = false; return withClaude(startGo, sayInClaude); } toast(err.message); }
}
function setGo(g) {
  const was = S.go; S.go = g; ensurePoll(); sideWork();
  if (was && was.state === 'running' && g && g.id === was.id && g.state !== 'running') goFinished(g);
  else if (was && was.state === 'running' && g && g.id !== was.id) loadEdits(true).then(() => toast(`${Ed()} finished ${was.name}.`)).catch(() => {});      // the next one in line started before this page looked
  if (S.T) {
    renderStatus(); renderGoBox();
    const b = $('#gobtn'); if (b) { b.disabled = !goReady(); b.textContent = S.T.footage ? startWord() : goWord(); b.title = goTitle(); }
    const sb = $('.startbox'); if (sb) sb.hidden = goBusy() && S.go && S.go.edit === S.edit;
    const sl = $('#startline'); if (sl) sl.textContent = startLine();
  }
}
const goBusy = () => !!((S.go && S.go.state === 'running') || (S.job && S.job.state === 'running'));
/* A line for "make the changes" runs, kept by this page (Dec 13 2026). The server lines up first edits of new footage
   only. Until it lines up notes runs as well, the page remembers which videos are waiting (in this browser) and starts
   each one when Claude is free: after the run or render before it, and after anything in the server's own line.
   The page has to be open for the next one to start; a line left behind is picked up the next time the page opens.
   Stop on the running edit empties this line too. */
const NLKEY = 'review.noteline';
function noteLine() { try { const a = JSON.parse(localStorage.getItem(NLKEY) || '[]'); return Array.isArray(a) ? a.filter(x => x && x.edit) : []; } catch (e) { return []; } }
function saveNoteLine(a) { try { if (a.length) localStorage.setItem(NLKEY, JSON.stringify(a)); else localStorage.removeItem(NLKEY); } catch (e) { /* private window: the line lasts as long as the page */ } }
function inNoteLine(id) { return noteLine().some(x => x.edit === id); }
function dropNoteLine(id) { const a = noteLine(), b = a.filter(x => x.edit !== id); if (b.length !== a.length) saveNoteLine(b); pumpNoteLine(); }
const lineName = it => { const e = S.edits.find(x => x.id === it.edit); return simple() ? niceName(e || { name: it.name }) : (e ? e.name : it.name); };
const goingName = () => (S.go && S.go.state === 'running' ? lineName({ edit: S.go.edit, name: S.go.name }) : S.job && S.job.state === 'running' ? 'the render' : 'the one before it');
function refreshGoUi() {
  renderSide();
  if (!S.T) return;
  renderStatus(); renderGoBox();
  const b = $('#gobtn'); if (b) { b.disabled = !goReady(); b.textContent = S.T.footage ? startWord() : goWord(); b.title = goTitle(); }
}
function lineUpNotes() {
  const e = curEdit(), a = noteLine();
  if (!a.some(x => x.edit === S.edit)) { a.push({ edit: S.edit, name: e ? e.name : S.T.name, model: goModel(), at: Date.now() }); saveNoteLine(a); }
  pumpNoteLine(); refreshGoUi();
  toast(`In line. It starts when ${ed()} finishes ${goingName()}. Keep this page open.`);
}
function leaveNoteLine(id) { dropNoteLine(id); refreshGoUi(); toast('Taken out of the line. Nothing starts by itself now.'); }
let nlTimer = null, nlBusy = false, nlIdle = 0;
function pumpNoteLine() {
  if (noteLine().length) { if (!nlTimer) nlTimer = setInterval(tickNoteLine, 3000); }
  else if (nlTimer) { clearInterval(nlTimer); nlTimer = null; nlIdle = 0; }
}
async function tickNoteLine() {
  if (nlBusy) return;
  const a = noteLine(); if (!a.length) return pumpNoteLine();
  nlBusy = true;
  try {
    const j = await api('/api/job'); setJob(j.job); setGo(j.go); setQueue(j.queue);      // what is true now, and the page shows the last run finishing
    const busy = (j.go && j.go.state === 'running') || (j.job && j.job.state === 'running') || (j.queue && j.queue.waiting && j.queue.waiting.length);
    if (busy) { nlIdle = 0; return; }
    if (++nlIdle < 2) return;                                   // one more look before starting the next one
    nlIdle = 0;
    const it = a[0];
    try {
      const r = await api('/api/go', { edit: it.edit, model: it.model });
      dropNoteLine(it.edit);
      if (S.edit === it.edit) { S.goHidden = null; S.sent = null; S.R = { ...S.R, ...r.review }; }
      setGo(r.go); if (S.T) renderTabs(); renderSide();
      if (r.quick) { setJob(r.job); toast(`Quick changes on ${lineName(it)}: rendering ${r.job.stem}, no AI run needed.` + (r.quick.lesson ? ' A lesson takes several minutes.' : '')); }
      else toast(`${Ed()} started on ${lineName(it)}.`);
    } catch (err) {
      if (/already working on|still running/.test(err.message)) return;      // something else got in first: keep waiting
      dropNoteLine(it.edit); refreshGoUi(); toast(`${lineName(it)} left the line: ${err.message}`);
    }
  } catch (e) { /* the server did not answer: look again in a moment */ }
  finally { nlBusy = false; pumpNoteLine(); }
}

/* a finished render is not a finished request: when notes are still open after a run, every place that says "ready" says that too */
const openLeft = g => (g && g.check && g.check.open) || 0;
function stillOpen(g) {
  const o = openLeft(g), all = o + ((g.check && g.check.closed) || 0);
  return o ? ` ${o === all ? (o === 1 ? 'Your note is' : `All ${o} of your notes are`) : `${o} of your ${all} notes ${o === 1 ? 'is' : 'are'}`} still open: not everything you asked for was done. The summary under Notes says why.` : '';
}
async function goFinished(g) {
  await loadEdits(true);
  const made = S.edits.find(x => x.id === (g.new_edit || g.edit)), gname = simple() && made ? niceName(made) : g.name;
  { notifyDone(g.test || g.state === 'stopped' ? null : g.state === 'failed' ? 'Your editor ran into a problem' : g.fresh ? (g.new_edit ? 'Your first cut is ready' : 'Your editor finished')
      : g.new ? (openLeft(g) ? 'A new version is ready, with notes still open' : 'A new version is ready') : openLeft(g) ? 'Your editor finished, with notes still open' : 'Your editor finished', made ? niceName(made) : g.name); }
  if (g.fresh && g.new_edit && g.state !== 'failed') {            // the first edit of dropped footage: it is listed as an edit of its own now
    if ((S.edit !== g.edit && curEdit()) || atHome()) return toast(`The first cut of ${gname} is ready.`);      // on the list: its row now says so, nothing opens by itself
    S.tab = 'notes'; S.nfilter = 'open';
    await openEdit(g.new_edit, g.new);
    return toast(simple() ? 'The first cut is ready. Watch it, then say what to change, or press Looks good.' : 'The first cut is ready. Watch it, then approve it or leave notes.');
  }
  if (g.edit !== S.edit) return toast(`${Ed()} finished ${gname}.`);
  if (g.new && g.state !== 'failed') {
    const from = S.stem, at = await mapTime(from, g.new, V.currentTime || 0);
    S.tab = 'notes'; S.nfilter = openLeft(g) ? 'open' : 'done';      // notes still open: land on them, not on the list of what was done
    await openEdit(S.edit, g.new, at);
    toast(openLeft(g) ? `${simple() ? cap1(vnice(g.new)) : vlabel(g.new)} is ready.${stillOpen(g)}`
      : simple() ? `${cap1(vnice(g.new))} is ready. Each note below has play buttons to compare it with ${vnice(from)}.` : `${vlabel(g.new)} is ready. Each note below has play buttons to compare it with ${vlabel(from)}.`);
  } else {
    try { S.R = await api(`/api/review?edit=${S.edit}`); } catch (e) { /* keep what we have */ }
    renderTabs(); renderSide();
    toast(g.state === 'done' ? (g.fresh ? `${Ed()} finished without a finished video. Its summary is under Notes.` : `${Ed()} finished without making a new version.${stillOpen(g) || ' Its summary is under Notes.'}`) : g.state === 'stopped' ? S.stopNote || 'Stopped.' : `${Ed()} ran into a problem. The details are under Notes.`);
    S.stopNote = null;
  }
}
/* a quick change (made by the page from notes, no AI run) can be taken back while it is the newest version and not approved */
function quickUndoable() {
  const ce = curEdit(); if (!ce || !ce.versions || !ce.versions.length || !S.R) return null;
  const last = ce.versions[ce.versions.length - 1].stem, mk = S.R.made && S.R.made[last];
  return mk && mk.by === 'page' && !(S.R.approved && S.R.approved[last]) ? { stem: last, notes: mk.notes || [] } : null;
}
function quickUndo() {
  return api('/api/quick/undo', { edit: S.edit }).then(async j => { await loadEdits(true); await openEdit(S.edit); toast(`That change is undone. Your note is open again, and Go will hand it to ${ed()} this time.`); }).catch(err => toast(err.message));
}
function renderGoBox() {
  renderSimpleBar();
  const box = $('#gobox'); if (!box) return;
  const g = S.go; box.innerHTML = '';
  if (S.T && !S.T.footage && goBusy() && inNoteLine(S.edit) && !(g && g.state === 'running' && g.edit === S.edit)) {
    box.hidden = false;
    box.append(h('div', { class: 'gh' }, h('span', { text: 'In line' }), h('div', { class: 'grow' }),
      h('button', { text: 'Take out', title: 'Takes this one out of the line. Your notes stay.', onclick: () => leaveNoteLine(S.edit) })),
      h('div', { class: 'gq', text: `It starts when ${ed()} finishes ${goingName()}. Keep this page open: the page starts it when its turn comes.` }));
    return;
  }
  if (!g || (g.edit !== S.edit && g.new_edit !== S.edit) || g.test || S.goHidden === g.id) {
    const qu = !simple() && S.T && !S.T.footage ? quickUndoable() : null;      // the last change was a quick one: its Undo stays in sight
    box.hidden = !(qu && qu.stem === S.stem);
    if (!box.hidden) box.append(h('div', { class: 'gq' }, 'This version was made straight away from your notes, with no AI run.  ', lk('Undo', 'Takes this version back: it goes to the Trash and its notes open again', quickUndo)));
    return;
  }
  box.hidden = false;
  const running = g.state === 'running';
  const sm = simple(), who = sm ? 'Your editor' : 'Claude', title = running ? `${who} is working  \u00B7  ${sm ? soFar(g.elapsed) : tc(g.elapsed, 0)}` : g.state === 'done' ? `${who} finished in ${tc(g.elapsed, 0)}${g.new ? '  \u00B7  made ' + (sm ? vnice(g.new) : vlabel(g.new)) : ''}${g.check && g.check.open ? `  \u00B7  ${g.check.open} ${g.check.open === 1 ? 'note' : 'notes'} still open` : ''}` : g.state === 'stopped' ? 'Stopped' : `${who} ran into a problem`;
  box.append(h('div', { class: 'gh' }, h('span', { class: running ? 'run' : g.state === 'failed' ? 'bad' : '', text: title }), h('div', { class: 'grow' }),
    running && g.model ? h('span', { class: 'gm', title: 'The Claude model doing this run', text: g.model }) : null,
    running ? h('button', { text: 'Stop', title: S.queue.waiting.length || noteLine().length ? 'Stops this edit and empties the line behind it' : 'Stops this run', onclick: () => api('/api/go/stop', { edit: S.edit }).then(j => { const n = (j.cleared || 0) + noteLine().length; saveNoteLine([]); pumpNoteLine(); S.stopNote = n ? `Stopped. The ${n} in line ${n === 1 ? 'was' : 'were'} taken out too.` : null; setGo(j.go); setQueue(j.queue); renderSide(); if (S.stopNote) toast(S.stopNote); }).catch(e => toast(e.message)) })
      : h('button', { class: 'quiet', text: 'Hide', onclick: () => { S.goHidden = g.id; renderGoBox(); } })));
  if (running && S.queue.waiting.length) box.append(h('div', { class: 'gq' }, `Next in line: ${S.queue.waiting.map(q => q.name).join(', ')}`,
    lk('Empty the line', 'Nothing more starts after this one. The footage stays in the list.', () => api('/api/queue/clear', {}).then(j => { setQueue(j.queue); renderGoBox(); }).catch(e => toast(e.message)))));
  if (running && sm) box.append(h('div', { class: 'ga now', text: 'Now: ' + stageGuess(g.activity || []) }), h('div', { class: 'ga', text: 'You can leave this page. Keep the computer awake.' }));
  else if (running) for (const a of g.activity || []) box.append(h('div', { class: 'ga', text: a }));
  else if (g.result) {                                              // the first paragraph; the rest on request, so it never pushes the notes and questions off the screen
    const all = g.result.replace(/\*\*/g, '').trim(), first = all.split(/\n\s*\n/)[0], more = first.length < all.length, full = S.goFull === g.id;
    box.append(h('div', { class: 'gr', text: full ? all : first }));
    if (more) box.append(h('div', { class: 'ga' }, lk(full ? 'Show less' : 'Read the whole report', '', () => { S.goFull = full ? null : g.id; renderGoBox(); })));
  }
  else for (const a of (g.activity || []).slice(-3)) box.append(h('div', { class: 'ga', text: a }));
  const qs = !running && S.R ? (S.R.asks || []).filter(a => (a.status || 'open') === 'open' && a.kind !== 'file') : [];
  if (qs.length) box.append(h('div', { class: 'gq' }, qs.length === 1 ? 'One question is waiting for you.  ' : `${qs.length} questions are waiting for you.  `, h('button', { text: 'Answer', title: 'Goes to the question and its answer buttons', onclick: () => {
    S.tab = 'notes'; S.nfilter = 'open'; S.askOpen = qs[0].id; renderTabs(); const el = $(`.ask[data-id="${qs[0].id}"]`); if (el) el.scrollIntoView({ block: 'center' }); } })));
}

/* ------------------------------------------------------------------ selection panel */
function select(sel) { S.sel = sel; markSel(); renderSelection(); }
const takeWords = i => S.T.words.filter(w => w.take === i).map(w => w.w).join(' ');
function renderSelection() {
  const box = $('#selection'), T = S.T, s = S.sel; box.innerHTML = '';
  if (!s || !T.tracks) { box.hidden = true; return; }
  box.hidden = false;
  const ed = T.editable;      // course lessons show their tracks, but changes to them go through notes
  const head = (kind, meta) => box.append(h('div', { class: 'hd' }, h('span', { class: 'kind', text: kind }),
    h('button', { class: 'quiet x', text: 'Close', onclick: () => select(null) })), h('div', { class: 'meta', text: meta }));
  const acts = (...kids) => box.append(h('div', { class: 'acts' }, kids));
  const tog = (on, text, onText, change, danger = true) => h('button', { class: (on ? 'on ' : '') + (danger ? 'danger' : ''), text: on ? onText : text, onclick: () => toggleChange(change) });
  const playBtn = (text, t, post) => h('button', { text, title: `Plays from ${lead()} seconds before it, then comes back here`, onclick: () => playAround(t, post) });
  const noteBtn = (label, ref) => h('button', { text: 'Note about this', onclick: () => { S.about = { label, ref }; renderCtx(); $('#note').focus(); } });
  if (s.kind === 'take') {
    const tk = T.takes[s.id]; if (!tk || tk.dropped) { box.hidden = true; return; }
    const said = takeWords(tk.i);
    head(`Take ${tk.i + 1} of ${T.takes.length}`, `${tc(tk.e0)} to ${tc(tk.e1)}  ·  ${secs(tk.e1 - tk.e0)}  ·  source ${tk.in.toFixed(2)} to ${tk.out.toFixed(2)}`);
    box.append(h('div', { class: 'said', text: said || '(no words)' }));
    const pz = pending(c => c.op === 'zoom' && c.take === tk.i), cur = pz ? pz.zoom : tk.zoom;
    if (ed) acts(h('span', { class: 'lbl', text: 'Punch-in' }), h('div', { class: 'seg' }, T.zooms.map(z => h('button', { class: (Math.abs(z - cur) < 1e-3 ? 'on' : '') + (pz && Math.abs(z - cur) < 1e-3 ? ' pend' : ''), text: String(z), onclick: () => setTakeZoom(tk, z) }))));
    const hasPause = T.joins.some(j => j.kind === 'pause' && j.a === tk.i);
    acts(ed ? tog(!!pending(c => c.op === 'cut_take' && c.take === tk.i), 'Cut this take', 'Will be cut · undo', { op: 'cut_take', take: tk.i, t: tk.e0, label: `Cut take ${tk.i + 1} at ${tc(tk.e0)}: "${clip(said, 60)}"` }) : null,
      ed && hasPause && tk.tighten ? tog(!!pending(c => c.op === 'keep_pauses' && c.take === tk.i), 'Keep its pauses', 'Pauses kept · undo', { op: 'keep_pauses', take: tk.i, t: tk.e0, label: `Take ${tk.i + 1} at ${tc(tk.e0)}: keep the pauses` }, false) : null,
      noteBtn(`take ${tk.i + 1} at ${tc(tk.e0)}`, tk.ref || `segments[${tk.i}], source ${tk.in}-${tk.out}`));
  } else if (s.kind === 'join') {
    const j = T.joins[s.id]; if (!j) { box.hidden = true; return; }
    if (j.kind === 'pause') {
      head('Pause tightened', `${tc(j.e)}  ·  ${secs(j.gap)} taken out  ·  source ${j.src0.toFixed(2)} to ${j.src1.toFixed(2)}`);
      const tk = T.takes[j.a];
      acts(playBtn('Play this spot', j.e), ed ? tog(!!pending(c => c.op === 'keep_pauses' && c.take === j.a), `Keep take ${j.a + 1}'s pauses`, 'Pauses kept · undo', { op: 'keep_pauses', take: j.a, t: j.e, label: `Take ${j.a + 1} at ${tc(tk.e0)}: keep the pauses` }, false) : null,
        T.raw ? h('button', { text: 'Play what was cut', onclick: () => playRaw(j) }) : null,
        ed ? null : noteBtn(`the pause at ${tc(j.e)}`, j.ref));
    } else if (j.kind === 'jump') {
      head('Reordered', `${tc(j.e)}  ·  the next take comes from ${secs(-j.gap)} earlier in the recording`);
      box.append(h('div', { class: 'why', text: 'Nothing was removed between these two takes; they were shot in a different order. Leave a note if the order should change.' }));
      acts(playBtn('Play this join', j.e), noteBtn(`the join at ${tc(j.e)}`, j.ref || `between segments[${j.a}] and segments[${j.b}]`));
    } else {
      head('Cut', `${tc(j.e)}  ·  ${secs(j.gap)} removed  ·  source ${j.src0.toFixed(2)} to ${j.src1.toFixed(2)}`);
      box.append(h('div', { class: 'said gone', text: j.words || '(no words in here: dead air between takes)' }));
      if (j.why) box.append(h('div', { class: 'why', text: 'Why: ' + j.why }));
      const on = !!pending(c => c.op === 'restore' && c.a === j.a);
      acts(playBtn('Play this cut', j.e), T.raw ? h('button', { text: 'Play what was cut', onclick: () => playRaw(j) }) : null,
        ed && j.restorable ? tog(on, 'Put it back', 'Will be put back · undo', { op: 'restore', a: j.a, t: j.e, label: `Put back ${secs(j.gap)} at ${tc(j.e)}: "${clip(j.words || 'dead air', 60)}"` }, false) : null,
        noteBtn(`the cut at ${tc(j.e)}`, j.ref || `source ${j.src0}-${j.src1}, between segments[${j.a}] and segments[${j.b}]`));
      if (!ed) box.append(h('div', { class: 'why', text: 'To bring any of this back, leave a note about it.' }));
      else if (!j.restorable) box.append(h('div', { class: 'why', text: 'This one cannot be put back from here because more than one take sits between. Leave a note instead.' }));
      else if (j.gap > 20) box.append(h('div', { class: 'why', text: `Putting this back adds ${secs(j.gap)} of footage (pauses inside it are still tightened).` }));
    }
  } else if (s.kind === 'sound') {
    const sd = T.sounds[s.id]; if (!sd) { box.hidden = true; return; }
    head('Sound', `${tc(sd.e)}  ·  ${sd.label}`);
    if (sd.note) box.append(h('div', { class: 'said', text: sd.note }));
    if (sd.ref && ed) {
      const ch = sd.ref.list === 'sounds' ? { op: 'remove', list: 'sounds', idx: sd.ref.idx } : { op: 'mute', list: sd.ref.list, idx: sd.ref.idx, sub: sd.ref.sub ?? null };
      ch.label = `Remove the sound "${sd.label}" at ${tc(sd.e)}`; ch.t = sd.e;
      acts(tog(!!pending(c => ckey(c) === ckey(ch)), 'Remove this sound', 'Will be removed · undo', ch), noteBtn(`the sound "${sd.label}" at ${tc(sd.e)}`, `${sd.ref.list}[${sd.ref.idx}] sfx`));
    } else acts(noteBtn(`the sound "${sd.label}" at ${tc(sd.e)}`, sd.nref || 'sfx'));
  } else {
    const g = [...T.graphics, ...T.broll].find(x => x.list === s.kind && x.idx === s.id); if (!g) { box.hidden = true; return; }
    const isB = T.broll.includes(g), what = isB ? 'B-roll' : 'Graphic';
    head(g.list === 'broll' ? 'B-roll' : `${what}: ${g.type}`, `${tc(g.e0)} to ${tc(g.e1)}  ·  ${secs(g.e1 - g.e0)}${g.anchor ? '  ·  ' + g.anchor : ''}`);
    box.append(h('div', { class: 'said', text: g.label }));
    acts(playBtn('Play it', g.e0, clamp(g.e1 - g.e0 + 0.5, 2, 8)), ed ? tog(!!pending(c => c.op === 'remove' && c.list === g.list && c.idx === g.idx), 'Remove', 'Will be removed · undo', { op: 'remove', list: g.list, idx: g.idx, t: g.e0, label: `Remove the ${what.toLowerCase()} "${g.label}" at ${tc(g.e0)}` }) : null,
      noteBtn(`${what.toLowerCase()} "${clip(g.label, 50)}" at ${tc(g.e0)}`, g.ref || `${g.list}[${g.idx}]`));
  }
}
function playRaw(j) {
  V.pause(); $$('#selection video').forEach(v => v.remove());
  const a = Math.max(0, j.src0 - 1), b = j.src1 + 1;
  const rv = h('video', { src: `${S.T.raw}#t=${a.toFixed(2)},${b.toFixed(2)}`, controls: true, autoplay: true, playsinline: true });
  rv.addEventListener('timeupdate', () => { if (rv.currentTime >= b) rv.pause(); });
  rv.addEventListener('error', () => rv.replaceWith(h('div', { class: 'why', text: 'The raw recording could not be played in this browser. The words above are what was removed.' })));
  $('#selection').append(rv);
}

/* ------------------------------------------------------------------ tabs */
function renderTabs() {
  if (simple() && S.tab === 'changes') S.tab = 'notes';
  const open = S.R.notes.filter(n => n.status !== 'done').length;
  $$('#tabs button').forEach(b => {
    const t = b.dataset.tab; b.classList.toggle('on', t === S.tab);
    b.hidden = t === 'changes' && !S.T.editable && !S.T.swappable && !S.T.report && !S.T.warnings.length;
    const n = t === 'notes' ? open : t === 'changes' ? S.changes.length : 0, qn = t === 'notes' ? asksOpen().length : 0;
    b.innerHTML = ''; b.append(t[0].toUpperCase() + t.slice(1), n ? h('b', { text: String(n) }) : '',
      qn ? h('b', { class: 'q', title: `Your editor has ${qn === 1 ? 'a question' : qn + ' questions'} for you`, text: qn + '?' }) : '');
  });
  renderTabBody(); renderSeek();
}
$('#tabs').onclick = ev => { const b = ev.target.closest('button'); if (b) { S.tab = b.dataset.tab; renderTabs(); } };
function renderTabBody() {
  const keep = $('#tabbody').scrollTop;
  ({ notes: renderNotes, transcript: renderTranscript, changes: renderChanges })[S.tab]();
  $('#tabbody').scrollTop = keep;
}

function renderNotes() {
  const box = $('#tabbody'); box.innerHTML = '';
  // a note the page could not check is closed for the editor (it is not sent to another run) and still waits for the person: it stays in To do
  const waits = n => n.status === 'done' && !!n.pending && !n.accepted;
  const all = S.R.notes, open = all.filter(n => n.status !== 'done' || waits(n)), doneAll = all.filter(n => n.status === 'done' && !waits(n)), older = doneAll.filter(n => !inRound(n)), done = S.showOlder ? doneAll : doneAll.filter(inRound);
  const foot = !!S.T.footage, isOpen = S.nfilter === 'open';
  const asks = cap('asks') ? S.R.asks || [] : [], asksTodo = asks.filter(a => (a.status || 'open') === 'open'), asksDone = asks.filter(a => (a.status || 'open') !== 'open');
  box.append(h('div', { class: 'bar' },
    h('div', { class: 'seg' }, h('button', { class: isOpen ? 'on' : '', title: 'Notes not handled yet, and questions waiting for your answer', text: `To do ${open.length + asksTodo.length}`, onclick: () => { S.nfilter = 'open'; renderNotes(); } }),
      h('button', { class: isOpen ? '' : 'on', title: 'What was changed for the version you are watching', text: `Done ${done.length}`, onclick: () => { S.nfilter = 'done'; renderNotes(); } })),
    h('div', { class: 'grow' }),
    h('div', { class: 'split' },
      h('button', { id: 'gobtn', class: 'primary', text: foot ? startWord() : goWord(), disabled: !goReady(), title: goTitle(), onclick: startGo }),
      S.caps.includes('models') && S.models.length > 1 ? h('button', { id: 'gomodel', type: 'button', title: `Which Claude model does the work. Now: ${goModelName()}`, 'aria-label': 'Choose the Claude model', onclick: ev => modelMenu(ev.currentTarget) }) : null)));
  box.append(h('div', { id: 'gobox', hidden: true })); renderGoBox();
  if (foot) {
    const e = curEdit(), mk = cap('makes') ? makeFor(e) : null, inLine = !!e && queued(e);
    const eg = { reel: 'Optional. For example: the part about pricing, under 30 seconds.', full: 'Optional. For example: leave out the story at the start.', lesson: 'Optional. For example: Lesson 7, Your Website.' };
    box.append(h('div', { class: 'startbox', hidden: goBusy() && S.go && S.go.edit === S.edit },
      h('div', { class: 'sb1', text: `What should ${ed()} make from this?` }),
      mk && S.makes.length > 1 ? [makeSeg(mk, id => { localStorage.setItem('review.make.' + shapeOf(e), id); renderNotes(); }), h('div', { class: 'sb2', text: makeOf(mk).hint + '.' })] : null,
      h('textarea', { id: 'brief', rows: '3', placeholder: mk ? eg[mk] || 'Optional. Anything Claude should know.' : 'For example: one 45-second reel about pricing. Leave it empty for one reel of the strongest part.',
        oninput: ev => localStorage.setItem(briefKey(), ev.target.value) }, localStorage.getItem(briefKey()) || ''),
      cap('styles') && S.styles.length ? h('div', { class: 'sb2' }, 'Style: ', h('span', { class: 'lk bpick', text: styleName(styleFor(e)) || 'none picked', title: 'How this kind of video is made: shape, captions, fonts, music', onclick: ev => sheetMenu(ev.currentTarget, 'style') })) : null,
      cap('brands') && S.brands.length > 1 ? h('div', { class: 'sb2' }, 'Brand: ', h('span', { class: 'lk bpick', text: brandName(S.R && S.R.brand) || brandName((S.styles.find(x => x.id === styleFor(e)) || {}).brand) || 'none picked', title: 'Which brand sheet this video follows', onclick: ev => brandMenu(ev.currentTarget) })) : null,
      h('div', { class: 'sb2', id: 'startline', text: startLine() }),
      h('div', { class: 'sbx' },
        inLine ? lk('Take it out of the line', 'It stays in the list, and can be started later', () => api('/api/queue/clear', { edit: e.id }).then(j => setQueue(j.queue)).catch(err => toast(err.message))) : null,
        cap('remove') && e && e.removable && !inLine ? lk('Remove this footage', 'Takes it out of the list and moves this copy to the Trash', () => removeFootage(e)) : null)));
  }
  if (S.sent) box.append(h('div', { class: 'sent' }, 'Saved, and copied to the clipboard. Paste this into Claude:', h('code', { text: S.sent }),
    h('button', { text: 'Copy again', onclick: () => navigator.clipboard.writeText(S.sent).then(() => toast('Copied.')) })));
  // one list in the order things happen in the video: each question sits at its own moment, between the notes, folded to one line
  // until it is opened. More than two requests for files still fold under one line at the end, since none of them is required.
  const qs = isOpen ? asksTodo : asksDone, wants = isOpen ? qs.filter(a => a.kind === 'file') : [], fold = wants.length > 2, inList = fold ? qs.filter(a => a.kind !== 'file') : qs;
  const shut = fold && !S.askFilesOpen && !wants.some(a => a.id === S.answering);
  const rows = [...(isOpen ? open : done).map(n => ({ n, x: n })), ...inList.map(q => ({ a: q, x: q }))].sort((p, q) => byHere(p.x, q.x));
  const firstQ = isOpen ? (rows.find(r => r.a) || {}).a : null, openQ = S.askOpen === undefined ? (firstQ ? firstQ.id : null) : S.askOpen;
  const olderLine = () => !isOpen && older.length ? h('div', { class: 'askh fold' + (S.showOlder ? '' : ' shut'), title: 'Notes from earlier versions, already finished before the version you are watching was made.', onclick: () => { S.showOlder = !S.showOlder; renderTabBody(); } }, h('span', { class: 'car' }), `${S.showOlder ? 'Hide' : 'Show'} earlier rounds  ·  ${older.length}`) : null;
  if (!rows.length && !fold && !(foot && isOpen)) box.append(h('div', { class: 'empty' }, isOpen ? (doneAll.length ? 'Nothing left to do here. What was changed is under Done.' : 'No notes yet. Pause where something is off and type below.') : older.length ? 'No notes were finished for this version.' : 'Nothing marked done yet.'));
  const eo = curEdit(), vs = eo ? eo.versions : [], multi = vs.length > 1;
  // every note can be played in context: its own version and the one to compare it with (the newest, or for a note on the newest, the one before)
  const plays = n => {
    const i = vs.findIndex(v => v.stem === n.v); if (i < 0) return null;
    if (foot || !multi) return h('span', { class: 'pl' }, lk('▶', `Play from ${lead()} seconds before this note`, () => playSpot(n.v, n.v, n.t)));
    const k = i === vs.length - 1 ? i - 1 : vs.length - 1, pair = [vs[Math.min(i, k)], vs[Math.max(i, k)]];
    return h('span', { class: 'pl' }, pair.map((v, pi) => lk('▶ ' + v.label, `Play this spot in ${v.label}. It starts ${lead()} seconds before the note, or before the change near it. While it plays, F plays it in ${pair[1 - pi].label}.`, () => playSpot(v.stem, n.v, n.t, pair[1 - pi].stem))));
  };
  const noteRow = n => {
    const waiting = n.status === 'done' && !!n.pending && !n.accepted, isDone = n.status === 'done' && !waiting, pinEdit = !isDone && !waiting && S.caps.includes('pinedit') && !pinLocked();
    const del = h('button', { class: 'quiet', text: 'Delete', onclick: () => { if (del.dataset.sure) noteOp({ op: 'delete', id: n.id }); else { del.dataset.sure = 1; del.textContent = 'Really delete?'; setTimeout(() => { delete del.dataset.sure; del.textContent = 'Delete'; }, 2500); } } });
    return h('div', { class: 'note' + (isDone ? ' done' : '') + (isDone && S.noteOpen === n.id ? ' open' : ''), data: { id: n.id }, title: isDone ? 'Click to see all of it' : null,
      onclick: isDone ? ev => { if (ev.target.closest('button, .lk, .t, .fchip') || String(getSelection())) return; const row = ev.currentTarget, was = row.classList.contains('open'); $$('#tabbody .note.open').forEach(x => x.classList.remove('open')); row.classList.toggle('open', !was); S.noteOpen = was ? null : n.id; } : null },
      h('div', { class: 'hd' },
        h('span', { class: 't', title: hereTitle(n), text: hereLabel(n) + (n.t1 != null && n.v === S.stem ? ' to ' + tc(n.t1) : ''), onclick: () => goHere(n) }), plays(n),
        h('div', { class: 'grow' }),
        waiting ? null : h('button', { class: 'quiet ndone', text: isDone ? 'Try again' : 'Done', title: isDone ? 'Not fixed? Sends this same note to your editor again' : 'Nothing more to do on this note', onclick: () => noteOp({ op: 'status', id: n.id, status: isDone ? 'open' : 'done' }) }), del),
      n.quote ? h('div', { class: 'q', text: '“' + n.quote + '”' }) : null,
      n.ask && askOf(n.ask) ? h('div', { class: 'ab', title: askOf(n.ask).text, text: 'Your answer to: “' + clip(askOf(n.ask).text, 90) + '”' }) : null,
      h('div', { class: 'tx', text: n.text }),
      n.files && n.files.length ? h('div', { class: 'files' }, n.files.map(f => fileChip(f, !isDone && !n.sent ? () => noteOp({ op: 'unfile', id: n.id, name: f.name }) : null))) : null,
      n.item ? h('div', { class: 'ab', text: 'About ' + n.item.label }) : null,
      n.pin ? h('div', { class: 'ab' }, pinEdit ? 'Points at a spot' : 'Points at a spot on the picture', pinEdit ? [lk('Move', 'Click a new spot on the video for this note', () => movePin(n)), lk('Remove', 'Take the spot off this note', () => pinOp(n, 'unpin')),
          n.pin_prev ? lk('Undo', 'Put the spot back where it was before', () => pinOp(n, 'pin_undo')) : null] : null)
        : n.pin_prev && pinEdit ? h('div', { class: 'ab off' }, 'Spot taken off', lk('Undo', 'Put the spot back', () => pinOp(n, 'pin_undo'))) : null,
      verifyLine(n),
      n.reply ? h('div', { class: 'rp' }, n.reply, n.by === 'page' && (quickUndoable() || { notes: [] }).notes.includes(n.id)
        ? [' ', lk('Undo', 'Takes this change back: the version it made goes to the Trash and this note opens again', quickUndo)]
        : null) : null,
      n.reply && n.done && n.by !== 'page' && !foot && !waiting ? h('div', { class: 'nundo' }, lk('Undo this', 'Asks your editor to put this back the way it was before', () => undoNote(n))) : null);
  };
  for (const r of rows) box.append(r.a ? askLine(r.a, r.a.id === S.answering || r.a.id === openQ) : noteRow(r.n));
  if (fold) box.append(h('div', { class: 'askh fold' + (shut ? ' shut' : ''), title: 'Photos, screenshots and recordings that would improve this video. None of them is required.',
    onclick: () => { S.askFilesOpen = shut; renderTabBody(); } }, h('span', { class: 'car' }), `Files that would help  ·  ${wants.length}`), ...(shut ? [] : wants.map(a => askLine(a, true))));
  const ol = olderLine(); if (ol) box.append(ol);
}
// a question in the list: one line until it is opened (the first unanswered one opens by itself), then the whole question with its answers
function askLine(a, wide) {
  if (wide) return askRow(a);
  const file = a.kind === 'file', timed = a.t != null && curEdit() && curEdit().versions.some(v => v.stem === a.v);
  return h('div', { class: 'ask shut' + ((a.status || 'open') !== 'open' ? ' done' : ''), data: { id: a.id }, title: 'Click to open this question', onclick: () => { S.askOpen = a.id; renderTabBody(); } },
    h('span', { class: 'kind', text: file ? 'File' : 'Question' }), timed ? h('span', { class: 't', text: hereLabel(a) }) : null, h('span', { class: 'tx1', text: a.text }));
}
function showNote(n) {
  S.tab = 'notes'; S.nfilter = n.status === 'done' ? 'done' : 'open'; renderTabs();
  const el = $(`.note[data-id="${n.id}"]`); if (el) { el.classList.add('cur'); el.scrollIntoView({ block: 'nearest' }); }
}
async function noteOp(body) {
  try { S.R = await api('/api/note', { edit: S.edit, ...body }); } catch (err) { toast(err.message); return false; }
  syncEdit(); renderTabs(); renderTimeline();
  return true;
}
// "Undo this" on a note the editor handled: a new note asks for the old state back. The first note is closed, so the two
// never ask for opposite things in the same round. (Opening the old note again only repeats its own words.)
async function undoNote(n) {
  const text = `Undo this change and put it back the way it was before. My earlier note said: "${n.text}"`;
  if (S.R.notes.some(x => x.status !== 'done' && x.text === text && x.t === n.t)) return toast('Already asked. Press ' + goWord() + ' to have it put back.');
  const body = { op: 'add', v: n.v, t: n.t, text }; if (n.quote) body.quote = n.quote;
  S.nfilter = 'open';
  if (!(await noteOp(body))) return;
  if (n.status !== 'done') await noteOp({ op: 'status', id: n.id, status: 'done' });
  toast(`Added to your notes. Press ${goWord()} to have it put back.`);
}
async function sendNotes() {
  try {
    const j = await api('/api/send', { edit: S.edit, brief: ($('#brief') || {}).value || '' }); S.R = { ...S.R, ...j.review }; S.sent = j.prompt;
    try { await navigator.clipboard.writeText(j.prompt); } catch (e) { /* the box below still shows it */ }
    renderNotes();
  } catch (err) { toast(err.message); }
}

// Find in the transcript: type a word or a phrase, every place it is said lights up, Enter goes to the next one and moves the video there.
const FIND = { q: '', hits: [], k: -1, key: '', norm: null };
const fnorm = t => String(t).toLowerCase().replace(/[‘’]/g, "'").replace(/[^a-z0-9']+/g, ' ').trim();
function findHits(fresh) {
  const T = S.T, q = fnorm(FIND.q); FIND.hits = [];
  if (!T || !q) { FIND.k = -1; return; }
  const key = S.edit + '|' + S.stem; if (FIND.key !== key || !FIND.norm || FIND.norm.length !== T.words.length) { FIND.key = key; FIND.norm = T.words.map(w => fnorm(w.w)); fresh = true; }
  const W = FIND.norm;
  if (T.phrases) W.forEach((w, i) => { if (w.includes(q)) FIND.hits.push([i, i]); });
  else {
    const toks = q.split(' '), last = toks.length - 1;      // whole words, except the last one typed, which may still be half a word
    for (let i = 0; i + last < W.length; i++) {
      let ok = true;
      for (let j = 0; j <= last && ok; j++) ok = j < last ? W[i + j] === toks[j] : W[i + j].startsWith(toks[j]);
      if (ok) FIND.hits.push([i, i + last]);
    }
  }
  if (fresh || FIND.k < 0 || FIND.k >= FIND.hits.length) {      // start from the first place after the moment on screen
    const t = V.currentTime || 0, k = FIND.hits.findIndex(x => (T.words[x[1]].e ?? T.words[x[0]].s) >= t);
    FIND.k = FIND.hits.length ? (k < 0 ? 0 : k) : -1;
  }
}
function paintFind(scroll) {
  const cnt = $('#txcount'); if (!cnt) return;
  const n = FIND.hits.length, q = fnorm(FIND.q);
  cnt.textContent = !q ? '' : n ? `${FIND.k + 1} of ${n}` : 'Not said';
  $('#txprev').hidden = $('#txnext').hidden = n < 2;
  $$('#tabbody .hit').forEach(e => e.classList.remove('hit', 'hitcur'));
  if (!n) return;
  const els = {}; $$('#tabbody .script [data-i]').forEach(e => { els[e.dataset.i] = e; });
  FIND.hits.forEach(([a, b], k) => { for (let i = a; i <= b; i++) { const e = els[i]; if (e) { e.classList.add('hit'); if (k === FIND.k) e.classList.add('hitcur'); } } });
  if (scroll) { const e = els[FIND.hits[FIND.k][0]]; if (e) e.scrollIntoView({ block: 'center' }); }
}
function stepFind(d) {
  const n = FIND.hits.length; if (!n) return;
  FIND.k = (FIND.k + d + n) % n; seek(S.T.words[FIND.hits[FIND.k][0]].s); paintFind(true);
}
function renderTranscript() {
  const f = document.activeElement, had = !!f && f.id === 'txfind', caret = had ? f.selectionStart : 0;
  renderTranscript0();
  if (fnorm(FIND.q)) { findHits(); paintFind(); }
  if (had) { const i = $('#txfind'); if (i) { i.focus(); i.setSelectionRange(caret, caret); } }
}
function renderTranscript0() {
  const box = $('#tabbody'), T = S.T; box.innerHTML = '';
  if (!T.words.length) return box.append(h('div', { class: 'empty', text: T.footage ? 'No transcript yet. It is made when the edit starts.' : 'No transcript was found next to this video.' }));
  box.append(h('div', { class: 'bar txbar' },
    h('input', { id: 'txfind', type: 'text', placeholder: 'Find a word or phrase', title: T.footage ? 'Searches what was said in the recording' : `Searches what is said in ${T.label || 'this version'}. Enter goes to the next place, Shift+Enter to the one before.`, spellcheck: 'false', autocomplete: 'off', value: FIND.q,
      oninput: ev => { FIND.q = ev.target.value; findHits(true); paintFind(true); }, onkeydown: ev => { if (ev.key === 'Enter') { ev.preventDefault(); stepFind(ev.shiftKey ? -1 : 1); } } }),
    h('span', { id: 'txcount' }), h('button', { id: 'txprev', class: 'step', type: 'button', hidden: true, title: 'The place before (Shift+Enter)', text: '\u2039', onclick: () => stepFind(-1) }), h('button', { id: 'txnext', class: 'step', type: 'button', hidden: true, title: 'The next place (Enter)', text: '\u203A', onclick: () => stepFind(1) }),
    h('div', { class: 'grow' }),
    h('button', { id: 'copytx', title: 'Copies every word of this version as plain text, ready to paste into another chat or a document', onclick: copyTranscript }, 'Copy transcript')));
  if (T.phrases) {
    const sc = h('div', { class: 'script', style: { padding: '8px 0 40px' } });
    T.words.forEach((w, i) => sc.append(h('div', { class: 'phrase' + (i === S.curW ? ' now' : ''), data: { i }, onclick: () => seek(w.s) }, h('span', { text: tc(w.s, 0) }), w.w)));
    return box.append(sc);
  }
  const cutW = new Set(), swapW = new Set(), swapAfter = {};
  for (const c of S.changes) {
    if (c.op === 'swap_words') { for (let i = c.w0; i <= c.w1; i++) swapW.add(i); swapAfter[c.w1] = c.new; }
    if (c.op === 'cut_words') for (let i = c.w0; i <= c.w1; i++) cutW.add(i);
    if (c.op === 'cut_take') T.words.forEach((w, i) => { if (w.take === c.take) cutW.add(i); });
  }
  const sc = h('div', { class: 'script' }); let p = h('p');
  const joinMark = ji => {
    const j = T.joins[ji], k = 'join:' + ji, on = selKey(S.sel) === k;
    if (j.kind === 'pause') return h('span', { class: 'jx pause' + (on ? ' on' : ''), data: { sel: k }, title: `${secs(j.gap)} pause tightened`, text: '·' });
    const back = pending(c => c.op === 'restore' && c.a === j.a);
    const m = h('span', { class: `jx ${j.kind}${on ? ' on' : ''}${back ? ' back' : ''}`, data: { sel: k }, text: j.kind === 'jump' ? '↺ reordered' : (back ? '+ ' : '− ') + secs(j.gap) });
    return on && j.words ? [m, h('span', { class: 'dropped', text: j.words })] : m;
  };
  T.words.forEach((w, i) => {
    for (const ji of S.jmap[i] || []) {
      if (T.joins[ji].kind !== 'pause' && p.childNodes.length) { sc.append(p); p = h('p'); }
      p.append(...[].concat(joinMark(ji)));
    }
    const cls = ['w']; if (i === S.curW) cls.push('now'); if (cutW.has(i)) cls.push('cutp'); if (swapW.has(i)) cls.push('swapp'); if (S.wsel && i >= S.wsel[0] && i <= S.wsel[1]) cls.push('selw');
    p.append(h('span', { class: cls.join(' '), data: { i }, text: w.w }), ' ');
    if (swapAfter[i] != null) p.append(h('span', { class: 'swapn', title: 'Said instead in the next version', text: swapAfter[i] }), ' ');
  });
  sc.append(p); box.append(sc);
  if (S.swap) return box.append(swapBox());
  if (S.wsel) {
    const [a, b] = S.wsel, wa = T.words[a], wb = T.words[b], text = T.words.slice(a, b + 1).map(w => w.w).join(' ');
    const ch = { op: 'cut_words', w0: a, w1: b, t: wa.s, label: `Cut "${clip(text, 70)}" (${tc(wa.s)} to ${tc(wb.e)})` };
    box.append(h('div', { class: 'selbar' }, h('span', { class: 'info', text: `${b - a + 1} word${b > a ? 's' : ''}  ${tc(wa.s)} to ${tc(wb.e)}` }),
      T.editable ? h('button', { class: 'danger', text: 'Cut', title: 'Cut these words in the next version', onclick: () => { S.wsel = null; S.range = null; toggleChange(ch); renderCtx(); } }) : null,
      T.swappable && b - a < 25 ? h('button', { text: 'Change words', title: 'Say something else here, in your own voice', onclick: () => openSwap(a, b) }) : null,
      h('button', { text: 'Note', title: 'Write a note about these words', onclick: () => { $('#note').focus(); } }),
      h('button', { class: 'quiet', text: 'Clear', onclick: () => { S.wsel = null; S.range = null; renderTabBody(); renderCtx(); } })));
  }
}
// words: click to jump, drag (or shift-click) to select a run
let drag = null;
$('#tabbody').addEventListener('mousedown', ev => {
  if (S.tab !== 'transcript' || !S.T || S.T.phrases) return;
  const jx = ev.target.closest('.jx');
  if (jx) { const id = +jx.dataset.sel.split(':')[1]; select(selKey(S.sel) === jx.dataset.sel ? null : { kind: 'join', id }); seek(Math.max(0, S.T.joins[id].e - lead())); renderTabBody(); return; }
  const w = ev.target.closest('.w'); if (!w) return;
  const i = +w.dataset.i;
  if (ev.shiftKey && drag) return setWsel(Math.min(drag.a, i), Math.max(drag.a, i), true);
  drag = { a: i, moved: false, down: true };
  const up = () => { removeEventListener('mouseup', up); drag.down = false; if (!drag.moved) { if (S.wsel) { S.wsel = null; S.range = null; renderTabBody(); renderCtx(); } seek(S.T.words[i].s); } else { renderTabBody(); } };
  addEventListener('mouseup', up);
});
$('#tabbody').addEventListener('mouseover', ev => {
  if (!drag || !drag.down) return; const w = ev.target.closest('.w'); if (!w) return;
  const i = +w.dataset.i; if (i === drag.a && !drag.moved) return;
  drag.moved = true; setWsel(Math.min(drag.a, i), Math.max(drag.a, i), false);
});
function setWsel(a, b, rebuild) {
  S.wsel = [a, b]; const T = S.T; S.range = { t: T.words[a].s, t1: T.words[b].e, w0: a, w1: b };
  if (rebuild) renderTabBody(); else $$('#tabbody .w').forEach(n => n.classList.toggle('selw', +n.dataset.i >= a && +n.dataset.i <= b));
  renderCtx();
}

/* ------------------------------------------------------------------ change words (review/swap.py) */
function openSwap(a, b) {
  const old = S.T.words.slice(a, b + 1).map(w => w.w).join(' ');
  const was = S.changes.find(c => c.op === 'swap_words' && c.w0 === a && c.w1 === b);
  S.swap = { w0: a, w1: b, old, text: was ? was.new : '', state: 'edit', job: null, takes: [] };
  V.pause(); renderTabBody();
  setTimeout(() => { const i = $('#swapin'); if (i) { i.focus(); i.select(); } }, 0);
}
async function makeSwap(extra = {}) {
  const sw = S.swap; if (!sw) return;
  const inp = $('#swapin'); if (inp) sw.text = inp.value.trim();
  if (!sw.text) return toast('Type the words to say instead.');
  stopSwapAudio();
  try {
    const j = await api('/api/swap', { edit: S.edit, v: S.stem, w0: sw.w0, w1: sw.w1, text: sw.text, ...extra });
    sw.state = 'working'; sw.job = j.swap; renderTabBody(); pollSwap(j.swap.id);
  } catch (err) { toast(err.message); }
}
function pollSwap(id) {
  clearInterval(S.swapPoll);
  S.swapPoll = setInterval(async () => {
    const sw = S.swap; if (!sw || !sw.job || sw.job.id !== id) return clearInterval(S.swapPoll);
    try {
      const j = (await api('/api/swap?id=' + encodeURIComponent(id))).swap;
      sw.job = j;
      if (j.state === 'working') { const m = $('#swapmsg'); if (m) m.textContent = `${j.msg || 'Working'}…  ${tc(j.elapsed, 0)}`; return; }
      clearInterval(S.swapPoll); sw.state = j.state;
      if (j.state === 'ready') { sw.takes = [...new Set([...(sw.takes || []), ...(j.takes || []), j.seed].filter(x => x != null))]; }
      if (S.tab === 'transcript') renderTabBody();
    } catch (e) { /* the server may be busy; try again */ }
  }, 700);
}
function stopSwapAudio() { if (S.swapAudio) { S.swapAudio.pause(); S.swapAudio = null; } }
function playSwap(url) {
  V.pause(); stopSwapAudio();
  const a = new Audio(url); S.swapAudio = a; a.play().catch(() => toast('Could not play the clip.'));
}
function addSwap() {
  const sw = S.swap, j = sw && sw.job; if (!j || j.state !== 'ready') return;
  S.changes = S.changes.filter(c => !(c.op === 'swap_words' && c.w0 <= sw.w1 && c.w1 >= sw.w0));
  S.changes.push({ op: 'swap_words', id: j.swap, w0: sw.w0, w1: sw.w1, old: j.old, new: j.new, t: S.T.words[sw.w0].s,
    label: `Change "${clip(j.old, 40)}" to "${clip(j.new, 40)}" at ${tc(S.T.words[sw.w0].s)} (${j.how})` });
  S.swap = null; S.wsel = null; S.range = null; stopSwapAudio();
  saveChanges(); renderCtx();
  toast(`Added. Render ${nextLabel()} under Changes to hear it in the video.`);
}
function swapBox() {
  const sw = S.swap, j = sw.job, T = S.T, busy = sw.state === 'working';
  const close = h('button', { class: 'quiet', text: 'Cancel', onclick: () => { S.swap = null; stopSwapAudio(); clearInterval(S.swapPoll); renderTabBody(); } });
  const box = h('div', { class: 'swapbox' },
    h('div', { class: 'srow' }, h('span', { class: 'lbl', text: 'Change' }), h('span', { class: 'old', text: `“${clip(sw.old, 80)}”` }),
      h('span', { class: 'at', text: tc(T.words[sw.w0].s) })),
    h('div', { class: 'srow' }, h('span', { class: 'lbl', text: 'To' }),
      h('input', { id: 'swapin', type: 'text', value: sw.text, placeholder: 'the words to say instead', disabled: busy, spellcheck: 'true',
        onkeydown: ev => { if (ev.key === 'Enter') { ev.preventDefault(); makeSwap(); } else if (ev.key === 'Escape') { ev.preventDefault(); close.click(); } },
        oninput: ev => { sw.text = ev.target.value; } }),
      h('button', { class: 'primary', text: busy ? 'Making…' : sw.state === 'ready' ? 'Make again' : 'Make it', disabled: busy, onclick: () => makeSwap() })));
  if (sw.state === 'edit') box.append(h('div', { class: 'shint', text: 'If you say these words somewhere else in this video, that take is used. If not, Voicebox says them in your voice, copied from this video. Up to half a minute.' }));
  if (busy) box.append(h('div', { class: 'smsg', id: 'swapmsg', text: `${(j && j.msg) || 'Starting'}…` }));
  if (sw.state === 'failed') box.append(h('div', { class: 'serr', text: (j && j.error) || 'That did not work.' }));
  if (sw.state === 'ready' && j) {
    box.append(h('div', { class: 'sres' },
      h('div', { text: `${j.lifted ? 'Uses' : 'Made by'} ${j.how}.` }),
      j.heard ? h('div', { class: 'dim', text: `A check by ear (whisper) hears: “${j.heard}”` }) : null,
      j.gap >= 0.15 ? h('div', { class: 'dim', text: `The new words are shorter, so there is about ${j.gap.toFixed(1)} s of extra pause around them.` }) : null),
      h('div', { class: 'srow' },
        h('button', { text: '▶  With the change', onclick: () => playSwap(j.preview) }),
        h('button', { text: '▶  As it was', onclick: () => playSwap(j.original) }),
        h('div', { class: 'grow' }),
        j.lifted ? h('button', { class: 'quiet', text: 'Use Voicebox instead', onclick: () => makeSwap({ mode: 'voice' }) })
          : h('button', { class: 'quiet', text: 'Try another take', onclick: () => makeSwap({ mode: 'voice', seed: Math.max(0, ...(sw.takes || [0])) + 1 }) })),
      h('div', { class: 'srow' }, h('div', { class: 'grow' }), close, h('button', { class: 'primary', text: 'Add to changes', onclick: addSwap })));
  } else box.append(h('div', { class: 'srow' }, h('div', { class: 'grow' }), close));
  return box;
}

function renderChanges() {
  const box = $('#tabbody'), T = S.T, j = S.job; box.innerHTML = '';
  const running = j && j.state === 'running';
  if (T.editable || T.swappable) {
    box.append(h('div', { class: 'bar' }, h('span', { text: S.changes.length ? `${S.changes.length} queued for ${nextLabel()}` : 'Nothing queued' }), h('div', { class: 'grow' }),
      h('button', { class: 'primary', text: running ? 'Rendering…' : `Render ${nextLabel()}`, disabled: !S.changes.length || running, onclick: startRender })));
    if (!S.changes.length && !running) box.append(h('div', { class: 'hint', text: T.editable
      ? 'Click a take, a red cut, a graphic, a b-roll clip or a sound on the timeline to cut it, put it back or remove it. In the transcript, drag across words to cut them, or to change what you say (Change words). Each change waits here until you render the next version; this version is never altered.'
      : 'On this version you can change what you say: in the transcript, drag across the words and click Change words. Anything else goes in a note. Each change waits here until you render the next version; this version is never altered.' }));
    S.changes.forEach((c, i) => box.append(h('div', { class: 'chg' }, h('span', { class: 'lb', text: c.label || c.op }),
      h('button', { class: 'quiet', text: 'Undo', onclick: () => { S.changes.splice(i, 1); saveChanges(); } }))));
  }
  if (j && (running || j.state === 'failed') && j.edit === S.edit) {
    box.append(h('div', { class: 'sect', text: running ? `Rendering ${j.stem}  ·  ${tc(j.elapsed, 0)}` : `Render of ${j.stem} failed` }));
    for (const w of j.warn || []) box.append(h('div', { class: 'rep' }, h('span', { class: 'w1', text: w })));
    box.append(h('div', { class: 'rep', text: (j.tail || []).join('\n') }));
  }
  if (T.warnings.length) { box.append(h('div', { class: 'sect', text: 'About this version' })); for (const w of T.warnings) box.append(h('div', { class: 'rep' }, h('span', { class: 'w1', text: w }))); }
  if (T.report) {
    box.append(h('div', { class: 'sect', text: 'Render report' }));
    for (const l of T.report.bad) box.append(h('div', { class: 'rep' }, h('span', { class: 'b1', text: l })));
    for (const l of T.report.summary) box.append(h('div', { class: 'rep', text: l }));
    if (T.report.lines.length) {
      const full = h('div', { hidden: true }, T.report.lines.map(l => h('div', { class: 'rep' }, h('span', { class: /BLOCKER|Error|Traceback/.test(l) ? 'b1' : /^WARN/.test(l) ? 'w1' : '', text: l }))));
      const btn = h('button', { class: 'quiet', text: 'Show the full report', onclick: () => { full.hidden = !full.hidden; btn.textContent = full.hidden ? 'Show the full report' : 'Hide the full report'; } });
      box.append(h('div', { style: { padding: '0 6px 8px' } }, btn), full);
    }
  }
  const mk = S.R.made && S.R.made[S.stem];
  if (mk && mk.by === 'page') {                                  // a quick change: made by the page from the notes, with no AI run; the newest one can be taken back
    box.append(h('div', { class: 'sect', text: 'Made by' }));
    const qu = quickUndoable();
    box.append(h('div', { class: 'rep' }, `A quick change from your notes on ${vlabel(mk.from)}. No AI run was used.  `,
      qu && qu.stem === S.stem ? lk('Undo', 'Takes this version back: it goes to the Trash and its notes open again, so Go sends them to your editor instead.', quickUndo) : null));
  } else if (mk) { box.append(h('div', { class: 'sect', text: 'Made by' })); box.append(h('div', { class: 'rep', text: `Claude${mk.model ? ' on ' + mk.model : ''}, ${mk.from === 'the raw footage' ? 'from the raw footage' : 'from your notes on ' + vlabel(mk.from)}` })); }
  const hist = (S.R.history || []).filter(x => x.to === S.stem);
  for (const x of hist) {
    box.append(h('div', { class: 'sect', text: `Made from ${vlabel(x.from)} with` }));
    x.changes.forEach((c, i) => {
      const t = x.ts && x.ts[i], both = t != null && curEdit() && curEdit().versions.some(v => v.stem === x.from);
      box.append(h('div', { class: 'rep' }, c, both ? h('div', { class: 'pl' },
        lk('\u25B6 ' + vlabel(x.from), `How it was in ${vlabel(x.from)}, starting ${lead()} seconds before`, () => playSpot(x.from, x.from, t, S.stem)),
        lk('\u25B6 ' + vlabel(S.stem), `How it is now, starting ${lead()} seconds before`, () => playSpot(S.stem, x.from, t, x.from))) : null));
    });
  }
}

/* ------------------------------------------------------------------ notes composer */
function quoteAt(t, t1) {
  const ws = S.T.words; if (!ws.length) return '';
  if (S.T.phrases) { const k = wordAt(t); return k >= 0 ? ws[k].w : ''; }
  const pick = t1 != null ? ws.filter(w => w.s >= t - 0.01 && w.s < t1) : ws.filter(w => w.e > t - 1.2 && w.s < t + 2.2);
  return clip(pick.map(w => w.w).join(' '), 160);
}
function renderCtx() {
  if (!S.T) return;
  const box = $('#ctx'), r = S.range, t = V.currentTime || 0; box.innerHTML = '';
  const ans = S.answering ? askOf(S.answering) : null;
  if (ans) box.append(h('b', { text: 'Your answer' }), ' to “' + clip(ans.text, 44) + '”', h('span', { class: 'rm', text: '✕', title: 'Not an answer to that question', onclick: () => { S.answering = null; renderCtx(); renderTray(); renderTabBody(); } }));
  else if (r) box.append(h('b', { text: `${tc(r.t)} to ${tc(r.t1)}` }), '  “' + clip(quoteAt(r.t, r.t1), 60) + '”');
  else { const q = quoteAt(t); box.append('At ', h('b', { text: tc(t) }), q ? '  “' + clip(q, 56) + '”' : ''); }
  if (S.about) box.append(h('span', { class: 'ab', text: '  ·  about ' + S.about.label }), h('span', { class: 'rm', text: '✕', title: 'Not about this item', onclick: () => { S.about = null; renderCtx(); } }));
  if (S.pin) box.prepend(h('span', { class: 'ab', text: 'Pointing at a spot  ·  ' }));
  pinButtons();
}
function srcAt(t) { const k = wordAt(t), w = S.T.words[k]; return w && w.src != null ? +(w.src + (t - w.s)).toFixed(3) : null; }
$('#note').addEventListener('input', () => { if (!V.paused) V.pause(); });
$('#note').addEventListener('keydown', ev => { if (ev.key === 'Enter' && !ev.shiftKey) { ev.preventDefault(); $('#composer').requestSubmit(); } });
$('#composer').addEventListener('submit', async ev => {
  ev.preventDefault();
  if (!S.T) return;
  if (att) return toast('Wait for the files to finish copying.');
  const fs = tray().map(f => f.name), ans = S.answering ? askOf(S.answering) : null;
  let text = $('#note').value.trim();
  if (!text && fs.length) text = ans ? (fs.length > 1 ? 'Here are the files.' : 'Here is the file.') : fs.length > 1 ? 'Use these files here.' : 'Use this file here.';
  if (!text) return;
  // an answer belongs to the moment its question is about; everything else to where the video is paused
  const there = ans && ans.t != null && ans.v && curEdit().versions.some(v => v.stem === ans.v);
  const r = there ? null : S.range, v = there ? ans.v : S.stem, t = there ? ans.t : r ? r.t : +(V.currentTime || 0).toFixed(3);
  const body = { op: 'add', v, t: +t.toFixed(3), text };
  if (v === S.stem) body.quote = quoteAt(t, r ? r.t1 : null);
  if (r) body.t1 = +r.t1.toFixed(3);
  if (!S.T.phrases && v === S.stem) { body.src = srcAt(t); if (r) body.src1 = srcAt(r.t1); }
  if (S.about && !there) body.item = S.about;
  if (fs.length) body.files = fs;
  if (ans) body.ask = ans.id;
  const pin = there ? null : S.pin, still = pin ? pinStill(pin) : null, before = new Set(S.R.notes.map(n => n.id));
  if (pin) body.pin = pin;
  // What is about to be cleared, kept until the server has the note: if the save fails, all of it goes back as it was.
  const typed = { text: $('#note').value, range: S.range, wsel: S.wsel, about: S.about, pin: S.pin, pinHist: S.pinHist, answering: S.answering };
  $('#note').value = ''; S.range = null; S.wsel = null; S.about = null; S.pin = null; S.pinHist = []; S.answering = null; S.tab = 'notes'; S.nfilter = 'open';
  // The note is in, so hand the keyboard back to the player: Space plays on, the arrows step, N starts the next note.
  // (Left in the box, the cursor made Space type a space.)
  if ($('#composer').contains(document.activeElement)) document.activeElement.blur();
  if (!(await noteOp(body))) {      // not saved (the toast says why): the words, the spot and what they were about are put back
    const box = $('#note'); box.value = [typed.text, box.value].filter(x => x && x.trim()).join(' ');
    S.range = typed.range; S.wsel = typed.wsel; S.about = typed.about; S.pin = typed.pin; S.pinHist = typed.pinHist; S.answering = typed.answering;
    pinsKey = null; renderPins(); renderCtx(); renderTray(); box.focus();
    return;
  }
  renderTray();
  const made = S.R.notes.find(n => !before.has(n.id));
  if (pin && still && made) { try { S.R = await api('/api/pin', { edit: S.edit, id: made.id, jpeg: still }); } catch (e) { /* the note keeps its spot without the picture */ } }
  pinsKey = null; renderPins(); renderCtx();
});

/* ------------------------------------------------------------------ top bar actions, misc */
// A version with a measured defect (a word cut short, an empty panel) takes a second, deliberate press: the first press
// says what was found, the second approves it anyway. The checks can be wrong, and it is the person's video.
$('#approve').onclick = async () => {
  const again = S.second === 'ok:' + S.stem; S.second = null;
  try { S.R = await api('/api/approve', { edit: S.edit, v: S.stem, off: !!(S.R.approved && S.R.approved[S.stem]), force: again }); renderTop(); syncEdit(); }
  catch (e) { if (e.canForce) { S.second = 'ok:' + S.stem; toast(e.message + ' Press again to approve it as it is.'); } else toast(e.message); }
};
$('#reveal').onclick = () => api('/api/reveal', { edit: S.edit, v: S.stem }).catch(e => toast(e.message));
$('#packbtn').onclick = () => openPack();
$('#refresh').onclick = () => loadEdits(true).then(() => toast('Up to date.'));
$('#flip').onclick = flip;
$('#filter').oninput = ev => { S.filter = ev.target.value; renderSide(); };
$('#groupby').onclick = ev => { const b = ev.target.closest('button'); if (!b) return; localStorage.setItem('review.groupBy', b.dataset.g); renderSide(); };
$('#sidebtn').onclick = () => document.body.classList.toggle('side-open');
$('#edits').addEventListener('click', () => document.body.classList.remove('side-open'));

/* ------------------------------------------------------------------ new edit: drop footage on the page */
// A file the person drags in (or picks) is theirs to hand over wherever it lives: Downloads, an SD card, Photos. The
// page sends it to its own server, which writes it into the Edits folder, so nobody has to choose a place for footage.
const gb = b => (b >= 1e9 ? (b / 1e9).toFixed(1) + ' GB' : Math.max(1, Math.round(b / 1e6)) + ' MB');
const FOOTAGE = /\.(mp4|mov|m4v|mxf|mts|m2ts|avi|mkv|webm|wav|mp3|m4a|aac|aiff?)$/i;
let up = null, dragN = 0;      // up: the copy that is running
const dragsFiles = ev => !!ev.dataTransfer && [...ev.dataTransfer.types].includes('Files');
function modal(...kids) { const m = $('#modal'); m.innerHTML = ''; m.append(h('div', { class: 'mbox' }, kids)); m.hidden = false; }
function closeModal() { const m = $('#modal'); m.hidden = true; m.innerHTML = ''; }
// What a drop can become. With an edit on screen the page splits in two while files are dragged over it: the notes panel
// takes files FOR this edit (photos, b-roll, music), the rest of the page starts a new edit. Photos and documents can only
// be files for this edit, so the whole page takes them. With nothing open, or on an older server, every drop is a new edit.
function dropMode(ev) {
  const its = [...(ev.dataTransfer.items || [])].filter(i => i.kind === 'file');
  const noFootage = its.length > 0 && its.every(i => i.type && !/^(video|audio)\//.test(i.type));
  const add = cap('files') && !!S.T && !att, fresh = cap('new') && !up;
  return noFootage ? (add ? 'add' : fresh ? 'new' : null) : add && fresh ? 'both' : fresh ? 'new' : add ? 'add' : null;
}
const panelLeft = () => $('#panel').getBoundingClientRect().left;
function showDrop(ev) {
  const d = $('#drop'), mode = dropMode(ev);
  if (!mode) { d.hidden = true; return null; }
  const zone = mode === 'both' ? (ev.clientX >= panelLeft() ? 'add' : 'new') : mode;
  d.dataset.mode = mode; d.hidden = false;
  const za = d.querySelector('[data-z="add"]'), zn = d.querySelector('[data-z="new"]');
  za.style.width = mode === 'both' ? Math.round(innerWidth - panelLeft()) + 'px' : ''; za.classList.toggle('hot', zone === 'add'); zn.classList.toggle('hot', zone === 'new');
  za.querySelector('b').textContent = S.T ? 'Add to ' + clip(simple() && curEdit() ? niceName(curEdit()) : S.T.name, 34) : 'Add to this video';
  zn.querySelector('b').textContent = simple() ? 'New video' : 'New edit';
  return zone;
}
addEventListener('dragenter', ev => { if (!dragsFiles(ev)) return; ev.preventDefault(); if (libOpen() || projOpen()) return; dragN++; showDrop(ev); });
addEventListener('dragover', ev => { if (dragsFiles(ev)) { ev.preventDefault(); if (libOpen() || projOpen()) { libZone(ev); ev.dataTransfer.dropEffect = 'copy'; return; } ev.dataTransfer.dropEffect = showDrop(ev) ? 'copy' : 'none'; } });
addEventListener('dragleave', ev => { if (!dragsFiles(ev)) return; if (libOpen() || projOpen()) { if (!ev.relatedTarget) $$('.lshelf.hot').forEach(x => x.classList.remove('hot')); return; } dragN = Math.max(0, dragN - 1); if (!dragN) $('#drop').hidden = true; });
addEventListener('drop', ev => {
  if (!dragsFiles(ev)) return;
  ev.preventDefault(); dragN = 0;      // never let the browser open the file in place of the page
  if (libOpen()) {      // the library box is open: every drop is for the library, on the shelf under the pointer if there is one
    const s = libZone(ev); $$('.lshelf.hot').forEach(x => x.classList.remove('hot')); $('#drop').hidden = true;
    return libAdd([...ev.dataTransfer.files], s);
  }
  if (projOpen()) {      // a project is open: every drop is for it, sorted by the page unless it lands on a shelf
    const s = libZone(ev); $$('.lshelf.hot').forEach(x => x.classList.remove('hot')); $('#drop').hidden = true;
    return droppedItems(ev).then(fs => projAdd(PROJ.data.id, fs, s));
  }
  const zone = showDrop(ev), files = [...ev.dataTransfer.files], all = droppedItems(ev); $('#drop').hidden = true;
  if (zone === 'add') {      // dropped right on one of the editor's questions: the files are the answer to it
    const el = document.elementsFromPoint(ev.clientX, ev.clientY).find(x => x.classList && x.classList.contains('ask') && !x.classList.contains('done'));
    return attachFiles(files, el ? askOf(el.dataset.id) : null);
  }
  if (!S.caps.includes('new')) return toast('Restart the review page to turn on New edit.');
  if (up) return toast('A copy is already running.');
  all.then(newEdit);
});
$('#newedit').onclick = () => $('#pick').click();
$('#pick').onchange = ev => { const fs = [...ev.target.files]; ev.target.value = ''; newEdit(fs); };
/* What was dropped, folders opened up: files, each knowing the folder it came from ("Course/B-roll"), so a folder the person
   already named is believed. The entries have to be taken while the drop is still happening; reading them can wait. */
function droppedItems(ev) {
  const its = [...(ev.dataTransfer.items || [])].filter(i => i.kind === 'file').map(i => (i.webkitGetAsEntry ? i.webkitGetAsEntry() : null)), flat = [...ev.dataTransfer.files];
  if (!its.some(x => x && x.isDirectory)) return Promise.resolve(flat);
  const out = [], file = (x, dir) => new Promise(res => x.file(f => { if (!f.name.startsWith('.')) { f.dir = dir; out.push(f); } res(); }, () => res()));
  const walk = async (x, dir) => {
    if (!x || x.name.startsWith('.')) return;
    if (x.isFile) return file(x, dir);
    const r = x.createReader(), here = dir ? dir + '/' + x.name : x.name;
    for (;;) { const some = await new Promise(res => r.readEntries(res, () => res([]))); if (!some.length) break; for (const y of some) await walk(y, here); }
  };
  return (async () => { for (const x of its) await walk(x, ''); out.top = its.filter(x => x && x.isDirectory).map(x => x.name)[0] || ''; return out; })();
}
function newEdit(files) {
  if (up) return toast('A copy is already running.');
  const top = files.top || '';
  files = files.filter(f => f && f.name && (f.dir == null || PROJ_TAKES.test(f.name))); if (!files.length) return toast(top ? `Nothing in ${top} is a file this page takes.` : 'No files there.');
  if (cap('projects') && (files.length > 1 || files.some(f => f.dir || !FOOTAGE.test(f.name)))) return manyFiles(files, top);
  oneVideo(files);
}
function oneVideo(files) {
  const bad = files.find(f => !FOOTAGE.test(f.name));
  if (bad) return toast(`${bad.name} is not a video or sound file.` + (!bad.type ? ' Drop the files themselves, not a folder.' : ''));
  const total = files.reduce((a, f) => a + f.size, 0), hm = S.home || {}, short = hm.free != null && total + 1e9 > hm.free;
  const start = () => startCopy(files, nameIn.value.trim());
  const nameIn = h('input', { type: 'text', value: files[0].name.replace(/\.[^.]+$/, ''), spellcheck: 'false', onkeydown: ev => { if (ev.key === 'Enter' && !go.disabled) { ev.preventDefault(); start(); } } });
  const go = h('button', { class: 'primary', text: 'Copy and open', disabled: !hm.ok || short, onclick: start });
  const where = !hm.ok ? `The Edits folder is not there${hm.show ? ' (' + hm.show + ')' : ''}. Check that its drive is connected, then press Refresh.`
    : short ? `Not enough room in ${hm.show}: this needs ${gb(total)} and there is ${gb(hm.free)} free.`
      : `Copies into ${hm.show}${hm.free != null ? '  \u00B7  ' + gb(hm.free) + ' free' : ''}. Your original ${files.length > 1 ? 'files are' : 'file is'} not changed.`;
  modal(h('div', { class: 'mt', text: simple() ? 'New video' : 'New edit' }),
    h('label', { class: 'mrow' }, h('span', { text: 'Name' }), nameIn),
    h('div', { class: 'mfiles' }, files.map(f => h('div', {}, h('span', { text: f.name }), h('b', { text: gb(f.size) })))),
    h('div', { class: 'mnote' + (!hm.ok || short ? ' bad' : ''), text: where }),
    h('div', { class: 'macts' }, h('button', { text: 'Cancel', onclick: closeModal }), go));
  nameIn.focus(); nameIn.select();
}
async function startCopy(files, name) {
  let j;
  try { j = await api('/api/new', { name, files: files.map(f => ({ name: f.name, size: f.size })) }); } catch (err) { return toast(err.message); }
  const total = files.reduce((a, f) => a + f.size, 0) || 1, bar = h('i'), msg = h('div', { class: 'mnote' }); let done = 0;
  up = { to: j.to, xhr: null, stop: false };
  modal(h('div', { class: 'mt', text: 'Copying into ' + j.name }), msg, h('div', { class: 'mbar' }, bar),
    h('div', { class: 'macts' }, h('button', { text: 'Cancel', onclick: () => { up.stop = true; if (up.xhr) up.xhr.abort(); } })));
  const show = (f, sent) => { msg.textContent = `${f.name}   ${gb(done + sent)} of ${gb(total)}`; bar.style.width = ((done + sent) / total * 100).toFixed(1) + '%'; };
  try {
    for (const f of files) {
      show(f, 0);
      await new Promise((res, rej) => {
        const x = new XMLHttpRequest(); up.xhr = x;
        x.open('PUT', `/api/upload?to=${j.to}&name=${enc(f.name)}`);
        x.setRequestHeader('X-Review', '1'); x.setRequestHeader('Content-Type', 'application/octet-stream');
        x.upload.onprogress = ev => show(f, ev.loaded);
        x.onload = () => { if (x.status === 200) return res(); let m = 'The copy failed.'; try { m = JSON.parse(x.responseText).error || m; } catch (e) { /* keep the plain message */ } rej(new Error(m)); };
        x.onerror = () => rej(new Error('The copy was interrupted.')); x.onabort = () => rej(new Error('Copy cancelled.'));
        x.send(f);
      });
      done += f.size;
    }
  } catch (err) {
    up = null; closeModal();
    await api('/api/new/cancel', { to: j.to }).catch(() => {});
    return toast(err.message + ' Nothing was kept.');
  }
  up = null; closeModal();
  await loadEdits(true);
  if (!S.edits.some(e => e.id === j.edit)) return toast(`Copied into ${j.name}. Press Refresh if it is not in the list yet.`);
  S.tab = 'notes'; S.nfilter = 'open'; await openEdit(j.edit);
  toast(`Copied. Say what you want made, then press ${simple() ? 'Start the edit' : 'Start'}.`);
}
addEventListener('beforeunload', ev => { if (up || att) { ev.preventDefault(); ev.returnValue = ''; } });

/* ------------------------------------------------------------------ what to make, the line of first edits, Remove */
const cap = c => S.caps.includes(c);
const queued = e => S.queue.waiting.some(q => q.edit === e.id);
const long = sec => { sec = Math.round(sec || 0); return sec >= 60 ? Math.floor(sec / 60) + ':' + String(sec % 60).padStart(2, '0') : sec + ' s'; };
const clipText = e => (e.clip ? (e.clip.n > 1 ? e.clip.n + ' clips  ' : '') + long(e.clip.dur) : '');
const byName = (a, b) => a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: 'base' });
// The choice is remembered per shape of footage (a phone clip and a 16:9 recording are rarely made into the same thing).
// Before any choice: a landscape recording over three minutes is offered whole, everything else as a short reel.
const shapeOf = e => (e && e.clip && e.clip.w > e.clip.h ? 'wide' : 'tall');
function makeFor(e) {
  const ids = S.makes.map(m => m.id); if (!ids.length) return null;
  const last = localStorage.getItem('review.make.' + shapeOf(e));
  if (ids.includes(last)) return last;
  return shapeOf(e) === 'wide' && e.clip.dur > 180 && ids.includes('full') ? 'full' : ids[0];
}
const makeOf = id => S.makes.find(m => m.id === id) || { label: '', hint: '' };
const makeSeg = (cur, pick) => h('div', { class: 'seg makes' }, S.makes.map(m => h('button', { type: 'button', class: m.id === cur ? 'on' : '', text: m.label, title: m.hint, onclick: () => pick(m.id) })));
function startLine() {
  const e = curEdit();
  if (e && queued(e)) return `In line: it starts when ${ed()} finishes the one before it.`;
  if (goBusy() && cap('queue')) return simple() ? 'Your editor is busy with another video. Add this one to the line and it starts next.' : 'Claude is busy with another edit. Queue puts this one next in line.';
  return `Then press ${simple() ? 'Start the edit' : 'Start'}. Notes are optional: pause on a moment and type below what matters there (use this take, skip this part).`;
}
function setQueue(q) {
  const was = S.queue, seen = S.queueSeen;
  S.queue = { waiting: (q && q.waiting) || [], skipped: (q && q.skipped) || [] }; S.queueSeen = true;
  const sk = S.queue.skipped;
  if (seen && sk.length > was.skipped.length) toast(`Skipped ${sk[sk.length - 1].name}: ${sk[sk.length - 1].why}`);
  ensurePoll(); sideWork();
  if (S.T && was.waiting.map(x => x.edit).join() !== S.queue.waiting.map(x => x.edit).join()) {
    renderStatus(); renderGoBox();
    if (S.T.footage && S.tab === 'notes' && document.activeElement !== $('#brief')) renderTabBody();
  }
}
/* Several files at once are usually several videos (a course recorded in one day), sometimes the parts of one. The page asks. */
function manyFiles(files, top) {
  const plain = files.every(f => FOOTAGE.test(f.name)), total = files.reduce((a, f) => a + f.size, 0), hm = S.home || {}, short = hm.free != null && total + 1e9 > hm.free;
  const one = () => { closeModal(); oneVideo(files); }, body = h('div'), pick = h('select', { class: 'psel' }), nameIn = h('input', { type: 'text', value: top, placeholder: 'My course', spellcheck: 'false' });
  const go = h('button', { class: 'primary', text: 'Copy and sort', disabled: !hm.ok || short });
  for (const [v, t] of [['', 'A new project']].concat(S.projects.map(p => [p.id, p.name]))) pick.append(h('option', { value: v, text: t }));
  const nameRow = h('label', { class: 'mrow' }, h('span', { text: 'Name' }), nameIn), draw = () => { nameRow.hidden = !!pick.value; };
  pick.onchange = draw;
  go.onclick = async () => {
    let id = pick.value;
    if (!id) {
      if (!nameIn.value.trim()) { nameIn.focus(); return toast('Give the project a name first.'); }
      try { id = (await api('/api/project', { op: 'new', name: nameIn.value.trim() })).id; } catch (err) { return toast(err.message); }
    }
    closeModal(); await openProject(id); projAdd(id, files);
  };
  nameIn.onkeydown = ev => { if (ev.key === 'Enter' && !go.disabled) { ev.preventDefault(); go.click(); } };
  const show = files.slice(0, 60);
  body.append(...[h('div', { class: 'mnote', text: 'Each recording becomes a video of its own. B-roll, music, photos and scripts are sorted for you and used in all of them.' }),
    S.projects.length ? h('label', { class: 'mrow' }, h('span', { text: 'Put them in' }), pick) : null, nameRow,
    h('div', { class: 'mfiles' }, show.map(f => h('div', {}, h('span', { text: (f.dir ? f.dir + '/' : '') + f.name }), h('b', { text: gb(f.size) }))), files.length > 60 ? h('div', {}, h('span', { text: `and ${files.length - 60} more` })) : null),
    h('div', { class: 'mnote' + (!hm.ok || short ? ' bad' : ''), text: !hm.ok ? 'The Edits folder is not there. Check that its drive is connected, then press Refresh.' : short ? `Not enough room in ${hm.show}: this needs ${gb(total)} and there is ${gb(hm.free)} free.`
      : `${files.length} files, ${gb(total)}. Copied into ${hm.show}; your originals are not changed.` })].filter(Boolean));
  modal(h('div', { class: 'mt', text: 'Put these in a project' }), body,
    h('div', { class: 'macts' }, plain ? h('button', { text: 'They are parts of one video', title: 'Makes a single edit from all of these recordings', onclick: one }) : null, h('button', { text: 'Cancel', onclick: closeModal }), go));
  draw(); if (!pick.value) { nameIn.focus(); nameIn.select(); }
}
/* ------------------------------------------------------------------ projects */
// One folder for a whole course, series or campaign. Everything goes in at once; the page listens to each recording and
// puts it on a shelf: talking is a video, a silent clip is b-roll, sound with no words is music. Any file can be moved,
// and one the person moved stays where they put it.
const PROJ_TAKES = /\.(jpe?g|png|hei[cf]|gif|webp|tiff?|bmp|svg|pdf|psd|ai|eps|txt|md|rtf|docx|srt|vtt|ttf|otf|mp4|mov|m4v|mxf|mts|m2ts|avi|mkv|webm|wav|mp3|m4a|aac|aiff?)$/i;
const PROJ = { data: null, up: null, peek: null, shelf: null, t: null };
const projOpen = () => !!$('#modal .mbox.proj');
async function openProject(id) {
  try { PROJ.data = await api('/api/project?id=' + enc(id)); } catch (err) { return toast(err.message); }
  PROJ.peek = null; drawProject(); pollProject();
}
function pollProject() {      // while files are still being listened to, the shelves fill in by themselves
  clearTimeout(PROJ.t); if (!projOpen() || !PROJ.data) return;
  if (!PROJ.data.sorting && !PROJ.up) return;
  PROJ.t = setTimeout(async () => {
    if (!projOpen()) return;
    try { const j = await api('/api/project?id=' + enc(PROJ.data.id)); if (projOpen() && j.id === PROJ.data.id) { const was = PROJ.data.sorting; PROJ.data = j; drawProject(); if (was && !j.sorting) loadEdits(true); } } catch (err) { /* the next look will do */ }
    pollProject();
  }, 1200);
}
function newProject() {
  const nameIn = h('input', { type: 'text', placeholder: 'My course', spellcheck: 'false' }), go = h('button', { class: 'primary', text: 'Make the project' });
  go.onclick = async () => {
    if (!nameIn.value.trim()) { nameIn.focus(); return toast('Give the project a name first.'); }
    try { const j = await api('/api/project', { op: 'new', name: nameIn.value.trim() }); await loadEdits(true); closeModal(); openProject(j.id); } catch (err) { toast(err.message); }
  };
  nameIn.onkeydown = ev => { if (ev.key === 'Enter') { ev.preventDefault(); go.click(); } };
  modal(h('div', { class: 'mt', text: 'New project' }), h('div', { class: 'mnote', text: 'One place for a course, a series or a campaign: all its recordings, with the b-roll, music, photos and scripts that go with them.' }),
    h('label', { class: 'mrow' }, h('span', { text: 'Name' }), nameIn), h('div', { class: 'macts' }, h('button', { text: 'Cancel', onclick: closeModal }), go));
  nameIn.focus();
}
const projOp = (body, said) => api('/api/project', { id: PROJ.data.id, ...body }).then(j => { if (j.shelves) { PROJ.data = j; drawProject(); pollProject(); loadEdits(true); } if (said) toast(said); return j; }).catch(err => toast(err.message));
async function projAdd(id, files, shelf) {
  if (up || PROJ.up) return toast('Files are still copying. Add more when they finish.');
  const ok = files.filter(f => f && f.name && PROJ_TAKES.test(f.name)), left = files.length - ok.length;
  if (!ok.length) return toast('None of those is a kind of file a project takes. It takes video, sound, pictures and documents.');
  const ext = n => (n.match(/\.[^.]+$/) || [''])[0].toLowerCase(), list = ok.map((f, i) => ({ f, as: `f${i}${ext(f.name)}` })), total = ok.reduce((a, f) => a + f.size, 0) || 1; let j, done = 0;
  try { j = await api('/api/project', { op: 'add', id, files: list.map(x => ({ name: x.f.name, as: x.as, size: x.f.size, folder: x.f.dir || '', shelf: shelf || '' })) }); } catch (err) { return toast(err.message); }
  up = { to: j.to, xhr: null, stop: false }; PROJ.up = { name: ok[0].name, pct: 0, i: 1, n: ok.length }; projStat(); let n = 0, why = '';
  try {
    for (const x of list) {
      n++; Object.assign(PROJ.up, { name: x.f.name, i: n }); projStat();
      await new Promise((res, rej) => {
        const q = new XMLHttpRequest(); up.xhr = q;
        q.open('PUT', `/api/upload?to=${j.to}&name=${enc(x.as)}`); q.setRequestHeader('X-Review', '1'); q.setRequestHeader('Content-Type', 'application/octet-stream');
        q.upload.onprogress = ev => { PROJ.up.pct = Math.round((done + ev.loaded) / total * 100); projStat(); };
        q.onload = () => { if (q.status === 200) return res(); let m = 'The copy failed.'; try { m = JSON.parse(q.responseText).error || m; } catch (e) { /* keep the plain message */ } rej(new Error(m)); };
        q.onerror = () => rej(new Error('The copy was interrupted.')); q.onabort = () => rej(new Error('Stopped.')); q.send(x.f);
      });
      done += x.f.size; if (projOpen()) api('/api/project?id=' + enc(id)).then(d => { if (projOpen() && PROJ.data.id === d.id) { PROJ.data = d; drawProject(); } }).catch(() => {});
    }
  } catch (err) { why = err.message; await api('/api/new/cancel', { to: j.to }).catch(() => {}); }
  up = null; PROJ.up = null; await loadEdits(true);
  if (projOpen() && PROJ.data.id === id) { try { PROJ.data = await api('/api/project?id=' + enc(id)); } catch (err) { /* shown as it was */ } drawProject(); pollProject(); }
  toast(why ? `${why} ${n - 1 ? `${n - 1} of ${ok.length} files had arrived and are kept.` : 'Nothing had arrived yet.'}` : `${ok.length} ${ok.length === 1 ? 'file is' : 'files are'} in.` + (left ? ` ${left} left out: not a kind of file this page takes.` : ''));
}
function projStat() {
  const el = $('#projstat'); if (!el || !PROJ.data) return; el.innerHTML = '';
  if (PROJ.up) el.append(`Copying ${PROJ.up.i} of ${PROJ.up.n}: ${clip(PROJ.up.name, 40)}  ${PROJ.up.pct}%  `, lk('Stop', 'Stop copying. What has already arrived stays.', () => { if (up && up.xhr) up.xhr.abort(); }));
  else if (PROJ.data.sorting) el.append(`Listening to ${PROJ.data.sorting} ${PROJ.data.sorting === 1 ? 'file' : 'files'} to sort ${PROJ.data.sorting === 1 ? 'it' : 'them'}. You can keep working.`);
  else if (!PROJ.data.can_listen) el.append('This computer cannot listen to recordings yet, so every video went to Videos. Move the ones that are b-roll.');
  else el.append(PROJ.data.count ? 'Sorted by what is in each file. If one is in the wrong place, move it.' : 'Drop everything here at once: recordings, b-roll, music, photos, scripts. Whole folders are fine too.');
  el.hidden = false; const go = $('#projgo'); if (go) go.disabled = !!PROJ.up || !!PROJ.data.sorting || !projReady().length;
}
const projReady = () => (PROJ.data ? PROJ.data.shelves[0].files.filter(f => !f.made && !queued({ id: f.edit }) && !working({ id: f.edit })) : []);
function projRow(s, f) {
  const vid = s.id === 'videos', open = PROJ.peek === f.key, pic = f.kind === 'image' && !/\.(tiff?|svg|psd|ai|eps)$/i.test(f.name), can = pic || f.kind === 'video' || f.kind === 'audio';
  const face = pic ? h('img', { src: f.url, alt: '', loading: 'lazy', onerror: ev => ev.target.replaceWith(document.createTextNode('photo')) }) : vid ? h('img', { src: `/api/thumb?edit=${f.edit}`, alt: '', loading: 'lazy', onerror: ev => ev.target.replaceWith(document.createTextNode('video')) })
    : f.kind === 'video' ? 'video' : f.kind === 'audio' ? 'sound' : (f.name.split('.').pop() || 'file').toLowerCase();
  const names = Object.fromEntries(PROJ.data.shelves.map(x => [x.id, x.name])), mv = f.can.length ? h('select', { class: 'pmove', title: 'Put this file on another shelf', onchange: ev => projOp({ op: 'move', key: f.key, shelf: ev.target.value }) }, h('option', { value: '', text: 'Move to', selected: true, disabled: true }), f.can.map(x => h('option', { value: x, text: names[x] }))) : h('span', { class: 'pmove' });
  const e = vid ? S.edits.find(x => x.id === f.edit) : null, stand = !vid ? '' : f.made ? 'Ready to watch' : e && working(e) ? 'Being cut now' : e && queued(e) ? 'Waiting its turn' : f.short ? `${long(f.dur)}, left out` : f.dur ? long(f.dur) : '';
  const field = vid ? 'title' : 'note';
  return [h('div', { class: 'lrow prw' },
    h('span', { class: 'lth' + (can ? ' can' : ''), title: can ? (open ? 'Close it' : f.kind === 'image' ? 'Look at it' : 'Play it') : 'This kind of file opens in its own app.', onclick: can ? () => { PROJ.peek = open ? null : f.key; drawProject(); } : null }, face),
    h('span', { class: 'lfn', title: f.name }, h('span', { text: f.name }), h('i', { text: stand || (f.size < 1e6 ? Math.max(1, Math.round(f.size / 1e3)) + ' KB' : gb(f.size)) }), vid && f.heard ? h('em', { text: '\u201C' + clip(f.heard, 90) + '\u201D' }) : null),
    h('input', { class: 'lnote', type: 'text', value: f[field] || '', placeholder: vid ? 'Give it a title' : 'What it is, or when to use it', spellcheck: 'false', autocomplete: 'off', maxlength: vid ? '120' : '300', data: { key: f.key },
      onkeydown: ev => { if (ev.key === 'Enter') ev.target.blur(); }, onchange: ev => projOp({ op: field, key: f.key, text: ev.target.value }) }),
    mv, f.made || (e && working(e)) ? h('span') : h('span', { class: 'lrm', text: '✕', title: 'Take this out of the project. It goes to the Trash.', onclick: () => projOp({ op: 'remove', key: f.key }, `${clip(f.name, 40)} is in the Trash.`) })),
  open ? h('div', { class: 'lpeek' }, f.kind === 'image' ? h('img', { src: f.url, alt: f.name }) : f.kind === 'video' ? h('video', { src: f.url, controls: true, playsinline: true, autoplay: true }) : h('audio', { src: f.url, controls: true, autoplay: true })) : null];
}
function drawProject() {
  const P = PROJ.data; if (!P) return;
  const was = $('#modal .mbox.proj .lbody'), top = was ? was.scrollTop : 0, a = document.activeElement;
  if (projOpen() && a && $('#modal').contains(a) && (a.id === 'pbrief' || a.id === 'pname' || a.tagName === 'SELECT' || a.classList.contains('lnote'))) { projStat(); return; }      // never redraw under someone's typing: the next look catches up
  if (projOpen() && PROJ.peek && $('#modal .lpeek video, #modal .lpeek audio') && PROJ.playing === PROJ.peek) { projStat(); return; }
  PROJ.playing = PROJ.peek; V.pause();
  const sel = (id, label, list, cur) => list.length ? h('label', { class: 'prule' }, h('span', { text: label }), h('select', { class: 'psel', onchange: ev => projOp({ op: 'set', [id]: ev.target.value }) }, h('option', { value: '', text: id === 'brand' && list.length === 1 ? list[0].name : 'None picked' }), id === 'brand' && list.length === 1 ? null : list.map(x => h('option', { value: x.id, text: x.name, selected: x.id === cur })))) : null;
  const shelves = P.shelves.map(s => h('div', { class: 'lshelf', data: { shelf: s.id } },
    h('div', { class: 'lhead' }, h('span', { class: 'ln', text: s.name }), h('span', { class: 'lc', text: s.files.length ? String(s.files.length) : '' }), h('span', { class: 'lhint', text: s.hint }),
      h('button', { type: 'button', text: 'Add', title: `Choose files to put in ${s.name}`, onclick: () => { PROJ.shelf = s.id; $('#pickproj').click(); } })),
    s.files.length ? s.files.map(f => projRow(s, f)) : h('div', { class: 'lempty', text: 'Nothing here yet.' })));
  const n = projReady().filter(f => !f.short).length;
  modal(h('div', { class: 'lib-head' }, h('input', { id: 'pname', class: 'pname', type: 'text', value: P.name, title: 'The project\u2019s name. Click to change it.', spellcheck: 'false', maxlength: '80', onkeydown: ev => { if (ev.key === 'Enter') ev.target.blur(); }, onchange: ev => projOp({ op: 'set', name: ev.target.value }) })),
    h('div', { id: 'projstat', class: 'mnote' }),
    h('textarea', { id: 'pbrief', rows: '2', maxlength: '2000', placeholder: 'What should your editor know for every video in this project? Who it is for, what to keep, what to leave out.', text: P.brief, onchange: ev => projOp({ op: 'set', brief: ev.target.value }) }),
    cap('styles') || cap('brands') ? h('div', { class: 'prules' }, sel('style', 'Style', S.styles || [], P.style), sel('brand', 'Brand', S.brands || [], P.brand)) : null,
    h('div', { class: 'lbody' }, shelves),
    h('div', { class: 'macts' }, h('button', { type: 'button', text: 'Show the folder', title: P.show, onclick: () => api('/api/project', { op: 'reveal', id: P.id }).catch(err => toast(err.message)) }),
      h('button', { type: 'button', text: 'Add files', onclick: () => { PROJ.shelf = null; $('#pickproj').click(); } }), h('button', { type: 'button', text: 'Done', onclick: () => { closeModal(); PROJ.playing = null; } }),
      cap('queue') ? h('button', { id: 'projgo', class: 'primary', type: 'button', text: n ? `Edit ${n === 1 ? 'this video' : `these ${n} videos`}` : 'Edit the videos', onclick: () => { closeModal(); PROJ.playing = null; loadEdits(true).then(() => startAll(P.id)); } }) : null));
  $('#modal .mbox').classList.add('lib', 'proj'); $('#modal .lbody').scrollTop = top; projStat();
}
// Start all: every piece of footage that is waiting, ticked (a clip under 15 seconds starts unticked: usually a false start)
function startAll(pid) {      // a project's own Start takes only its videos, in the project's order
  const list = S.edits.filter(e => e.kind === 'new' && !working(e) && !queued(e) && (!pid || (e.proj && e.proj.id === pid))).sort((a, b) => (a.proj && b.proj && a.proj.id === b.proj.id ? a.proj.order - b.proj.order : byName(a, b)));
  if (!list.length) return toast('No footage is waiting.');
  const on = new Map(list.map(e => [e.id, !(e.clip && e.clip.dur > 0 && e.clip.dur < 15)]));
  const picked = () => list.filter(e => on.get(e.id));
  let mk = cap('makes') ? makeFor(picked()[0] || list[0]) : null;
  const ta = h('textarea', { rows: '3', placeholder: 'Optional: anything Claude should know for all of them.' });
  const go = h('button', { class: 'primary' }), seg = h('div'), hint = h('div', { class: 'mnote' });
  const draw = () => {
    const n = picked().length;
    go.textContent = n ? `Start ${n}` : 'Start'; go.disabled = !n;
    seg.innerHTML = ''; if (mk && S.makes.length > 1) seg.append(makeSeg(mk, id => { mk = id; draw(); }));
    hint.textContent = (mk ? makeOf(mk).hint + '. ' : '') + (S.canGo === false ? 'One at a time, in this order. ' + (S.canConnect ? 'The first time, you sign in to Claude once. ' : 'It opens the Claude app with the request typed in, and you press Return there. ') + 'The computer has to stay awake.' : `One at a time, in this order, on ${goModelName()}. You can close this page. The computer has to stay awake.`);
  };
  go.onclick = () => {
    askToNotify();
    const all = ta.value.trim(); return start(picked().map(e => ({ edit: e.id, make: mk, brief: [localStorage.getItem('review.brief.' + e.id) || '', all].map(x => x.trim()).filter(Boolean).join(' ') })));
  };
  const start = async items => {      // also what runs again once the page is signed in to Claude
    go.disabled = true;
    const byHand = async () => {      // one line for all of them
      const j = await api('/api/send/many', { items });
      if (mk) localStorage.setItem('review.make.' + shapeOf(picked()[0]), mk);
      items.forEach(it => localStorage.removeItem('review.brief.' + it.edit));
      await loadEdits(true); return pasteBox(j.prompt, j.n > 1 ? 'these edits' : 'the edit', j.n > 1 ? 'each video shows up here as it is finished.' : 'the first cut shows up here by itself.', () => start(items));
    };
    try {
      if (S.canGo === false) return await withClaude(() => start(items), byHand);
      let j; try { j = await api('/api/queue', { items, model: goModel() }); } catch (err) { if (!NO_CLAUDE.test(err.message)) throw err; S.canGo = false; return await withClaude(() => start(items), byHand); }
      if (mk) localStorage.setItem('review.make.' + shapeOf(picked()[0]), mk);
      items.forEach(it => localStorage.removeItem('review.brief.' + it.edit));
      closeModal(); S.goHidden = null; await loadEdits(true); setGo(j.go); setQueue(j.queue); if (S.T) renderTabs();
      toast(j.added > 1 ? `Started. ${j.added} edits, one after another.` : j.added ? 'Started.' : 'Those were already in line.');
    } catch (err) { go.disabled = false; toast(err.message); }
  };
  modal(h('div', { class: 'mt', text: pid && list[0].proj ? 'Edit the videos in ' + list[0].proj.name : 'Start all new footage' }),
    h('div', { class: 'mfiles qrows' }, list.map(e => h('label', {},
      h('input', { type: 'checkbox', checked: on.get(e.id), onchange: ev => { on.set(e.id, ev.target.checked); draw(); } }),
      h('span', { text: e.proj ? e.proj.title : e.name, title: e.proj && e.proj.heard ? e.proj.heard : e.name }), h('b', { text: clipText(e) })))),
    seg, ta, hint,
    h('div', { class: 'macts' }, h('button', { text: 'Cancel', onclick: closeModal }), go));
  draw();
}
function removeFootage(e) {
  const inbox = S.T && S.T.inbox && e.id === S.edit, go = h('button', { class: 'primary', text: 'Move to Trash' });
  go.onclick = async () => {
    go.disabled = true;
    try {
      const j = await api('/api/remove', { edit: e.id });
      closeModal(); localStorage.removeItem('review.brief.' + e.id);
      const gone = S.edit === e.id; await loadEdits(true);
      if (gone && simple()) goHome();
      else if (gone) { const nx = S.edits.find(x => x.kind === 'new') || S.edits.find(x => x.kind === 'plan') || S.edits[0]; if (nx) await openEdit(nx.id); else location.hash = ''; }
      toast(j.trash ? `${e.name} is in the Trash.` : `${e.name} was moved to ${j.where}.`);
    } catch (err) { go.disabled = false; toast(err.message); }
  };
  modal(h('div', { class: 'mt', text: 'Remove ' + e.name + '?' }),
    h('div', { class: 'mnote', text: inbox ? 'This file goes from the Inbox to the Trash. It leaves the list. You can drag it back out of the Trash.'
      : `The copy in ${(S.home || {}).show || 'your Edits folder'} goes to the Trash${e.clip ? ' (' + clipText(e) + ')' : ''}, with anything made in its folder. It leaves the list. The file you dropped in is not touched.` }),
    h('div', { class: 'macts' }, h('button', { text: 'Cancel', onclick: closeModal }), go));
}

/* ------------------------------------------------------------------ files for this edit, and the editor's questions */
// Files: a photo, a clip of b-roll, a music track or a logo is copied by the page's server into this edit's own files
// folder and waits in the tray above the note box. The next note takes the files in the tray with it, so every file
// arrives with a sentence saying what it is for, at the moment it is for. Claude reads the paths from the notes brief.
// Questions: what Claude asked when it delivered a version (a decision, or a file only the person has). An answer that
// needs a change is written in the same note box and becomes a note; "it's fine as it is" just closes the question.
const ATTACH = /\.(jpe?g|png|hei[cf]|gif|webp|tiff?|bmp|svg|pdf|psd|ai|eps|txt|md|rtf|docx|srt|vtt|ttf|otf|mp4|mov|m4v|mxf|mts|m2ts|avi|mkv|webm|wav|mp3|m4a|aac|aiff?)$/i;
let att = null;      // the copy that is running: { xhr, name, pct }
const tray = () => (cap('files') && S.R && S.R.tray) || [];
const asksOpen = () => (cap('asks') && S.R && S.R.asks ? S.R.asks.filter(a => (a.status || 'open') === 'open') : []);
const askOf = id => ((S.R && S.R.asks) || []).find(a => a.id === id) || null;
async function attachFiles(files, ask) {
  if (!cap('files')) return toast('Restart the review page to turn on files.');
  if (!S.T) return toast('Open a video first, then add files to it.');
  if (att) return toast('Files are still copying. Add more when they finish.');
  files = files.filter(f => f && f.name); if (!files.length) return;
  const bad = files.find(f => !ATTACH.test(f.name));
  if (bad) return toast(`${bad.name} is not a kind of file this page takes. It takes photos, video, sound, PDFs and documents.` + (!bad.type && !bad.name.includes('.') ? ' Drop the files themselves, not a folder.' : ''));
  const edit = S.edit, total = files.reduce((a, f) => a + f.size, 0) || 1; let done = 0;
  if (ask) S.answering = ask.id;
  att = { xhr: null, name: files[0].name, pct: 0 };
  if (S.tab !== 'notes' || S.nfilter !== 'open') { S.tab = 'notes'; S.nfilter = 'open'; renderTabs(); } else renderTabBody();
  renderTray(); renderCtx();
  try {
    for (const f of files) {
      att.name = f.name; renderTray();
      const j = await new Promise((res, rej) => {
        const x = new XMLHttpRequest(); att.xhr = x;
        x.open('PUT', `/api/attach?edit=${edit}&name=${enc(f.name)}`);
        x.setRequestHeader('X-Review', '1'); x.setRequestHeader('Content-Type', 'application/octet-stream');
        x.upload.onprogress = ev => { att.pct = Math.round((done + ev.loaded) / total * 100); renderTray(); };
        x.onload = () => { let r = {}; try { r = JSON.parse(x.responseText); } catch (e) { /* keep the plain message */ } if (x.status === 200) res(r); else rej(new Error(r.error || 'The copy failed.')); };
        x.onerror = () => rej(new Error('The copy was interrupted.')); x.onabort = () => rej(new Error('Stopped. What had already copied is still here.'));
        x.send(f);
      });
      done += f.size;
      if (S.edit === edit && j.review) S.R = { ...S.R, ...j.review };
    }
  } catch (err) { toast(err.message); }
  att = null;
  if (S.edit !== edit) return;
  renderTray(); renderCtx();
  if (tray().length) $('#note').focus();
}
function fileChip(f, onRemove) {
  const pic = f.kind === 'image' && f.url && !/\.(tiff?|svg)$/i.test(f.name);
  return h('span', { class: 'fchip' + (f.missing ? ' gone' : ''), title: f.missing ? `${f.name} is no longer where the page put it.` : `${f.name}  \u00B7  ${gb(f.size)}. Click to look at it.`,
    onclick: ev => { if (!ev.target.closest('.rm')) showFile(f); } },
    pic ? h('img', { src: f.url, alt: '', loading: 'lazy', onerror: ev => ev.target.remove() }) : h('i', { text: f.kind === 'video' ? 'video' : f.kind === 'audio' ? 'sound' : (f.name.split('.').pop() || 'file').toLowerCase() }),
    h('span', { class: 'fn', text: clip(f.name, 26) }),
    onRemove ? h('span', { class: 'rm', text: '✕', title: 'Take this file off. It goes to the Trash.', onclick: onRemove }) : null);
}
function showFile(f) {
  if (f.missing || !f.url) return toast(`${f.name} is no longer where the page put it.`);
  V.pause();
  const body = f.kind === 'image' ? h('img', { class: 'fview', src: f.url, alt: f.name }) : f.kind === 'video' ? h('video', { class: 'fview', src: f.url, controls: true, playsinline: true })
    : f.kind === 'audio' ? h('audio', { class: 'fview', src: f.url, controls: true }) : h('div', { class: 'mnote', text: 'This kind of file opens in its own app. Show in Finder takes you to it.' });
  modal(h('div', { class: 'mt', text: f.name }), body, h('div', { class: 'mnote', text: gb(f.size) }),
    h('div', { class: 'macts' }, h('button', { text: 'Show in Finder', onclick: () => api('/api/reveal', { edit: S.edit, file: f.name }).catch(e => toast(e.message)) }), h('button', { class: 'primary', text: 'Done', onclick: closeModal })));
}
function renderTray() {
  const box = $('#tray'); if (!box) return; box.innerHTML = '';
  const fs = S.T ? tray() : []; box.hidden = !fs.length && !att;
  for (const f of fs) box.append(fileChip(f, () => api('/api/attach/remove', { edit: S.edit, name: f.name }).then(r => { S.R = { ...S.R, ...r }; renderTray(); }).catch(e => toast(e.message))));
  if (att) box.append(h('span', { class: 'fchip up' }, h('span', { class: 'fn', text: `Copying ${clip(att.name, 22)}  ${att.pct}%` }), h('span', { class: 'rm', text: 'Stop', onclick: () => { if (att && att.xhr) att.xhr.abort(); } })));
  $('#note').placeholder = fs.length || att ? `Say what ${fs.length > 1 ? 'these are' : 'this is'} for. Enter saves it.` : S.answering ? 'Type your answer. Enter saves it.' : simple() ? 'Pause where something is off, then type what should change.' : 'Type a note. Enter saves it.';
}
// What the page itself measured when this note was closed (review/verify.py). Three things a person can see: it was
// measured and is fixed; it was measured and is NOT fixed (the note is back in To do); it could not be measured, so look.
function verifyLine(n) {
  const v = n.verify, out = [], cap1 = t => t ? ' ' + t[0].toUpperCase() + t.slice(1) + (/[.!?]$/.test(t) ? '' : '.') : '';
  if (n.restored) out.push(h('div', { class: 'vf look', text: 'Your editor changed or removed this note. It has been put back as you wrote it.' }));
  if (n.stuck) out.push(h('div', { class: 'vf bad', text: 'Your editor tried twice and this is still not fixed. Say what you would accept, or fix it by hand.' }));
  if (!v) return out.length ? out : null;
  const ver = v.to ? ' (' + (String(v.to).match(/-(v\d+)$/) || [, v.to])[1] + ')' : '';
  if (v.status === 'fixed') out.push(h('div', { class: 'vf ok', title: 'The page measured this moment before and after', text: 'Checked: fixed' + ver + '.' + cap1(v.why) }));
  else if (v.status === 'not_fixed') out.push(h('div', { class: 'vf bad', title: 'The page measured the new version itself', text: 'Checked: not fixed' + ver + '.' + cap1(v.why) }));
  else if (v.status === 'unchecked') out.push(h('div', { class: 'vf look', title: 'Nothing could be measured, so this one needs your eyes or ears', text: (n.accepted ? 'Not checked by the page' : 'Not checked: yours to look at') + ver + '.' + cap1(v.why) + (v.unmeasured ? ' Your editor says: ' + v.unmeasured : '') }));
  if (v.also) out.push(h('div', { class: 'vf look', title: 'A fault the page measured at this moment. It is not what this note asks for, so the note is not held up by it.', text: 'Also measured at this moment:' + cap1(v.also) }));
  // the person's own answer for a note the page could not check. It stays out of another editing run until they say Not fixed.
  if (n.status === 'done' && n.pending && !n.accepted) out.push(h('div', { class: 'vfacts' },
    h('button', { text: "It's fixed", title: 'You have looked or listened and it is fine', onclick: () => noteOp({ op: 'accept', id: n.id }) }),
    h('button', { class: 'quiet', text: 'Not fixed', title: 'Puts it back in the list for your editor', onclick: () => noteOp({ op: 'status', id: n.id, status: 'open' }) })));
  return out.length ? out : null;
}
function askRow(a) {
  const st = a.status || 'open', file = a.kind === 'file', e = curEdit(), vs = e ? e.versions : [], timed = a.t != null && vs.some(v => v.stem === a.v), opts = a.options || [];
  const row = h('div', { class: 'ask' + (S.answering === a.id ? ' cur' : '') + (st !== 'open' ? ' done' : ''), data: { id: a.id } },
    h('div', { class: 'hd' }, h('span', { class: 'kind', title: 'Click to fold this question', text: file ? 'Needs a file from you' : a.kind === 'preference' ? 'Your editor suggests remembering this' : 'Question', onclick: () => { S.askOpen = S.askOpen === a.id || S.askOpen === undefined ? null : S.askOpen; if (S.answering === a.id) S.answering = null; renderCtx(); renderTray(); renderTabBody(); } }),
      timed ? h('span', { class: 't', title: hereTitle(a), text: hereLabel(a), onclick: () => goHere(a) }) : null,
      timed ? lk('\u25B6 Play', `Play from ${lead()} seconds before it, in the version you are watching`, () => playSpot(S.stem, a.v, a.t)) : null),
    h('div', { class: 'tx', text: a.text }));
  const pick = () => { S.answering = a.id; renderCtx(); renderTray(); renderTabBody(); };
  if (st === 'open') row.append(h('div', { class: 'acts' },
    opts.map(o => h('button', { text: o, title: a.kind === 'preference' ? (o === a.keep ? 'It stays in this video only.' : 'Saves it to your preferences. Your editor follows it in every future video.') : o === a.keep ? 'This is how it is now. Nothing changes.' : 'Answers with this. Go then makes the change.', onclick: () => pickOption(a, o) })),
    file ? h('button', { text: 'Add the file', title: 'Choose it, or drag it onto this box', onclick: () => { pick(); $('#pickfiles').click(); } }) : null,
    a.kind === 'preference' ? null : h('button', { class: opts.length || file ? 'quiet' : '', text: file ? 'Answer in words' : opts.length ? 'Something else' : 'Answer', title: 'Type your answer in the box below', onclick: () => { pick(); $('#note').focus(); } }),
    a.keep ? null : h('button', { class: 'quiet', text: file ? "I don't have this" : "It's fine as it is", title: file ? 'Your editor goes on without it' : 'Nothing changes', onclick: () => askOp(a, file ? 'skip' : 'keep') })));
  else {
    const n = st === 'answered' ? S.R.notes.find(x => x.id === a.note) : null;
    row.append(h('div', { class: 'ans' }, st === 'answered' ? 'You answered: ' + (n ? clip(n.text, 140) : '(that note was removed)') : st === 'kept' ? 'You said: ' + (a.answer || "it's fine as it is") : st === 'remembered' ? 'Saved to your preferences.' : "You said you don't have this.",
      st === 'answered' ? (n ? lk('See the note', '', () => showNote(n)) : null) : lk('Undo', 'Open the question again', () => askOp(a, 'reopen'))));
  }
  return row;
}
async function askOp(a, op, answer) {
  try { S.R = { ...S.R, ...(await api('/api/ask', { edit: S.edit, id: a.id, op, answer })) }; } catch (err) { return toast(err.message); }
  if (S.answering === a.id) S.answering = null;
  S.askOpen = undefined;
  syncEdit(); renderTabs(); renderCtx(); renderTray();
}
function pickOption(a, o) {
  if (a.keep && o === a.keep) return askOp(a, 'keep', o);
  if (a.kind === 'preference') return askOp(a, 'remember', o);     // the page saves it to the person's preferences; nothing goes to the editor
  // any other answer is a change to make: it becomes a note at the moment the question is about
  const there = a.t != null && a.v && curEdit().versions.some(v => v.stem === a.v);
  if (S.answering === a.id) S.answering = null;
  S.askOpen = undefined;
  return noteOp({ op: 'add', v: there ? a.v : S.stem, t: there ? a.t : +(V.currentTime || 0).toFixed(3), text: o, ask: a.id }).then(() => { renderCtx(); renderTray(); });
}
$('#addfiles').onclick = () => $('#pickfiles').click();
// the things used once in a while sit behind one button beside the note box, so the row above it stays quiet
function moreMenu(btn) {
  if (closeMenu()) return;
  const r = btn.getBoundingClientRect(), items = [];
  if (cap('files')) items.push(['Add files', 'Photos, b-roll, music or a logo for this video', () => $('#pickfiles').click()]);
  if (cap('pins')) items.push([S.pin ? 'Move the spot' : 'Point at a spot', 'Then click the exact place on the picture you mean', () => $('#pinbtn').click()]);
  if (cap('styles') && S.T && S.styles.length) items.push([`Style: ${styleName(styleFor(curEdit())) || 'none picked'}`, 'How this kind of video is made: shape, captions, fonts, music', () => sheetMenu(btn, 'style')]);
  if (cap('brands') && S.T && S.brands.length > 1) items.push([`Brand: ${brandName(S.R && S.R.brand) || 'none picked'}`, 'Which brand sheet this video follows', () => brandMenu(btn)]);
  if (cap('library')) items.push(['Open the library', 'Music, b-roll, photos and logos you use on more than one video', openLibrary]);
  if (!simple() && S.T) items.push(['Copy the notes for Claude', `One line to paste into a Claude chat, instead of pressing ${S.T.footage ? 'Start' : 'Go'}`, sendNotes]);
  if (!items.length) return toast('Nothing more to add here.');
  const m = h('div', { class: 'menu' }, items.map(([t, note, fn]) => h('div', { class: 'mi', onclick: () => { closeMenu(); fn(); } }, h('span', { class: 'ck' }), h('span', { text: t }), h('span', { class: 'mnote', text: note }))));
  document.body.append(m);
  m.style.left = Math.max(8, Math.round(r.right - m.offsetWidth)) + 'px'; m.style.top = Math.max(8, Math.round(r.top - m.offsetHeight - 4)) + 'px';      // it opens upward: the button sits at the foot of the panel
  addEventListener('mousedown', menuAway, true);
}
$('#morebtn').onclick = ev => moreMenu(ev.currentTarget);
$('#picklook').onchange = ev => { const x = ev.target.files[0]; ev.target.value = ''; if (x) receiveLook(x); };
$('#pickproj').onchange = ev => { const fs = [...ev.target.files]; ev.target.value = ''; if (PROJ.data) projAdd(PROJ.data.id, fs, PROJ.shelf); };
$('#pickfiles').onchange = ev => { const fs = [...ev.target.files]; ev.target.value = ''; attachFiles(fs, S.answering ? askOf(S.answering) : null); };

/* ------------------------------------------------------------------ the library */
// Music, b-roll, photos, logos and brand papers that belong to no single video: one folder the editor looks in first on
// every edit. The box lists each shelf. While it is open, files dropped anywhere on the page go to the shelf under the
// pointer, or else to the shelf their kind belongs on. Each file can carry one line saying what it is or when to use it.
const LIB = { data: null, up: null, peek: null, shelf: null, tab: 'files', bid: '', sid: '', form: null, dirty: false, confirm: false, said: '', held: null };
const libOpen = () => !!$('#modal .mbox.lib');
async function openLibrary() {
  if (!cap('library')) return toast('Restart the review page to turn on the library.');
  try { LIB.data = await api('/api/library'); } catch (err) { return toast(err.message); }
  MV.open = null; MV.find = ''; MV.hits = null; if (LIB.data.learn && (MV.busy(LIB.data.learn) || LIB.data.learn.state === 'handed')) pollLearn();
  LIB.peek = null; LIB.confirm = false; if (!LIB.dirty) { LIB.form = null; LIB.said = ''; }
  S.styles = (LIB.data.styles || []).map(x => ({ id: x.id, name: x.name, shape: x.shape, brand: x.brand }));
  const d = LIB.data.draft; if (d && d.state === 'running') pollDraft(); else if (d) draftDone(d);
  drawLibrary();
}
function libZone(ev) {      // the shelf under the pointer while files are dragged over the box
  const el = document.elementFromPoint(ev.clientX, ev.clientY), s = el && el.closest ? el.closest('.lshelf') : null;
  $$('.lshelf.hot').forEach(x => { if (x !== s) x.classList.remove('hot'); });
  if (s) s.classList.add('hot');
  return s ? s.dataset.shelf : null;
}
function libRow(s, f) {
  const key = s.id + '/' + f.name, pic = f.kind === 'image' && !/\.(tiff?|svg|psd|ai|eps)$/i.test(f.name), open = LIB.peek === key;
  const op = (body, said) => api('/api/library', { shelf: s.id, name: f.name, ...body }).then(j => { LIB.data = j; drawLibrary(); if (said) toast(said); }).catch(err => toast(err.message));
  const peek = () => { LIB.peek = open ? null : key; drawLibrary(); };
  const can = f.kind === 'image' ? pic : f.kind === 'video' || f.kind === 'audio';
  const face = pic ? h('img', { src: f.url, alt: '', loading: 'lazy', onerror: ev => ev.target.replaceWith(document.createTextNode('photo')) })
    : f.kind === 'video' ? 'video' : f.kind === 'audio' ? 'sound' : (f.name.split('.').pop() || 'file').toLowerCase();
  return [h('div', { class: 'lrow' },
    h('span', { class: 'lth' + (can ? ' can' : ''), title: can ? (open ? 'Close it' : f.kind === 'image' ? 'Look at it' : 'Play it') : 'This kind of file opens in its own app.', onclick: can ? peek : null }, face),
    h('span', { class: 'lfn', title: f.name }, h('span', { text: f.name }), h('i', { text: f.size < 1e6 ? Math.max(1, Math.round(f.size / 1e3)) + ' KB' : gb(f.size) })),
    h('input', { class: 'lnote', type: 'text', value: f.note || '', placeholder: 'What it is, or when to use it', spellcheck: 'false', autocomplete: 'off', maxlength: '300', data: { key },
      onkeydown: ev => { if (ev.key === 'Enter') ev.target.blur(); }, onchange: ev => op({ op: 'note', text: ev.target.value }) }),
    h('span', { class: 'lrm', text: '✕', title: 'Take this out of the library. It goes to the Trash.', onclick: () => op({ op: 'remove' }, `${clip(f.name, 40)} is in the Trash.`) })),
  open ? h('div', { class: 'lpeek' }, f.kind === 'image' ? h('img', { src: f.url, alt: f.name }) : f.kind === 'video' ? h('video', { src: f.url, controls: true, playsinline: true, autoplay: true }) : h('audio', { src: f.url, controls: true, autoplay: true })) : null];
}
function libStat() {
  const el = $('#libstat'); if (!el) return;
  el.hidden = !LIB.up; el.innerHTML = '';
  if (LIB.up) el.append(`Copying ${clip(LIB.up.name, 40)}  ${LIB.up.pct}%  `, lk('Stop', 'Stop copying. What has already copied stays.', () => { if (LIB.up && LIB.up.xhr) LIB.up.xhr.abort(); }));
}
function libFilesBody(L) {
  const shelves = L.shelves.map(s => { const n = s.files.length + s.more; return h('div', { class: 'lshelf', data: { shelf: s.id } },
    h('div', { class: 'lhead' }, h('span', { class: 'ln', text: s.name }), h('span', { class: 'lc', text: n ? String(n) : '' }), h('span', { class: 'lhint', text: s.hint }),
      h('button', { type: 'button', text: 'Add', title: `Choose files to add to ${s.name}`, onclick: () => { LIB.shelf = s.id; $('#picklib').click(); } })),
    s.files.length ? s.files.map(f => libRow(s, f)) : h('div', { class: 'lempty', text: 'Nothing here yet.' }),
    s.more ? h('div', { class: 'lempty', text: `and ${s.more} more in the folder` }) : null); });
  return [h('div', { class: 'mnote' + (L.ok ? '' : ' bad'), text: L.ok ? `Things you use on more than one video. ${Ed()} looks here before making music, finding b-roll or asking you for a photo or a logo. Drop files anywhere on this page to add them.`
      : `The library's folder cannot be reached right now: ${L.show}. Is its drive connected?` }),
    h('div', { class: 'lbody' }, shelves),
    h('div', { id: 'libstat', class: 'mnote', hidden: true }),
    h('div', { class: 'macts' }, h('button', { type: 'button', text: 'Show the folder', title: L.show, onclick: () => api('/api/library', { op: 'reveal' }).catch(err => toast(err.message)) }),
      h('button', { class: 'primary', type: 'button', text: 'Done', onclick: closeModal }))];
}
function drawLibrary() {
  const L = LIB.data; if (!L) return;
  const tab = LIB.tab === 'brand' && cap('brands') ? 'brand' : LIB.tab === 'style' && cap('styles') ? 'style' : LIB.tab === 'moves' && cap('moves') ? 'moves' : 'files', brand = tab === 'brand';
  const was = $('#modal .lbody'), top = was && was.dataset.tab === tab ? was.scrollTop : 0, a = document.activeElement;
  const typing = a && a.classList && a.classList.contains('lnote') ? { key: a.dataset.key, value: a.value, at: a.selectionStart } : null;
  V.pause();
  const names = [['files', 'Files'], ['brand', 'Brand sheet']].concat(cap('styles') ? [['style', 'Styles']] : [], cap('moves') ? [['moves', 'Moves']] : []);
  const tabs = cap('brands') ? h('div', { class: 'seg ltabs' }, names.map(([id, t]) =>
    h('button', { type: 'button', class: tab === id ? 'on' : '', text: t, onclick: () => {
      if (id === tab) return;
      if (LIB.dirty) return toast('Save or undo your changes first.');
      LIB.tab = id; LIB.form = null; LIB.confirm = false; LIB.said = '';
      if (id === 'brand' && LIB.held) { const d = LIB.held; LIB.held = null; return draftDone(d); }
      drawLibrary();
    } }))) : null;
  modal(h('div', { class: 'lib-head' }, h('div', { class: 'mt', text: 'Library' }), tabs), brand ? libBrandBody(L) : tab === 'style' ? libStyleBody(L) : tab === 'moves' ? libMovesBody(L) : libFilesBody(L));
  $('#modal .mbox').classList.add('lib'); const lb = $('#modal .lbody'); lb.dataset.tab = tab; lb.scrollTop = top; libStat(); brandStat(); if (tab === 'moves') movesShown();
  if (typing) { const el = $$('#modal .lnote').find(x => x.dataset.key === typing.key); if (el) { el.value = typing.value; el.focus(); try { el.setSelectionRange(typing.at, typing.at); } catch (err) { /* nothing to restore */ } } }
}

/* ------------------------------------------------------------------ brand sheets */
// One short sheet per brand: its colors and fonts and what each is for, how the logo is used, how on-screen words
// should read, and anything the editor must always or never do. The form holds a working copy; nothing is kept until
// Save. With one brand the editor follows it on every video; with several, a video follows the one picked for it (More,
// or the Start box). "Fill it in from my files" has Claude read the Brand and Logos shelves and put a draft in the form.
const blankBrand = () => ({ id: '', name: '', colors: [], fonts: [], logo: '', words: '', rules: '' });
const brandsNow = () => (LIB.data && LIB.data.brands) || [];
const brandName = id => ((S.brands || []).find(b => b.id === id) || { name: '' }).name;
function brandForm() {      // the working copy on screen: the saved sheet until something is typed
  if (!LIB.form) { const b = brandsNow().find(x => x.id === LIB.bid) || brandsNow()[0]; LIB.bid = b ? b.id : ''; LIB.form = JSON.parse(JSON.stringify(b || blankBrand())); LIB.dirty = false; }
  return LIB.form;
}
function brandTouched() { LIB.dirty = true; LIB.said = ''; brandStat(); }
function brandStat() {
  const sv = $('#bsave'); if (!sv) return;
  sv.disabled = !LIB.dirty; $('#bundo').hidden = !LIB.dirty; $('#bstate').textContent = LIB.said || (LIB.dirty ? 'Not saved yet.' : '');
  $('#bdone').classList.toggle('primary', !LIB.dirty); sv.classList.toggle('primary', !!LIB.dirty);
}
function syncBrands() { S.brands = brandsNow().map(b => ({ id: b.id, name: b.name })); if (S.T) renderTabBody(); }
function showBrand(id, fresh) {
  if (LIB.dirty) return toast('Save or undo your changes first.');
  LIB.bid = fresh ? '' : id; LIB.form = fresh ? blankBrand() : null; LIB.confirm = false; LIB.said = ''; drawLibrary();
  if (fresh) { const el = $('#bname'); if (el) el.focus(); }
}
async function saveBrand() {
  const f = brandForm(); if (!f.name.trim()) { const el = $('#bname'); if (el) el.focus(); return toast('Give the brand a name first.'); }
  try {
    const j = await api('/api/brand', { op: 'save', brand: f });
    LIB.data = j; LIB.bid = j.saved; LIB.form = null; LIB.dirty = false; LIB.said = 'Saved.'; syncBrands(); drawLibrary();
  } catch (err) { toast(err.message); }
}
async function removeBrand() {
  try { LIB.data = await api('/api/brand', { op: 'remove', id: LIB.bid }); LIB.bid = ''; LIB.form = null; LIB.dirty = false; LIB.confirm = false; syncBrands(); drawLibrary(); toast('Removed.'); }
  catch (err) { toast(err.message); }
}
const draftText = d => `Reading your brand files  ·  ${tc(d.elapsed || 0, 0)}`;
let draftT = null;
async function startDraft() {
  const f = brandForm();
  try { const j = await api('/api/brand', { op: 'draft', id: f.id, name: f.name }); LIB.data.draft = j.draft; pollDraft(); drawLibrary(); } catch (err) { toast(err.message); }
}
function pollDraft() {
  clearInterval(draftT);
  draftT = setInterval(async () => {
    let j; try { j = await api('/api/brand/draft'); } catch (err) { return; }
    const d = j.draft; if (LIB.data) LIB.data.draft = d;
    if (d && d.state === 'running') { const el = $('#bdraft .bdt'); if (el) el.textContent = draftText(d); return; }
    clearInterval(draftT); draftT = null; if (d) draftDone(d);
  }, 3000);
}
function draftDone(d) {
  api('/api/brand', { op: 'draft_clear' }).catch(() => {}); if (LIB.data) LIB.data.draft = null;
  if (d.state === 'done' && d.draft && LIB.dirty && LIB.tab === 'style') { LIB.held = d; return toast('Your brand sheet is filled in. Save this style, then open the Brand sheet tab to check it.'); }
  if (d.state === 'done' && d.draft) {
    LIB.bid = d.brand || ''; LIB.form = { ...blankBrand(), ...d.draft, id: d.brand || '' }; LIB.dirty = true; LIB.tab = 'brand'; LIB.confirm = false;
    LIB.said = 'Filled in from your files. Check it, fix what is wrong, then save.';
    if (libOpen()) drawLibrary(); else toast('Your brand sheet is filled in and waiting for you to check it. Open the library.');
  } else { toast(d.state === 'stopped' ? 'Stopped. Nothing was changed.' : d.error || 'Reading your files did not finish.'); if (libOpen()) drawLibrary(); }
}
function libBrandBody(L) {
  const bs = brandsNow(), f = brandForm(), d = L.draft && L.draft.state === 'running' ? L.draft : null;
  const row = (label, ...kids) => h('div', { class: 'brow' }, h('span', { class: 'bl', text: label }), h('div', { class: 'bf' }, kids));
  const inp = (obj, k, ph, cls, id) => h('input', { id, class: cls || '', type: 'text', value: obj[k] || '', placeholder: ph, spellcheck: 'false', autocomplete: 'off', oninput: ev => { obj[k] = ev.target.value; brandTouched(); } });
  const area = (k, ph) => h('textarea', { rows: '2', placeholder: ph, oninput: ev => { f[k] = ev.target.value; brandTouched(); } }, f[k] || '');
  const rm = (list, i) => h('span', { class: 'lrm', text: '✕', title: 'Take this line off', onclick: () => { list.splice(i, 1); brandTouched(); drawLibrary(); } });
  const add = (list, item, text, cls) => lk(text, '', () => { list.push(item); brandTouched(); drawLibrary(); const els = $$('#modal .' + cls); if (els.length) els[els.length - 1].focus(); });
  const color = (c, i) => {
    const sw = h('span', { class: 'bsw' }), paint = () => { const v = (c.hex || '').trim(), ok = /^#?([0-9a-f]{3}|[0-9a-f]{6})$/i.test(v); sw.style.background = ok ? (v[0] === '#' ? v : '#' + v) : 'none'; sw.classList.toggle('none', !ok); };
    paint();
    return h('div', { class: 'bline' }, sw, h('input', { class: 'bhex', type: 'text', value: c.hex || '', placeholder: '#F15B46', spellcheck: 'false', autocomplete: 'off', oninput: ev => { c.hex = ev.target.value; paint(); brandTouched(); } }),
      inp(c, 'use', 'What it is for: background, accent, text'), rm(f.colors, i));
  };
  const font = (x, i) => h('div', { class: 'bline' }, inp(x, 'name', 'Font name', 'bfont'), inp(x, 'use', 'What it is for: headlines, captions, handwriting'), rm(f.fonts, i));
  const many = bs.length > 1 || (bs.length === 1 && !f.id);
  return [
    h('div', { class: 'mnote', text: bs.length > 1 ? `What is always true of each brand. ${Ed()} follows a sheet on every video you pick that brand for: open the video, press More, then Brand.`
      : `What is always true of your brand: colors, fonts, the logo, how the words should read. ${Ed()} follows it on every video.` }),
    h('div', { class: 'lbody bform' },
      bs.length ? h('div', { class: 'bpickrow' }, h('div', { class: 'seg' }, bs.map(b => h('button', { type: 'button', class: b.id === f.id ? 'on' : '', text: clip(b.name, 22), onclick: () => showBrand(b.id) })),
        !f.id ? h('button', { type: 'button', class: 'on', text: 'New brand' }) : null), f.id ? lk('Add another brand', 'A second sheet, for another business or channel', () => showBrand('', true)) : null) : null,
      row('Name', inp(f, 'name', many ? 'This brand’s name' : 'Your brand’s name', '', 'bname')),
      L.can_draft ? row('', h('div', { id: 'bdraft', class: 'bdraft' }, d
        ? [h('span', { class: 'bdt run', text: draftText(d) }), lk('Stop', 'Stop reading. Nothing is changed.', () => api('/api/brand', { op: 'draft_stop' }).catch(err => toast(err.message)))]
        : [h('button', { type: 'button', text: 'Fill it in from my files', title: 'Reads what is on your Brand and Logos shelves and fills in this sheet for you to check', onclick: startDraft }),
          h('span', { class: 'bdt', text: `${Ed()} reads your Brand and Logos shelves and fills this in. Nothing is saved until you press Save.` })])) : null,
      row('Colors', f.colors.map(color), add(f.colors, { hex: '', use: '' }, 'Add a color', 'bhex')),
      row('Fonts', f.fonts.map(font), add(f.fonts, { name: '', use: '' }, 'Add a font', 'bfont')),
      row('Logo', area('logo', 'Where the logo goes and which file to use. For example: white logo, bottom right, on the end card only.')),
      row('Wording', area('words', 'How captions and on-screen words should read, and words to avoid.')),
      row('Other rules', area('rules', `Anything ${ed()} should always or never do for this brand.`)),
      f.id ? h('div', { class: 'brow' }, h('span', { class: 'bl' }), h('div', { class: 'bf bend' }, LIB.confirm
        ? [h('span', { text: `Remove ${clip(f.name, 30)}? Videos set to it go back to no brand.` }), h('button', { type: 'button', text: 'Remove', onclick: removeBrand }), h('button', { type: 'button', text: 'Keep', onclick: () => { LIB.confirm = false; drawLibrary(); } })]
        : lk('Remove this brand', 'Takes this sheet out of the library', () => { LIB.confirm = true; drawLibrary(); }))) : null),
    h('div', { class: 'macts' }, h('span', { id: 'bstate', class: 'bstate' }),
      h('button', { id: 'bundo', type: 'button', text: 'Undo changes', hidden: true, onclick: () => { LIB.form = f.id ? null : blankBrand(); LIB.dirty = false; LIB.said = ''; drawLibrary(); } }),
      h('button', { id: 'bsave', type: 'button', text: 'Save', onclick: saveBrand }),
      h('button', { id: 'bdone', type: 'button', text: 'Done', onclick: () => { if (LIB.dirty) return toast('Save or undo your changes first.'); closeModal(); } }))];
}
function sheetMenu(btn, kind) {      // which brand sheet, or which style, the video on screen follows
  closeMenu();
  const style = kind === 'style', list = style ? S.styles : S.brands, r = btn.getBoundingClientRect(), cur = (S.R && S.R[kind]) || '', edit = S.edit, e = curEdit(), foot = !!(S.T && S.T.footage);
  const pick = id => api(style ? '/api/style' : '/api/brand', { op: 'pick', edit, id }).then(j => {
    if (style && foot && e) localStorage.setItem('review.style.' + shapeOf(e), id);      // new footage of this shape starts in the same style next time
    if (S.edit !== edit) return;
    S.R = { ...S.R, ...j }; renderTabBody();
    const name = (list.find(x => x.id === id) || { name: '' }).name;
    toast(id ? `This video follows ${name}.` + (style && j.brand && j.brand !== cur0 ? ` Its brand is ${brandName(j.brand)}.` : '') : style ? 'No style is picked for this video.' : 'No brand is picked for this video.');
  }).catch(err => toast(err.message));
  const cur0 = (S.R && S.R.brand) || '';
  const m = h('div', { class: 'menu' }, h('div', { class: 'mh', text: style ? 'Make this video in the style' : 'This video is for' }),
    [...list, { id: '', name: style ? 'No style' : 'No brand' }].map(x => h('div', { class: 'mi' + (x.id === cur ? ' on' : ''), onclick: () => { closeMenu(); pick(x.id); } },
      h('span', { class: 'ck', text: x.id === cur ? '✓' : '' }), h('span', { text: x.name }),
      x.id ? (style && x.brand && brandName(x.brand) ? h('span', { class: 'mnote', text: brandName(x.brand) }) : null) : h('span', { class: 'mnote', text: style ? 'Follow no style' : 'Keep the look it has; follow no sheet' }))));
  document.body.append(m);
  m.style.left = Math.max(8, Math.min(Math.round(r.left), innerWidth - m.offsetWidth - 8)) + 'px';
  m.style.top = (r.bottom + m.offsetHeight + 8 > innerHeight ? Math.max(8, Math.round(r.top - m.offsetHeight - 4)) : Math.round(r.bottom + 4)) + 'px';
  addEventListener('mousedown', menuAway, true);
}
const brandMenu = btn => sheetMenu(btn, 'brand');
const styleName = id => ((S.styles || []).find(x => x.id === id) || { name: '' }).name;
// New footage with no style picked starts in the style last picked for footage of its shape; '' was an explicit "No style".
function styleFor(e) {
  if (S.R && S.R.style) return S.R.style;
  if (!e || e.kind !== 'new') return '';
  const id = localStorage.getItem('review.style.' + shapeOf(e)) || '';
  return S.styles.some(x => x.id === id) ? id : '';
}

/* ------------------------------------------------------------------ styles */
// A style is a named recipe for one place a video goes: its shape, how the captions look, the fonts it may and may never
// use, its music, and any other rules. The brand sheet says what is true everywhere; a style says which of it this
// kind of video uses. The form shares the brand sheet's working copy and Save / Undo row (one of the two is open at a time).
const blankStyle = () => ({ id: '', name: '', brand: '', shape: '', fonts_only: [], fonts_never: [], length: '', captions: '', music: '', rules: '', look: '', own: {} });
const stylesNow = () => (LIB.data && LIB.data.styles) || [];
function styleForm() {
  if (!LIB.form) { const st = stylesNow().find(x => x.id === LIB.sid) || stylesNow()[0]; LIB.sid = st ? st.id : ''; LIB.form = JSON.parse(JSON.stringify(st || blankStyle())); LIB.dirty = false; }
  return LIB.form;
}
function syncStyles() { S.styles = stylesNow().map(x => ({ id: x.id, name: x.name, shape: x.shape, brand: x.brand })); if (S.T) renderTabBody(); }
function showStyle(id, fresh) {
  if (LIB.dirty) return toast('Save or undo your changes first.');
  LIB.sid = fresh ? '' : id; LIB.form = fresh ? blankStyle() : null; LIB.confirm = false; LIB.said = ''; drawLibrary();
  if (fresh) { const el = $('#bname'); if (el) el.focus(); }
}
async function saveStyle() {
  const f = styleForm(); if (!f.name.trim()) { const el = $('#bname'); if (el) el.focus(); return toast('Give the style a name first.'); }
  try {
    const j = await api('/api/style', { op: 'save', style: f });
    LIB.data = j; LIB.sid = j.saved; LIB.form = null; LIB.dirty = false; LIB.said = 'Saved.'; syncStyles(); drawLibrary();
  } catch (err) { toast(err.message); }
}
async function removeStyle() {
  try { LIB.data = await api('/api/style', { op: 'remove', id: LIB.sid }); LIB.sid = ''; LIB.form = null; LIB.dirty = false; LIB.confirm = false; syncStyles(); drawLibrary(); toast('Removed.'); }
  catch (err) { toast(err.message); }
}
const PAPERS = { kraft: 'Brown paper', 'legal-pad': 'Yellow legal pad', 'black-grid': 'Black grid', 'blue-graph': 'Blue graph paper' };
async function receiveLook(file) {
  if (LIB.dirty) return toast('Save or undo your changes first.');
  let j; try { if (file.size > 200000) throw 0; j = JSON.parse(await file.text()); } catch (e) { return toast('That file is not a look made by this page.'); }
  try { const r = await api('/api/style', { op: 'receive', file: j }); LIB.data = r; LIB.sid = r.saved; LIB.form = null; LIB.said = 'Added.'; syncStyles(); drawLibrary(); } catch (err) { toast(err.message); }
}
function libStyleBody(L) {
  const ss = stylesNow(), bs = brandsNow(), f = styleForm();
  const row = (label, ...kids) => h('div', { class: 'brow' }, h('span', { class: 'bl', text: label }), h('div', { class: 'bf' }, kids));
  const inp = (k, ph, id) => h('input', { id, type: 'text', value: f[k] || '', placeholder: ph, spellcheck: 'false', autocomplete: 'off', oninput: ev => { f[k] = ev.target.value; brandTouched(); } });
  const list = (k, ph) => h('input', { type: 'text', value: (f[k] || []).join(', '), placeholder: ph, spellcheck: 'false', autocomplete: 'off',
    oninput: ev => { f[k] = ev.target.value.split(/[,;]+/).map(x => x.trim()).filter(Boolean); brandTouched(); } });
  const area = (k, ph) => h('textarea', { rows: '2', placeholder: ph, oninput: ev => { f[k] = ev.target.value; brandTouched(); } }, f[k] || '');
  const seg = (k, opts) => h('div', { class: 'seg' }, opts.map(([v, t]) => h('button', { type: 'button', class: (f[k] || '') === v ? 'on' : '', text: t, onclick: () => { if ((f[k] || '') === v) return; f[k] = v; brandTouched(); drawLibrary(); } })));
  const looks = L.looks || [], lk0 = looks.find(x => x.id === f.look) || null; f.own = f.own || {};
  const shelf = id => ((L.shelves || []).find(x => x.id === id) || { files: [] }).files, own = (label, kid) => h('label', {}, h('span', { text: label }), kid);
  const pick = (k, opts) => h('select', { class: 'psel', onchange: ev => { f.own[k] = ev.target.value; brandTouched(); } }, opts.map(([v, t]) => h('option', { value: v, text: t, selected: (f.own[k] || '') === v })));
  const face = (k, was) => h('input', { type: 'text', list: 'lookfaces', value: f.own[k] || '', placeholder: was, spellcheck: 'false', autocomplete: 'off', oninput: ev => { f.own[k] = ev.target.value; brandTouched(); } });
  const files = shelf('brand').filter(x => x.path && /\.(ttf|otf)$/i.test(x.name));
  const fonts = f.brand ? ((bs.find(b => b.id === f.brand) || { fonts: [] }).fonts || []).map(x => x.name) : [...new Set(bs.flatMap(b => (b.fonts || []).map(x => x.name)))];
  return [
    h('div', { class: 'mnote', text: `A style is how one kind of video is made: an Instagram reel, a YouTube video, a course lesson. ${Ed()} follows it on every video you pick it for: open the video, press More, then Style.` }),
    h('div', { class: 'lbody bform' },
      ss.length ? h('div', { class: 'bpickrow' }, h('div', { class: 'seg' }, ss.map(x => h('button', { type: 'button', class: x.id === f.id ? 'on' : '', text: clip(x.name, 22), onclick: () => showStyle(x.id) })),
        !f.id ? h('button', { type: 'button', class: 'on', text: 'New style' }) : null), f.id ? lk('Add another style', 'One more kind of video', () => showStyle('', true)) : null) : null,
      row('Name', inp('name', 'For example: Instagram reel', 'bname')),
      looks.length ? row('Look', h('div', { class: 'looks' }, looks.map(x => h('button', { type: 'button', class: 'look' + (f.look === x.id ? ' on' : ''), title: `${x.about}\nGood for: ${x.good_for}`, onclick: () => { f.look = f.look === x.id ? '' : x.id; f.own = {}; if (f.look && !f.name.trim()) f.name = 'My ' + x.name.toLowerCase(); brandTouched(); drawLibrary(); } },
        x.pic ? h('img', { src: x.pic, alt: '' }) : null, h('b', { text: x.name }), h('span', { text: x.about })))),
        lk0 ? h('div', { class: 'lookown' }, own('Your color', h('span', { class: 'lcol' }, h('input', { type: 'color', value: f.own.accent || lk0.accent, oninput: ev => { f.own.accent = ev.target.value.toUpperCase(); brandTouched(); ev.target.nextSibling.textContent = f.own.accent; } }), h('i', { text: f.own.accent || lk0.accent }))),
          own('Paper', pick('paper', [['', PAPERS[lk0.paper] ? 'As it comes: ' + PAPERS[lk0.paper] : 'As it comes: solid color'], ...Object.entries(PAPERS).filter(([k]) => k !== lk0.paper)])),
          own('Title font', face('title_font', lk0.title_font)), own('Handwriting', face('hand_font', lk0.hand_font)),
          own('Name on the cards', h('input', { type: 'text', value: f.own.course || '', placeholder: 'Your course or show', maxlength: '80', spellcheck: 'false', oninput: ev => { f.own.course = ev.target.value; brandTouched(); } })),
          own('Photo of you', pick('photo', [['', 'None'], ...shelf('photos').filter(x => x.path).map(x => [x.path, clip(x.name, 34)])]))) : h('div', { class: 'bdt', text: 'Pick one to start from, then make it yours. Or leave it and describe your own below.' })) : null,
      bs.length > 1 ? row('Brand', seg('brand', [['', 'Any brand'], ...bs.map(b => [b.id, clip(b.name, 18)])])) : null,
      row('Shape', seg('shape', [['', 'As filmed'], ['tall', 'Tall 9:16'], ['wide', 'Wide 16:9'], ['square', 'Square']])),
      row('Length', inp('length', 'For example: under 60 seconds. Leave empty for no rule.')),
      row('Captions', area('captions', 'How the words on screen look and where they sit. For example: handwritten font, yellow, at the bottom. Or: none burned in.')),
      row('Fonts', h('div', { class: 'bline2' }, h('span', { text: 'Use only' }), list('fonts_only', 'Font names, with commas. Empty means any font on the brand sheet.')),
        h('div', { class: 'bline2' }, h('span', { text: 'Never use' }), list('fonts_never', 'Font names, with commas')),
        fonts.length ? h('div', { class: 'bdt', text: 'On the brand sheet: ' + fonts.join(', ') + '.' }) : null),
      row('Music', inp('music', 'For example: none. Or: a quiet bed from the Music shelf.')),
      row('Other rules', area('rules', `Anything else ${ed()} should always or never do in this kind of video: pace, graphics, sound effects, how it opens and ends.`)),
      f.id ? h('div', { class: 'brow' }, h('span', { class: 'bl' }), h('div', { class: 'bf bend' }, LIB.confirm
        ? [h('span', { text: `Remove ${clip(f.name, 30)}? Videos set to it go back to no style.` }), h('button', { type: 'button', text: 'Remove', onclick: removeStyle }), h('button', { type: 'button', text: 'Keep', onclick: () => { LIB.confirm = false; drawLibrary(); } })]
        : [lk('Remove this style', 'Takes this style out of the library', () => { LIB.confirm = true; drawLibrary(); }), lk('Save as a file to share', 'Anyone with this editor can add it to theirs. Your photo and font files are not in it.', () => { if (LIB.dirty) return toast('Save or undo your changes first.'); api('/api/style', { op: 'share', id: f.id }).then(j => toast('Saved. It is selected in Finder.' + (j.left.length ? ` Left out: ${j.left.join(' and ')}.` : ''))).catch(err => toast(err.message)); })])) : null,
      h('div', { class: 'brow' }, h('span', { class: 'bl' }), h('div', { class: 'bf bend' }, lk('Add a look someone sent you', 'A file that ends in .look.json', () => $('#picklook').click()))),
      h('datalist', { id: 'lookfaces' }, [...new Set([...fonts, 'Avenir Next', 'Avenir Next Condensed', 'Helvetica Neue', 'Georgia', 'Didot', 'Futura', 'Gill Sans', 'Marker Felt', 'Bradley Hand', 'Noteworthy', 'Chalkduster', 'Snell Roundhand'])].map(x => h('option', { value: x })), files.map(x => h('option', { value: x.path, label: x.name })))),
    h('div', { class: 'macts' }, h('span', { id: 'bstate', class: 'bstate' }),
      h('button', { id: 'bundo', type: 'button', text: 'Undo changes', hidden: true, onclick: () => { LIB.form = f.id ? null : blankStyle(); LIB.dirty = false; LIB.said = ''; drawLibrary(); } }),
      h('button', { id: 'bsave', type: 'button', text: 'Save', onclick: saveStyle }),
      h('button', { id: 'bdone', type: 'button', text: 'Done', onclick: () => { if (LIB.dirty) return toast('Save or undo your changes first.'); closeModal(); } }))];
}
async function libAdd(files, shelf) {
  if (LIB.tab === 'moves' && cap('moves') && libOpen() && !shelf) return moveClip(files);
  if (!cap('library')) return toast('Restart the review page to turn on the library.');
  if (LIB.up) return toast('Files are still copying. Add more when they finish.');
  files = files.filter(f => f && f.name); if (!files.length) return;
  const bad = files.find(f => !ATTACH.test(f.name));
  if (bad) return toast(`${bad.name} is not a kind of file the library takes. It takes photos, video, sound, fonts, PDFs and documents.` + (!bad.type && !bad.name.includes('.') ? ' Drop the files themselves, not a folder.' : ''));
  const total = files.reduce((n, f) => n + f.size, 0) || 1; let done = 0, added = 0;
  LIB.up = { xhr: null, name: files[0].name, pct: 0 }; libStat();
  try {
    for (const f of files) {
      LIB.up.name = f.name; libStat();
      const j = await new Promise((res, rej) => {
        const x = new XMLHttpRequest(); LIB.up.xhr = x;
        x.open('PUT', `/api/library/add?name=${enc(f.name)}` + (shelf ? `&shelf=${enc(shelf)}` : ''));
        x.setRequestHeader('X-Review', '1'); x.setRequestHeader('Content-Type', 'application/octet-stream');
        x.upload.onprogress = ev => { LIB.up.pct = Math.round((done + ev.loaded) / total * 100); libStat(); };
        x.onload = () => { let r = {}; try { r = JSON.parse(x.responseText); } catch (e) { /* keep the plain message */ } if (x.status === 200) res(r); else rej(new Error(r.error || 'The copy failed.')); };
        x.onerror = () => rej(new Error('The copy was interrupted.')); x.onabort = () => rej(new Error('Stopped. What had already copied is in the library.'));
        x.send(f);
      });
      done += f.size; added++;
      if (j.library) LIB.data = j.library;
      if (libOpen()) drawLibrary();
    }
  } catch (err) { toast(err.message); }
  LIB.up = null;
  if (libOpen()) drawLibrary(); else if (added) toast(added > 1 ? `${added} files added to the library.` : 'Added to the library.');
}
$('#libbtn').onclick = openLibrary; $('#homelib').onclick = openLibrary; $('#projbtn').onclick = $('#homeproj').onclick = $('#wnewproj').onclick = newProject;
$('#pickmove').onchange = ev => { const x = [...ev.target.files]; ev.target.value = ''; if (x.length) moveClip(x); };
$('#picklib').onchange = ev => { const fs = [...ev.target.files], s = LIB.shelf; ev.target.value = ''; LIB.shelf = null; libAdd(fs, s); };

/* ------------------------------------------------------------------ moves */
// One trick that can be dropped into any video: a text effect, a transition or a layout. The wall shows each one moving,
// so it is found by looking; the box above it takes a description. A new one starts from something seen elsewhere: a
// recording dropped here, or a link and a time, and a line about what was good. What comes back sits beside the original.
const MV = { open: null, find: '', hits: null, form: null, up: null, t: null, ft: null, change: false, confirm: false, busy: j => !!j && (j.state === 'reading' || j.state === 'running') };
const MOVE_KINDS = [['text', 'Text'], ['transition', 'Transitions'], ['layout', 'Layouts']];
const moveApi = (body, said) => api('/api/move', body).then(j => { LIB.data = j; if (said) toast(said); drawLibrary(); return j; }).catch(err => { toast(err.message); });
const moveClipEl = (src, poster, cls) => h('video', { class: cls || '', data: { src }, poster: poster || null, muted: true, loop: true, playsinline: true, preload: 'none' });
let moveEye = null;
function movesShown() {      // only what is on screen plays
  if (moveEye) moveEye.disconnect();
  moveEye = new IntersectionObserver(es => es.forEach(x => { const v = x.target; if (x.isIntersecting) { if (!v.src) v.src = v.dataset.src; v.muted = true; v.play().catch(() => {}); } else v.pause(); }), { root: $('#modal .lbody') });
  $$('#modal video[data-src]').forEach(v => moveEye.observe(v));
}
const learnText = j => j.state === 'reading' ? 'Getting that moment' : `Making your version  ·  ${tc(j.elapsed || 0, 0)}`;
function pollLearn() {
  clearInterval(MV.t);
  MV.t = setInterval(async () => {
    let j; try { j = (await api('/api/move/learn')).learn; } catch (err) { return; }
    const was = LIB.data && LIB.data.learn; if (LIB.data) LIB.data.learn = j;
    if (MV.busy(j) || (j && j.state === 'handed')) { const el = $('#mlearn .bdt'); if (el && MV.busy(j)) el.textContent = learnText(j); if (!was || was.state !== j.state) if (libOpen() && LIB.tab === 'moves') drawLibrary(); return; }
    clearInterval(MV.t); MV.t = null;
    if (libOpen() && LIB.tab === 'moves') drawLibrary(); else if (j) toast(j.state === 'done' ? 'Your Move is ready to look at. Open the library, then Moves.' : j.state === 'failed' ? 'Your Move did not work out. Open the library, then Moves.' : 'Stopped.');
  }, 2500);
}
async function moveClip(files) {
  const f = files[0]; if (MV.up || !f) return;
  if (files.length > 1) return toast('One recording at a time.');
  const was = LIB.data.learn;      // a link that could not be read: the recording takes its place, with what was already typed
  if (was && !was.theirs && !was.move && !MV.busy(was)) { MV.form = { url: was.url || '', at: was.at || '', note: was.note || '' }; if (!(await moveApi({ op: 'discard' }))) return; }
  else if (was) return toast('Finish with the Move you are making first: save it or throw it away.');
  MV.form = MV.form || { url: '', at: '', note: '' }; MV.open = null; MV.up = { pct: 0 }; drawLibrary();
  try {
    const j = await new Promise((res, rej) => {
      const x = new XMLHttpRequest(); x.open('PUT', `/api/move/clip?name=${enc(f.name)}`); x.setRequestHeader('X-Review', '1'); x.setRequestHeader('Content-Type', 'application/octet-stream');
      x.upload.onprogress = ev => { const el = $('#mclip'); if (el) el.textContent = `Copying ${Math.round(ev.loaded / (f.size || 1) * 100)}%`; };
      x.onload = () => { let q = {}; try { q = JSON.parse(x.responseText); } catch (e) { /* keep the plain message */ } if (x.status === 200) res(q); else rej(new Error(q.error || 'The copy failed.')); };
      x.onerror = () => rej(new Error('The copy was interrupted.')); x.send(f);
    });
    MV.form.clip = j.clip; MV.form.name = f.name;
  } catch (err) { toast(err.message); }
  MV.up = null; if (libOpen()) { drawLibrary(); const n = $('#mnote'); if (n) n.focus(); }
}
async function makeMove() {
  const f = MV.form;
  if (!f.clip && !f.url.trim()) return toast('Paste a link, or drop a recording of the part you liked.');
  if (!f.note.trim()) { $('#mnote').focus(); return toast('Say what you liked about it.'); }
  const j = await moveApi({ op: 'learn', clip: f.clip, url: f.url, at: f.at, note: f.note }); if (j) { MV.form = null; pollLearn(); drawLibrary(); }
}
function useMove(m) {
  if (!S.T) return toast('Open the video you want it in first. Then come back here and press this again.');
  const ask = m.kind === 'transition' ? 'on this cut' : 'here'; closeModal();
  const n = $('#note'), had = n.value.trim(); n.value = `${had ? had + ' ' : ''}Use the Move "${m.name}" ${ask}` + (m.kind === 'transition' ? '.' : m.fields.some(x => x.kind === 'picture') ? '. The picture is ' : m.fields.length ? '. The words are ' : '.');
  n.focus(); n.setSelectionRange(n.value.length, n.value.length); toast(m.fields.length ? 'Finish the note, then press Enter.' : 'Press Enter to save the note.');
}
function moveFind(q) {
  MV.find = q; clearTimeout(MV.ft);
  if (!q.trim()) { MV.hits = null; return moveWall(); }
  MV.ft = setTimeout(async () => { try { const j = await api('/api/move', { op: 'find', q }); if (MV.find === q) { MV.hits = j.ids; moveWall(); } } catch (err) { toast(err.message); } }, 250);
}
const moveTile = m => h('button', { type: 'button', class: 'move', title: m.about, onclick: () => { MV.open = m.id; MV.confirm = false; drawLibrary(); } }, moveClipEl(m.video, m.poster), h('b', { text: m.name }), m.note ? h('span', { text: '“' + clip(m.note, 70) + '”' }) : h('span', { text: clip(m.about, 84) }));
function moveWall() {
  const el = $('#mwall'); if (!el) return; const ms = LIB.data.moves || []; el.innerHTML = '';
  if (MV.hits) {
    const got = MV.hits.map(id => ms.find(m => m.id === id)).filter(Boolean);
    el.append(got.length ? h('div', { class: 'moves' }, got.map(moveTile)) : h('div', { class: 'lempty', text: 'Nothing fits that. Try the words you would use to a friend, such as "the big word behind me".' }));
  } else for (const [k, t] of MOVE_KINDS) {
    const got = ms.filter(m => m.kind === k); if (got.length) el.append(h('div', { class: 'mkind', text: t }), h('div', { class: 'moves' }, got.map(moveTile)));
  }
  movesShown();
}
function moveMaking(j) {
  const m = j.move, pair = h('div', { class: 'mpair' }, j.theirs || j.still ? h('figure', {}, j.theirs ? moveClipEl(j.theirs) : h('img', { class: 'mstill', src: j.still, alt: 'Stills of what you saw' }), h('figcaption', { text: 'What you saw' })) : null, j.ours && m ? h('figure', {}, moveClipEl(j.ours), h('figcaption', { text: 'Your version' })) : null);
  if (MV.busy(j)) return h('div', { id: 'mlearn', class: 'mlearn' }, h('div', { class: 'bdraft' }, h('span', { class: 'bdt run', text: learnText(j) }), lk('Stop', 'Stop making it', () => moveApi({ op: 'stop' }))),
    h('div', { class: 'bdt', text: 'This takes a few minutes, up to about 15. You can close this box and keep working.' }), h('div', { class: 'mask', text: '“' + j.note + '”' }), pair);
  if (j.state === 'handed') return h('div', { id: 'mlearn', class: 'mlearn' }, h('div', { class: 'bdt', text: 'Press Open in Claude, then Return in the Claude app. ' + (j.watch ? 'Claude opens the video in a browser, looks at that moment and makes your version. Nothing is downloaded. ' : '') + 'Your version shows up here when it is ready.' }),
    h('div', { class: 'bline' }, h('input', { type: 'text', value: j.line, readonly: true, onfocus: ev => ev.target.select() }), h('button', { type: 'button', class: 'primary', text: 'Open in Claude', onclick: () => openInClaude(j.line) }), h('button', { type: 'button', text: 'Copy', onclick: () => navigator.clipboard.writeText(j.line).then(() => toast('Copied.')).catch(() => toast('Select the line and press Cmd+C.')) })),
    h('div', { class: 'mask', text: '“' + j.note + '”' }), j.watch && !j.still ? h('div', { class: 'bdt', text: 'If the site will not show the video, drop a screen recording of that part here instead.' }) : null, pair, h('div', { class: 'mbtns' }, h('button', { type: 'button', text: 'Throw it away', onclick: () => moveApi({ op: 'discard' }, 'Thrown away.') })));
  const change = () => { const v = $('#mchange').value.trim(); if (!v) return $('#mchange').focus(); moveApi({ op: 'change', text: v }).then(x => { if (x) { MV.change = false; pollLearn(); drawLibrary(); } }); };
  return h('div', { id: 'mlearn', class: 'mlearn' }, m ? [h('div', { class: 'mname' }, h('b', { text: m.name }), h('span', { text: m.about }))] : null, j.state === 'done' ? null : h('div', { class: 'bdt bad', text: j.state === 'stopped' ? 'Stopped.' : j.error || 'It did not finish.' }),
    pair, m && m.differs ? h('div', { class: 'bdt', text: 'What is different: ' + m.differs }) : null,
    MV.change ? h('div', { class: 'bline' }, h('input', { id: 'mchange', type: 'text', placeholder: 'For example: slower, and the word lower on the screen', maxlength: '600', onkeydown: ev => { if (ev.key === 'Enter') change(); } }), h('button', { type: 'button', text: 'Make the change', onclick: change })) : null,
    h('div', { class: 'mbtns' }, m ? h('button', { type: 'button', class: 'primary', text: 'Save to my Moves', onclick: () => moveApi({ op: 'keep' }, 'Saved.').then(x => { if (x) { MV.open = x.saved; drawLibrary(); } }) }) : h('button', { type: 'button', text: 'Try again', onclick: () => moveApi({ op: 'again' }).then(x => { if (x) pollLearn(); }) }),
      m && !MV.change ? h('button', { type: 'button', text: 'Ask for a change', onclick: () => { MV.change = true; drawLibrary(); $('#mchange').focus(); } }) : null, h('button', { type: 'button', text: 'Throw it away', onclick: () => moveApi({ op: 'discard' }, 'Thrown away.') })));
}
function moveForm() {
  const f = MV.form, inp = (k, ph, id, cls) => h('input', { id, class: cls || '', type: 'text', value: f[k] || '', placeholder: ph, maxlength: '600', spellcheck: 'false', autocomplete: 'off', oninput: ev => { f[k] = ev.target.value; }, onkeydown: ev => { if (ev.key === 'Enter') makeMove(); } });
  const row = (label, ...kids) => h('div', { class: 'brow' }, h('span', { class: 'bl', text: label }), h('div', { class: 'bf' }, kids));
  return h('div', { class: 'mlearn' },
    f.clip || MV.up ? row('Recording', MV.up ? h('span', { id: 'mclip', class: 'bdt', text: 'Copying' }) : h('div', { class: 'bdraft' }, h('span', { text: clip(f.name || 'Your recording', 44) }), lk('Use something else', '', () => { f.clip = null; drawLibrary(); }))) : null,
    row('Link', inp('url', f.clip ? 'Optional: where you saw it, to find it again' : 'Paste a link from YouTube or Instagram', 'murl'), f.clip || MV.up ? null : h('div', { class: 'bdt' }, 'Or drop a screen recording of it anywhere here (Shift-Command-5 makes one). ', lk('Choose a file', '', () => $('#pickmove').click()))),
    row('When', inp('at', '0:10', 'mat', 'mat')), row('What you like', inp('note', 'For example: the big word is behind their head', 'mnote')),
    row('', h('div', { class: 'bdt', text: `${Ed()} copies the idea in your colors and font, never their footage, words or music.` + ' For very fast effects, a screen recording works best.' }),
      h('div', { class: 'mbtns' }, h('button', { type: 'button', class: 'primary', text: 'Make my version', onclick: makeMove }), h('button', { type: 'button', text: 'Cancel', onclick: () => { MV.form = null; drawLibrary(); } }))));
}
function moveOne(m) {
  const save = body => moveApi({ op: 'edit', id: m.id, ...body }), from = m.from || {};
  return [h('div', { class: 'mback' }, lk('All Moves', '', () => { MV.open = null; drawLibrary(); })),
    h('div', { class: 'mpair' }, m.theirs || m.still ? h('figure', {}, m.theirs ? moveClipEl(m.theirs) : h('img', { class: 'mstill', src: m.still, alt: 'Stills of what you saw' }), h('figcaption', { text: 'What you saw' })) : null, h('figure', {}, moveClipEl(m.video, m.poster), h('figcaption', { text: m.own ? 'Your version' : 'Sample' }))),
    m.own ? h('div', { class: 'brow' }, h('span', { class: 'bl', text: 'Name' }), h('div', { class: 'bf' }, h('input', { type: 'text', value: m.name, maxlength: '60', onchange: ev => save({ name: ev.target.value }) }))) : h('div', { class: 'mname' }, h('b', { text: m.name })),
    h('div', { class: 'mname' }, h('span', { text: m.about })), m.differs ? h('div', { class: 'bdt', text: 'What is different: ' + m.differs }) : null,
    m.own ? h('div', { class: 'brow' }, h('span', { class: 'bl', text: 'Your note' }), h('div', { class: 'bf' }, h('input', { type: 'text', value: m.note || '', maxlength: '600', placeholder: 'What you like about it, or when to use it', onchange: ev => save({ note: ev.target.value }) }),
      from.url ? h('div', { class: 'bdt' }, h('a', { href: from.url, target: '_blank', rel: 'noopener noreferrer', text: 'Where you saw it' }), from.at ? ` at ${from.at}` : '') : null)) : null,
    h('div', { class: 'mbtns' }, h('button', { type: 'button', class: 'primary', text: 'Use in this video', onclick: () => useMove(m) }), m.own ? (MV.confirm ? [h('button', { type: 'button', text: 'Move it to the Trash', onclick: () => { MV.open = null; moveApi({ op: 'remove', id: m.id }, 'It is in the Trash.'); } }), h('button', { type: 'button', text: 'Keep it', onclick: () => { MV.confirm = false; drawLibrary(); } })]
      : h('button', { type: 'button', text: 'Remove', onclick: () => { MV.confirm = true; drawLibrary(); } })) : null)];
}
function libMovesBody(L) {
  const m = MV.open && (L.moves || []).find(x => x.id === MV.open); setTimeout(moveWall, 0);
  return [h('div', { class: 'mnote', text: `A Move is one trick you can drop into any video: a text effect, a transition or a layout. Find one here, or tell ${ed()} what it looks like in a note.` }),
    h('div', { class: 'lbody bform' }, m ? moveOne(m) : [
      L.learn ? moveMaking(L.learn) : MV.form ? moveForm() : h('div', { class: 'mtop' }, h('input', { id: 'mfind', type: 'text', value: MV.find, placeholder: 'Describe the one you want: the words behind my head', spellcheck: 'false', autocomplete: 'off', oninput: ev => moveFind(ev.target.value) }),
        h('button', { type: 'button', text: 'Add one you saw', title: 'From a screen recording or a link', onclick: () => { MV.form = { url: '', at: '', note: '' }; MV.find = ''; MV.hits = null; drawLibrary(); $('#murl').focus(); } })),
      h('div', { id: 'mwall' })]),
    h('div', { class: 'macts' }, h('button', { class: 'primary', type: 'button', text: 'Done', onclick: closeModal }))];
}

/* ------------------------------------------------------------------ the guide */
// How to use the page, inside the page: a first-run checklist that doubles as a test script, then one short section per
// thing a person can do. The words follow the view on screen (the simple view says "your editor" and "Make this change",
// the full view "Claude" and "Go"), so the guide always names the buttons the reader can actually see. Ticks on the
// checklist are kept in this browser (review.guide.ticks).
const GUIDE = { sec: 'start' };
const gTicks = () => { try { return JSON.parse(localStorage.getItem('review.guide.ticks')) || {}; } catch (err) { return {}; } };
function gTick(id) { const t = gTicks(); if (t[id]) delete t[id]; else t[id] = 1; try { localStorage.setItem('review.guide.ticks', JSON.stringify(t)); } catch (err) { /* a private window: the ticks last until it closes */ } drawGuide(); }
function guideSections() {
  const sm = simple(), B = t => h('b', { text: t }), P = (...k) => h('p', null, k), H = t => h('h4', { text: t });
  const UL = (...items) => h('ul', null, items.map(i => h('li', null, i))), go = (id, t) => lk(t, '', () => { GUIDE.sec = id; drawGuide(); });
  const bNew = sm ? 'New video' : 'New edit', bStart = sm ? 'Start the edit' : 'Start', bGo = sm ? 'Make this change' : 'Go', bOk = sm ? 'Looks good' : 'Approve', bPack = sm ? 'Get it ready to post' : 'Ready to post';
  const libAt = sm ? ['the ', B('Library'), ' button beside ', B('New video'), ' on the list of your videos'] : ['the ', B('Library'), ' button in the side column'];
  const ticks = gTicks();
  const step = (id, title, ...body) => h('div', { class: 'gstep' + (ticks[id] ? ' done' : ''), onclick: ev => { if (!ev.target.closest('.lk')) gTick(id); } },
    h('span', { class: 'gck', text: ticks[id] ? '✓' : '' }), h('div', null, h('div', { class: 'gst', text: title }), h('div', { class: 'gsb' }, body)));
  const first = ['g1', 'g2', 'g3', 'g4', 'g5', 'g6', 'g7'], once = ['s1', 's2', 's3'], left = [...first, ...once].filter(k => !ticks[k]).length;
  return [
    ['start', 'Start here', () => [
      P(`This page is where you hand a recording to ${ed()}, watch what comes back, and say what to change. Work through this list once and you have used every part of it. Click a step to tick it off.`),
      H('Your first video'),
      step('g1', 'Add a recording', 'Drag a video file onto this page, or press ', B(bNew), '. Give it a name. Your original file is copied, never changed. ', go('add', 'More on adding videos')),
      step('g2', 'Say what to make', 'Choose ', B('Short reel'), ' or ', B('Whole video'), '. The box under it is optional: use it for anything specific, such as "the part about pricing, under 30 seconds".'),
      step('g3', 'Start it, then wait', 'Press ', B(bStart), `. A short clip takes a few minutes and a long recording can take up to an hour. You can leave this page. Keep the computer awake.`),
      step('g4', 'Watch the first cut and leave a note', 'Press ', B('Play'), '. Pause where something is off, type what should change, and press Enter. The note remembers the moment you paused on. ', go('notes', 'What makes a good note')),
      step('g5', 'Ask for the changes', 'Press ', B(bGo), `. ${Ed()} makes a new version with your notes applied. Every earlier version is kept, so nothing is lost by asking.`),
      step('g6', 'Approve it', 'When a version needs nothing more, press ', B(bOk), '. You can take an approval back.'),
      step('g7', 'Get it ready to post', 'Press ', B(bPack), '. You get one folder with the video, its captions, a thumbnail and the words as text. ', go('post', 'More on posting')),
      H('Set up once'),
      step('s1', 'Put your files in the library', 'Music, b-roll, photos and logos you use on more than one video. ', go('library', 'How the library works')),
      step('s2', 'Fill in your brand sheet', 'Your colors, fonts, logo rules and wording, so you never have to repeat them. ', go('brand', 'How the brand sheet works')),
      step('s3', 'Make a style', 'One for each kind of video you make, such as an Instagram reel and a YouTube video. ', go('styles', 'How styles work')),
      P(h('span', { class: 'gdim', text: left ? `${left} of ${first.length + once.length} steps left.` : 'All done. You have used every part of the page.' }))]],
    ['add', 'Adding a video', () => [
      P('Drag a video or sound file onto the page from anywhere: Downloads, AirDrop, a camera card. Or press ', B(bNew), ' and choose it.'),
      UL(['The page asks for a name and copies the file into its own folder. The original stays where it was, untouched.'],
        ['Phone and camera files both work. If the page cannot show a camera file, it says so and still edits it.'],
        cap('projects') ? ['Several files dropped together go into a project, one video per recording. If they are parts of one video, say so in the box that opens.'] : ['Several files dropped together become one video with several clips.'],
        [`Dropped more than one recording? Each waits under New footage until you start it. If ${ed()} is busy, the next one waits in line and starts by itself.`],
        ['Changed your mind before starting? ', B('Remove this footage'), ' moves the copy to the Trash.']),
      S.home && S.home.show ? P(h('span', { class: 'gdim', text: `Your videos are kept in ${S.home.show}` })) : null]],
    ...(cap('projects') ? [['projects', 'Projects', () => [
      P('A project is one place for a whole course, a series or a campaign. Drop everything in at once: the recordings, b-roll, music, photos and scripts. A whole folder is fine too.'),
      H('It sorts itself'),
      UL([B('Videos'), ': recordings with talking in them. Each one becomes a video of its own.'], [B('Voice recordings'), ': sound from a separate microphone.'], [B('B-roll'), ': video with no talking.'], [B('Music'), ': sound with no talking.'], [B('Photos and logos'), ' and ', B('Scripts and documents'), '.']),
      P('To tell them apart, the page listens to about a minute of each file on this computer. If one lands in the wrong place, use ', B('Move to'), '. A file you move stays where you put it, and a folder you already named "B-roll" or "Music" is believed.'),
      H('Then'),
      UL(['Give each video a title if you like. Its first words are shown so you can tell which is which.'], ['Say once what is true for all of them, and pick a style for the whole project.'], ['Press ', B('Edit these videos'), '. They are made one after another. Come back later: the project shows how many are ready to watch.']),
      P(`${Ed()} can use the b-roll, music, photos and scripts in every video of the project. The library is for things you use in more than one project.`),
      P(h('span', { class: 'gdim', text: 'A project is an ordinary folder. Files you put in it in Finder are sorted too.' }))]]] : []),
    ['notes', 'Notes and changes', () => [
      P(`A note is how you talk to ${ed()}. Pause the video at the moment you mean, type, press Enter. Then press `, B(bGo), '.'),
      H('Notes that work'),
      UL(['Say what you want to see, in plain words: "cut the story about the airport", "make this caption bigger", "put the logo here".'],
        ['One thing per note. Five short notes beat one long paragraph.'],
        ['Pause first. The note is tied to the moment on screen, so "this" and "here" mean something.'],
        ['If you are not sure how to fix it, say what feels wrong: "this part drags".']),
      H('Pointing at a spot'),
      P('To say where on the picture, press ', B('More'), ' beside the note box, then ', B('Point at a spot'), ', and click the exact place. Then type the note.'),
      H('Handing over a file'),
      P('To give a photo, a clip, music or a logo for this one video, drag it onto the notes panel on the right, or press ', B('More'), ' then ', B('Add files'), '. It waits above the note box. Your next note says what it is for. Things you will use again belong in ', go('library', 'the library'), ' instead.'),
      H(`When ${ed()} asks you something`),
      P(`After a version, ${ed()} may leave a question or ask for something only you have, such as a real screenshot. It shows in the Notes list at the moment it is about. Answer it there, or say you do not have it.`),
      H('Versions'),
      P('Every round makes a new version: version 1, version 2, and so on. Earlier ones are never overwritten, and you can go back and watch any of them.')]],
    ['library', 'The library', () => [
      P('The library is for things you use on more than one video. Open it with ', libAt, ', or with ', B('More'), ' when a video is open.'),
      UL([B('Music'), ': tracks to put under your videos.'], [B('B-roll'), ': clips to cut away to.'], [B('Photos'), ': people, places and products.'], [B('Logos'), ': your logo files.'], [B('Brand'), ': brand guidelines, fonts and color sheets.']),
      P('With the library open, drop files anywhere on the page. They go to the shelf under your pointer, or get sorted by type. ', B('Add'), ' on a shelf lets you choose files instead.'),
      P('Each file has a line beside it: ', B('What it is, or when to use it'), `. Fill it in. "Upbeat, reels only" or "white logo, for dark backgrounds" tells ${ed()} far more than a file name does.`),
      P(`${Ed()} looks here before making music, finding b-roll, or asking you for a photo or a logo.`),
      P(h('span', { class: 'gdim', text: 'The library is an ordinary folder. Show the folder opens it, and files you put there in Finder appear here too. The small ✕ on a row moves that file to the Trash.' }))]],
    ['brand', 'Your brand sheet', () => [
      P('The brand sheet is the second tab of the library. It holds what is always true of your brand, so you say it once.'),
      UL([B('Colors'), ': each color and what it is for, such as background, accent or text.'], [B('Fonts'), ': each font and what it is for, such as headlines, captions or handwriting.'],
        [B('Logo'), ': where it goes and which file to use.'], [B('Wording'), ': how captions and on-screen words should read, and words to avoid.'], [B('Other rules'), `: anything ${ed()} should always or never do.`]),
      H('The quick way'),
      S.canGo === false
        ? P('Put your brand guidelines, a color sheet, your fonts or your logo on the Brand and Logos shelves. Then say in the Claude app: "Fill in my brand sheet from the files in my library." When it is done, open this tab again and check what it wrote.')
        : P('Put your brand guidelines, a color sheet, your fonts or your logo on the Brand and Logos shelves. Then press ', B('Fill it in from my files'), `. ${Ed()} reads them and fills in the sheet, usually in under a minute. Check it, fix what is wrong, then press `, B('Save'), '. Nothing is kept until you do.'),
      H('More than one brand'),
      P('Press ', B('Add another brand'), ' for a second business or channel. With one brand, every video follows it. With several, you choose per video: open the video, press ', B('More'), ', then ', B('Brand'), '.')]],
    ...(cap('moves') ? [['moves', 'Moves', () => [
      P('A Move is one trick you can drop into any video: a text effect, a transition or a layout. Your brand is who you are, a style is how a whole kind of video looks, and a Move is one moment. They are in the last tab of the library.'),
      H('Finding one'),
      UL(['Look at the wall. Every Move is playing, so you can spot it without knowing its name.'], ['Or describe it in the box: "the big word behind me".'], ['Open the video you want it in, pause where it should go, then press ', B('Use in this video'), ' on the Move. It writes the note for you to finish.'], [`You can skip all that and say it in a note: "do the one where the words land as I say them". If more than one fits, ${ed()} uses the closest and asks about the others.`]),
      H('Adding one you saw'),
      ...([UL(['Press ', B('Add one you saw'), '. Paste the link, or drop a screen recording of it.'], ['Say when it happens and what you like about it: "the big word is behind their head".'], [`${Ed()} studies those few seconds and makes your version, in your colors and font. ` + (S.canGo === false ? 'The page opens the Claude app with the request typed in, and you press Return there.' : 'It takes a few minutes, up to about 15, and you can keep working.')], ['You see the two side by side. Save it, ask for a change, or throw it away.'], ['With a link, you may get one line to paste into the Claude app. Claude then opens the video in a browser and looks at that moment. Nothing is downloaded, and you see stills of theirs instead of a clip.'])]),
      P('A screen recording always works: Shift-Command-5 on a Mac, or the screen recorder on your phone. A link needs a browser Claude can use: the one inside the Claude app, or Chrome with the Claude extension. Some sites ask you to sign in there first.'),
      P(h('span', { class: 'gdim', text: 'A Move copies the idea, never the footage, words, logo or music. The clip or stills you saved it from stay on this Mac.' }))]]] : []),
    ['styles', 'Styles', () => [
      P('A style is how one kind of video is made. The brand sheet says what your brand is. A style says which parts of it a certain kind of video uses.'),
      P('For example: an ', B('Instagram reel'), ' style that is tall, uses your handwriting font for captions and has music, and a ', B('YouTube video'), ' style that is wide, never uses the handwriting font and has no music.'),
      H('What a style holds'),
      UL([B('Shape'), ': tall, wide, square, or as filmed.'], [B('Length'), ' and ', B('Captions'), ', in your own words.'], [B('Fonts'), ': a "Use only" list and a "Never use" list.'], [B('Music'), ' and ', B('Other rules'), '.'], [B('Brand'), ', if the style belongs to one of several brands.']),
      ...(cap('looks') ? [H('Start from a look'),
        P('A look is how everything is drawn: the paper, the colors, the lettering, the opening and closing cards, the side panels. Pick one of the ready-made looks, then make it yours with your own color, paper, fonts, photo and the name of your course or show.'),
        P(B('Save as a file to share'), ' makes a file you can send to anyone who has this editor. ', B('Add a look someone sent you'), ' brings one in.')] : []),
      H('Using one'),
      P('Styles are the third tab of the library. To use one, open a video, press ', B('More'), ', then ', B('Style'), `. New footage has the same choice in its Start box, and remembers the style you picked last time for a recording of that shape.`),
      P(`${Ed()} follows the style on every version of that video and checks its own fonts against it before handing the video back. A video with no style picked follows none.`)]],
    ['post', 'Posting', () => [
      P('Approve a version, then press ', B(bPack), '. The page makes one folder for that video.'),
      UL(['The final video.'], ['Its captions, as files most platforms accept.'], ['A thumbnail. To choose another frame, move the video to it and press ', B('Use the frame on screen'), '.'], ['What you said, as plain text.'], [`The post text: a title, a description and a caption, once you ask ${ed()} to write it.`]),
      P(B('Show the folder'), ' opens it in Finder. The page does not post anything for you: you upload from that folder.')]],
    ['dock', 'Keep it in your Dock', () => dockSteps(P, B, H)],
    ['know', 'Good to know', () => [
      H(`While ${ed()} works`),
      UL(['You can close the page or use the computer for other things. Keep the computer awake and plugged in.'], ['One video is worked on at a time. Others wait in line and start by themselves.'], [B('Stop'), ' ends the run. Your recording and every earlier version stay as they were.']),
      H('What stays on your computer'),
      P(`Your recordings and finished videos stay on this computer. To make its decisions, ${ed()} reads the transcript and looks at still frames, the same way it reads anything else you give Claude. Editing runs on your Claude plan.`),
      H('If something looks wrong'),
      UL(['A video is missing from the list: press ', B('Refresh'), ', and check that its drive is connected.'], [`${bStart} does nothing: ${ed()} may be busy with another video. The top of the page says what it is working on.`],
        ['You do not like a change: press Undo this under the note, then the button that makes the changes. The earlier version is still there too. Nothing was overwritten.']),
      sm ? P('Want to see every cut, graphic and sound on a timeline? ', B('Full view'), ', top right, shows the edit itself. ', B('Simple view'), ' brings this screen back.')
        : P('Too much on screen? ', B('Simple view'), ', top right, shows only your videos, the player and what to change. ', lk('Keyboard shortcuts', 'Every keyboard shortcut on this page', () => showKeys()), ' are one click away.')]],
  ];
}
function drawGuide() {
  const secs = guideSections(), cur = secs.find(x => x[0] === GUIDE.sec) || secs[0], was = $('#modal .gbody'), top = was && was.dataset.sec === cur[0] ? was.scrollTop : 0;
  V.pause();
  modal(h('div', { class: 'ghead' }, h('div', { class: 'mt', text: 'Guide' }), h('div', { class: 'grow' }), h('button', { class: 'primary', type: 'button', text: 'Close', onclick: closeModal })),
    h('div', { class: 'gcols' },
      h('nav', { class: 'gnav' }, secs.map(([id, t]) => h('div', { class: 'gn' + (id === cur[0] ? ' on' : ''), text: t, onclick: () => { GUIDE.sec = id; drawGuide(); } }))),
      h('div', { class: 'gbody', data: { sec: cur[0] } }, h('h3', { text: cur[1] }), cur[2]())));
  $('#modal .mbox').classList.add('guide'); $('#modal .gbody').scrollTop = top;
}
function openGuide(sec) { if (sec) GUIDE.sec = sec; drawGuide(); }
$('#guidebtn').onclick = () => openGuide();
$('#wguide').onclick = () => openGuide('start');

/* ------------------------------------------------------------------ ready to post */
// One folder with everything needed to put an approved video online: the video, its captions, a thumbnail, the words as
// plain text and the post text. Opening the box makes the folder, or brings it up to the version on screen. The video is
// linked into it, never copied.
const POSTNOTE = 'Write the post text for this video';
async function openPack() {
  if (!S.T || S.T.footage || !cap('pack')) return;
  const p = S.R.pack;
  if (!p || p.stem !== S.stem || !p.files.length) {
    const again = S.second === 'pack:' + S.stem; S.second = null;
    try { S.R = { ...S.R, ...(await api('/api/pack', { edit: S.edit, v: S.stem, force: again })) }; }
    catch (err) { if (err.canForce) { S.second = 'pack:' + S.stem; return toast(err.message + ' Press again to get it ready as it is.'); } return toast(err.message); }
  }
  drawPack();
}
function drawPack() {
  const p = S.R.pack; if (!p) return;
  const of = k => p.files.filter(f => f.kind === k && !f.missing), vid = of('video')[0], caps = of('captions'), th = of('thumb')[0], tx = of('transcript')[0], pt = of('text')[0];
  const asked = S.R.notes.some(n => n.status !== 'done' && n.text.startsWith(POSTNOTE));
  const reveal = video => api('/api/pack', { edit: S.edit, op: 'reveal', video }).catch(err => toast(err.message));
  const row = (label, ok, body, act) => h('div', { class: 'prow' + (ok ? '' : ' no') }, h('span', { class: 'pk', text: ok ? '✓' : '–' }), h('span', { class: 'pl1', text: label }), h('span', { class: 'pb' }, body), act || null);
  modal(h('div', { class: 'mt', text: 'Ready to post' }),
    h('div', { class: 'mnote', text: `${simple() ? niceName(curEdit() || { name: S.T.name }) : S.T.name}, ${simple() ? vnice(S.stem) : vlabel(S.stem)}. Everything you need to post it is in one folder.` }),
    h('div', { class: 'prows' },
      row('Video', !!vid || p.video === 'in_place', vid ? `${vid.name}  ·  ${gb(vid.size)}` : p.video === 'in_place' ? 'It stays on its own drive.' : 'Its drive is not connected.', vid || p.video !== 'in_place' ? null : h('button', { class: 'quiet', type: 'button', text: 'Show it', onclick: () => reveal(true) })),
      row('Captions', caps.length > 0, caps.length ? caps.map(f => f.name.split('.').pop().toUpperCase()).join(' and ') + (caps.length > 1 ? ' files' : ' file') : 'None were made for this video.'),
      row('Thumbnail', !!th, th ? h('img', { class: 'pth', src: th.url, alt: '' }) : 'Not made yet.',
        h('button', { class: 'quiet', type: 'button', title: 'Saves the frame the video is on right now. To pick another, close this box, move the video to that frame, and open the box again.', text: 'Use the frame on screen', onclick: packThumb })),
      row('Transcript', !!tx, tx ? 'What is said, as plain text.' : 'No captions to make it from.'),
      row('Post text', !!pt, pt ? 'A title, a description and a caption.' : asked ? `Asked for. Press ${simple() ? 'Make this change' : 'Go'} and ${ed()} writes it.` : 'Not written yet.',
        pt || asked ? null : h('button', { class: 'quiet', type: 'button', text: `Ask ${ed()} to write it`, onclick: askPostText }))),
    h('div', { class: 'macts' }, h('button', { type: 'button', text: 'Done', onclick: closeModal }), h('button', { class: 'primary', type: 'button', text: 'Show the folder', onclick: () => reveal(false) })));
}
async function packThumb() {
  const t = +(V.currentTime || 0).toFixed(3);
  try { S.R = { ...S.R, ...(await api('/api/pack', { edit: S.edit, v: S.stem, op: 'thumb', t })) }; drawPack(); toast(`Thumbnail saved from ${tc(t)}.`); } catch (err) { toast(err.message); }
}
async function askPostText() {
  await noteOp({ op: 'add', v: S.stem, t: 0, text: `${POSTNOTE}: a title, a short description and a caption, saved in its Ready to post folder. No new version of the video is needed.` });
  if (S.R.pack) drawPack();
}

/* ------------------------------------------------------------------ the transcript as plain text */
// The words of the version on screen, in paragraphs, with one line on top saying what it is: for pasting into another chat
// or a document. A new paragraph starts at a real pause once the paragraph has some length, so it reads like speech.
function transcriptText() {
  const T = S.T, ws = T.words, out = []; let p = [], n = 0;
  ws.forEach((w, i) => {
    const prev = ws[i - 1], gap = prev ? w.s - prev.e : 0, words = String(w.w).trim().split(/\s+/).length;
    if (p.length && ((gap >= 0.7 && n >= 45) || (prev && prev.take !== w.take && n >= 30) || n >= 140) && /[.!?…"”]$/.test(String(prev.w).trim())) { out.push(p.join(' ')); p = []; n = 0; }
    p.push(String(w.w).trim()); n += words;
  });
  if (p.length) out.push(p.join(' '));
  const e = curEdit(), many = e && e.versions.length > 1;
  return `${T.name}${many ? ' (' + T.label + ')' : ''}, transcript, ${tc(T.duration, 0)}\n\n` + out.join('\n\n') + '\n';
}
async function copyTranscript() {
  const text = transcriptText(), words = text.split(/\s+/).length;
  try { await navigator.clipboard.writeText(text); }
  catch (err) {      // a page that is not in front cannot write to the clipboard: fall back to selecting it in a box
    const ta = h('textarea', { class: 'fview', rows: '14', readonly: true }); ta.value = text;
    modal(h('div', { class: 'mt', text: 'Transcript' }), ta, h('div', { class: 'mnote', text: 'Press Cmd+C to copy it.' }), h('div', { class: 'macts' }, h('button', { class: 'primary', text: 'Done', onclick: closeModal })));
    ta.focus(); ta.select(); return;
  }
  const b = $('#copytx'); if (b) { b.textContent = 'Copied'; setTimeout(() => { if (b.isConnected) b.textContent = 'Copy transcript'; }, 1600); }
  toast(`Copied the transcript: about ${words.toLocaleString()} words. Paste it anywhere.`);
}

/* ------------------------------------------------------------------ the simple view */
// The same page with less on it, for someone who is not an editor: their videos with a still and a status in words, the
// player with one seek bar, and one place to say what should change. Nothing works differently: its buttons call what Go,
// Approve and Show in Finder already do. The choice sits in this browser (review.view). Until one is made the server's
// config decides (review.view: "simple" on a new install), and a server that says nothing means the full view.
if (localStorage.getItem('review.view') === 'simple') {      // before the first paint, for someone who chose it
  document.body.classList.add('simple');
  if (location.hash.length < 2) { document.body.classList.add('athome'); $('#home').hidden = false; }      // no address of a video: the list
}
const viewNow = () => localStorage.getItem('review.view') || S.viewDefault || 'full';
const simple = () => viewNow() === 'simple';
const cap1 = t => t.charAt(0).toUpperCase() + t.slice(1);
const ed = () => (simple() ? 'your editor' : 'Claude'), Ed = () => (simple() ? 'Your editor' : 'Claude');
const vnice = stem => { const l = vlabel(stem), m = /^v(\d+)$/.exec(l); return m ? 'version ' + m[1] : l; };
const soFar = sec => (sec < 50 ? 'just started' : Math.max(1, Math.round(sec / 60)) + ' min so far');
// A name a person would use: "vbf-10-client-experience" reads "Video Business Foundations: 10 Client experience", the
// page's own "2026-12-13-talk-about-pricing" reads "Talk about pricing". Camera names (IMG_3592) and "folder / file" stay.
function niceName(e) {
  const p = partsOf(e); let m;
  if (e.proj) return e.proj.title;
  if (p && p.slug) return seriesHead(p) + (S.series[p.key.toLowerCase()] ? ': ' : ' ') + p.no + (p.item ? ' ' + p.item : '');
  if (/\s[·/]\s/.test(e.name)) return e.name;
  if ((m = /^\d{4}-\d{2}-\d{2}-(.+)$/.exec(e.name))) return pretty(m[1]);
  return /^[a-z0-9]+(-[a-z0-9]+)+$/.test(e.name) ? pretty(e.name) : e.name;
}
/* In the simple view the page has two screens. Home is the list of videos, each with one next step. Choosing a video shows
   only that video (the player, its notes, the two buttons), with "Your videos" at the top left as the way back. On home no
   video is open at all (S.T is null), so nothing meant for one video (the shortcuts, dropped files, the end of a run) acts
   on a video that is not on screen. The address carries it: no #... is home, #id/stem is a video, and Back and Forward work. */
const atHome = () => simple() && S.screen === 'home';
function syncScreen() {      // the classes follow the view, the screen, and whether there is anything to list
  const on = simple(), home = on && S.screen === 'home' && !document.body.classList.contains('firstrun');
  document.body.classList.toggle('simple', on); document.body.classList.toggle('athome', home);
  $('#home').hidden = !home;
  return home;
}
function applyViewClass() {
  const on = simple(); syncScreen();
  const vb = $('#viewbtn'); vb.textContent = on ? 'Full view' : 'Simple view';
  vb.title = on ? 'Shows the edit itself: every cut, graphic and sound on a timeline, with the quick fixes' : 'A calmer screen: your videos with one next step each, the player, and what to change';
  $('#reveal').textContent = on ? 'Show the file' : 'Show in Finder';
}
function showScreen(name) { S.screen = name; if (syncScreen()) renderHome(); }
function goHome(fromHistory) {
  if (!simple()) return;
  V.pause(); around = null; V.removeAttribute('src'); V.load(); closeMenu(); stopSwapAudio();
  S.edit = null; S.stem = null; S.T = null; S.R = null; S.sel = null; S.answering = null; S.spot = null; S.other = null; S.pin = null; S.pinHist = []; S.repin = null; setPinMode(false);
  if (!fromHistory) history.pushState(null, '', location.pathname + location.search);
  showScreen('home');
}
function openFromHome(e, notes) {      // a row or its button: that video becomes the screen, and Back returns to the list
  history.pushState(null, '', '#' + e.id);
  if (notes) { S.tab = 'notes'; S.nfilter = 'open'; }
  return openEdit(e.id).then(() => { if (!S.T) history.replaceState(null, '', location.pathname + location.search); });
}
addEventListener('popstate', () => {
  if (!simple()) return;
  const [id, stem] = location.hash.slice(1).split('/');
  if (id && S.edits.some(e => e.id === id)) return openEdit(id, stem ? decodeURIComponent(stem) : undefined);
  if (id) history.replaceState(null, '', location.pathname + location.search);      // an address of a video that is not in the list any more
  goHome(true);
});
function setView(v) {
  localStorage.setItem('review.view', v);
  if (simple() && !S.T) S.screen = 'home';
  applyViewClass();
  if (!simple() && !S.T && S.edits.length) return openEdit((S.edits.find(e => e.kind === 'plan') || S.edits[0]).id);      // the full view always has a video on screen
  if (atHome()) return showScreen('home');
  renderSide();
  if (S.T) { renderAll(); updateTime(true); pinsKey = null; renderPins(); }
}
$('#viewbtn').onclick = () => setView(simple() ? 'full' : 'simple');
$('#homebtn').onclick = () => goHome();
$('#homenew').onclick = () => $('#pick').click();
$('#homefilter').oninput = ev => { S.filter = ev.target.value; $('#filter').value = S.filter; renderHome(); };

/* home: one row per video, with a still, where it stands in words, and the one thing to do next */
const dateWord = sec => new Date(sec * 1000).toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
function nextStep(e) {
  const st = stateOf(e), run = S.go && S.go.state === 'running' && S.go.edit === e.id, since = run ? ', ' + soFar(S.go.elapsed || 0) : '';
  const q = e.asks && cap('asks') ? `, ${e.asks} ${e.asks === 1 ? 'question' : 'questions'} for you` : '';
  if (working(e)) return { text: (st === 'new' ? 'Your editor is cutting it' : 'Your editor is making your changes') + since, tone: 'run' };
  if (queued(e) || inNoteLine(e.id)) return { text: 'Waiting its turn', tone: '' };
  if (st === 'new' && e.handed && S.canGo === false) return { text: 'Handed to the Claude app. It starts when you press Return there', tone: '', btn: 'Open it again', act: () => openFromHome(e) };
  if (st === 'new') return { text: 'Ready to edit', tone: 'now', btn: 'Start the edit', act: () => openFromHome(e) };      // opens it on its Start box; nothing starts by itself
  if (st === 'fix') return { text: `You asked for ${e.open} ${e.open === 1 ? 'change' : 'changes'}`, tone: 'now', btn: 'Make the changes', act: () => openFromHome(e, true) };      // opens it with that button in reach
  if (st === 'done') return cap('pack') ? { text: 'You approved it', tone: 'ok', btn: 'Get it ready to post', act: () => { S.wantPack = e.id; openFromHome(e); } }
    : { text: 'You approved it', tone: 'ok', btn: 'Show the file', act: () => api('/api/reveal', { edit: e.id, v: lastStem(e) }).catch(err => toast(err.message)) };
  if (st === 'old') return { text: 'Made ' + dateWord(e.mtime), tone: '' };
  if (unseen(e)) {
    const m = /^v(\d+)$/.exec(e.versions[e.versions.length - 1].label);
    return { text: (e.versions.length === 1 ? 'First cut is ready' : m ? `Version ${m[1]} is ready` : 'A new version is ready') + q, tone: 'now', btn: 'Watch it', act: () => openFromHome(e) };
  }
  return { text: 'Not approved yet' + q, tone: '', btn: 'Watch it', act: () => openFromHome(e) };
}
const THUMBS = new Map();      // one picture element per video and render, kept across redraws so the list never flickers
function thumbEl(e) {
  if (!cap('thumbs')) return h('span', { class: 'th' });
  const key = e.id + '|' + Math.round(e.mtime); let el = THUMBS.get(key);
  if (!el) {
    el = h('img', { class: 'th', alt: '', loading: 'lazy', src: `/api/thumb?edit=${e.id}&m=${Math.round(e.mtime)}` });
    el.addEventListener('error', () => { const blank = h('span', { class: 'th' }); THUMBS.set(key, blank); el.replaceWith(blank); });      // a sound-only file, or one ffmpeg cannot read
    THUMBS.set(key, el);
  }
  return el;
}
/* which set a video belongs to: its project, or what its folder's name says ("2026-12-23-vss-1-2-build-a-studio" is lesson 1.2
   of vss, "vss-01-five-reasons" is lesson 01 of the same set) */
function setParts(e) {
  if (e.proj) return partsOf(e);
  const n = e.name.replace(/^\d{4}-\d{2}-\d{2}-/, ''), m = /^([a-z][a-z0-9]*)-(\d{1,2})-(\d{1,2})-(.+)$/i.exec(n);
  if (m) return { key: m[1], no: m[2] + '.' + m[3], item: pretty(m[4]), slug: true, at: +m[2] * 100 + +m[3] };
  const p = nameParts(n);
  return p && p.slug ? { ...p, at: parseInt(p.no, 10) || 0 } : null;
}
function projHead(box, pj, rows, sk, count) {      // a project's heading: closes like any other, and opens the project itself
  const shutS = shutSeries(), isShut = !S.filter && !!shutS[sk];
  box.append(h('div', { class: 'hv-group pj' + (isShut ? ' shut' : ''), title: pj.name, onclick: () => {
    if (!rows) return openProject(pj.id); if (S.filter) return; const s = shutSeries(); if (s[sk]) delete s[sk]; else s[sk] = 1; localStorage.setItem('review.shutSeries', JSON.stringify(s)); renderHome();
  } }, h('span', { class: 'car' }), h('span', { text: pj.name }), h('span', { class: 'n', text: pj.sorting ? `Listening to ${pj.sorting} ${pj.sorting === 1 ? 'file' : 'files'}` : count }),
    h('button', { type: 'button', text: 'Open project', title: 'Its recordings, b-roll, music, photos and scripts', onclick: ev => { ev.stopPropagation(); openProject(pj.id); } })));
  return !isShut;
}
function homeRow(e, p) {
  const n = nextStep(e); if (e.kind === 'new' && e.proj && !e.proj.named && e.proj.heard) n.text += '  \u00B7  \u201C' + clip(e.proj.heard, 70) + '\u201D';      // "IMG_4821" says nothing; its first words do
  return h('div', { class: 'hv-row' + (n.tone ? ' ' + n.tone : ''), title: e.name, onclick: () => openFromHome(e, stateOf(e) === 'fix') }, thumbEl(e),
    h('div', { class: 'hv-x' },
      h('div', { class: 'hv-n' }, p && p.no && p.item ? h('span', { class: 'no', text: p.no }) : null, p ? p.item || p.no : niceName(e)),
      h('div', { class: 'hv-s', text: n.text })),
    n.btn ? h('button', { type: 'button', text: n.btn, onclick: ev => { ev.stopPropagation(); n.act(); } }) : null);
}
function renderHome() {
  const box = $('#homelist'); if (!box || !atHome() || document.body.classList.contains('firstrun')) return;      // with nothing to list, the welcome box is the home screen
  const pane = $('#home'), y = pane.scrollTop; box.innerHTML = '';
  $('#title').textContent = PAGE; $('#title').title = '';
  const f = norm(S.filter), shut = shutGroups(), shutS = shutSeries();
  const hay = e => { const p = partsOf(e); return norm(e.name + ' ' + niceName(e) + ' ' + (p ? seriesHead(p) : '')); };
  const all = S.edits.filter(e => !f || hay(e).includes(f));
  const old = all.filter(e => stateOf(e) === 'old' && !e.proj), cur = all.filter(e => stateOf(e) !== 'old');
  const head = (sk, label, rows, count) => {      // a project heading; it closes and opens on its own, and remembers
    const isShut = !f && !!shutS[sk];
    box.append(h('div', { class: 'hv-group' + (isShut ? ' shut' : ''), title: label, onclick: () => {
      if (S.filter) return; const s = shutSeries(); if (s[sk]) delete s[sk]; else s[sk] = 1; localStorage.setItem('review.shutSeries', JSON.stringify(s)); renderHome();
    } }, h('span', { class: 'car' }), h('span', { text: label }), h('span', { class: 'n', text: count || String(rows.length) })));
    return !isShut;
  };
  const group = (list, gk) => {
    const { sets, loose } = bySeries(list);
    for (const s of sets) if (head(gk + '/' + s.key, s.head, s.rows)) for (const r of s.rows) box.append(homeRow(r.e, r.p));
    if (sets.length && loose.length) { if (head(gk + '/~', 'Other videos', loose)) for (const e of loose) box.append(homeRow(e, null)); }
    else for (const e of loose) box.append(homeRow(e, null));
  };
  /* A project, or a course recorded in one go, sits together at the top in its own order, finished videos included, so "come back
     and watch what is ready" is one list. A set known only by its file names goes back to its usual place once nothing in it waits. */
  const inSet = new Set(), sets = new Map();
  for (const e of all) { const p = setParts(e); if (p && (e.proj || cur.includes(e))) { const k = p.key.toLowerCase(); if (!sets.has(k)) sets.set(k, []); sets.get(k).push({ e, p }); } }
  const busy = rows => rows.some(r => r.e.kind === 'new' || stateOf(r.e) === 'review' || stateOf(r.e) === 'fix');
  const list = [...sets].filter(([, rows]) => rows[0].e.proj || (rows.length > 1 && rows.some(r => r.e.kind === 'new'))).sort((a, b) => busy(b[1]) - busy(a[1]) || Math.max(...b[1].map(r => r.e.mtime)) - Math.max(...a[1].map(r => r.e.mtime)));
  for (const p of S.projects.filter(p => !p.videos && !f)) projHead(box, p, null, 'home/project ' + p.id, 'Nothing to edit yet');      // a project with no recordings in it still has to be reachable
  for (const [k, rows] of list) {
    const ready = rows.filter(r => r.e.kind !== 'new').length, pj = rows[0].e.proj ? S.projects.find(p => p.id === rows[0].e.proj.id) : null, count = `${ready} of ${rows.length} ready to watch`;
    rows.sort((a, b) => a.p.at - b.p.at || nameOrder(a.e, b.e)); rows.forEach(r => inSet.add(r.e));
    if (pj ? projHead(box, pj, rows, 'home/' + k, count) : head('home/set/' + k, seriesHead(rows[0].p), rows, count)) for (const r of rows) box.append(homeRow(r.e, r.p));
  }
  for (const e of cur.filter(x => x.kind === 'new' && !inSet.has(x))) box.append(homeRow(e, null));      // other recordings waiting for their first edit come next
  group(cur.filter(x => x.kind !== 'new' && !inSet.has(x)), 'home');
  if (old.length) {
    const closed = !f && !!shut.old;
    box.append(h('div', { class: 'hv-group old' + (closed ? ' shut' : ''), title: `Not looked at here, and nothing new in ${S.olderDays || 7} days`, onclick: () => {
      if (S.filter) return; const s = shutGroups(); s.old = !s.old; localStorage.setItem('review.shut', JSON.stringify(s)); renderHome();
    } }, h('span', { class: 'car' }), h('span', { text: 'Older' }), h('span', { class: 'n', text: String(old.length) })));
    if (!closed) group(old, 'home-old');
  }
  if (!box.children.length) box.append(h('div', { class: 'hv-none', text: S.edits.length ? 'Nothing matches that.' : S.scanning ? 'Looking for your videos…' : 'No videos yet.' }));
  const fi = $('#homefilter'); fi.hidden = !S.filter && S.edits.length <= 12; if (fi.value !== S.filter) fi.value = S.filter;
  const short = x => x.path.replace(/^\/Users\/[^/]+/, '~'), r = $('#homeroots'); r.innerHTML = '';      // a folder that cannot be read explains a list that looks short
  for (const x of S.roots.filter(x => !x.ok || x.waiting)) r.append(h('div', { text: (!x.ok ? 'This folder is not connected, so its videos are not listed: ' : 'Waiting for macOS to allow this folder: ') + short(x) }));
  pane.scrollTop = y;
}
/* the player: one bar to move through the video, with a mark at each open note and each of the editor's questions */
function renderSeek() {
  const box = $('#seekticks'); if (!box) return; box.innerHTML = '';
  if (!S.T || !S.R || !simple()) return;
  const D = S.T.duration || 1, at = t => ({ left: clamp((t || 0) / D, 0, 1) * 100 + '%' });
  for (const n of S.R.notes) if (n.v === S.stem && n.status !== 'done') box.append(h('i', { title: clip(n.text || '', 90), style: at(n.t) }));
  for (const a of asksOpen()) if (a.v === S.stem && a.t != null) box.append(h('i', { class: 'q', title: clip(a.text || '', 90), style: at(a.t) }));
}
{
  const bar = $('#seek'); let held = false;
  const go = ev => { if (!S.T) return; const r = bar.getBoundingClientRect(); seek(clamp((ev.clientX - r.left) / Math.max(1, r.width), 0, 1) * (S.T.duration || V.duration || 0)); };
  bar.addEventListener('pointerdown', ev => { if (ev.button) return; held = true; try { bar.setPointerCapture(ev.pointerId); } catch (err) { /* a synthetic pointer has nothing to capture */ } go(ev); ev.preventDefault(); });
  bar.addEventListener('pointermove', ev => { if (held) go(ev); });
  const drop = () => { held = false; };
  bar.addEventListener('pointerup', drop); bar.addEventListener('pointercancel', drop);
}

/* under the note box: the two things a person does with a version */
function renderSimpleBar() {
  const box = $('#simplebar'); if (!box) return; box.innerHTML = '';
  box.hidden = !simple() || !S.T || !S.R; if (box.hidden) return;
  const foot = !!S.T.footage, on = !!(S.R.approved && S.R.approved[S.stem]), open = S.R.notes.filter(n => n.status !== 'done').length;
  const mine = !!(S.go && S.go.state === 'running' && S.go.edit === S.edit), ready = goReady(), e = curEdit();
  if (on && !foot) box.append(h('div', { class: 'sdone' }, h('b', { text: 'Approved.' }), ' Your finished video is ready. ',
    cap('pack') ? h('button', { class: 'primary', type: 'button', title: 'The video, its captions, a thumbnail and the post text, in one folder', text: 'Get it ready to post', onclick: () => openPack() }) : null,
    lk('Show the file', 'Opens its folder with the video selected', () => $('#reveal').click())));
  const lined = !foot && goBusy() && inNoteLine(S.edit), lineable = !foot && ready && goBusy();
  const word = foot ? ({ Start: 'Start the edit', Queue: 'Add to the line', 'In line': 'In line' })[startWord()] || 'Start the edit'
    : lined ? 'In line' : open > 1 ? `Make these ${open} changes` : open ? 'Make this change' : 'Make changes';
  const why = ready && S.canGo === false ? (S.canConnect ? 'The first time, you sign in to Claude once. After that this starts by itself.' : `Opens the Claude app with the request typed in. You press Return there, and your editor makes the ${foot ? 'first cut' : 'next version'}.`)
    : lineable ? 'Your editor is busy with another video. This puts yours in line: it starts when that one finishes. Keep this page open.'
    : ready ? (foot ? 'Your editor makes the first cut from this recording. You can leave the page meanwhile.' : 'Your editor makes the next version with what you asked for. You can leave the page meanwhile.')
    : mine ? 'Your editor is already working on this one.' : foot ? (e && queued(e) ? 'This one is already in line.' : 'Your editor is busy. Try again in a moment.')
      : lined ? 'This one is in line. It starts when your editor finishes the one before it.'
      : goBusy() ? 'Your editor is busy with another video. This can start when it finishes.' : 'Write a note or answer a question first. Then this makes the next version.';
  box.append(h('div', { class: 'sacts' },
    h('button', { id: 'sgo', class: 'primary', disabled: !ready, title: why, text: word, onclick: startGo }),
    foot ? null : h('button', { id: 'sok', class: on ? 'on' : '', title: on ? 'Click to take your approval back' : 'Nothing more to change: this version is the one', text: on ? 'Approved ✓' : 'Looks good', onclick: () => $('#approve').click() })));
  const qu = foot ? null : quickUndoable();                      // the last change was a quick one: its Undo stays in sight until the version is approved or replaced
  if (qu && qu.stem === S.stem) box.append(h('div', { class: 'ga' }, 'Your last change was made straight away from your note. Not what you wanted?  ', lk('Undo', 'Takes that change back and opens your note again', quickUndo)));
}

/* ------------------------------------------------------------------ kept in the Dock like any other app
   Chrome, Edge and Safari can save this page as an app with its own window and icon. A small tip offers it until it is saved or
   closed. Chrome and Edge hand the page a real install button after a while (beforeinstallprompt); before that, and in every
   other browser, the tip opens the steps. Once saved, the app's own window shows the last step one time: macOS drops an app's
   icon from the Dock when it quits unless Keep in Dock is on. review.dock: '' (offer), 'app' (saved, last step not seen), 'no'. */
let dockAsk = null;
const dockIs = () => { try { return localStorage.getItem('review.dock') || ''; } catch (err) { return ''; } };
const dockSet = v => { try { localStorage.setItem('review.dock', v); } catch (err) { /* a private window: asked again next time */ } renderDock(); };
const ownWindow = () => matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
const browserIs = () => { const u = navigator.userAgent; return /Edg\//.test(u) ? 'edge' : /Firefox\//.test(u) ? 'firefox' : /Chrome\//.test(u) ? 'chrome' : /Safari\//.test(u) ? 'safari' : 'other'; };
const dockName = () => (PAGE === 'Review' ? 'the page' : PAGE);
function renderDock() {
  const own = ownWindow(), v = dockIs(), show = v !== 'no' && (own || v !== 'app');
  for (const box of $$('.docktip')) {
    box.innerHTML = ''; box.hidden = !show; if (!show) continue;
    const small = (t, f, c) => h('button', { type: 'button', class: c || '', text: t, onclick: f });
    box.append(h('img', { src: '/icon-192.png', alt: '' }),
      own ? h('div', { class: 'dt' }, h('b', { text: 'One last step. ' }), `Hold Control and click the ${dockName() === 'the page' ? 'new' : dockName()} icon in your Dock, then choose Options, Keep in Dock.`)
        : h('div', { class: 'dt' }, h('b', { text: 'Keep this in your Dock. ' }), 'Open it with one click, even when Claude is closed.'),
      h('div', { class: 'dl' }, own ? small('Done', () => dockSet('no')) : [small(dockAsk ? 'Install' : 'Show me how', dockGo), small('Not now', () => { dockSet('no'); toast('You can find this later in the Guide, under Keep it in your Dock.'); }, 'quiet')]));
  }
}
async function dockGo() {
  if (!dockAsk) return openGuide('dock');
  const ask = dockAsk; dockAsk = null;      // the browser lets each offer be used once
  try { ask.prompt(); await ask.userChoice; } catch (err) { openGuide('dock'); }
  renderDock();
}
function dockSteps(P, B, H) {
  const OL = (...items) => h('ol', null, items.map(i => h('li', null, i))), at = browserIs(), n = dockName(), inst = PAGE === 'Review' ? 'Install' : 'Install ' + PAGE;
  const keep = () => ['Hold Control and click its icon in the Dock, then choose ', B('Options'), ', ', B('Keep in Dock'), '.'];
  const chrome = [H('In Google Chrome'), dockAsk ? P(h('button', { type: 'button', class: 'primary', text: inst, onclick: () => { closeModal(); dockGo(); } })) : null,
    OL(['Click the three dots at the top right of Chrome.'], ['Choose ', B('Cast, save, and share'), '. Some versions call it Save and share.'],
      ['Choose ', B(inst), ' (some versions say ', B('Install page as app'), '), then press ', B('Install'), '.'], keep())];
  const edge = [H('In Microsoft Edge'), OL(['Click the three dots at the top right of Edge.'], ['Choose ', B('More tools'), ', then ', B('Apps'), ', then the line that starts with ', B('Install'), '.'], keep())];
  const safari = [H('In Safari'), OL(['In the menu bar at the top of the screen, choose ', B('File'), ', then ', B('Add to Dock'), '. This needs macOS Sonoma or newer.'], ['Press ', B('Add'), '. The icon stays in your Dock.'])];
  const order = at === 'safari' ? [safari, chrome] : at === 'edge' ? [edge, chrome, safari] : [chrome, safari];
  return [P(`Save ${n} as an app and it gets its own icon and its own window. It opens with one click, even when Claude is closed, and it is still there after you restart your Mac.`),
    ownWindow() ? P(h('span', { class: 'gdim', text: 'You are in the saved app now. Only the last step is left, if you have not done it: Keep in Dock.' }))
      : at === 'firefox' || at === 'other' ? P('This browser may not be able to save a page as an app. Copy the address of this page into Chrome or Safari and do it there, or press Cmd+D here to bookmark it.') : null, order,
    H('Good to know'), P('It works on this Mac only, because your videos and your editor are here.'),
    P('If the icon ever opens a page that cannot be reached, open the editor from Claude once ("open the editor"). If it still cannot be reached, the address has changed: take the old icon out of your Dock and save the page again.')];
}
addEventListener('beforeinstallprompt', ev => { ev.preventDefault(); dockAsk = ev; renderDock(); });
addEventListener('appinstalled', () => { dockAsk = null; dockSet('app'); });
matchMedia('(display-mode: standalone)').addEventListener('change', renderDock);      // Chrome moves this very tab into the new window
addEventListener('storage', ev => { if (ev.key === 'review.dock') renderDock(); });

/* nothing in the list yet: say what to do first */
function renderWelcome() {
  renderDock();
  const none = !S.edits.length && !S.scanning;
  document.body.classList.toggle('firstrun', none);      // not 'empty': that class already styles the empty-list messages
  $('#welcome').hidden = !none; $('#wpick').hidden = !cap('new'); syncScreen();
  if (none) { $('#title').textContent = 'Welcome'; $('#title').title = ''; }
}
$('#wpick').onclick = () => $('#pick').click();

/* while Claude works: what it is doing, in a few words, guessed from its latest lines */
const STAGES = [[/notes\.py|close (the|each|every) note|closing|summary|wrap/i, 'wrapping up'],
  [/check|\bqa\b|verify|voice_gaps|loudness|listen|frame[_ ]report|contact sheet|compare/i, 'checking the result'],
  [/render|assembl|compose|encode|ffmpeg|export|deliver/i, 'putting the video together'],
  [/caption|subtitle|\.srt|\.vtt/i, 'adding captions'],
  [/graphic|\bcards?\b|b-?roll|overlay|sound|sfx|music|zoom|punch/i, 'adding graphics and sound'],
  [/plan|segment|\btakes?\b|retake|\bcuts?\b|edl|trim|pause/i, 'choosing takes and making the cuts'],
  [/transcri|whisper|word[- ]level/i, 'listening to the recording'],
  [/skill|instruction|brief|config|memory|notes\.md|reading/i, 'reading your notes and its instructions']];
function stageGuess(acts) {
  for (let i = acts.length - 1; i >= 0; i--) for (const [re, name] of STAGES) if (re.test(acts[i])) return name;
  return 'working on it';
}

/* a long edit ends while the person is somewhere else: tell them */
function askToNotify() { try { if ('Notification' in window && Notification.permission === 'default') Notification.requestPermission(); } catch (err) { /* this browser has no notifications */ } }
function notifyDone(title, name) {
  if (!title || !document.hidden) return;
  try {
    if ('Notification' in window && Notification.permission === 'granted') { const n = new Notification(title, { body: name || '' }); n.onclick = () => { window.focus(); n.close(); }; }
  } catch (err) { /* the tab title below still says it */ }
  document.title = '✓ ' + title;
  const back = () => { document.title = PAGE; removeEventListener('focus', back); document.removeEventListener('visibilitychange', seen); };
  const seen = () => { if (!document.hidden) back(); };
  addEventListener('focus', back); document.addEventListener('visibilitychange', seen);
}

let toastT = null;
function toast(msg) { const t = $('#toast'); t.textContent = msg; t.hidden = false; clearTimeout(toastT); toastT = setTimeout(() => (t.hidden = true), 3500); }
let rz = null;
addEventListener('resize', () => { clearTimeout(rz); rz = setTimeout(() => { if (S.T) { renderTimeline(); pinsKey = null; renderPins(); } }, 120); });
V.addEventListener('loadedmetadata', () => { pinsKey = null; renderPins(); });

/* ------------------------------------------------------------------ keeping the list current */
// Edits that arrive from outside the page (a Claude session delivering a lesson, a render run in a terminal) used to wait
// for Refresh, so the list could show names that were hours old. Look again when the page comes back into view and once a
// minute while it is in view; a scan takes a few hundredths of a second. Never while a dialog is open or a file is uploading.
let listAt = 0, listBusy = false;
async function quietRefresh() {
  if (listBusy || document.hidden || !$('#modal').hidden || up || att || Date.now() - listAt < 10000) return;
  listBusy = true; listAt = Date.now();
  try {
    const had = new Map(S.edits.map(e => [e.id, e.versions.length]));
    await loadEdits(true);
    if (!had.size) return;
    const fresh = S.edits.filter(e => e.kind !== 'new' && (!had.has(e.id) || e.versions.length > had.get(e.id)));
    if (fresh.length) toast('New in the list: ' + fresh.slice(0, 3).map(e => (simple() ? niceName(e) : `${e.name} ${e.versions[e.versions.length - 1].label}`)).join(', ') + (fresh.length > 3 ? ` and ${fresh.length - 3} more` : '') + '.');
  } catch (err) { /* the server is restarting: the next look will find it */ } finally { listBusy = false; }
}
document.addEventListener('visibilitychange', quietRefresh);
addEventListener('focus', quietRefresh);
setInterval(quietRefresh, 60000);

(async function boot() {
  try { await loadEdits(); } catch (err) { return toast(err.message); }
  pumpNoteLine();
  const [id, stem] = location.hash.slice(1).split('/');
  if (simple() && !S.edits.some(e => e.id === id)) {      // the simple view opens on the list unless the address names a video
    if (id) history.replaceState(null, '', location.pathname + location.search);
    return showScreen('home');
  }
  const first = S.edits.find(e => e.id === id) || S.edits.find(e => e.kind === 'plan') || S.edits[0];
  if (first) openEdit(first.id, stem ? decodeURIComponent(stem) : undefined);
  else $('#title').textContent = S.scanning ? 'Looking for your videos\u2026' : 'Welcome';
})();
