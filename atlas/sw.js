/* 看過的內容直接用快取顯示，同時在背景抓新版；沒有網路時仍可看上一次的資料。
   頁面會另外用 no-store 檢查資料版本，有新資料就換上。 */
const V = 'atlas-1';
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', e => { e.waitUntil(caches.keys().then(k => Promise.all(k.filter(x => x.startsWith('atlas-') && x !== V).map(x => caches.delete(x)))).then(() => self.clients.claim())); });
const trim = async c => { const k = (await c.keys()).filter(x => x.url.includes('/data/s/')); if (k.length > 300) await Promise.all(k.slice(0, k.length - 300).map(x => c.delete(x))); };
self.addEventListener('fetch', e => {
  const r = e.request, u = new URL(r.url);
  if (r.method !== 'GET' || r.cache === 'no-store' || u.origin !== location.origin || !u.href.startsWith(self.registration.scope)) return;
  e.respondWith((async () => {
    const c = await caches.open(V), hit = await c.match(r);
    const net = fetch(r).then(async s => { if (s.ok) { await c.put(r, s.clone()); if (u.pathname.includes('/data/s/')) await trim(c); } return s; });
    if (!hit) return net;
    e.waitUntil(net.catch(() => {})); return hit;
  })());
});
