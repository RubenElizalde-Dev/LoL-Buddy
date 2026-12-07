// LoL Buddy en el celular: recibe los avisos de tu PC (aunque el celular este bloqueado).
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));

self.addEventListener("push", e => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch (err) { d = {body: e.data && e.data.text()}; }
  e.waitUntil((async () => {
    if (d.url) {   // la direccion de tu PC cambia al reiniciar LoL Buddy: cada aviso trae la actual
      try {
        const c = await caches.open("lb");
        const r = await c.match("cfg");
        const cfg = r ? await r.json() : {};
        if (cfg.k) { cfg.u = d.url; await c.put("cfg", new Response(JSON.stringify(cfg))); }
      } catch (err) {}
    }
    const wins = await self.clients.matchAll({type: "window", includeUncontrolled: true});
    wins.forEach(w => w.postMessage({type: "push", data: d}));
    await self.registration.showNotification(d.title || "LoL Buddy", {
      body: d.body || "", tag: d.tag || "lb", renotify: !d.silent, silent: !!d.silent, icon: "icon-256.png",
      vibrate: d.silent ? [] : [220, 90, 220], requireInteraction: d.tag === "lb-choice", data: d, timestamp: d.at || Date.now()
    });
  })());
});

self.addEventListener("notificationclick", e => {
  e.notification.close();
  e.waitUntil((async () => {
    const scope = self.registration.scope;
    const wins = await self.clients.matchAll({type: "window", includeUncontrolled: true});
    const w = wins.find(c => c.url.startsWith(scope));
    if (w) { await w.focus(); w.postMessage({type: "push"}); return; }
    await self.clients.openWindow(scope);
  })());
});
