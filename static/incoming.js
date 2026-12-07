// On every page: check every 4 seconds whether someone is calling, and if
// so show a banner linking to that chat, where the call can be answered.
// (Inside that chat, static/call.js shows the call itself instead.)
//
// AI citation: this file was generated with the help of Claude (Anthropic).

(function () {
    const banner = document.getElementById("incoming-call");
    if (!banner) {
        return;
    }
    const panel = document.getElementById("call-panel");
    const currentChat = panel ? panel.dataset.chat : null;

    async function check() {
        const data = await fetch("/calls/incoming").then(r => r.json()).catch(() => null);
        const call = data && data.call;
        if (call && String(call.chat_id) !== currentChat) {
            banner.querySelector("[data-caller]").textContent = call.caller;
            banner.href = `/chat/${call.chat_id}`;
            banner.hidden = false;
        } else {
            banner.hidden = true;
        }
    }

    check();
    setInterval(check, 4000);
})();
