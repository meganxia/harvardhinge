// Notification sounds (AI citation: written with Claude).
//
// window.hingeSound("like" | "match" | "weekly") plays one of the sounds in
// static/sounds/ (made by make_sounds.py): a soft double "bloop" for a
// secret admirer, a bright arpeggio when you like each other, and a
// sparkly shimmer for your Weekly Match. Turn them off in Settings →
// Notifications (the page's <body data-sounds="off">).
//
// Browsers only let a page play sound after you've used the site, so the
// very first sound on a fresh visit may be skipped. That's expected.
(function () {
    const cache = {};
    window.hingeSound = function (name) {
        if (document.body.dataset.sounds === "off") {
            return;
        }
        const audio = cache[name] || (cache[name] = new Audio(`/static/sounds/${name}.wav`));
        audio.currentTime = 0;
        audio.volume = 0.7;
        audio.play().catch(() => {});   // blocked until the person has tapped something: skip quietly
    };
    // Full-screen moments say which sound goes with them: <div data-sound="match">.
    const moment = document.querySelector("[data-sound]");
    if (moment) {
        setTimeout(() => window.hingeSound(moment.dataset.sound), Number(moment.dataset.soundDelay || 150));
    }
})();
