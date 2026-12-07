// Counts down to the Weekly Match reveal. Any element with
// data-countdown="<ISO time>" gets its [data-unit] children updated every
// second. When it reaches zero while you watch, the page reloads once: the
// server then runs the matching and shows the reveal. A countdown that is
// already at zero when the page opens never reloads (that would loop).
//
// AI citation: this file was generated with the help of Claude (Anthropic).

(function () {
    document.querySelectorAll("[data-countdown]").forEach(element => {
        const deadline = new Date(element.dataset.countdown).getTime();
        const reloadAtZero = deadline > Date.now();
        const units = {
            days: element.querySelector('[data-unit="days"]'),
            hours: element.querySelector('[data-unit="hours"]'),
            minutes: element.querySelector('[data-unit="minutes"]'),
            seconds: element.querySelector('[data-unit="seconds"]'),
        };

        function tick() {
            let left = Math.max(0, Math.floor((deadline - Date.now()) / 1000));
            if (left === 0) {
                clearInterval(timer);
                if (reloadAtZero) {
                    setTimeout(() => location.reload(), 1500);
                }
            }
            if (units.days) {          // without a days box, hours just keep counting up
                units.days.textContent = Math.floor(left / 86400);
                left %= 86400;
            }
            units.hours.textContent = Math.floor(left / 3600);
            left %= 3600;
            units.minutes.textContent = String(Math.floor(left / 60)).padStart(2, "0");
            units.seconds.textContent = String(left % 60).padStart(2, "0");
        }

        const timer = setInterval(tick, 1000);
        tick();
    });
})();
