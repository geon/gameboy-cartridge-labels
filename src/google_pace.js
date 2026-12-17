// Google's pace, shared by every tab searching www.google.com (src/lens_tab.js, src/image_search_tab.js; the user,
// 2026-12-17: image searches split the throttling with the other Google searches). The tabs share localStorage (one
// origin): before each request a tab waits for the next slot, "google.next" (ms), and moves it GOOGLE_GAP_MS ahead, so
// all of them together make one request every 60 to 90 s, as Lens alone did. The slot goes to the tab waiting longest:
// each waiting tab keeps "google.wait.<tab>" = {since, beat} (beat refreshed while it waits; a tab silent for
// STALE_MS no longer counts). When Google asks whether it's a robot, a tab sets "google.blocked" (its time) and every
// tab stops; a run starts again only after localStorage.removeItem('google.blocked') in one of the tabs.
window.GOOGLE_PACE = window.GOOGLE_PACE || (() => {
  const NEXT = 'google.next', BLOCKED = 'google.blocked', WAIT = 'google.wait.';
  const GOOGLE_GAP_MS = [60e3, 90e3], STALE_MS = 15e3, POLL_MS = 2000;
  const me = Math.random().toString(36).slice(2, 10);
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const waiters = () => {
    const now = Date.now(), out = [];
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i);
      if (!k || !k.startsWith(WAIT)) continue;
      try {
        const v = JSON.parse(localStorage.getItem(k));
        if (now - v.beat < STALE_MS) out.push({id: k.slice(WAIT.length), since: v.since}); else localStorage.removeItem(k);
      } catch (e) { localStorage.removeItem(k); }
    }
    return out.sort((a, b) => a.since - b.since || (a.id < b.id ? -1 : 1));
  };
  return {
    id: me,
    blocked: () => localStorage.getItem(BLOCKED),
    block: () => localStorage.setItem(BLOCKED, new Date().toISOString()),
    next: () => new Date(+(localStorage.getItem(NEXT) || 0)).toISOString(),
    waiting: () => waiters(),
    // Waits for this tab's slot; true when it may send one request, false when Google blocked us (or stop() says so).
    async slot(stop) {
      const since = Date.now();
      try {
        for (;;) {
          if (localStorage.getItem(BLOCKED) || (stop && stop())) return false;
          localStorage.setItem(WAIT + me, JSON.stringify({since, beat: Date.now()}));
          const t = +(localStorage.getItem(NEXT) || 0), now = Date.now();
          if (now >= t && waiters()[0]?.id === me) {
            localStorage.setItem(NEXT, String(now + GOOGLE_GAP_MS[0] + Math.random() * (GOOGLE_GAP_MS[1] - GOOGLE_GAP_MS[0])));
            return true;
          }
          await sleep(POLL_MS + Math.random() * 500);
        }
      } finally {
        localStorage.removeItem(WAIT + me);
      }
    },
  };
})();
