/* 看過的內容先用快取顯示，同時在背景抓新版；新聞與資料狀態先走網路，2.5 秒沒回應才用快取。離線時仍可看上一次的資料。 */
const V = 'ea-61', LIVE = /\/data\/(ns|mops|meta|board|bond|robot)\.json$/, PART = /\/data\/(s|u?wd|u?wg)\//, MINE = /^\/(index\.html|[\w-]+\.(js|css|woff2)|pic\/[\w-]+\.webp|data\/.+)?$/;
self.addEventListener('install', () => self.skipWaiting());
/* 換大版時清掉舊快取，並讓開著的頁面自動換成新版 */
self.addEventListener('activate', e => { e.waitUntil((async () => {
  const old = (await caches.keys()).filter(x => x !== V && /^(atlas|ea)-/.test(x)); await Promise.all(old.map(x => caches.delete(x))); await self.clients.claim();
  if (old.length) for (const c of await self.clients.matchAll({ type: 'window' })) if (!/\/(books|portfolio|broker)\//.test(c.url)) c.navigate(c.url).catch(() => {});
})()); });
const trim = async c => { const k = (await c.keys()).filter(x => PART.test(x.url)); if (k.length > 400) await Promise.all(k.slice(0, k.length - 400).map(x => c.delete(x))); };
self.addEventListener('fetch', e => {
  const r = e.request, u = new URL(r.url), base = self.registration.scope;
  if (r.method !== 'GET' || r.cache === 'no-store' || !u.href.startsWith(base) || !MINE.test('/' + u.href.slice(base.length).split(/[?#]/)[0])) return;
  e.respondWith((async () => {
    const c = await caches.open(V), hit = await c.match(r);
    const net = fetch(r).then(async s => { if (s.ok) { await c.put(r, s.clone()); if (PART.test(u.pathname)) await trim(c); } return s; });
    if (!hit) return net;
    if (LIVE.test(u.pathname)) return Promise.race([net.catch(() => hit), new Promise(f => setTimeout(() => f(hit), 2500))]);
    e.waitUntil(net.catch(() => {})); return hit;
  })());
});
