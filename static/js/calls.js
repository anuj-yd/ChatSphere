document.addEventListener("DOMContentLoaded", () => {
  const csrf = document.querySelector('#call-csrf [name="csrfmiddlewaretoken"]')?.value;
  const banner = document.querySelector("#incoming-call");
  const answer = document.querySelector("#incoming-answer");
  const decline = document.querySelector("#incoming-decline");
  const dialog = document.querySelector("#call-dialog");
  const heading = document.querySelector("#call-heading");
  const status = document.querySelector("#call-status");
  const localVideo = document.querySelector("#local-video");
  const remoteVideo = document.querySelector("#remote-video");
  const remoteAudio = document.querySelector("#remote-audio");
  const videoArea = document.querySelector("#call-video-area");
  const mute = document.querySelector("#call-mute");
  const camera = document.querySelector("#call-camera");
  const end = document.querySelector("#call-end");
  const enableSound = document.querySelector("#call-play");
  const layout = document.querySelector("[data-conversation]");
  if (!csrf || !banner || !dialog) return;

  let current = null, incoming = null, local = null, peer = null;
  let cursor = 0, timer = null, incomingTimer = null, offerMade = false, busy = false;
  let queuedCandidates = [];
  const actionURL = (id) => `/chat/calls/${encodeURIComponent(id)}/action/`;
  const signalURL = (id) => `/chat/calls/${encodeURIComponent(id)}/signal/`;

  async function post(url, values) {
    const data = new FormData();
    for (const [key, value] of Object.entries(values)) data.append(key, value);
    const response = await fetch(url, {method: "POST", headers: {"X-CSRFToken": csrf}, body: data, credentials: "same-origin"});
    let result;
    try { result = await response.json(); } catch (_) { throw new Error("Session expired or the server could not respond."); }
    if (!response.ok) throw new Error(result.error || "The call could not be completed.");
    return result;
  }

  function showDialog(title, text) {
    heading.textContent = title; status.textContent = text;
    if (!dialog.open) dialog.showModal();
  }
  function stopMedia() {
    clearTimeout(timer); timer = null;
    if (peer) { peer.onicecandidate = null; peer.ontrack = null; peer.onconnectionstatechange = null; peer.close(); }
    peer = null;
    if (local) local.getTracks().forEach((track) => track.stop());
    local = null; localVideo.srcObject = null; remoteVideo.srcObject = null; remoteAudio.srcObject = null;
    queuedCandidates = []; cursor = 0; offerMade = false;
    videoArea.hidden = true; camera.hidden = true;
    enableSound.hidden = true;
    mute.disabled = true; camera.disabled = true;
    mute.textContent = "Mute"; mute.setAttribute("aria-pressed", "false");
    camera.textContent = "Turn camera off"; camera.setAttribute("aria-pressed", "false");
  }
  function finish(message, closeDialog = false) {
    stopMedia(); current = null; busy = false;
    end.textContent = "Close";
    if (closeDialog) { if (dialog.open) dialog.close(); }
    else showDialog("Call ended", message);
  }
  async function hangUp(closeDialog = false) {
    const call = current;
    stopMedia(); current = null;
    if (call) {
      try { await post(actionURL(call.id), {action: "end"}); } catch (_) { /* The server will expire a disconnected call. */ }
    }
    finish("The call has ended.", closeDialog);
  }
  async function getMedia(kind) {
    if (!navigator.mediaDevices?.getUserMedia || !window.RTCPeerConnection) throw new Error("Calling requires a supported browser on HTTPS or localhost.");
    return navigator.mediaDevices.getUserMedia({audio: true, video: kind === "video"});
  }
  function mediaError(error) {
    if (error.name === "NotAllowedError" || error.name === "PermissionDeniedError") return "Microphone or camera permission was denied. Check your browser settings and try again.";
    if (error.name === "NotFoundError") return "A microphone or camera could not be found.";
    return error.message || "Could not access your microphone or camera.";
  }
  async function signal(kind, payload) {
    if (!current) return;
    await post(signalURL(current.id), {kind, payload: JSON.stringify(payload)});
  }
  function createPeer(iceServers, kind) {
    peer = new RTCPeerConnection({iceServers});
    mute.disabled = false; camera.disabled = false;
    local.getTracks().forEach((track) => peer.addTrack(track, local));
    videoArea.hidden = kind !== "video"; camera.hidden = kind !== "video";
    if (kind === "video") localVideo.srcObject = local;
    peer.onicecandidate = ({candidate}) => {
      if (candidate) signal("candidate", candidate.toJSON()).catch(() => { status.textContent = "Connection interrupted. You can end the call and try again."; });
    };
    peer.ontrack = (event) => {
      const stream = event.streams[0] || new MediaStream([event.track]);
      const media = kind === "video" ? remoteVideo : remoteAudio;
      media.srcObject = stream;
      media.play().catch(() => { enableSound.hidden = false; });
    };
    peer.onconnectionstatechange = () => {
      if (!peer) return;
      if (peer.connectionState === "connected") status.textContent = "Connected";
      else if (peer.connectionState === "failed") status.textContent = "Connection failed. A TURN server may be needed on this network.";
      else if (peer.connectionState === "disconnected") status.textContent = "Connection interrupted…";
    };
  }
  async function handleSignal(item) {
    if (item.kind === "candidate") {
      if (!peer.remoteDescription) queuedCandidates.push(item.payload);
      else await peer.addIceCandidate(item.payload);
      return;
    }
    await peer.setRemoteDescription(item.payload);
    for (const candidate of queuedCandidates) await peer.addIceCandidate(candidate);
    queuedCandidates = [];
    if (item.kind === "offer") {
      await peer.setLocalDescription(await peer.createAnswer());
      await signal("answer", peer.localDescription.toJSON());
    }
  }
  async function pollCall() {
    if (!current) return;
    const callId = current.id;
    try {
      const response = await fetch(`/chat/calls/${encodeURIComponent(callId)}/state/?after=${cursor}`, {credentials: "same-origin", cache: "no-store"});
      if (!response.ok) throw new Error("Connection interrupted.");
      const data = await response.json();
      if (!current || current.id !== callId) return;
      if (data.call.status === "ended") { finish("The other person ended or declined the call."); return; }
      if (data.call.status === "accepted" && current.caller && !offerMade) {
        offerMade = true; status.textContent = "Connecting…";
        await peer.setLocalDescription(await peer.createOffer());
        await signal("offer", peer.localDescription.toJSON());
      }
      for (const item of data.signals) { await handleSignal(item); cursor = item.id; }
    } catch (error) { if (current) status.textContent = "Connection interrupted. Check your network or end the call."; }
    if (current && current.id === callId) timer = setTimeout(pollCall, 1200);
  }
  async function beginCall(kind) {
    if (busy || current || !layout) return;
    busy = true;
    try {
      local = await getMedia(kind);
      const data = await post(`/chat/calls/start/${layout.dataset.conversation}/`, {kind});
      current = data.call; end.textContent = "End call";
      createPeer(data.ice_servers, kind);
      showDialog(`${kind === "video" ? "Video" : "Voice"} call with ${current.other}`, "Calling…");
      pollCall();
    } catch (error) {
      const failedCall = current; stopMedia(); current = null;
      if (failedCall) { try { await post(actionURL(failedCall.id), {action: "end"}); } catch (_) {} }
      showDialog("Could not start call", mediaError(error)); end.textContent = "Close";
    }
    finally { busy = false; }
  }
  document.querySelectorAll("[data-call-start]").forEach((button) => button.addEventListener("click", () => beginCall(button.dataset.callStart)));

  async function refreshIncoming() {
    if (current || busy) { incomingTimer = setTimeout(refreshIncoming, 3000); return; }
    try {
      const response = await fetch("/chat/calls/incoming/", {credentials: "same-origin", cache: "no-store"});
      if (!response.ok || response.redirected) throw new Error();
      const data = await response.json(); incoming = data.call;
      banner.hidden = !incoming;
      if (incoming) {
        document.querySelector("#incoming-call-title").textContent = `${incoming.other} is calling`;
        document.querySelector("#incoming-call-kind").textContent = incoming.kind === "video" ? "Incoming video call" : "Incoming voice call";
        answer.textContent = layout?.dataset.conversation === String(incoming.conversation_id) ? "Answer" : "Open chat to answer";
      }
    } catch (_) { banner.hidden = true; }
    incomingTimer = setTimeout(refreshIncoming, 3000);
  }
  answer.addEventListener("click", async () => {
    if (!incoming || busy) return;
    if (!layout || layout.dataset.conversation !== String(incoming.conversation_id)) {
      window.location.assign(`${incoming.url}?call=${encodeURIComponent(incoming.id)}`);
      return;
    }
    const call = incoming; busy = true; answer.disabled = true; decline.disabled = true;
    try {
      local = await getMedia(call.kind);
      const data = await post(actionURL(call.id), {action: "accept"});
      current = data.call; incoming = null; banner.hidden = true; end.textContent = "End call";
      createPeer(data.ice_servers, call.kind);
      showDialog(`${call.kind === "video" ? "Video" : "Voice"} call with ${call.other}`, "Connecting…");
      pollCall();
    } catch (error) {
      const failedCall = current; stopMedia(); current = null;
      if (failedCall) { try { await post(actionURL(failedCall.id), {action: "end"}); } catch (_) {} }
      showDialog("Could not answer", mediaError(error)); end.textContent = "Close";
    }
    finally { busy = false; answer.disabled = false; decline.disabled = false; }
  });
  decline.addEventListener("click", async () => {
    if (!incoming || busy) return;
    busy = true; decline.disabled = true;
    try { await post(actionURL(incoming.id), {action: "end"}); incoming = null; banner.hidden = true; }
    catch (_) { document.querySelector("#incoming-call-kind").textContent = "Could not decline. Please try again."; }
    finally { busy = false; decline.disabled = false; }
  });
  mute.addEventListener("click", () => {
    if (!local) return;
    const track = local.getAudioTracks()[0]; if (!track) return;
    track.enabled = !track.enabled; mute.textContent = track.enabled ? "Mute" : "Unmute"; mute.setAttribute("aria-pressed", String(!track.enabled));
  });
  camera.addEventListener("click", () => {
    if (!local) return;
    const track = local.getVideoTracks()[0]; if (!track) return;
    track.enabled = !track.enabled; camera.textContent = track.enabled ? "Turn camera off" : "Turn camera on"; camera.setAttribute("aria-pressed", String(!track.enabled));
  });
  enableSound.addEventListener("click", async () => {
    try {
      await (current?.kind === "video" ? remoteVideo : remoteAudio).play();
      enableSound.hidden = true;
    } catch (_) { status.textContent = "Could not start remote audio. Check your browser sound settings."; }
  });
  end.addEventListener("click", () => hangUp(true));
  dialog.addEventListener("cancel", (event) => { event.preventDefault(); hangUp(true); });
  window.addEventListener("pagehide", () => {
    clearTimeout(incomingTimer);
    if (current && navigator.sendBeacon) {
      const data = new FormData(); data.append("csrfmiddlewaretoken", csrf); data.append("action", "end");
      navigator.sendBeacon(actionURL(current.id), data);
    }
    stopMedia();
  });
  refreshIncoming();
});
