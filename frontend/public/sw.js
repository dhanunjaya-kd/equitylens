const CACHE = 'equitylens-shell-v3'

self.addEventListener('install', (e) => {
  self.skipWaiting()
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(['/manifest.webmanifest', '/icon.svg', '/icon-192.png'])).catch(() => {}))
})

self.addEventListener('activate', (e) => {
  e.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  )
})

self.addEventListener('fetch', (e) => {
  const url = new URL(e.request.url)
  if (e.request.method !== 'GET' || url.origin !== self.location.origin || url.pathname.startsWith('/api/') || url.pathname.startsWith('/assets/OwnerDiagnostics-') || ['/guide.mp4', '/guide_poster.jpg'].includes(url.pathname)) return
  if (e.request.mode === 'navigate' || url.pathname === '/' || url.pathname.endsWith('.html')) {
    // keep the latest page so the app still opens when the server is out of reach
    e.respondWith(fetch(e.request).then((res) => {
      if (res.ok) { const copy = res.clone(); caches.open(CACHE).then((c) => c.put('/index.html', copy)).catch(() => {}) }
      return res
    }).catch(() => caches.match('/index.html')))
    return
  }
  e.respondWith(
    caches.match(e.request).then((hit) => {
      const net = fetch(e.request).then((res) => {
        if (res.ok && !/no-store|private/i.test(res.headers.get('cache-control') || '')) caches.open(CACHE).then((c) => c.put(e.request, res.clone())).catch(() => {})
        return res
      }).catch(() => hit)
      return hit || net
    }),
  )
})
