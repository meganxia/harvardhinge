// Harvard Hinge's service worker (AI citation: written with Claude).
//
// It makes the site installable as an app (Add to Home Screen) and shows
// push notifications (see push.py) even when the app is closed. It doesn't
// cache pages: everything always comes fresh from the server.

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", event => event.waitUntil(self.clients.claim()));

self.addEventListener("push", event => {
    let data = {};
    try {
        data = event.data ? event.data.json() : {};
    } catch (error) {
        data = {body: event.data ? event.data.text() : ""};
    }
    event.waitUntil(self.registration.showNotification(data.title || "Harvard Hinge", {
        body: data.body || "",
        icon: "/static/icons/icon-192.png",
        badge: "/static/icons/icon-192.png",
        data: {url: data.url || "/"},
    }));
});

// Tapping a notification opens the app (or the tab that's already open) on that page.
self.addEventListener("notificationclick", event => {
    event.notification.close();
    const url = new URL(event.notification.data.url || "/", self.location.origin).href;
    event.waitUntil((async () => {
        const windows = await self.clients.matchAll({type: "window", includeUncontrolled: true});
        for (const client of windows) {
            if (new URL(client.url).origin === self.location.origin && "focus" in client) {
                await client.focus();
                if ("navigate" in client) {
                    return client.navigate(url);
                }
                return;
            }
        }
        return self.clients.openWindow(url);
    })());
});
