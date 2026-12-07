// Voice messages in chat.
//
// Uses the browser's built-in MediaRecorder: tap the mic to record, then
// Send (or Cancel). The recording is uploaded to /chat/<id>/voice, which
// checks it's really audio and saves it. Recordings stop at 2 minutes.
//
// AI citation: this file was generated with the help of Claude (Anthropic).

(function () {
    const micButton = document.getElementById("voice-button");
    const bar = document.getElementById("voice-recording");
    const composer = document.getElementById("composer");
    if (!micButton || !bar) {
        return;
    }
    if (!window.MediaRecorder || !navigator.mediaDevices) {
        micButton.hidden = true;  // this browser can't record
        return;
    }

    const MAX_SECONDS = 120;
    const timeText = bar.querySelector("[data-time]");
    let recorder = null;
    let microphone = null;
    let chunks = [];
    let startedAt = 0;
    let clock = null;
    let cancelled = false;

    async function start() {
        try {
            microphone = await navigator.mediaDevices.getUserMedia({audio: true});
        } catch (error) {
            alert("Harvard Hinge needs microphone access to record a voice message.");
            return;
        }
        recorder = new MediaRecorder(microphone);
        chunks = [];
        cancelled = false;
        recorder.ondataavailable = event => chunks.push(event.data);
        recorder.onstop = upload;
        recorder.start();

        startedAt = Date.now();
        bar.hidden = false;
        composer.classList.add("d-none");
        clock = setInterval(tick, 250);
    }

    function tick() {
        const seconds = Math.floor((Date.now() - startedAt) / 1000);
        timeText.textContent = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
        if (seconds >= MAX_SECONDS) {
            stop();
        }
    }

    function stop() {
        clearInterval(clock);
        if (recorder && recorder.state !== "inactive") {
            recorder.stop();
        }
        microphone.getTracks().forEach(track => track.stop());
    }

    async function upload() {
        bar.hidden = true;
        composer.classList.remove("d-none");
        if (cancelled) {
            return;
        }
        const form = new FormData();
        form.append("audio", new Blob(chunks, {type: recorder.mimeType}), "voice-message");
        const response = await fetch(`/chat/${micButton.dataset.chat}/voice`, {method: "POST", body: form});
        if (!response.ok) {
            const data = await response.json().catch(() => ({}));
            alert(data.error || "Couldn't send your voice message.");
        }
        location.reload();
    }

    micButton.addEventListener("click", start);
    bar.querySelector("[data-send]").addEventListener("click", stop);
    bar.querySelector("[data-cancel]").addEventListener("click", () => {
        cancelled = true;
        stop();
    });
})();
