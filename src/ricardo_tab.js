// Ricardo (www.ricardo.ch) whole-category crawl in a ricardo.ch tab, for ricardo_photos.py ingest (the user, 2026-12-01:
// the Game Boy games category). Plain curl gets HTTP 403 there; the tab's own fetches don't. Set before loading (the run
// file, ricardo_photos.py run): window.RC_PASS, RC_CATEGORY (the category path), RC_OTHER (titles naming another system:
// ebay_photos.NOT_GAME_BOY), RC_CIB (complete in box: tradera_photos.CIB, fetched last), RC_SKIP (item ids downloaded
// before).
// First the category pages (?page=<n>, 60 listings each, one every 3 to 5 s) until a page brings no new listing (past the
// last page, Ricardo keeps serving listings); the listing's id and title come from its link (/de/a/<title>-<id>/). Then
// each listing page (one every 4 to 6 s): its schema.org Product (<script type="application/ld+json">) has the title
// (name) and every photo (image: https://img.ricardostatic.ch/images/<uuid>/t_1800x1350/<slug>). Batches downloaded as
// ricardo-<pass>-batch-<n>.json ({id: {url, title, images}}) every 2 minutes; ids batched are kept in localStorage, so a
// reloaded tab carries on.
(function () {
const pass = window.RC_PASS, key = 'RC.done.' + pass;
const RC = window.RC = {pass, listings: [], pending: {}, done: new Set(), pages: 0, items: 0, running: false, batch: 0};
try { RC.done = new Set(JSON.parse(localStorage.getItem(key) || '[]')); } catch (e) {}
const skip = new Set((window.RC_SKIP || []).map(String));
const other = new RegExp(window.RC_OTHER, 'i'), cib = new RegExp(window.RC_CIB, 'i');
RC.sleep = ms => new Promise(r => setTimeout(r, ms));
RC.get = async function (url) {
  const r = await fetch(url, {credentials: 'include'});
  if (!r.ok) { const e = new Error('HTTP ' + r.status); e.http = r.status; throw e; }
  return r.text();
};
RC.list = async function (n) {
  const d = new DOMParser().parseFromString(await RC.get(window.RC_CATEGORY + '?page=' + n), 'text/html');
  const out = new Map();
  for (const a of d.querySelectorAll('a[href*="/a/"]')) {
    const m = a.getAttribute('href').match(/\/a\/([^/]+)-(\d{6,})\/?$/);
    if (m && !out.has(m[2])) out.set(m[2], {id: m[2], url: new URL(a.getAttribute('href'), location.origin).href, slug: m[1]});
  }
  return [...out.values()];
};
RC.item = async function (v) {
  const d = new DOMParser().parseFromString(await RC.get(v.url), 'text/html');
  for (const s of d.querySelectorAll('script[type="application/ld+json"]')) {
    let j; try { j = JSON.parse(s.textContent); } catch (e) { continue; }
    for (const p of [].concat(j['@graph'] || j)) {
      if (p['@type'] === 'Product' && p.image && ((p.url || '') + (p['@id'] || '')).includes(v.id))
        return {url: v.url, title: p.name, images: [].concat(p.image)};
    }
  }
  return null;
};
RC.flush = function () {
  const ids = Object.keys(RC.pending);
  if (!ids.length) return 0;
  RC.batch++;
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([JSON.stringify(RC.pending)], {type: 'application/json'}));
  a.download = 'ricardo-' + pass + '-batch-' + String(RC.batch).padStart(3, '0') + '-' + Date.now() + '.json';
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
    if (!RC.listed) {
      const seen = new Set();
      for (let n = 1; n < 1000 && !RC.stop; n++) {
        const got = await RC.retry(() => RC.list(n));
        const fresh = got.filter(v => !seen.has(v.id));
        if (!fresh.length) break;
        fresh.forEach(v => { seen.add(v.id); RC.listings.push(v); });
        RC.pages = n;
        await RC.sleep(3000 + Math.random() * 2000);
      }
      if (RC.stop) return;
      RC.listed = true;
      RC.listings = RC.listings.filter(v => !other.test(v.slug.replace(/-/g, ' ')));
      RC.listings.sort((a, b) => cib.test(a.slug.replace(/-/g, ' ')) - cib.test(b.slug.replace(/-/g, ' ')));
    }
    for (const v of RC.listings) {
      if (RC.stop) break;
      if (skip.has(v.id) || RC.done.has(v.id) || v.id in RC.pending) continue;
      RC.current = v.id;
      const r = await RC.retry(() => RC.item(v));
      RC.pending[v.id] = r || {url: v.url, title: v.slug, images: []};
      RC.items++;
      await RC.sleep(4000 + Math.random() * 2000);
    }
    RC.finished = !RC.stop;
  } catch (e) { RC.error = (RC.current || '') + ': ' + e.message; RC.errorAt = new Date().toISOString(); }
  finally { RC.running = false; RC.flush(); }
};
RC.flushTimer = setInterval(RC.flush, 120000);
RC.run();
})();
