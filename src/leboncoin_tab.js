// Leboncoin (www.leboncoin.fr) searches in a www.leboncoin.fr tab, for leboncoin_photos.py (curl gets a block page).
// Set before loading: window.LB_RUN (the run id, src/search_run.py), window.LB_QUEUE (the queries:
// leboncoin_photos.queries). A search fetches /recherche?text=<query> game boy and reads the page's __NEXT_DATA__:
// every ad of the first page (35) with its title, the start of its text, its category and its photos (urls_large,
// rule ad-large: the largest Leboncoin serves, mostly 800 px). When it finds nothing, once more with q.short (the
// title before its colon or dash). The ads are filtered by the ingest. Results: {release: {query, ads: [...]}};
// batches downloaded as leboncoin-<run>-batch-<n>.json.
(function () {
const run = window.LB_RUN, key = 'LB.results.' + run;
const LB = window.LB = {run, results: {}, queue: [], running: false, done: 0};
try { LB.results = JSON.parse(localStorage.getItem(key) || '{}'); } catch (e) {}
LB.sleep = ms => new Promise(r => setTimeout(r, ms));
LB.load = async function (query) {
  const r = await fetch('/recherche?text=' + encodeURIComponent(query + ' game boy'));
  if (!r.ok) { const e = new Error('HTTP ' + r.status); e.http = r.status; throw e; }
  const d = new DOMParser().parseFromString(await r.text(), 'text/html');
  const nd = d.getElementById('__NEXT_DATA__');
  if (!nd) throw new Error('no __NEXT_DATA__ (blocked?)');
  const sd = JSON.parse(nd.textContent).props.pageProps.searchData || {};
  return (sd.ads || []).map(a => ({id: String(a.list_id), title: a.subject || '', body: (a.body || '').slice(0, 500),
    category: a.category_name || '', url: a.url, imgs: (a.images && (a.images.urls_large || a.images.urls)) || []}));
};
LB.search = async function (q) {
  let query = q.query, ads = await LB.load(query);
  if (!ads.length && q.short && q.short !== q.query) { await LB.sleep(5000); query = q.short; ads = await LB.load(query); }
  return {query, ads};
};
LB.flushed = new Set(); LB.batch = 0;
LB.flush = function () {
  const part = {};
  for (const [r, v] of Object.entries(LB.results)) if (!LB.flushed.has(r)) { part[r] = v; LB.flushed.add(r); }
  if (!Object.keys(part).length) return 0;
  LB.batch++;
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([JSON.stringify(part)], {type: 'application/json'}));
  a.download = 'leboncoin-' + run + '-batch-' + String(LB.batch).padStart(3, '0') + '.json'; document.body.appendChild(a); a.click(); a.remove();
  return Object.keys(part).length;
};
LB.run = async function () {
  if (LB.running) return; LB.running = true; LB.error = null; LB.stop = false;
  try {
    for (const q of LB.queue) {
      if (LB.stop) break;
      if (q.release in LB.results) continue;
      LB.current = q.release;
      let tries = 0, ok = false;
      while (!ok && !LB.stop) {
        try { LB.results[q.release] = await LB.search(q); ok = true; }
        catch (e) {
          if (tries < 3) { tries++; await LB.sleep(60000); continue; }
          LB.error = q.release + ': ' + e.message; LB.errorAt = new Date().toISOString(); break;
        }
      }
      if (!ok) break;
      LB.done++;
      try { localStorage.setItem(key, JSON.stringify(LB.results)); } catch (e) {}
      await LB.sleep(60000 + Math.random() * 30000);  // 20–30 s tripped DataDome after 4 searches (2026-12-19)
    }
  } finally { LB.running = false; LB.flush(); }
};
LB.flushTimer = setInterval(LB.flush, 120000);
if (window.LB_QUEUE) { LB.queue = window.LB_QUEUE; LB.loaded = LB.queue.length; LB.run(); }
})();
