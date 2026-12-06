// Part 2. Service worker, served from /sw.js so its scope is the whole site.
// - App shell (page, manifest, icons, /static/) and the last map data: network first, cache as the offline fallback.
// - Part 4: Leaflet, Leaflet-Geoman, marker-cluster and Bootstrap are self-hosted under /static/vendor/ and precached,
//   so the map works offline and the demo does not depend on unpkg or jsDelivr.
// - Live buses (/api/bus-vehicles/), bike alerts (/api/stations/geofence/), walking routes (/api/route/)
//   and every non-GET request (area search is a POST) are never cached.
// - Part 3: login pages (/accounts/...), /api/me/ and /api/my-favourites/ are network only, never cached.
//   The map page HTML is the same for everyone (login state is fetched from /api/me/), so caching it is safe.
const CACHE = 'dublin-bike-v7';
const DATA = ['/api/stations/', '/api/bus-routes/', '/api/bus-stops/', '/api/lanes/', '/api/parks/'];
const SHELL = [
    '/',
    '/manifest.webmanifest',
    '/static/css/ui.css',
    '/static/js/ui.js',
    '/static/js/map-tools.js',
    '/static/js/insights.js',
    '/static/icons/icon-192.png',
    '/static/icons/icon-512.png',
    '/static/vendor/bootstrap/bootstrap.min.css',
    '/static/vendor/bootstrap/bootstrap.bundle.min.js',
    '/static/vendor/leaflet/leaflet.css',
    '/static/vendor/leaflet/leaflet.js',
    '/static/vendor/leaflet/images/layers.png',
    '/static/vendor/leaflet/images/layers-2x.png',
    '/static/vendor/leaflet/images/marker-icon.png',
    '/static/vendor/leaflet/images/marker-icon-2x.png',
    '/static/vendor/leaflet/images/marker-shadow.png',
    '/static/vendor/markercluster/MarkerCluster.css',
    '/static/vendor/markercluster/leaflet.markercluster.js',
    '/static/vendor/geoman/leaflet-geoman.css',
    '/static/vendor/geoman/leaflet-geoman.min.js'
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

self.addEventListener('fetch', (event) => {
    const request = event.request;
    if (request.method !== 'GET') return;
    const url = new URL(request.url);

    if (url.origin !== self.location.origin) return;

    // Account data and pages: leave to the browser (network only). Do not cache.
    const PRIVATE_PREFIXES = ['/accounts/', '/api/me/', '/api/my-favourites/', '/admin/'];
    if (PRIVATE_PREFIXES.some((prefix) => url.pathname.startsWith(prefix))) return;

    const shell = url.pathname === '/' || url.pathname === '/manifest.webmanifest' || url.pathname.startsWith('/static/');
    if (shell || DATA.includes(url.pathname)) {
        event.respondWith(networkFirst(request));
    }
});
