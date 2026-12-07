// Voice calls in chat, using WebRTC.
//
// The audio travels directly between the two browsers. The server (the
// /chat/<id>/call route in app.py) only passes along each side's connection
// description, called an SDP:
//   1. The caller makes an "offer" and POSTs it.
//   2. The other person's page, which checks every 2 seconds, sees the call
//      ringing. If they accept, it makes an "answer" and POSTs it.
//   3. The caller's page sees the answer, and the browsers connect.
// To keep things simple we wait until each browser has gathered all of its
// network addresses ("ICE candidates") before sending its SDP, so the
// addresses travel inside the SDP and no separate exchange is needed.
//
// AI citation: this file was generated with the help of Claude (Anthropic).

(function () {
    const panel = document.getElementById("call-panel");
    const callButton = document.getElementById("call-button");
    if (!panel || !callButton) {
        return;
    }
    if (!window.RTCPeerConnection || !navigator.mediaDevices) {
        callButton.hidden = true;  // this browser can't do calls
        return;
    }

    const url = `/chat/${panel.dataset.chat}/call`;
    const name = panel.dataset.name;
    const statusText = panel.querySelector("[data-status]");
    const acceptButton = panel.querySelector("[data-accept]");
    const declineButton = panel.querySelector("[data-decline]");
    const hangupButton = panel.querySelector("[data-hangup]");
    const remoteAudio = document.getElementById("remote-audio");

    let peer = null;          // the RTCPeerConnection
    let microphone = null;    // our audio stream
    let callId = null;        // the server's id for the current call
    let role = null;          // "caller" or "callee"
    let pendingOffer = null;  // an incoming call's offer, until we accept
    let startedAt = null;
    let clock = null;

    // Show the panel in one of its states: idle, calling, incoming, active.
    function show(state, text) {
        panel.hidden = state === "idle";
        statusText.textContent = text || "";
        acceptButton.hidden = state !== "incoming";
        declineButton.hidden = state !== "incoming";
        hangupButton.hidden = state !== "calling" && state !== "active";
        callButton.disabled = state !== "idle";
    }

    async function send(body) {
        const response = await fetch(url, {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify(body),
        });
        const data = await response.json().catch(() => ({}));
        return {ok: response.ok, ...data};
    }

    // Get the microphone and create the connection.
    async function prepare() {
        microphone = await navigator.mediaDevices.getUserMedia({audio: true});
        peer = new RTCPeerConnection({iceServers: [{urls: "stun:stun.l.google.com:19302"}]});
        microphone.getTracks().forEach(track => peer.addTrack(track, microphone));
        peer.ontrack = event => { remoteAudio.srcObject = event.streams[0]; };
    }

    // Wait (up to 3 seconds) until all network addresses are in our SDP.
    function addressesGathered() {
        return new Promise(resolve => {
            if (peer.iceGatheringState === "complete") {
                return resolve();
            }
            peer.addEventListener("icegatheringstatechange", () => {
                if (peer.iceGatheringState === "complete") {
                    resolve();
                }
            });
            setTimeout(resolve, 3000);
        });
    }

    function cleanUp() {
        if (microphone) {
            microphone.getTracks().forEach(track => track.stop());
        }
        if (peer) {
            peer.close();
        }
        clearInterval(clock);
        peer = microphone = callId = role = pendingOffer = startedAt = null;
        show("idle");
    }

    function connected() {
        startedAt = Date.now();
        show("active", "On call · 0:00");
        clock = setInterval(() => {
            const seconds = Math.floor((Date.now() - startedAt) / 1000);
            statusText.textContent = `On call · ${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
        }, 1000);
    }

    async function startCall() {
        show("calling", "Connecting your microphone...");
        try {
            await prepare();
        } catch (error) {
            cleanUp();
            alert("Harvard Hinge needs microphone access to make a call.");
            return;
        }
        await peer.setLocalDescription(await peer.createOffer());
        await addressesGathered();
        const result = await send({action: "start", sdp: peer.localDescription.sdp});
        if (!result.ok) {
            cleanUp();
            alert(result.error || "Couldn't start the call.");
            return;
        }
        callId = result.id;
        role = "caller";
        show("calling", `Calling ${name}...`);
    }

    async function acceptCall() {
        show("incoming", "Connecting...");
        try {
            await prepare();
        } catch (error) {
            alert("Harvard Hinge needs microphone access to answer.");
            return endCall("decline");
        }
        await peer.setRemoteDescription({type: "offer", sdp: pendingOffer});
        await peer.setLocalDescription(await peer.createAnswer());
        await addressesGathered();
        const result = await send({action: "answer", id: callId, sdp: peer.localDescription.sdp});
        if (!result.ok) {
            cleanUp();
            return;
        }
        role = "callee";
        connected();
    }

    async function endCall(action) {
        if (callId) {
            await send({action: action, id: callId});
        }
        cleanUp();
        location.reload();  // show the call record in the chat
    }

    // Every 2 seconds: is someone calling? Did they answer? Did they hang up?
    async function check() {
        const data = await fetch(url).then(r => r.json()).catch(() => null);
        if (!data) {
            return;
        }
        const call = data.call;
        if (!call) {
            if (callId) {        // the other person hung up, or nobody answered
                cleanUp();
                location.reload();
            }
            return;
        }
        if (call.incoming && call.status === "ringing" && !callId) {
            callId = call.id;
            pendingOffer = call.offer;
            show("incoming", `${name} is calling...`);
        }
        if (role === "caller" && call.status === "active" && call.answer && peer.signalingState === "have-local-offer") {
            await peer.setRemoteDescription({type: "answer", sdp: call.answer});
            connected();
        }
    }

    callButton.addEventListener("click", startCall);
    acceptButton.addEventListener("click", acceptCall);
    declineButton.addEventListener("click", () => endCall("decline"));
    hangupButton.addEventListener("click", () => endCall("end"));
    window.addEventListener("beforeunload", () => {
        if (callId && role) {
            navigator.sendBeacon(url, new Blob([JSON.stringify({action: "end", id: callId})], {type: "application/json"}));
        }
    });

    show("idle");
    check();
    setInterval(check, 2000);
})();
