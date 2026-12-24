/* 看過的內容先用快取顯示，同時在背景抓新版；新聞與資料狀態先走網路，2.5 秒沒回應才用快取。離線時仍可看上一次的資料。 */
const V = 'ea-2', LIVE = /\/data\/(ns|mops|meta)\.json$/, MINE = /^\/(index\.html|[a-z]+\.(js|css|woff2)|data\/.+)?$/;
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', e => { e.waitUntil(caches.keys().then(k => Promise.all(k.filter(x => x !== V && /^(atlas|ea)-/.test(x)).map(x => caches.delete(x)))).then(() => self.clients.claim())); });
const trim = async c => { const k = (await c.keys()).filter(x => x.url.includes('/data/s/')); if (k.length > 300) await Promise.all(k.slice(0, k.length - 300).map(x => c.delete(x))); };
self.addEventListener('fetch', e => {
  const r = e.request, u = new URL(r.url), base = self.registration.scope;
  if (r.method !== 'GET' || r.cache === 'no-store' || !u.href.startsWith(base) || !MINE.test('/' + u.href.slice(base.length).split(/[?#]/)[0])) return;
  e.respondWith((async () => {
    const c = await caches.open(V), hit = await c.match(r);
    const net = fetch(r).then(async s => { if (s.ok) { await c.put(r, s.clone()); if (u.pathname.includes('/data/s/')) await trim(c); } return s; });
    if (!hit) return net;
    if (LIVE.test(u.pathname)) return Promise.race([net.catch(() => hit), new Promise(f => setTimeout(() => f(hit), 2500))]);
    e.waitUntil(net.catch(() => {})); return hit;
  })());
});
