// Notifications: "You have a new secret admirer", "It's a match!", "Your Weekly Match is here".
//
// Every 8 seconds, ask the server for anything new (/notifications/poll,
// which sends each notification only once). If the person allowed browser
// notifications (Settings, or the last step of the welcome walkthrough),
// show a real system notification; otherwise show a small banner in the
// page. Either way, tapping it opens the app's home, which shows the
// one-at-a-time full-screen moments (/recap). Each kind has its own sound
// (sounds.js), and a Weekly Match gets a special sparkly banner.
//
// Limitation: these only arrive while Harvard Hinge is open in a tab.
// Notifications with the site closed would need a service worker and a
// push service (Web Push), which is beyond this project.
//
// AI citation: this file was generated with the help of Claude (Anthropic).

(function () {
    const area = document.getElementById("toast-area");
    if (!area) {
        return;
    }

    const SOUNDS = {like: "like", match: "match", connect: "match", huzz: "weekly"};

    function showInPage(item) {
        const toast = document.createElement("a");
        toast.href = "/";
        if (item.kind === "huzz") {
            // Weekly Match: a bigger banner that bursts with sparkles.
            toast.className = "app-toast weekly-toast";
            toast.innerHTML = '<span class="weekly-toast-burst" aria-hidden="true">' + "<i></i>".repeat(12) + '</span>'
                + '<i class="bi hh-cards-fill weekly-toast-icon"></i><span><strong>Weekly Match</strong><span class="d-block" data-text></span></span>';
            toast.querySelector("[data-text]").textContent = item.text;
        } else {
            toast.className = "app-toast";
            toast.innerHTML = '<img src="/static/logo.svg" alt="" width="28" height="28"><span data-text></span>';
            toast.querySelector("[data-text]").textContent = item.text;  // textContent, so names can't inject HTML
        }
        area.appendChild(toast);
        setTimeout(() => toast.remove(), item.kind === "huzz" ? 10000 : 6000);
    }

    function show(item) {
        if (window.hingeSound && SOUNDS[item.kind]) {
            window.hingeSound(SOUNDS[item.kind]);
        }
        if (window.Notification && Notification.permission === "granted" && document.hidden) {
            const notification = new Notification(item.kind === "huzz" ? "✨ Your Weekly Match is here" : "Harvard Hinge",
                                                  {body: item.text, icon: "/static/logo.svg"});
            notification.onclick = () => {
                window.focus();
                location.href = "/";
            };
        } else {
            showInPage(item);
        }
    }

    async function check() {
        const items = await fetch("/notifications/poll").then(r => r.json()).catch(() => []);
        items.forEach(show);
    }

    // Any button with data-enable-notifications asks for permission.
    // On iPhone, notifications only work once Harvard Hinge is on the Home Screen.
    const iphone = /iPhone|iPad|iPod/.test(navigator.userAgent);
    const installed = window.matchMedia("(display-mode: standalone)").matches || navigator.standalone;
    document.querySelectorAll("[data-enable-notifications]").forEach(button => {
        if (!window.Notification) {
            button.disabled = true;
            button.textContent = iphone && !installed
                ? "First add Harvard Hinge to your Home Screen (Share → Add to Home Screen)"
                : "This browser doesn't support notifications";
            return;
        }
        if (Notification.permission === "granted") {
            button.textContent = "Notifications are on ✓";
        }
        button.addEventListener("click", async () => {
            const result = await Notification.requestPermission();
            if (result === "granted" && window.hingePush) {
                await window.hingePush.enable();   // also when the app is closed (static/pwa.js)
            }
            button.textContent = result === "granted" ? "Notifications are on ✓" : "Notifications are blocked in your browser settings";
        });
    });

    setTimeout(check, 1500);
    setInterval(check, 8000);
})();
