const CACHE_NAME = "control-ganado-shell-v11";
const APP_SHELL = [
    "/",
    "/index.html",
    "/consulta.html",
    "/styles.css",
    "/consulta.css",
    "/config.js",
    "/pwa.js",
    "/app.js",
    "/consulta.js",
    "/manifest.webmanifest",
    "/assets/icon.svg",
    "/assets/icon-192.png",
    "/assets/icon-512.png"
];
const APP_SHELL_PATHS = new Set(APP_SHELL);

self.addEventListener("install", (event) => {
    event.waitUntil(
        caches.open(CACHE_NAME).then((cache) => cache.addAll(APP_SHELL))
    );
});

self.addEventListener("activate", (event) => {
    event.waitUntil(
        caches.keys().then((keys) => Promise.all(
            keys
                .filter((key) => key.startsWith("control-ganado-shell-") && key !== CACHE_NAME)
                .map((key) => caches.delete(key))
        )).then(() => self.clients.claim())
    );
});

self.addEventListener("push", (event) => {
    let payload = {};
    if (event.data) {
        try {
            payload = event.data.json();
        } catch {
            payload = { body: event.data.text() };
        }
    }

    const destino = typeof payload.url === "string"
        ? payload.url
        : "/";
    let url = "/";
    try {
        const candidata = new URL(destino, self.location.origin);
        if (candidata.origin === self.location.origin) {
            url = `${candidata.pathname}${candidata.search}${candidata.hash}`;
        }
    } catch {
        url = "/";
    }

    event.waitUntil(self.registration.showNotification(
        payload.title || "Control Ganado",
        {
            body: payload.body || "Tienes una alerta ganadera pendiente.",
            icon: "/assets/icon-192.png",
            badge: "/assets/icon-192.png",
            tag: payload.tag || "control-ganado-alerta",
            data: { url }
        }
    ));
});

self.addEventListener("notificationclick", (event) => {
    event.notification.close();
    const destino = event.notification.data
        && typeof event.notification.data.url === "string"
        ? event.notification.data.url
        : "/";
    const url = new URL(destino, self.location.origin);
    const urlSegura = url.origin === self.location.origin
        ? url.href
        : self.location.origin;

    event.waitUntil(clients.matchAll({
        type: "window",
        includeUncontrolled: true
    }).then((ventanas) => {
        for (const ventana of ventanas) {
            if (ventana.url.startsWith(self.location.origin)) {
                return ventana.navigate(urlSegura).then(() => ventana.focus());
            }
        }
        return clients.openWindow(urlSegura);
    }));
});

self.addEventListener("fetch", (event) => {
    const request = event.request;
    const url = new URL(request.url);
    if (
        request.method !== "GET" ||
        url.origin !== self.location.origin ||
        !APP_SHELL_PATHS.has(url.pathname)
    ) {
        return;
    }

    event.respondWith(
        caches.open(CACHE_NAME).then(async (cache) => {
            const cached = await cache.match(url.pathname);
            try {
                const response = await fetch(request);
                if (response.ok) {
                    await cache.put(url.pathname, response.clone());
                }
                return response;
            } catch (error) {
                if (cached) {
                    return cached;
                }
                throw error;
            }
        })
    );
});
