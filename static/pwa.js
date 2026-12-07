// Installing Harvard Hinge as an app, and push notifications (AI citation:
// written with Claude). Registers the service worker (static/sw.js) on every
// page, so phones offer "Add to Home Screen" / "Install app", and keeps this
// device's push subscription (push.py) in step with who's signed in.
(function () {
    if (!("serviceWorker" in navigator)) {
        window.hingePush = {enable: async () => "unsupported"};
        return;
    }
    const signedIn = document.currentScript.dataset.signedIn === "1";
    const ready = navigator.serviceWorker.register("/sw.js", {scope: "/"}).then(() => navigator.serviceWorker.ready);

    function keyBytes(base64) {
        const padded = (base64 + "===".slice((base64.length + 3) % 4)).replace(/-/g, "+").replace(/_/g, "/");
        return Uint8Array.from(atob(padded), c => c.charCodeAt(0));
    }

    async function subscribe() {
        const {key} = await fetch("/push/key").then(r => r.json()).catch(() => ({}));
        if (!key || !("PushManager" in window)) {
            return false;   // push isn't set up on this server: in-page notifications still work
        }
        const registration = await ready;
        let subscription = await registration.pushManager.getSubscription();
        if (!subscription) {
            subscription = await registration.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: keyBytes(key)});
        }
        await fetch("/push/subscribe", {method: "POST", headers: {"Content-Type": "application/json"},
                                        body: JSON.stringify(subscription.toJSON())});
        return true;
    }

    // Called by "Turn on notifications" buttons (static/notify.js) after the
    // person allows notifications.
    window.hingePush = {
        enable: () => subscribe().catch(() => false),
    };

    if (signedIn && window.Notification && Notification.permission === "granted") {
        subscribe().catch(() => {});   // e.g. signed in on a device that allowed notifications before
    } else if (!signedIn) {
        // Nobody's signed in here (they logged out): stop this device getting
        // the last person's notifications.
        ready.then(r => r.pushManager && r.pushManager.getSubscription())
             .then(s => s && s.unsubscribe()).catch(() => {});
    }
})();
