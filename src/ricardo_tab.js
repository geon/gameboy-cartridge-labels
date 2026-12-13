// Ricardo (www.ricardo.ch) title searches in a ricardo.ch tab, for ricardo_photos.py ingest. Plain curl gets HTTP 403
// there; the tab's own fetches don't. Set before loading (the run file, src/search_run.py): window.RC_RUN (the run id),
// RC_QUEUE (ricardo_photos.queries: release, query, words), RC_CATEGORY (the category path searched in), RC_OTHER
// (titles naming another system: ebay_photos.NOT_GAME_BOY), RC_STOP (words the title match leaves out:
// tradera_photos.STOP), RC_PER_RELEASE (listing pages read per release).
// Per release, the search in the category (<category><query>/, its first page, up to 60 listings): a listing's title
// comes from its link (/de/a/<title>-<id>/); those holding 3/4 of the query's words (RC_STOP left out) and naming no
// other system are candidates; the first RC_PER_RELEASE candidates' listing pages are read (one every 4 to 6 s) for
// their schema.org Product: the title (name) and every photo (image). One search every 8 to 12 s. Batches downloaded as
// ricardo-<run>-batch-<n>.json ({release: {results, candidates: [{id, url, title, images}]}}) every 2 minutes; releases
// batched are kept in localStorage, so a reloaded tab carries on.
(function () {
const run = window.RC_RUN, key = 'RC.done.' + run;
const RC = window.RC = {run, queue: window.RC_QUEUE || [], pending: {}, done: new Set(), searches: 0, pages: 0,
                        running: false, batch: 0};
try { RC.done = new Set(JSON.parse(localStorage.getItem(key) || '[]')); } catch (e) {}
const other = new RegExp(window.RC_OTHER, 'i'), stop = new Set(window.RC_STOP || []);
RC.sleep = ms => new Promise(r => setTimeout(r, ms));
RC.words = s => s.toLowerCase().normalize('NFKD').replace(/[̀-ͯ]/g, '').replace(/[^a-z0-9 ]/g, ' ')
  .split(/\s+/).filter(w => w && !stop.has(w));
RC.matches = function (want, title) {
  const w = RC.words(want), have = new Set(RC.words(title));
  return w.filter(x => have.has(x)).length / Math.max(1, w.length) >= 0.75 && !other.test(title);
};
RC.get = async function (url) {
  const r = await fetch(url, {credentials: 'include'});
  if (!r.ok) { const e = new Error('HTTP ' + r.status); e.http = r.status; throw e; }
  return r.text();
};
RC.list = async function (query) {
  // HTTP 400: Ricardo refuses the query (some Japanese titles with Latin words, 2026-12-13): no results, not an error
  let html;
  try { html = await RC.get(window.RC_CATEGORY + encodeURIComponent(query) + '/'); }
  catch (e) { if (e.http === 400) return []; throw e; }
  const d = new DOMParser().parseFromString(html, 'text/html');
  const out = new Map();
  for (const a of d.querySelectorAll('a[href*="/a/"]')) {
    const m = a.getAttribute('href').match(/\/a\/([^/]+)-(\d{6,})\/?$/);
    if (m && !out.has(m[2])) out.set(m[2], {id: m[2], url: new URL(a.getAttribute('href'), location.origin).href,
                                            slug: m[1].replace(/-/g, ' ')});
  }
  return [...out.values()];
};
RC.item = async function (v) {
  const d = new DOMParser().parseFromString(await RC.get(v.url), 'text/html');
  for (const s of d.querySelectorAll('script[type="application/ld+json"]')) {
    let j; try { j = JSON.parse(s.textContent); } catch (e) { continue; }
    for (const p of [].concat(j['@graph'] || j)) {
      if (p['@type'] === 'Product' && p.image && ((p.url || '') + (p['@id'] || '')).includes(v.id))
        return {id: v.id, url: v.url, title: p.name, images: [].concat(p.image)};
    }
  }
  return null;
};
RC.search = async function (q) {
  const found = await RC.list(q.query);
  const cands = found.filter(v => RC.matches(q.query, v.slug));
  const out = [];
  for (const v of cands.slice(0, window.RC_PER_RELEASE || 5)) {
    await RC.sleep(4000 + Math.random() * 2000);
    const it = await RC.retry(() => RC.item(v));
    RC.pages++;
    if (it) out.push(it);
  }
  return {results: found.length, candidates: out};
};
RC.flush = function () {
  const ids = Object.keys(RC.pending);
  if (!ids.length) return 0;
  RC.batch++;
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([JSON.stringify(RC.pending)], {type: 'application/json'}));
  a.download = 'ricardo-' + run + '-batch-' + String(RC.batch).padStart(3, '0') + '-' + Date.now() + '.json';
  document.body.appendChild(a); a.click(); a.remove();
  ids.forEach(id => RC.done.add(id)); RC.pending = {};
  try { localStorage.setItem(key, JSON.stringify([...RC.done])); } catch (e) {}
  return ids.length;
};
RC.retry = async function (f) {
  for (let tries = 0; ; tries++) {
    try { return await f(); }
    catch (e) { if (tries >= 3 || RC.stop) throw e; await RC.sleep(e.http === undefined ? 60000 : 600000); }
  }
};
RC.run = async function () {
  if (RC.running) return; RC.running = true; RC.error = null; RC.stop = false;
  try {
    for (const q of RC.queue) {
      if (RC.stop) break;
      if (RC.done.has(q.release) || q.release in RC.pending) continue;
      RC.current = q.release;
      const r = await RC.retry(() => RC.search(q));  // not RC.pending[..] = await: a flush meanwhile replaces RC.pending
      RC.pending[q.release] = r;
      RC.searches++;
      await RC.sleep(8000 + Math.random() * 4000);
    }
    RC.finished = !RC.stop;
  } catch (e) { RC.error = (RC.current || '') + ': ' + e.message; RC.errorAt = new Date().toISOString(); }
  finally { RC.running = false; RC.flush(); }
};
RC.flushTimer = setInterval(RC.flush, 120000);
RC.run();
})();
