// Profile pop-ups on computers (AI citation: written with Claude).
//
// On a wide screen, clicking any link to /profile/<id> opens that profile in
// a pop-up window (an iframe showing /profile/<id>?embed=1, which has no tab
// bar and opens its links in this main window). On a phone it's a normal
// page with a Back button.
(function () {
    const popup = document.getElementById("profile-popup");
    if (!popup) {
        return;
    }
    const frame = popup.querySelector("iframe");
    const wide = window.matchMedia("(min-width: 768px)");

    document.addEventListener("click", function (event) {
        const link = event.target.closest('a[href^="/profile/"]');
        if (!link || !wide.matches || event.metaKey || event.ctrlKey || event.shiftKey) {
            return;  // phones, and "open in new tab", get the normal page
        }
        event.preventDefault();
        // Pass this page's light or dark mode, so the pop-up always matches it.
        frame.src = link.getAttribute("href") + "?embed=1&theme=" + document.documentElement.dataset.bsTheme;
        bootstrap.Modal.getOrCreateInstance(popup).show();
    });

    // ?popup=/profile/<id>: open that profile's pop-up right away (after
    // Listen along inside a pop-up, so it stays a pop-up), then tidy the URL.
    const params = new URLSearchParams(location.search);
    const reopen = params.get("popup");
    if (reopen) {
        params.delete("popup");
        history.replaceState(null, "", location.pathname + (params.toString() ? "?" + params : "") + location.hash);
        if (/^\/profile\/\d+$/.test(reopen) && wide.matches) {
            frame.src = reopen + "?embed=1&theme=" + document.documentElement.dataset.bsTheme;
            // Bootstrap's script loads after this one.
            document.addEventListener("DOMContentLoaded", () => bootstrap.Modal.getOrCreateInstance(popup).show());
        }
    }

    // Empty the frame when closed, so audio or modals inside it stop.
    popup.addEventListener("hidden.bs.modal", () => { frame.src = "about:blank"; });
})();
