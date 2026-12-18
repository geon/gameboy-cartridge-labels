// Yahoo Flea Market (PayPay Fleamarket) searches through Buyee (buyee.jp/paypayfleamarket) in a buyee.jp tab, for
// yahoo_flea_photos.py (Yahoo Japan shows visitors from the EEA a notice instead of the site). Set before loading:
// window.YF_RUN (the run id, src/search_run.py), window.YF_QUEUE (the queries, Jauce's: src/jauce_photos.py queries).
// A search fetches /paypayfleamarket/search?keyword=<query> (server-rendered); its titles are Buyee's English
// translations, so each listing's page is fetched too (3 s apart), for its Japanese title (the page title before
// " | ") and its own photos: the gallery, ul.slides > li > a.js-smartPhoto. Never other images of the page: it also
// shows recently viewed items. The titles must hold the query's title parts, as Jauce's.
// Results: {release: [{id, title, imgs}]}, at most 10, boxed listings (box, manual, unopened) last; batches downloaded
// as yahoo-flea-<run>-batch-<n>.json. The photos are fetched by the ingest (cdnyauction.buyee.jp).
(function () {
const run = window.YF_RUN, key = 'YF.results.' + run;
const YF = window.YF = {run, results: {}, queue: [], running: false, done: 0};
try { YF.results = JSON.parse(localStorage.getItem(key) || '{}'); } catch (e) {}
// left out: not a cartridge (box or manual only, no cartridge, guides, consoles, accessories, repros); lots kept (the user, 2026-11-17)
YF.BAD = /外箱のみ|箱のみ|空箱|説明書のみ|ソフト(なし|無し)|攻略本|ガイドブック|ケースのみ|ポスター|チラシ|本体|アダプタ|ケーブル|リプロ|互換/;
YF.BOXED = /箱(?!なし|無)|説明書(?!なし|無)|未開封/;
YF.MAX_PAGES = 8;  // listing pages fetched a search
YF.norm = s => s.normalize('NFKC').toLowerCase();
YF.sleep = ms => new Promise(r => setTimeout(r, ms));
YF.get = async function (path) {
  const r = await fetch(path);
  if (!r.ok) { const e = new Error('HTTP ' + r.status); e.http = r.status; throw e; }
  return new DOMParser().parseFromString(await r.text(), 'text/html');
};
YF.search = async function (q) {
  const exclude = new RegExp(q.exclude), plain = [], boxed = [];
  const d = await YF.get('/paypayfleamarket/search?keyword=' + encodeURIComponent(q.query));
  const ids = [...new Set([...d.querySelectorAll('a[href*="/paypayfleamarket/item/"]')]
    .map(a => (a.getAttribute('href').match(/item\/(z\d+)/) || [])[1]).filter(Boolean))];
  for (const id of ids.slice(0, YF.MAX_PAGES)) {
    await YF.sleep(3000);
    const p = await YF.get('/paypayfleamarket/item/' + id);
    const title = (p.title || '').split(' | ')[0].trim(), t = YF.norm(title);
    if (YF.BAD.test(t) || exclude.test(title) || !q.parts.every(x => t.includes(YF.norm(x)))) continue;
    const imgs = [...new Set([...p.querySelectorAll('ul.slides > li > a.js-smartPhoto')]
      .map(a => (a.getAttribute('href') || '').replace(/\?.*$/, '')).filter(s => /^https:\/\/cdnyauction\.buyee\.jp\//.test(s)))];
    if (!imgs.length) continue;
    (YF.BOXED.test(t) ? boxed : plain).push({id, title, imgs});
  }
  return plain.concat(boxed).slice(0, 10);
};
YF.flushed = new Set(); YF.batch = 0;
YF.flush = function () {
  const part = {};
  for (const [r, v] of Object.entries(YF.results)) if (!YF.flushed.has(r)) { part[r] = v; YF.flushed.add(r); }
  if (!Object.keys(part).length) return 0;
  YF.batch++;
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([JSON.stringify(part)], {type: 'application/json'}));
  a.download = 'yahoo-flea-' + run + '-batch-' + String(YF.batch).padStart(3, '0') + '.json'; document.body.appendChild(a); a.click(); a.remove();
  return Object.keys(part).length;
};
YF.run = async function () {
  if (YF.running) return; YF.running = true; YF.error = null; YF.stop = false;
  try {
    for (const q of YF.queue) {
      if (YF.stop) break;
      if (q.release in YF.results) continue;
      YF.current = q.release;
      let tries = 0, ok = false;
      while (!ok && !YF.stop) {
        try { YF.results[q.release] = await YF.search(q); ok = true; }
        catch (e) {
          if (tries < 3) { tries++; await YF.sleep(60000); continue; }
          YF.error = q.release + ': ' + e.message; YF.errorAt = new Date().toISOString(); break;
        }
      }
      if (!ok) break;
      YF.done++;
      try { localStorage.setItem(key, JSON.stringify(YF.results)); } catch (e) {}
      await YF.sleep(20000 + Math.random() * 10000);
    }
  } finally { YF.running = false; YF.flush(); }
};
YF.flushTimer = setInterval(YF.flush, 120000);
if (window.YF_QUEUE) { YF.queue = window.YF_QUEUE; YF.loaded = YF.queue.length; YF.run(); }
})();
