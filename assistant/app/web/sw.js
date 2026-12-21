// Service Worker: App-Hülle offline bereithalten + Push-Benachrichtigungen anzeigen
const CACHE = "ypa-v2.24";
const SHELL = ["/app/", "/app/manifest.webmanifest", "/app/ypa-192.png", "/app/ypa-180.png"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE && k !== API_CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

// Offline: diese Daten werden nach jedem erfolgreichen Laden gespeichert und ohne Netz von hier gezeigt
const API_CACHE = "ypa-api";
const OFFLINE_API = ["/app/api/me", "/app/api/today", "/app/api/todos", "/app/api/history", "/app/api/account",
  "/app/api/lights", "/app/api/setup", "/app/api/messages"];

function offlineCopy(r) {
  const h = new Headers(r.headers); h.set("X-Offline", "1");
  return r.blob().then((b) => new Response(b, { status: r.status, statusText: r.statusText, headers: h }));
}

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  if (url.pathname.startsWith("/app/api/")) {
    if (!OFFLINE_API.includes(url.pathname)) return;
    const isMsgs = url.pathname === "/app/api/messages";
    const keep = !isMsgs || url.searchParams.get("after") === "0";
    e.respondWith(fetch(e.request).then((r) => {
      if (r.ok && keep) { const copy = r.clone(); caches.open(API_CACHE).then((c) => c.put(e.request, copy)); }
      return r;
    }).catch(() => caches.open(API_CACHE).then((c) => c.match(e.request, { ignoreSearch: isMsgs }))
      .then((hit) => hit ? offlineCopy(hit) : new Response(JSON.stringify({ detail: "Offline – keine gespeicherten Daten" }),
        { status: 503, headers: { "Content-Type": "application/json", "X-Offline": "1" } }))));
    return;
  }
  if (url.pathname.startsWith("/app/files/")) return;
  // App-Hülle und Logos: sofort aus dem Speicher (schneller Start), im Hintergrund die neueste Version holen
  const cacheIt = SHELL.includes(url.pathname) || url.pathname.startsWith("/app/logo/");
  // Admin- und Nutzer-App teilen sich dieselbe Hülle (/app/ und /app/?admin=1)
  const key = url.pathname === "/app/" ? "/app/" : e.request;
  const network = fetch(e.request).then((r) => {
    if (r.ok && cacheIt) { const copy = r.clone(); caches.open(CACHE).then((c) => c.put(key, copy)); }
    return r;
  });
  // App öffnen: sofort die gespeicherte Hülle (kein Warten aufs Netz), im Hintergrund die neueste holen.
  // Neue Versionen kommen trotzdem gleich an: jede Version hat einen neuen Service Worker, der die Hülle frisch
  // speichert und die App neu lädt (controllerchange).
  if (url.pathname === "/app/" && e.request.mode === "navigate") {
    e.respondWith(caches.match(key).then((hit) => {
      if (hit) { e.waitUntil(network.catch(() => {})); return hit; }
      return network.catch(() => new Response("Offline", { status: 503 }));
    }));
    return;
  }
  // Sonst (z. B. Update-Prüfung): zuerst das Netz, nach 3 Sekunden ohne Antwort die gespeicherte Version
  if (url.pathname === "/app/") {
    e.respondWith(new Promise((resolve) => {
      let done = false;
      const fallback = () => caches.match(key).then((hit) => { if (!done) { done = true; resolve(hit || network); } });
      const timer = setTimeout(fallback, 3000);
      network.then((r) => { if (!done) { done = true; clearTimeout(timer); resolve(r); } }).catch(() => { clearTimeout(timer); fallback(); });
    }));
    return;
  }
  if (cacheIt) {
    e.respondWith(caches.match(key).then((hit) => {
      if (hit) { e.waitUntil(network.catch(() => {})); return hit; }
      return network.catch(() => caches.match("/app/"));
    }));
    return;
  }
  e.respondWith(network.catch(() => caches.match(e.request).then((hit) => hit || caches.match("/app/"))));
});

self.addEventListener("push", (e) => {
  let d = {};
  try { d = e.data.json(); } catch (_) { d = { body: e.data ? e.data.text() : "" }; }
  e.waitUntil(self.registration.showNotification(d.title || "YPA", {
    body: d.body || "", icon: "/app/ypa-192.png", badge: "/app/ypa-192.png", data: { url: d.url || "/app/#chat" },
  }));
});

self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const target = (e.notification.data && e.notification.data.url) || "/app/";
  e.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((list) => {
    for (const c of list) { if (c.url.includes("/app/")) { c.navigate(target); return c.focus(); } }
    return self.clients.openWindow(target);
  }));
});
