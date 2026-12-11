// Caicem PM service worker: runs in the background once the app is installed (app/pwa.py).
// Its only job: when there is no internet, show the "You're offline" page instead of the
// browser's error. It never stores customers' pages or data; those always come from the site.
const CACHE = "caicem-offline-{{ version }}";
const OFFLINE = "{{ offline }}";

self.addEventListener("install", event => {
  event.waitUntil(caches.open(CACHE).then(cache => cache.add(new Request(OFFLINE, {cache: "reload"}))));
  self.skipWaiting();
});

self.addEventListener("activate", event => {
  event.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys.filter(k => k.startsWith("caicem-") && k !== CACHE).map(k => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", event => {
  const request = event.request;
  if (request.method !== "GET" || request.mode !== "navigate") return;  // everything else: as normal
  event.respondWith(fetch(request).catch(() => caches.match(OFFLINE)));
});
