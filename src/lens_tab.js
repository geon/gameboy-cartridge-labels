// Google Lens searches, in a www.google.com tab (src/lens_photos.py): each queued label photo is posted to Lens's
// upload form into a hidden frame, its "Visual matches" page (udm=44, with LQ_TEXT added to the image) fetched and its
// matches read (LQ.parse). Batches of results are saved to ~/Downloads/lens-<run>-batch-<n>.json, taken in by
// src/lens_photos.py ingest. Paced by src/google_pace.js (loaded before this script): one Google request every 60 to
// 90 s from all Google tabs together (the user: very slow); every Google tab stops when Google asks if it's a robot.
// window.LQ_RUN: the run (src/search_run.py). The label photos come in bundles (the run folder's lens-bundle-<n>.bin,
// LQ_BUNDLES of them), loaded through the file input this script adds (#lensq): a 4-byte big-endian header length, the
// header {labels: {print: label photo}, files: [[name, offset, length]]}, then the JPEGs. The prints searched are kept
// in localStorage per run, so a reloaded tab (it crashes every few hours) goes on where it was.
window.LQ = {TEXT: window.LQ_TEXT || 'gameboy cartridge', RUN: window.LQ_RUN, expect: window.LQ_BUNDLES || 1};
const DONE = 'LQ.done.' + LQ.RUN, BATCH = 'LQ.batchN.' + LQ.RUN;
LQ.search = async function (file, text) {
  const bmp = await createImageBitmap(file); const dims = bmp.width + ',' + bmp.height; bmp.close();
  let fr = document.getElementById('lensframe'); if (fr) fr.remove();
  fr = document.createElement('iframe'); fr.name = 'lensframe'; fr.id = 'lensframe';
  fr.style = 'width:400px;height:300px;position:fixed;bottom:0;right:0;opacity:0.3'; document.body.appendChild(fr);
  const form = document.createElement('form'); form.method = 'post'; form.enctype = 'multipart/form-data'; form.target = 'lensframe';
  form.action = 'https://lens.google.com/v3/upload?ep=gsbubb&st=' + Date.now() + '&authuser=0&hl=en-SE&vpw=1322&vph=883';
  const fi = document.createElement('input'); fi.type = 'file'; fi.name = 'encoded_image';
  const dt = new DataTransfer(); dt.items.add(file); fi.files = dt.files; form.appendChild(fi);
  const di = document.createElement('input'); di.type = 'hidden'; di.name = 'processed_image_dimensions'; di.value = dims; form.appendChild(di);
  document.body.appendChild(form);
  const loaded = new Promise((res, rej) => { fr.onload = () => res(); setTimeout(() => rej('timeout'), 30000); });
  form.submit(); await loaded; form.remove(); fr.onload = null;
  let href; try { href = fr.contentWindow.location.href; } catch (e) { return {error: 'cross-origin frame: ' + e.message}; }
  const u = new URL(href);
  if (!u.searchParams.get('vsrid')) return {error: 'no vsrid', path: u.pathname, text: (fr.contentDocument?.body?.innerText || '').slice(0, 200)};
  if (text) { u.searchParams.set('q', text); u.searchParams.set('lns_mode', 'mu'); }
  u.searchParams.set('udm', '44');
  const html = await (await fetch(u.toString(), {credentials: 'include'})).text();
  return {html, url: u.toString()};
};
LQ.parse = function (html) {  // each match: ["<image url>",height,width], then its page address and title
  const J = s => { try { return JSON.parse('"' + s + '"'); } catch (e) { return s; } };
  const res = [];
  for (const x of html.matchAll(/\["(https?:\/\/[^"]+?\.(?:jpe?g|png|webp|avif)[^"]*)",(\d+),(\d+)\]/gi)) {
    const u = J(x[1]); if (u.includes('gstatic')) continue;
    const after = html.slice(x.index, x.index + 3000);
    const p = after.match(/"(https?:\/\/(?!encrypted|[^"]*gstatic)[^"]+?)","((?:[^"\x5c]|\x5c.){5,200}?)"/);
    res.push({image_url: u, width: +x[3], height: +x[2], title: p ? J(p[2]) : null, page_url: p ? J(p[1]) : null});
  }
  return res;
};
LQ.queue = []; LQ.pending = []; LQ.labels = {}; LQ.log = []; LQ.order = []; LQ.loaded = 0;
LQ.done = new Set(JSON.parse(localStorage.getItem(DONE) || '[]'));
LQ.batchN = +(localStorage.getItem(BATCH) || 0);
LQ.lastSave = Date.now();
LQ.save = function () {
  if (!LQ.pending.length) return;
  const name = 'lens-' + LQ.RUN + '-batch-' + String(++LQ.batchN).padStart(4, '0') + '.json';
  localStorage.setItem(BATCH, LQ.batchN);
  const url = URL.createObjectURL(new Blob([JSON.stringify(LQ.pending)], {type: 'application/json'}));
  const a = document.createElement('a'); a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60e3);
  LQ.log.push(new Date().toISOString() + ' saved ' + name + ' (' + LQ.pending.length + ')'); LQ.pending = []; LQ.lastSave = Date.now();
};
LQ.blocked = function (fr, html) {
  try {
    if (/\/sorry\//.test(fr.contentWindow.location.href)) return true;
    if (/unusual traffic|not a robot|captcha/i.test(fr.contentDocument?.body?.innerText || '')) return true;
  } catch (e) {}
  return html ? /unusual traffic|not a robot|recaptcha/i.test(html.slice(0, 200000)) && !/"https?:\/\/[^"]+\.(jpe?g|png|webp)",\d+,\d+\]/.test(html) : false;
};
LQ.run = async function () {
  if (LQ.running) return 'already running'; LQ.running = true; LQ.stop = false; let errors = 0;
  while (!LQ.stop && LQ.queue.length) {
    const f = LQ.queue[0]; const p = f.name.replace(/\.jpg$/, '');
    if (!await GOOGLE_PACE.slot(() => LQ.stop)) {
      if (GOOGLE_PACE.blocked()) LQ.log.push(new Date().toISOString() + ' Google blocked since ' + GOOGLE_PACE.blocked());
      break;
    }
    let r;
    try { r = await LQ.search(f, LQ.TEXT); } catch (e) { r = {error: String(e)}; }
    const fr = document.getElementById('lensframe');
    if (LQ.blocked(fr, r && r.html)) { GOOGLE_PACE.block(); LQ.stop = true; LQ.log.push(new Date().toISOString() + ' BLOCKED at ' + p); break; }
    if (fr) { fr.src = 'about:blank'; fr.remove(); }
    if (r.error) {
      errors++; LQ.log.push(new Date().toISOString() + ' error ' + p + ': ' + r.error);
      if (errors >= 3) { LQ.stop = true; LQ.log.push('stopped after 3 errors in a row'); break; }
    } else {
      errors = 0; LQ.queue.shift();
      LQ.pending.push({print: p, searched: new Date().toISOString(), text: LQ.TEXT, label_photo: LQ.labels[p] || null, matches: LQ.parse(r.html)});
      r = null;
      LQ.done.add(p); localStorage.setItem(DONE, JSON.stringify([...LQ.done]));
      LQ.count = (LQ.count || 0) + 1;
    }
    if (LQ.pending.length >= 5 || Date.now() - LQ.lastSave > 15 * 60e3) LQ.save();
    LQ.next = GOOGLE_PACE.next();
  }
  LQ.save(); LQ.running = false; LQ.log.push(new Date().toISOString() + ' run ended, queue ' + LQ.queue.length);
};
LQ.status = () => ({run: LQ.RUN, running: LQ.running, stop: LQ.stop, queued: LQ.queue.length, done: LQ.done.size,
  searched_this_load: LQ.count || 0, pending: LQ.pending.length, batches: LQ.batchN, next: LQ.next, loaded: LQ.loaded,
  expect: LQ.expect, log: LQ.log.slice(-5)});
(() => {
  const inp = document.createElement('input'); inp.type = 'file'; inp.multiple = true; inp.id = 'lensq';
  inp.setAttribute('aria-label', 'lens bundles input'); inp.style = 'position:fixed;top:40px;left:0;z-index:99999';
  document.body.appendChild(inp);
  inp.onchange = async () => {
    for (const bf of inp.files) {
      const buf = await bf.arrayBuffer(); const n = new DataView(buf).getUint32(0);
      const head = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, n)));
      Object.assign(LQ.labels, head.labels);
      for (const p of Object.keys(head.labels)) if (!LQ.order.includes(p)) LQ.order.push(p);
      for (const [name, off, len] of head.files) {
        if (LQ.done.has(name.replace(/\.jpg$/, '')) || LQ.queue.some(q => q.name === name)) continue;
        LQ.queue.push(new File([buf.slice(4 + n + off, 4 + n + off + len)], name, {type: 'image/jpeg'}));
      }
      LQ.loaded++;
    }
    const pos = Object.fromEntries(LQ.order.map((p, i) => [p + '.jpg', i]));
    LQ.queue.sort((a, b) => (pos[a.name] ?? 1e9) - (pos[b.name] ?? 1e9));
    if (!LQ.running && LQ.loaded >= LQ.expect) LQ.run();
  };
})();
