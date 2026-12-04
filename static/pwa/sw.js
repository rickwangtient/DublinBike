// Part 2. Service worker, served from /sw.js so its scope is the whole site.
// - App shell (page, manifest, icons, /static/) and the last map data: network first, cache as the offline fallback.
// - Leaflet, Bootstrap and marker-cluster from the CDNs: cache first, filled the first time they load.
// - Live buses (/api/bus-vehicles/) and every non-GET request are never cached.
// - Part 3: login pages (/accounts/...), /api/me/ and /api/my-favourites/ are network only, never cached.
//   The map page HTML is the same for everyone (login state is fetched from /api/me/), so caching it is safe.
const CACHE = 'dublin-bike-v5';
const DATA = ['/api/stations/', '/api/bus-routes/', '/api/bus-stops/', '/api/lanes/', '/api/parks/'];
const CDN_HOSTS = ['unpkg.com', 'cdn.jsdelivr.net'];
const SHELL = [
    '/',
    '/manifest.webmanifest',
    '/static/css/ui.css',
    '/static/js/ui.js',
    '/static/icons/icon-192.png',
    '/static/icons/icon-512.png',
    'https://cdn.jsdelivr.net/npm/bootstrap@5.3.8/dist/css/bootstrap.min.css',
    'https://cdn.jsdelivr.net/npm/bootstrap@5.3.8/dist/js/bootstrap.bundle.min.js',
    'https://unpkg.com/leaflet@1.9.4/dist/leaflet.css',
    'https://unpkg.com/leaflet@1.9.4/dist/leaflet.js',
    'https://unpkg.com/leaflet.markercluster@1.5.3/dist/MarkerCluster.css',
    'https://unpkg.com/leaflet.markercluster@1.5.3/dist/leaflet.markercluster.js'
];

self.addEventListener('install', (event) => {
    // One failed file must not stop the worker installing, so add them one by one.
    event.waitUntil(caches.open(CACHE).then((cache) => Promise.all(
        SHELL.map((url) => cache.add(url).catch(() => {}))
    )));
    self.skipWaiting();
});

self.addEventListener('activate', (event) => {
    event.waitUntil(caches.keys().then((keys) => Promise.all(
        keys.filter((key) => key !== CACHE).map((key) => caches.delete(key))
    )));
    self.clients.claim();
});

function networkFirst(request) {
    return fetch(request).then((response) => {
        if (response.ok) {
            const copy = response.clone();
            caches.open(CACHE).then((cache) => cache.put(request, copy));
        }
        return response;
    }).catch(() => caches.match(request));
}

function cacheFirst(request) {
    return caches.match(request).then((hit) => hit || fetch(request).then((response) => {
        if (response.ok) {
            const copy = response.clone();
            caches.open(CACHE).then((cache) => cache.put(request, copy));
        }
        return response;
    }));
}

self.addEventListener('fetch', (event) => {
    const request = event.request;
    if (request.method !== 'GET') return;
    const url = new URL(request.url);

    if (CDN_HOSTS.includes(url.hostname)) {
        event.respondWith(cacheFirst(request));
        return;
    }
    if (url.origin !== self.location.origin) return;

    // Account data and pages: leave to the browser (network only). Do not cache.
    const PRIVATE_PREFIXES = ['/accounts/', '/api/me/', '/api/my-favourites/', '/admin/'];
    if (PRIVATE_PREFIXES.some((prefix) => url.pathname.startsWith(prefix))) return;

    const shell = url.pathname === '/' || url.pathname === '/manifest.webmanifest' || url.pathname.startsWith('/static/');
    if (shell || DATA.includes(url.pathname)) {
        event.respondWith(networkFirst(request));
    }
});
