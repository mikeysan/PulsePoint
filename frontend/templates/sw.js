// Derived from the files below rather than hand-bumped. The worker is
// cache-first over /static/*, and nothing versions those URLs, so a
// stale name means a returning visitor keeps old JavaScript until
// someone remembers to change it. Rendered by the /sw.js route.
const CACHE_NAME = 'pulsepoint-{{ asset_version }}';

// Precached so a first visit primes a cache the app can fall back on with
// no network. Three deliberate absences:
//
//   '/' — its content changes with every refresh, and precaching it is
//   what let the globe show yesterday's news indefinitely.
//
//   Bootstrap from jsdelivr — cache.addAll is atomic, so one blocked
//   request rejects the install and the app gets no service worker at
//   all. An ad-blocker or a CDN incident on a first visit was enough.
//   It is still cached on demand; see CACHEABLE_ORIGINS.
//
//   Anything versioned by URL, which the browser caches anyway.
const ASSETS_TO_CACHE = [
    '/manifest.json',
    '/static/css/style.min.css',
    '/static/css/globe.css',
    '/static/js/theme.js',
    '/static/js/app-init.js',
    '/static/js/sw-register.js',
    '/static/js/vitals.js',
    '/static/js/time.js',
    '/static/js/bookmarks.js',
    '/static/js/feed.js',
    '/static/js/globe.js',
    '/static/vendor/d3.v7.min.js',
    '/static/vendor/topojson-client.v3.min.js',
    '/static/vendor/countries-110m.json',
    '/static/vendor/newspaper.svg'
];

// Third-party origins this app loads code from. Their URLs carry a version,
// so they are safe to serve from cache indefinitely.
const CACHEABLE_ORIGINS = [
    'https://cdn.jsdelivr.net'
];

// Install event - cache assets
self.addEventListener('install', event => {
    event.waitUntil(
        caches.open(CACHE_NAME)
            .then(cache => {
                console.log('Opened cache');
                return cache.addAll(ASSETS_TO_CACHE);
            })
    );
});

// Activate event - clean up old caches
self.addEventListener('activate', event => {
    event.waitUntil(
        caches.keys().then(cacheNames => {
            return Promise.all(
                cacheNames.map(cacheName => {
                    if (cacheName !== CACHE_NAME) {
                        return caches.delete(cacheName);
                    }
                })
            );
        })
    );
});

/**
 * Store a response for offline use, if it is one worth storing.
 *
 * Opaque and error responses are skipped: caching them would serve the
 * error back on every later visit.
 */
function remember(request, response) {
    if (!response || response.status !== 200) return;
    if (response.type !== 'basic' && response.type !== 'cors') return;

    const copy = response.clone();
    caches.open(CACHE_NAME).then(cache => cache.put(request, copy));
}

/**
 * Ask the network, fall back to the last good copy.
 *
 * For pages and for news: the point is that a reader with a connection
 * sees what was published since their last visit, and a reader without
 * one still sees something.
 */
async function networkFirst(request) {
    try {
        const response = await fetch(request);
        remember(request, response);
        return response;
    } catch (error) {
        const cached = await caches.match(request);
        if (cached) return cached;
        throw error;
    }
}

/**
 * Serve from cache, falling back to the network.
 *
 * For stylesheets, scripts and versioned libraries, which change only
 * when CACHE_NAME changes.
 */
async function cacheFirst(request) {
    const cached = await caches.match(request);
    if (cached) return cached;

    const response = await fetch(request);
    remember(request, response);
    return response;
}

// Fetch event - strategy depends on what is being asked for
self.addEventListener('fetch', event => {
    const request = event.request;

    if (request.method !== 'GET') return;

    let url;
    try {
        url = new URL(request.url);
    } catch (error) {
        return;
    }

    const sameOrigin = url.origin === self.location.origin;

    // Pages and the news behind them.
    if (request.mode === 'navigate'
        || (sameOrigin && url.pathname.startsWith('/api/'))) {
        event.respondWith(networkFirst(request));
        return;
    }

    // This app's own static files, and the libraries it loads by version.
    if ((sameOrigin && url.pathname.startsWith('/static/'))
        || CACHEABLE_ORIGINS.includes(url.origin)) {
        event.respondWith(cacheFirst(request));
        return;
    }

    // Everything else — RSS images, anything a story links to — is left
    // to the browser.
});
