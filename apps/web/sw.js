const CACHE_NAME = "kisanlog-shell-v26";
const SHELL_ASSETS = [
  "/",
  "/index.html",
  "/styles.css",
  "/claude-motion.css",
  "/minimal.css",
  "/theme-init.js",
  "/app.js",
  "/claude-motion.js",
  "/officer-dashboard.css",
  "/officer-dashboard.js",
  "/logo.svg",
  "/icon-192.png",
  "/icon-512.png",
  "/audio-worklet.js",
  "/manifest.webmanifest",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(SHELL_ASSETS)),
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k.startsWith("kisanlog-shell-") && k !== CACHE_NAME).map((k) => caches.delete(k))),
    ).then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/ws/")) {
    return;
  }
  if (url.origin !== self.location.origin || !SHELL_ASSETS.includes(url.pathname) || event.request.method !== "GET") {
    return;
  }
  event.respondWith(
    fetch(event.request)
      .then((resp) => {
        if (resp.ok) {
          const copy = resp.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(event.request, copy));
        }
        return resp;
      })
      .catch(async () => (await caches.match(event.request)) || new Response("Offline", { status: 503 })),
  );
});
