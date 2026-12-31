// RECALL service worker: keeps the app shell (page, scripts, styles, fonts, icons) so the installed app opens
// while the server is unreachable. It never touches data: the API, event streams, logins, uploads, downloads,
// media and transcripts always go straight to the network. Served at /sw.js (scope /) by src/web/app.py, which
// replaces the version below so every release gets a fresh cache.
"use strict";

const CACHE_PREFIX = "recall-shell-";
const VERSION = "__RECALL_VERSION__";
const CACHE_NAME = CACHE_PREFIX + VERSION;

const SHELL = [
  "/",
  "/static/style.css",
  "/static/filepanel.css",
  "/static/gitprojects.js",
  "/static/gitchanges.js",
  "/static/gitchangesview.js",
  "/static/gitstatusrefresh.js",
  "/static/githistory.js",
  "/static/githistoryview.js",
  "/static/gitcommit.js",
  "/static/gitcommitview.js",
  "/static/diffviewer.js",
  "/static/gitdifftab.js",
  "/static/filepanel.js",
  "/static/attachments.js",
  "/static/explorerlinks.js",
  "/static/splitview.js",
  "/static/turnrail.js",
  "/static/dashboard.js",
  "/static/app.js",
  "/static/appearance.js",
  "/static/settings-search.js",
  "/static/vendor/marked.umd.js",
  "/static/vendor/purify.min.js",
  "/static/vendor/highlight.min.js",
  "/static/vendor/panzoom.min.js",
  "/static/fonts/inter.woff2",
  "/static/fonts/fraunces.woff2",
  "/static/fonts/geist-mono.woff2",
  "/static/icons/manifest.webmanifest",
  "/static/icons/favicon-32.png",
  "/static/icons/apple-touch-icon-180.png",
  "/static/icons/icon-192.png",
  "/static/icons/icon-512.png",
  "/static/icons/recall-logo.svg",
];

// What this worker must never answer or store, even if it were ever listed above.
const NEVER_PREFIXES = ["/api/", "/static/uploads/", "/static/media/"];

const OFFLINE_PAGE = `<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>RECALL</title>
<style>
  body { margin: 0; min-height: 100vh; display: grid; place-items: center; font: 16px system-ui, sans-serif;
         background: #010911; color: #e8e8ea; text-align: center; }
  p { opacity: .7; margin: .4em 0 0; }
</style></head>
<body><main><h1>RECALL</h1><p>Offline, reconnecting...</p></main>
<script>
  const retry = () => fetch("/", { cache: "no-store" }).then((r) => { if (r.ok) location.reload(); }).catch(() => {});
  addEventListener("online", retry);
  setInterval(retry, 5000);
</script></body></html>`;

function neverHandle(request, url) {
  if (request.method !== "GET") return true; // writes pass through untouched
  if (url.origin !== self.location.origin) return true;
  if (NEVER_PREFIXES.some((prefix) => url.pathname.startsWith(prefix))) return true;
  if ((request.headers.get("accept") || "").includes("text/event-stream")) return true; // SSE
  if (request.headers.has("range")) return true; // media and downloads
  return false;
}

// The page and the stylesheet name every asset as /static/...?v=<VERSION> (src/web/assets.py), so the HTTP cache keeps
// them for a year and this worker answers them from its cache without asking the server.
function versioned(path) {
  return path === "/" ? path : `${path}?v=${VERSION}`;
}

function isShellRequest(request, url) {
  if (request.mode === "navigate") return url.pathname === "/";
  return SHELL.includes(url.pathname);
}

// Where a shell request goes: "page" (network first, so a new release is noticed), "asset" (cache first, current version),
// "network" (a page of an older version still asking for its own URLs, or an unversioned URL: the browser handles it).
function routeFor(request, url) {
  if (neverHandle(request, url) || !isShellRequest(request, url)) return "network";
  if (request.mode === "navigate" || url.pathname === "/") return "page";
  return url.searchParams.get("v") === VERSION ? "asset" : "network";
}

// Only a plain, successful, same-origin answer without a cookie is worth keeping.
function cacheable(response) {
  return response.ok && response.type === "basic" && !response.headers.has("set-cookie")
    && !(response.headers.get("content-type") || "").includes("text/event-stream");
}

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      // Only the page itself is fetched fresh; the versioned assets come from the HTTP cache when the page just loaded them.
      .then((cache) => cache.addAll(SHELL.map((path) => (path === "/" ? new Request(path, { cache: "reload" }) : versioned(path))))),
  );
  // A new version does not take over here: it waits until the page shows its "new version" banner and the user presses Reload,
  // which posts SKIP_WAITING. The very first install has no older worker, so it activates by itself.
});

self.addEventListener("message", (event) => {
  if (!event.data) return;
  if (event.data.type === "SKIP_WAITING") self.skipWaiting();
  // the page asks which version this worker is, to tell a worker it already runs from a newer one
  if (event.data.type === "GET_VERSION" && event.ports && event.ports[0]) event.ports[0].postMessage({ version: VERSION });
});

// A notification the page showed: focus the app and tell the page which chat (or the automations) to open.
self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const data = event.notification.data || {};
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((list) => {
      const page = list.find((client) => "focus" in client);
      if (!page) return self.clients.openWindow("/");
      page.postMessage({ type: "OPEN_FROM_NOTIFICATION", ...data });
      return page.focus();
    }),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((names) => Promise.all(names.filter((n) => n.startsWith(CACHE_PREFIX) && n !== CACHE_NAME).map((n) => caches.delete(n))))
      .then(() => self.clients.claim()),
  );
});

async function networkFirst(request, url) {
  const cache = await caches.open(CACHE_NAME);
  const key = request.mode === "navigate" ? "/" : request;
  try {
    const response = await fetch(request);
    if (cacheable(response)) await cache.put(key, response.clone());
    else if ([502, 503, 504].includes(response.status)) {
      const kept = await cache.match(key);
      if (kept) return kept; // the proxy answers while the server is down
    }
    return response;
  } catch (err) {
    const kept = await cache.match(key);
    if (kept) return kept;
    if (request.mode === "navigate") {
      return new Response(OFFLINE_PAGE, { status: 503, headers: { "Content-Type": "text/html; charset=utf-8" } });
    }
    throw err;
  }
}

// A versioned asset never changes: answer from the cache, fetch and keep it once when missing.
async function cacheFirst(request) {
  const cache = await caches.open(CACHE_NAME);
  const kept = await cache.match(request);
  if (kept) return kept;
  const response = await fetch(request);
  if (cacheable(response)) await cache.put(request, response.clone());
  return response;
}

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  const route = routeFor(event.request, url);
  if (route === "network") return; // the browser handles it
  event.respondWith(route === "asset" ? cacheFirst(event.request) : networkFirst(event.request, url));
});
