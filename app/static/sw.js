// Service worker: makes the app open and the songs you have used readable without a network.
//
// - App shell (HTML/CSS/JS/icons): precached; network first with a short timeout, so a deploy
//   shows up on the next load and a bad connection falls back to the cache.
// - GET /api/*: network first, cached copy when offline.
// - POST /api/transpose: not cacheable by the Cache API, but it is a pure function of the request
//   body, so each answer is stored under a key derived from a hash of the body. The transposition
//   logic stays on the server; the cache just remembers what it answered.
//
// Bump VERSION when the shape of cached data changes. The list below must match the files in
// app/static (a test checks it).

const VERSION = 'v2';
const SHELL_CACHE = `shell-${VERSION}`;
const API_CACHE = `api-${VERSION}`;
// Recorded guitar notes never change (one file per note), so they live in their own cache and
// are served cache-first; they are not part of PRECACHE because they are fetched when needed.
const SAMPLES_CACHE = 'samples-v1';
const SHELL_TIMEOUT_MS = 3000;
const API_TIMEOUT_MS = 5000;

const PRECACHE = [
  '/',
  '/css/app.css',
  '/icons/apple-touch-icon.png',
  '/icons/icon-192.png',
  '/icons/icon-512.png',
  '/icons/icon-maskable-512.png',
  '/js/api.js',
  '/js/audio.js',
  '/js/autoscroll.js',
  '/js/chordpop.js',
  '/js/dom.js',
  '/js/main.js',
  '/js/playlistmenu.js',
  '/js/popover.js',
  '/js/samples.js',
  '/js/search.js',
  '/js/storage.js',
  '/js/theme.js',
  '/js/thememenu.js',
  '/js/tunings.js',
  '/js/views/batch.js',
  '/js/views/editor.js',
  '/js/views/list.js',
  '/js/views/login.js',
  '/js/views/playlist.js',
  '/js/views/playlists.js',
  '/js/views/reader.js',
  '/js/views/tuner.js',
  '/js/voice.js',
  '/manifest.webmanifest',
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches
      .open(SHELL_CACHE)
      .then((cache) => cache.addAll(PRECACHE.map((url) => new Request(url, { cache: 'reload' }))))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((names) =>
        Promise.all(
          names
            .filter((n) => ![SHELL_CACHE, API_CACHE, SAMPLES_CACHE].includes(n))
            .map((n) => caches.delete(n)),
        ),
      )
      .then(() => self.clients.claim()),
  );
});

self.addEventListener('message', (event) => {
  // Sent on sign-out: the cached songs belong to the signed-in user.
  if (event.data?.type === 'clear-api') event.waitUntil(caches.delete(API_CACHE));
});

self.addEventListener('fetch', (event) => {
  const { request } = event;
  const url = new URL(request.url);
  if (url.origin !== location.origin) return;

  if (url.pathname.startsWith('/samples/') && request.method === 'GET') {
    event.respondWith(cacheFirst(request));
  } else if (url.pathname === '/api/transpose' && request.method === 'POST') {
    event.respondWith(transpose(request));
  } else if (url.pathname.startsWith('/api/')) {
    if (request.method === 'GET') event.respondWith(networkFirst(request, API_CACHE, API_TIMEOUT_MS));
    else event.respondWith(mutate(request, url));
  } else if (request.method === 'GET') {
    event.respondWith(shell(request));
  }
});

function withTimeout(promise, ms) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('timeout')), ms);
    promise.then(
      (value) => {
        clearTimeout(timer);
        resolve(value);
      },
      (error) => {
        clearTimeout(timer);
        reject(error);
      },
    );
  });
}

async function networkFirst(request, cacheName, timeoutMs, cacheKey = request) {
  const cache = await caches.open(cacheName);
  // The timeout only decides when to give up waiting and use the cache; the fetch itself
  // keeps going, so a slow response still refreshes the cache.
  const pending = fetch(request.clone());
  pending.then((response) => response.ok && cache.put(cacheKey, response.clone())).catch(() => {});
  try {
    return await withTimeout(
      pending.then((response) => response.clone()),
      timeoutMs,
    );
  } catch {
    const cached = await cache.match(cacheKey);
    if (cached) return cached;
    try {
      // Nothing saved: a slow answer is still better than an error.
      return (await pending).clone();
    } catch {
      return offlineResponse();
    }
  }
}

async function cacheFirst(request) {
  const cache = await caches.open(SAMPLES_CACHE);
  const cached = await cache.match(request);
  if (cached) return cached;
  const response = await fetch(request);
  if (response.ok) cache.put(request, response.clone()).catch(() => {});
  return response;
}

function shell(request) {
  // Every navigation is the single-page app; routing happens in the hash.
  const key = request.mode === 'navigate' ? new Request('/') : request;
  return networkFirst(request, SHELL_CACHE, SHELL_TIMEOUT_MS, key);
}

async function transpose(request) {
  const body = await request.clone().text();
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(body));
  const hash = Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('');
  return networkFirst(request, API_CACHE, API_TIMEOUT_MS, new Request(`/__cache/transpose/${hash}`));
}

async function mutate(request, url) {
  const response = await fetch(request);
  if (response.ok && url.pathname.startsWith('/api/songs')) {
    // The library changed: drop the stale copies of the list and of this song.
    const cache = await caches.open(API_CACHE);
    const keys = await cache.keys();
    await Promise.all(
      keys
        .filter((k) => {
          const path = new URL(k.url).pathname;
          return path === '/api/songs' || path === url.pathname;
        })
        .map((k) => cache.delete(k)),
    );
  }
  return response;
}

function offlineResponse() {
  return new Response(JSON.stringify({ detail: 'You are offline and this is not saved yet' }), {
    status: 503,
    headers: { 'Content-Type': 'application/json' },
  });
}
