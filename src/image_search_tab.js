// Image searches by title ("gameboy cartridge <title>", the user 2026-12-17) in a tab of the engine's own site, for
// src/image_search_photos.py ingest: Google Images in a www.google.com tab, Bing in www.bing.com, Yahoo in
// images.search.yahoo.com. Set before loading: window.IS_ENGINE (google, bing, yahoo), window.IS_RUN (the run id,
// src/search_run.py), window.IS_QUEUE ([{release, region, query, ...}]). Each search reads the engine's first results
// page without leaving the tab (IS.page): Bing and Yahoo by fetch(); Google in a hidden frame (fetched, it answers a
// page that needs JavaScript), read once its results are there (GOOGLE_WAIT_MS at most). Per result (IS.parse): the
// full-size image, its page and the page's title. Google is paced with every other Google tab (src/google_pace.js, loaded before this script);
// Bing and Yahoo one search every IS_GAP_MS. Batches downloaded as <site>-<run>-batch-<n>.json (site:
// <engine>-images) every BATCH_SEARCHES searches or BATCH_MS. Stops when the engine asks whether it's a robot, or after
// 3 errors in a row; the releases searched are kept in localStorage per run, so a reloaded tab goes on where it was.
window.IS = {ENGINE: window.IS_ENGINE, RUN: window.IS_RUN, SITE: window.IS_ENGINE + '-images',
             pending: [], log: [], count: 0, errors: 0};
(() => {
  const IS_GAP_MS = [30e3, 45e3], BATCH_SEARCHES = 5, BATCH_MS = 15 * 60e3, GOOGLE_WAIT_MS = 30e3;
  const DONE = 'IS.done.' + IS.RUN, BATCH = 'IS.batchN.' + IS.RUN;
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const J = s => { try { return JSON.parse('"' + s + '"'); } catch (e) { return s; } };
  const text = e => (e?.innerText || e?.textContent || '').replace(/\s+/g, ' ').trim();
  const abs = u => u && (/^https?:/.test(u) ? u : 'https://' + u.replace(/^\/\//, ''));
  IS.done = new Set(JSON.parse(localStorage.getItem(DONE) || '[]'));
  IS.batchN = +(localStorage.getItem(BATCH) || 0);
  IS.queue = (window.IS_QUEUE || []).filter(q => !IS.done.has(q.release));
  IS.lastSave = Date.now();
  IS.url = q => ({google: '/search?udm=2&q=', bing: '/images/search?q=', yahoo: '/search/images?p='})[IS.ENGINE] +
    encodeURIComponent(q);
  IS.parse = {
    // Google: the results ([data-lpage]: page address, title) in the same order as the full-size images in the page's
    // data (["<url>",height,width], each once or twice in a row; Google's own thumbnails left out).
    google(html, doc) {
      const imgs = [];
      for (const m of html.matchAll(/\["(https?:\/\/[^"]+?)",(\d+),(\d+)\]/g)) {
        if (/gstatic|encrypted-tbn/.test(m[1])) continue;
        const u = J(m[1]);
        if (!imgs.length || imgs[imgs.length - 1].image !== u) imgs.push({image: u, height: +m[2], width: +m[3]});
      }
      const els = [...doc.querySelectorAll('[data-lpage]')];
      if (imgs.length !== els.length) return {error: `results ${els.length}, images ${imgs.length}: not aligned`};
      return els.map((e, i) => ({...imgs[i], page: e.getAttribute('data-lpage'), title: text(e)}));
    },
    // Bing: each result's a.iusc carries its JSON in "m": murl (image), purl (page), t (title).
    bing(html, doc) {
      return [...doc.querySelectorAll('a.iusc[m]')].map(a => {
        const m = JSON.parse(a.getAttribute('m'));
        return {image: m.murl, page: m.purl, title: m.t || ''};
      });
    },
    // Yahoo: each result's link carries data-origurl (image) and data-referenceurl (page); its item's text: the
    // page's host and title.
    yahoo(html, doc) {
      return [...doc.querySelectorAll('a[data-origurl]')].map(a => ({
        image: abs(a.dataset.origurl), page: abs(a.dataset.referenceurl), title: text(a.closest('li'))}));
    },
  };
  IS.page = async function (query) {  // {html, doc} or {error}
    if (IS.ENGINE !== 'google') {
      const r = await fetch(IS.url(query), {credentials: 'include'});
      const html = await r.text();
      if (!r.ok) return {error: 'HTTP ' + r.status, html};
      return {html, doc: new DOMParser().parseFromString(html, 'text/html')};
    }
    document.getElementById('isframe')?.remove();
    const fr = document.createElement('iframe'); fr.id = 'isframe';
    fr.style = 'width:400px;height:300px;position:fixed;bottom:0;left:0;opacity:0.3'; document.body.appendChild(fr);
    fr.src = IS.url(query);
    const t0 = Date.now();
    try {
      while (Date.now() - t0 < GOOGLE_WAIT_MS) {
        await sleep(1000);
        let doc = null; try { doc = fr.contentDocument; } catch (e) { return {error: 'cross-origin frame: ' + e.message}; }
        if (!doc) continue;
        if (/\/sorry\//.test(fr.contentWindow.location.href)) return {html: 'unusual traffic', doc};
        if (doc.querySelector('[data-lpage]') && doc.readyState === 'complete') {
          return {html: doc.documentElement.innerHTML, doc};
        }
      }
      let doc = null; try { doc = fr.contentDocument; } catch (e) {}
      const html = doc?.documentElement?.innerHTML || '';
      return IS.robot(html) ? {html, doc} : {error: 'no results in ' + GOOGLE_WAIT_MS / 1000 + ' s'};
    } finally { setTimeout(() => { fr.src = 'about:blank'; fr.remove(); }, 100); }
  };
  IS.robot = html => /unusual traffic|not a robot|recaptcha|captcha/i.test(html.slice(0, 200000));
  IS.save = function () {
    if (!IS.pending.length) return;
    const name = IS.SITE + '-' + IS.RUN + '-batch-' + String(++IS.batchN).padStart(4, '0') + '.json';
    localStorage.setItem(BATCH, IS.batchN);
    const url = URL.createObjectURL(new Blob([JSON.stringify(IS.pending)], {type: 'application/json'}));
    const a = document.createElement('a'); a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60e3);
    IS.log.push(new Date().toISOString() + ' saved ' + name + ' (' + IS.pending.length + ')');
    IS.pending = []; IS.lastSave = Date.now();
  };
  IS.wait = async function () {  // true when the next search may go
    if (IS.ENGINE === 'google') {
      const ok = await GOOGLE_PACE.slot(() => IS.stop);
      if (!ok && GOOGLE_PACE.blocked()) IS.log.push(new Date().toISOString() + ' Google blocked since ' + GOOGLE_PACE.blocked());
      IS.next = GOOGLE_PACE.next();
      return ok;
    }
    if (IS.count) {
      const ms = IS_GAP_MS[0] + Math.random() * (IS_GAP_MS[1] - IS_GAP_MS[0]);
      IS.next = new Date(Date.now() + ms).toISOString();
      await sleep(ms);
    }
    return !IS.stop;
  };
  IS.run = async function () {
    if (IS.running) return 'already running';
    IS.running = true; IS.stop = false; IS.error = null; IS.errors = 0;
    try {
      while (!IS.stop && IS.queue.length) {
        if (!await IS.wait()) break;
        const q = IS.queue[0];
        let html = null, doc = null, error = null, results = null;
        try { ({html = null, doc = null, error = null} = await IS.page(q.query)); } catch (e) { error = String(e); }
        IS.count++;
        if (html !== null && doc) {
          try { results = IS.parse[IS.ENGINE](html, doc); } catch (e) { error = error || 'parse: ' + e; }
          if (results && results.error) { error = results.error; results = null; }
          if ((!results || !results.length) && IS.robot(html)) {
            if (IS.ENGINE === 'google') GOOGLE_PACE.block();
            IS.stop = true; IS.error = 'robot check at ' + q.release;
            IS.log.push(new Date().toISOString() + ' BLOCKED at ' + q.release); break;
          }
        }
        if (error) {
          IS.errors++; IS.log.push(new Date().toISOString() + ' error ' + q.release + ': ' + error);
          if (IS.errors >= 3) { IS.stop = true; IS.error = 'stopped after 3 errors in a row'; IS.log.push(IS.error); break; }
          continue;
        }
        IS.errors = 0; IS.queue.shift();
        IS.pending.push({...q, site: IS.SITE, run: IS.RUN, searched: new Date().toISOString(), results});
        IS.done.add(q.release); localStorage.setItem(DONE, JSON.stringify([...IS.done]));
        if (IS.pending.length >= BATCH_SEARCHES || Date.now() - IS.lastSave > BATCH_MS) IS.save();
      }
    } finally {
      IS.save(); IS.running = false;
      IS.log.push(new Date().toISOString() + ' run ended, queue ' + IS.queue.length);
    }
  };
  IS.status = () => ({site: IS.SITE, run: IS.RUN, running: IS.running, stop: IS.stop, error: IS.error,
    queued: IS.queue.length, done: IS.done.size, searched_this_load: IS.count, pending: IS.pending.length,
    batches: IS.batchN, next: IS.next, log: IS.log.slice(-5)});
  IS.run();
})();
