// "Listening along" bar (AI citation: written with Claude).
//
// Every 10 seconds, ask /listen/state what the person you're listening along
// with is playing. When the song changes, swap in Spotify's embedded player
// for the new song (if your own Premium Spotify is connected, the server
// also starts it there, and we say so). If the session ended, hide the bar.
(function () {
    const bar = document.getElementById("listen-bar");
    if (!bar) {
        return;
    }
    const label = bar.querySelector("[data-track]");
    const player = bar.querySelector("[data-player]");
    let current = null;

    async function refresh() {
        const state = await fetch("/listen/state").then(r => r.json()).catch(() => null);
        if (!state) {
            return;
        }
        if (!state.listening) {
            bar.remove();
            return;
        }
        const track = state.track;
        if (!track) {
            label.textContent = " · paused";
            return;
        }
        // textContent, never innerHTML: song titles come from Spotify.
        label.textContent = ` · ${track.title} by ${track.artist}${state.synced ? " · playing on your Spotify" : ""}`;
        if (track.track_id !== current) {
            current = track.track_id;
            const frame = document.createElement("iframe");
            frame.src = `https://open.spotify.com/embed/track/${encodeURIComponent(track.track_id)}?utm_source=harvardhinge`;
            frame.height = 80;
            frame.allow = "autoplay; clipboard-write; encrypted-media; fullscreen; picture-in-picture";
            frame.loading = "lazy";
            frame.title = `${track.title} on Spotify`;
            player.replaceChildren(frame);
        }
    }

    refresh();
    setInterval(refresh, 10000);
})();
