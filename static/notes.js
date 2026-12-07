// AI citation: written with the help of Claude (Anthropic).
// Notes on Huzz Hunter: if a note is longer than its bubble, roll it
// sideways like a ticker (see .rolling in styles.css) instead of cutting it
// off with "...". The text is doubled so the loop has no gap.
document.querySelectorAll(".status-row .status-text").forEach(function (box) {
    if (box.scrollWidth <= box.clientWidth + 1 || document.body.classList.contains("reduce-motion")
            || window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
        return;
    }
    const text = box.textContent;
    const track = document.createElement("span");
    track.className = "roll-track";
    for (let i = 0; i < 2; i++) {
        const copy = document.createElement("span");
        copy.textContent = text;
        if (i) copy.setAttribute("aria-hidden", "true");
        track.appendChild(copy);
    }
    box.textContent = "";
    box.appendChild(track);
    box.classList.add("rolling");
    // About 30 pixels a second, whatever the length.
    box.style.setProperty("--roll", Math.max(4, track.scrollWidth / 2 / 30) + "s");
});
