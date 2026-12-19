// Mercari Japan (jp.mercari.com) searches in a jp.mercari.com tab, for mercari_jp_photos.py. Set before loading:
// window.MJ_RUN (the run id, src/search_run.py), window.MJ_QUEUE (the queries, Jauce's: src/jauce_photos.py queries).
// A search loads /search?keyword=<query> in a frame of the tab (the page is built by script: fetch() gives no
// results), nearly transparent and in the viewport (off screen, its results never render), and scrolls it until its
// result cells stop filling in (a cell gets its link only when scrolled into view). A search with no hits shows loose
// matches instead, so the listing titles (the thumbnails' alt text) must hold the query's title parts, as Jauce's.
// Results: {release: [{id, title}]}, at most 10, boxed listings (box, manual, unopened) last; batches downloaded as
// mercari-jp-<run>-batch-<n>.json. The photos are fetched by the ingest (static.mercdn.net, numbered _1, _2, ...).
(function () {
const run = window.MJ_RUN, key = 'MJ.results.' + run;
const MJ = window.MJ = {run, results: {}, queue: [], running: false, done: 0};
try { MJ.results = JSON.parse(localStorage.getItem(key) || '{}'); } catch (e) {}
// left out: not a cartridge (box or manual only, no cartridge, guides, consoles, accessories, repros); lots kept (the user, 2026-11-17)
MJ.BAD = /外箱のみ|箱のみ|空箱|説明書のみ|ソフト(なし|無し)|攻略本|ガイドブック|ケースのみ|ポスター|チラシ|本体|アダプタ|ケーブル|リプロ|互換/;
MJ.BOXED = /箱(?!なし|無)|説明書(?!なし|無)|未開封/;
MJ.norm = s => s.normalize('NFKC').toLowerCase();
MJ.sleep = ms => new Promise(r => setTimeout(r, ms));
MJ.load = async function (query) {
  const f = document.createElement('iframe');
  f.style = 'position:fixed;left:0;top:0;width:1200px;height:1500px;opacity:0.01;pointer-events:none;border:0';
  f.src = '/search?keyword=' + encodeURIComponent(query);
  document.body.appendChild(f);
  try {
    let d = null;
    for (let i = 0; i < 40; i++) {  // the result grid, up to 40 s
      await MJ.sleep(1000);
      d = f.contentDocument;
      if (d && d.querySelector('[data-testid="item-grid-empty-state"]')) return [];  // no results (stopped the run, 2026-12-19)
      if (d && d.querySelector('[data-testid="search-item-grid"] li[data-testid="item-cell"]')) break;
      d = null;
    }
    if (!d) { const e = new Error('no result grid'); e.http = 0; throw e; }
    let last = -1;
    for (let i = 0; i < 30; i++) {  // scroll until the cells' links stop coming
      const n = d.querySelectorAll('[data-testid="search-item-grid"] a[href*="/item/"]').length;
      if (n === last && i > 2) break;
      last = n;
      f.contentWindow.scrollBy(0, 1200);
      await MJ.sleep(1200);
    }
    return [...d.querySelectorAll('[data-testid="search-item-grid"] a[href*="/item/"]')].map(a => ({
      id: (a.getAttribute('href').match(/\/item\/(m\d+)/) || [])[1],
      title: (a.querySelector('img')?.getAttribute('alt') || '').replace(/のサムネイル.*$/s, '').trim()})).filter(x => x.id);
  } finally { f.remove(); }
};
MJ.search = async function (q) {
  const exclude = new RegExp(q.exclude), plain = [], boxed = [];
  for (const it of await MJ.load(q.query)) {
    const t = MJ.norm(it.title);
    if (MJ.BAD.test(t) || exclude.test(it.title) || !q.parts.every(p => t.includes(MJ.norm(p)))) continue;
    if (plain.concat(boxed).some(o => o.id === it.id)) continue;
    (MJ.BOXED.test(t) ? boxed : plain).push(it);
  }
  return plain.concat(boxed).slice(0, 10);
};
MJ.flushed = new Set(); MJ.batch = 0;
MJ.flush = function () {
  const part = {};
  for (const [r, v] of Object.entries(MJ.results)) if (!MJ.flushed.has(r)) { part[r] = v; MJ.flushed.add(r); }
  if (!Object.keys(part).length) return 0;
  MJ.batch++;
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([JSON.stringify(part)], {type: 'application/json'}));
  a.download = 'mercari-jp-' + run + '-batch-' + String(MJ.batch).padStart(3, '0') + '.json'; document.body.appendChild(a); a.click(); a.remove();
  return Object.keys(part).length;
};
MJ.run = async function () {
  if (MJ.running) return; MJ.running = true; MJ.error = null; MJ.stop = false;
  try {
    for (const q of MJ.queue) {
      if (MJ.stop) break;
      if (q.release in MJ.results) continue;
      MJ.current = q.release;
      let tries = 0, ok = false;
      while (!ok && !MJ.stop) {
        try { MJ.results[q.release] = await MJ.search(q); ok = true; }
        catch (e) {
          if (tries < 3) { tries++; await MJ.sleep(60000); continue; }
          MJ.error = q.release + ': ' + e.message; MJ.errorAt = new Date().toISOString(); break;
        }
      }
      if (!ok) break;
      MJ.done++;
      try { localStorage.setItem(key, JSON.stringify(MJ.results)); } catch (e) {}
      await MJ.sleep(20000 + Math.random() * 10000);
    }
  } finally { MJ.running = false; MJ.flush(); }
};
MJ.flushTimer = setInterval(MJ.flush, 120000);
if (window.MJ_QUEUE) { MJ.queue = window.MJ_QUEUE; MJ.loaded = MJ.queue.length; MJ.run(); }
})();
