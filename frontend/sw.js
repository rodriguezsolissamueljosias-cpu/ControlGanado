const CACHE_NAME = "control-ganado-shell-v12";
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
        )).then(() => {
            if (!self.registration.pushManager) {
                return;
            }
            return self.registration.pushManager.getSubscription()
                .then((suscripcion) => (
                    suscripcion ? suscripcion.unsubscribe() : undefined
                ))
                .catch((error) => {
                    console.error(
                        "No se pudo quitar la suscripción push anterior.",
                        error
                    );
                });
        }).then(() => self.clients.claim())
    );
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
