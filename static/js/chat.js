document.addEventListener("DOMContentLoaded", () => {
  const layout = document.querySelector("[data-conversation]");
  if (!layout) return;
  const id = layout.dataset.conversation,
    list = document.querySelector("#message-list"),
    form = document.querySelector("#message-form"),
    input = form.querySelector("textarea"),
    status = document.querySelector("#network-status");
  let latest = Math.max(
    0,
    ...[...list.querySelectorAll("[data-message-id]")].map(
      (e) => +e.dataset.messageId,
    ),
  );
  const token = form.querySelector("[name=csrfmiddlewaretoken]").value;
  const sendButton = document.querySelector("#send-message");
  const scheduleButton = document.querySelector("#schedule-message");
  const scheduleDialog = document.querySelector("#schedule-dialog");
  const scheduleForm = document.querySelector("#schedule-form");
  const scheduleTime = document.querySelector("#schedule-time");
  const fileInput = document.querySelector("#attachment-input");
  const fileStatus = document.querySelector("#attachment-status");
  const fileName = document.querySelector("#attachment-name");
  const deleteDialog = document.querySelector("#delete-dialog");
  const pinnedBanner = document.querySelector("#pinned-banner");
  const pinnedText = document.querySelector("#pinned-text");
  const replyPreview = document.querySelector("#reply-preview");
  const replyPreviewSender = document.querySelector("#reply-preview-sender");
  const replyPreviewText = document.querySelector("#reply-preview-text");
  const cancelReply = document.querySelector("#cancel-reply");
  let pinnedId = pinnedBanner.dataset.messageId || null;
  const recordButton = document.querySelector("#voice-record");
  const voiceStatus = document.querySelector("#voice-status");
  const voiceLabel = document.querySelector("#voice-label");
  const voicePreview = document.querySelector("#voice-preview");
  const voiceStop = document.querySelector("#voice-stop");
  const voiceDiscard = document.querySelector("#voice-discard");
  let voiceFile = null, voiceUrl = null, recorder = null, stream = null;
  let recording = false, requestingMicrophone = false, discardRecording = false, voiceTimer = null;
  let selectedMessage = null;
  let sending = false;
  let readAcknowledged = 0, readPending = false;
  let currentReceipt = null;
  let replyingTo = null;
  const canSend = layout.dataset.canSend !== "false";
  if (!canSend) input.disabled = true;
  function updateComposer() {
    sendButton.disabled = !canSend || sending || recording || requestingMicrophone || (!input.value.trim() && !fileInput.files.length && !voiceFile);
    scheduleButton.disabled = !canSend || sending || recording || requestingMicrophone || !input.value.trim();
    recordButton.disabled = !canSend || sending || recording || requestingMicrophone;
    fileInput.disabled = !canSend || sending || recording || requestingMicrophone;
    input.style.height = "auto";
    const contentHeight = input.scrollHeight;
    input.style.height = `${Math.min(contentHeight, 130)}px`;
    input.style.overflowY = contentHeight > 130 ? "auto" : "hidden";
  }
  input.addEventListener("input", updateComposer);
  scheduleButton.addEventListener("click", () => {
    if (fileInput.files.length || voiceFile || replyingTo) {
      status.textContent = "Scheduling currently supports text messages only. Remove the attachment or reply first.";
      return;
    }
    scheduleForm.querySelector(".schedule-error").textContent = "";
    scheduleTime.value = "";
    scheduleDialog.showModal();
  });
  document.querySelector("#schedule-cancel").addEventListener("click", () => scheduleDialog.close());
  scheduleForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const selected = new Date(scheduleTime.value);
    const error = scheduleForm.querySelector(".schedule-error");
    if (Number.isNaN(selected.getTime()) || selected <= new Date()) { error.textContent = "Choose a future date and time."; return; }
    const button = scheduleForm.querySelector('[type="submit"]');
    button.disabled = true;
    const data = new FormData(); data.append("content", input.value); data.append("send_at", selected.toISOString());
    try {
      const response = await fetch(scheduleButton.dataset.url, {method: "POST", headers: {"X-CSRFToken": token}, body: data});
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Could not schedule this message.");
      scheduleDialog.close(); input.value = ""; updateComposer();
      status.textContent = `Message scheduled for ${selected.toLocaleString()}.`;
    } catch (err) { error.textContent = err.message || "Could not schedule this message."; }
    finally { button.disabled = false; }
  });
  fileInput.addEventListener("change", () => {
    if (fileInput.files.length) clearVoice();
    fileStatus.hidden = !fileInput.files.length;
    fileName.textContent = fileInput.files.length ? fileInput.files[0].name : "";
    updateComposer();
  });
  document.querySelector("#remove-attachment").addEventListener("click", () => {
    fileInput.value = "";
    fileStatus.hidden = true;
    updateComposer();
  });
  function clearVoice() {
    voiceFile = null;
    if (voiceUrl) URL.revokeObjectURL(voiceUrl);
    voiceUrl = null; voicePreview.removeAttribute("src"); voicePreview.hidden = true;
    voiceStatus.hidden = true;
  }
  function stopMicrophone() {
    if (voiceTimer) clearTimeout(voiceTimer);
    voiceTimer = null;
    if (stream) stream.getTracks().forEach((track) => track.stop());
    stream = null;
  }
  recordButton.addEventListener("click", async () => {
    if (sending || recording || requestingMicrophone) return;
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
      status.textContent = "Voice recording requires a supported browser and a secure connection (HTTPS or localhost).";
      return;
    }
    const mime = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/mp4"].find((type) => MediaRecorder.isTypeSupported(type));
    if (!mime) { status.textContent = "Voice recording is not supported by this browser."; return; }
    requestingMicrophone = true; updateComposer();
    try {
      stream = await navigator.mediaDevices.getUserMedia({audio: true});
      clearVoice(); fileInput.value = ""; fileStatus.hidden = true; status.textContent = "";
      const chunks = [];
      discardRecording = false;
      recorder = new MediaRecorder(stream, {mimeType: mime});
      recorder.addEventListener("dataavailable", (event) => { if (event.data.size) chunks.push(event.data); });
      recorder.addEventListener("stop", () => {
        stopMicrophone(); recording = false; voiceStop.hidden = true; voiceStop.disabled = false;
        if (discardRecording || !chunks.length) { clearVoice(); }
        else {
          const blob = new Blob(chunks, {type: recorder.mimeType});
          if (blob.size > 10 * 1024 * 1024) { clearVoice(); status.textContent = "Recording exceeds the 10 MB limit."; }
          else {
            const extension = mime.startsWith("audio/ogg") ? "ogg" : mime.startsWith("audio/mp4") ? "m4a" : "webm";
            voiceFile = new File([blob], `voice-message.${extension}`, {type: recorder.mimeType});
            voiceUrl = URL.createObjectURL(blob); voicePreview.src = voiceUrl; voicePreview.hidden = false;
            voiceLabel.textContent = "Voice message ready to send";
          }
        }
        updateComposer();
      }, {once: true});
      recorder.addEventListener("error", () => { discardRecording = true; status.textContent = "Recording failed. Please try again."; stopMicrophone(); });
      recorder.start(); recording = true; voiceStatus.hidden = false; voiceStop.hidden = false;
      voiceLabel.textContent = "Recording... (up to 60 seconds)";
      voiceTimer = setTimeout(() => { if (recorder?.state === "recording") recorder.stop(); }, 60000);
    } catch (error) {
      stopMicrophone(); status.textContent = "Could not access your microphone. Check your browser permissions and try again.";
    } finally { requestingMicrophone = false; updateComposer(); }
  });
  voiceStop.addEventListener("click", () => {
    if (recorder?.state === "recording") { voiceStop.disabled = true; recorder.stop(); }
  });
  voiceDiscard.addEventListener("click", () => {
    if (recording && recorder?.state === "recording") { discardRecording = true; recorder.stop(); }
    else clearVoice();
    updateComposer();
  });
  window.addEventListener("pagehide", stopMicrophone);
  updateComposer();
  function renderReactions(message, reactions = []) {
    if (!message || message.dataset.deleted === "true") return;
    let summary = message.querySelector(".reaction-summary");
    if (!summary) { summary = document.createElement("div"); summary.className = "reaction-summary"; message.querySelector(".bubble").after(summary); }
    summary.replaceChildren();
    reactions.forEach((reaction) => {
      const button = document.createElement("button");
      button.type = "button"; button.className = "reaction" + (reaction.mine ? " mine" : "");
      button.dataset.emoji = reaction.emoji; button.textContent = `${reaction.emoji} ${reaction.count}`;
      button.setAttribute("aria-label", `${reaction.emoji} reaction, ${reaction.count}`);
      summary.append(button);
    });
    summary.hidden = !reactions.length;
  }
  function setReply(message) {
    replyingTo = message;
    replyPreviewSender.textContent = message.dataset.sender || "Message";
    replyPreviewText.textContent = message.querySelector(".message-text")?.textContent || "Attachment";
    replyPreview.hidden = false; input.focus();
  }
  function clearReply() { replyingTo = null; replyPreview.hidden = true; }
  cancelReply.addEventListener("click", clearReply);
  function add(m) {
    if (document.querySelector(`[data-message-id="${m.id}"]`)) return;
    const wasNearBottom = list.scrollHeight - list.scrollTop - list.clientHeight < 100;
    document.querySelector("#empty-state")?.remove();
    const wrap = document.createElement("div");
    wrap.className = "message has-sender-avatar" + (m.mine ? " mine" : "") + (m.attachment_url ? " has-attachment" : "");
    const groupReceived = layout.dataset.group === "true" && !m.mine;
    const avatarWrap = document.createElement("span"); avatarWrap.className = "message-avatar";
    const avatar = document.createElement(m.sender_avatar ? "img" : "span");
    avatar.className = m.sender_avatar ? "avatar" : "avatar initials";
    if (m.sender_avatar) { avatar.src = m.sender_avatar; avatar.alt = `${m.sender}'s profile photo`; }
    else { avatar.textContent = m.sender_initials; avatar.setAttribute("aria-label", m.sender); }
    avatarWrap.append(avatar); wrap.append(avatarWrap);
    wrap.dataset.messageId = m.id;
    wrap.dataset.sender = m.sender;
    wrap.dataset.createdAt = m.created_at;
    if (m.is_deleted) wrap.dataset.deleted = "true";
    const bubble = document.createElement("div");
    bubble.className = "bubble";
    if (groupReceived) {
      const name = document.createElement("strong"); name.className = "message-sender"; name.textContent = m.sender; bubble.append(name);
    }
    if (m.reply_to) {
      const quote = document.createElement("button"); quote.type = "button"; quote.className = "reply-quote"; quote.dataset.replyId = m.reply_to.id;
      const sender = document.createElement("strong"); sender.textContent = m.reply_to.sender;
      const excerpt = document.createElement("span"); excerpt.textContent = m.reply_to.content;
      quote.append(sender, excerpt); bubble.append(quote);
    }
    if (m.attachment_url && m.attachment_type === "image") {
      const link = document.createElement("a");
      link.href = m.attachment_url; link.target = "_blank"; link.rel = "noopener";
      const img = document.createElement("img");
      img.className = "message-image"; img.src = m.attachment_url; img.alt = `Photo shared by ${m.sender}`;
      link.append(img); bubble.append(link);
    } else if (m.attachment_url && m.attachment_type === "audio") {
      bubble.classList.add("audio-bubble");
      const audio = document.createElement("audio");
      audio.className = "message-audio"; audio.controls = true; audio.preload = "metadata"; audio.src = m.attachment_url;
      bubble.append(audio);
    }
    if (m.content) {
      const text = document.createElement("span");
      text.className = "message-text";
      text.textContent = m.content;
      bubble.append(text);
    }
    if (!m.is_deleted) {
      const reactions = document.createElement("div"); reactions.className = "reaction-summary";
      wrap.append(bubble, reactions); renderReactions(wrap, m.reactions || []);
    } else wrap.append(bubble);
    const meta = document.createElement("small");
    meta.textContent = m.time;
    const edited = document.createElement("span");
    edited.className = "edited-label";
    edited.textContent = m.is_edited ? " · edited" : "";
    meta.append(edited);
    const metaRow = document.createElement("div");
    metaRow.className = "message-meta";
    metaRow.append(meta);
    if (m.mine && !m.is_deleted) {
      const receipt = document.createElement("span");
      receipt.className = "message-receipt receipt";
      receipt.textContent = "✓"; receipt.setAttribute("aria-label", "Sent"); receipt.title = "Sent";
      metaRow.append(receipt);
      if (currentReceipt) window.updateMessageReceipt?.(receipt, m.id, currentReceipt);
    }
    const menu = document.createElement("details"); menu.className = "message-menu";
    const summary = document.createElement("summary"); summary.setAttribute("aria-label", "Message actions"); summary.title = "Message actions";
    const chevron = document.createElement("i"); chevron.setAttribute("data-lucide", "chevron-down"); summary.append(chevron);
    const menuList = document.createElement("div"); menuList.className = "message-menu-list";
    if (m.mine && m.content && !m.is_deleted) {
      const edit = document.createElement("button");
      edit.type = "button"; edit.className = "edit-message";
      const icon = document.createElement("i"); icon.setAttribute("data-lucide", "pencil"); edit.append(icon, document.createTextNode(" Edit"));
      edit.setAttribute("aria-label", "Edit message"); edit.title = "Edit message";
      menuList.append(edit);
    }
    if (!m.is_deleted) {
      const reply = document.createElement("button"); reply.type = "button"; reply.className = "reply-message";
      const replyIcon = document.createElement("i"); replyIcon.setAttribute("data-lucide", "reply"); reply.append(replyIcon, document.createTextNode(" Reply")); menuList.append(reply);
      const react = document.createElement("button"); react.type = "button"; react.className = "react-message";
      const reactIcon = document.createElement("i"); reactIcon.setAttribute("data-lucide", "smile-plus"); react.append(reactIcon, document.createTextNode(" React")); menuList.append(react);
      const pin = document.createElement("button"); pin.type = "button"; pin.className = "pin-message";
      const pinIcon = document.createElement("i"); pinIcon.setAttribute("data-lucide", "pin");
      const label = document.createElement("span"); label.textContent = String(m.id) === pinnedId ? "Unpin" : "Pin";
      pin.append(pinIcon, label); menuList.append(pin);
    }
    const remove = document.createElement("button");
    remove.type = "button"; remove.className = "delete-message";
    remove.setAttribute("aria-label", "Delete message"); remove.title = "Delete message";
    const trash = document.createElement("i"); trash.setAttribute("data-lucide", "trash-2"); remove.append(trash, document.createTextNode(" Delete"));
    menuList.append(remove); menu.append(summary, menuList); metaRow.append(menu);
    wrap.append(metaRow);
    insertTimelineItem(wrap);
    const audio = bubble.querySelector("audio.message-audio");
    if (audio && window.enhanceAudioPlayer) window.enhanceAudioPlayer(audio);
    if (window.lucide) window.lucide.createIcons();
    latest = Math.max(latest, m.id);
    if (m.mine || wasNearBottom)
      list.scrollTop = list.scrollHeight;
  }
  function insertTimelineItem(item) {
    const timestamp = Date.parse(item.dataset.createdAt);
    const next = [...list.querySelectorAll(":scope > [data-created-at]")].find((entry) => Date.parse(entry.dataset.createdAt) > timestamp);
    if (next) list.insertBefore(item, next); else list.append(item);
  }
  function updateCallLogs(calls) {
    const visibleIds = new Set(calls.map((call) => call.id));
    list.querySelectorAll("[data-call-id]").forEach((entry) => { if (!visibleIds.has(entry.dataset.callId)) entry.remove(); });
    calls.forEach((call) => {
      let entry = list.querySelector(`[data-call-id="${call.id}"]`);
      if (!entry) {
        const nearBottom = list.scrollHeight - list.scrollTop - list.clientHeight < 100;
        document.querySelector("#empty-state")?.remove();
        entry = document.createElement("div"); entry.className = "call-log";
        entry.dataset.callId = call.id; entry.dataset.createdAt = call.created_at;
        const icon = document.createElement("span"); icon.className = "call-log-icon"; icon.setAttribute("aria-hidden", "true");
        const copy = document.createElement("span"); copy.className = "call-log-copy";
        const label = document.createElement("strong"); const time = document.createElement("small");
        copy.append(label, time); entry.append(icon, copy); insertTimelineItem(entry);
        if (nearBottom) list.scrollTop = list.scrollHeight;
      }
      entry.classList.toggle("mine", call.outgoing);
      entry.classList.toggle("missed", call.missed);
      entry.querySelector(".call-log-icon").textContent = call.outgoing ? "↗" : "↙";
      entry.querySelector("strong").textContent = `${call.label} · ${call.kind === "video" ? "Video" : "Voice"}`;
      entry.querySelector("small").textContent = call.time;
    });
  }
  function markDeleted(message) {
    if (!message || message.dataset.deleted === "true") return;
    message.dataset.deleted = "true";
    message.classList.remove("has-attachment");
    const bubble = message.querySelector(".bubble");
    bubble.replaceChildren();
    const text = document.createElement("em"); text.textContent = "This message was deleted."; bubble.append(text);
    message.querySelector(".edit-message")?.remove();
    message.querySelector(".pin-message")?.remove();
    message.querySelector(".message-receipt")?.remove();
    message.querySelector(".reaction-summary")?.remove();
    const edited = message.querySelector(".edited-label"); if (edited) edited.textContent = "";
  }
  list.addEventListener("click", (event) => {
    const quote = event.target.closest(".reply-quote");
    if (quote) {
      list.querySelector(`[data-message-id="${quote.dataset.replyId}"]`)?.scrollIntoView({behavior: "smooth", block: "center"});
      return;
    }
    const reply = event.target.closest(".reply-message");
    if (reply) { reply.closest("details").open = false; setReply(reply.closest(".message")); return; }
    const react = event.target.closest(".react-message");
    if (react) {
      const menu = react.closest(".message-menu-list");
      if (menu.querySelector(".emoji-picker")) return;
      const picker = document.createElement("div"); picker.className = "emoji-picker";
      ["👍", "❤️", "😂", "😮", "😢", "🙏"].forEach((emoji) => { const item = document.createElement("button"); item.type = "button"; item.className = "emoji-choice"; item.dataset.emoji = emoji; item.textContent = emoji; picker.append(item); });
      menu.append(picker); positionMenu(react.closest(".message-menu")); return;
    }
    const reaction = event.target.closest(".emoji-choice, .reaction");
    if (reaction) {
      const message = reaction.closest(".message"); const data = new FormData(); data.append("emoji", reaction.dataset.emoji);
      fetch(`/chat/api/message/${message.dataset.messageId}/react/`, {method: "POST", headers: {"X-CSRFToken": token}, body: data})
        .then((response) => response.ok ? response.json() : Promise.reject())
        .then((result) => { renderReactions(message, result.reactions); message.querySelector(".message-menu").open = false; })
        .catch(() => { status.textContent = "Could not update the reaction. Please try again."; });
      return;
    }
    const button = event.target.closest(".delete-message");
    if (!button) return;
    button.closest("details").open = false;
    selectedMessage = button.closest(".message");
    deleteDialog.querySelector('[data-delete-scope="everyone"]').hidden = !selectedMessage.classList.contains("mine") || selectedMessage.dataset.deleted === "true";
    deleteDialog.querySelector(".delete-error").textContent = "";
    deleteDialog.showModal();
  });
  deleteDialog.querySelector("[data-delete-cancel]").addEventListener("click", () => deleteDialog.close());
  deleteDialog.querySelectorAll("[data-delete-scope]").forEach((button) => {
    button.addEventListener("click", async () => {
      if (!selectedMessage) return;
      const buttons = deleteDialog.querySelectorAll("button"); buttons.forEach((item) => { item.disabled = true; });
      try {
        const data = new FormData(); data.append("scope", button.dataset.deleteScope);
        const response = await fetch(`/chat/api/message/${selectedMessage.dataset.messageId}/delete/`, {method: "POST", headers: {"X-CSRFToken": token}, body: data});
        if (!response.ok) throw new Error("Could not delete this message. Please try again.");
        if (selectedMessage.dataset.messageId === pinnedId) updatePinned(null);
        if (button.dataset.deleteScope === "me") selectedMessage.remove();
        else markDeleted(selectedMessage);
        deleteDialog.close();
      } catch (error) { deleteDialog.querySelector(".delete-error").textContent = error.message; }
      finally { buttons.forEach((item) => { item.disabled = false; }); }
    });
  });
  list.addEventListener("click", (event) => {
    const button = event.target.closest(".edit-message");
    if (!button) return;
    button.closest("details").open = false;
    const message = button.closest(".message");
    const text = message.querySelector(".message-text");
    if (!text || message.querySelector(".edit-message-form")) return;
    const editor = document.createElement("form");
    editor.className = "edit-message-form";
    const field = document.createElement("textarea");
    field.value = text.textContent; field.maxLength = 2000; field.required = true;
    field.setAttribute("aria-label", "Edit message text");
    const error = document.createElement("span");
    error.className = "edit-error"; error.setAttribute("role", "alert");
    const actions = document.createElement("div"); actions.className = "edit-actions";
    const cancel = document.createElement("button"); cancel.type = "button"; cancel.textContent = "Cancel";
    const save = document.createElement("button"); save.type = "submit"; save.textContent = "Save";
    actions.append(cancel, save); editor.append(field, error, actions);
    text.hidden = true; text.after(editor); button.hidden = true; field.focus();
    function closeEditor() { editor.remove(); text.hidden = false; button.hidden = false; button.closest("details").querySelector("summary").focus(); }
    cancel.addEventListener("click", closeEditor);
    editor.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!field.value.trim()) { error.textContent = "Message cannot be empty."; return; }
      save.disabled = true;
      try {
        const data = new FormData(); data.append("content", field.value);
        const response = await fetch(`/chat/api/message/${message.dataset.messageId}/edit/`, {method: "POST", headers: {"X-CSRFToken": token}, body: data});
        const result = await response.json();
        if (!response.ok) throw new Error("Could not save your edit. Please try again.");
        text.textContent = result.message.content;
        message.querySelector(".edited-label").textContent = " · edited";
        if (message.dataset.messageId === pinnedId) updatePinned(result.message);
        closeEditor();
      } catch (err) { error.textContent = err.message || "Could not save your edit. Please try again."; }
      finally { save.disabled = false; }
    });
  });
  function updatePinned(message) {
    pinnedId = message ? String(message.id) : null;
    pinnedBanner.hidden = !message;
    if (message) {
      pinnedBanner.dataset.messageId = message.id;
      pinnedText.textContent = (message.content || "Attachment").slice(0, 100);
    } else {
      delete pinnedBanner.dataset.messageId;
      pinnedText.textContent = "";
    }
    list.querySelectorAll(".pin-message").forEach((button) => {
      button.querySelector("span").textContent = button.closest(".message").dataset.messageId === pinnedId ? "Unpin" : "Pin";
    });
  }
  pinnedBanner.addEventListener("click", () => {
    const message = list.querySelector(`[data-message-id="${pinnedBanner.dataset.messageId}"]`);
    if (message) message.scrollIntoView({behavior: "smooth", block: "center"});
  });
  list.addEventListener("click", async (event) => {
    const button = event.target.closest(".pin-message");
    if (!button) return;
    const message = button.closest(".message");
    const data = new FormData(); data.append("action", message.dataset.messageId === pinnedId ? "unpin" : "pin");
    button.disabled = true;
    try {
      const response = await fetch(`/chat/api/message/${message.dataset.messageId}/pin/`, {method: "POST", headers: {"X-CSRFToken": token}, body: data});
      if (!response.ok) throw new Error("Could not update the pinned message.");
      const result = await response.json(); updatePinned(result.pinned);
      button.closest("details").open = false;
    } catch (error) { status.textContent = error.message || "Could not update the pinned message."; }
    finally { button.disabled = false; }
  });
  document.addEventListener("click", (event) => {
    list.querySelectorAll(".message-menu[open]").forEach((menu) => { if (!menu.contains(event.target)) menu.open = false; });
  });
  function positionMenu(menu) {
    const panel = menu.querySelector(".message-menu-list");
    const anchor = menu.querySelector("summary").getBoundingClientRect();
    const bounds = list.getBoundingClientRect();
    const padding = 8;
    panel.style.maxHeight = `${Math.max(80, bounds.height - padding * 2)}px`;
    const width = panel.offsetWidth, height = panel.offsetHeight;
    const left = Math.max(bounds.left + padding, Math.min(anchor.right - width, bounds.right - width - padding));
    const below = anchor.bottom + 4;
    const top = below + height <= bounds.bottom - padding ? below : Math.max(bounds.top + padding, anchor.top - height - 4);
    panel.style.left = `${left}px`; panel.style.top = `${top}px`;
  }
  list.addEventListener("toggle", (event) => {
    if (event.target.matches(".message-menu") && event.target.open) positionMenu(event.target);
  }, true);
  list.addEventListener("scroll", () => list.querySelectorAll(".message-menu[open]").forEach(positionMenu), {passive: true});
  window.addEventListener("resize", () => list.querySelectorAll(".message-menu[open]").forEach(positionMenu));
  async function poll() {
    if (document.hidden || sending) return;
    try {
      const r = await fetch(`/chat/api/${id}/messages/?after=${latest}`);
      if (!r.ok) throw Error();
      const data = await r.json();
      data.messages.forEach(add);
      updateCallLogs(data.calls || []);
      (data.reaction_updates || []).forEach((update) => renderReactions(list.querySelector(`[data-message-id="${update.id}"]`), update.reactions));
      (data.deleted_ids || []).forEach((messageId) => markDeleted(list.querySelector(`[data-message-id="${messageId}"]`)));
      updatePinned(data.pinned);
      currentReceipt = data.receipt;
      list.querySelectorAll(".message-receipt").forEach((element) => window.updateMessageReceipt?.(element, element.closest(".message").dataset.messageId, currentReceipt));
      markRead();
      if (status.textContent === "Reconnecting…") status.textContent = "";
    } catch {
      status.textContent = "Reconnecting…";
    }
  }
  async function markRead() {
    if (document.hidden || !document.hasFocus() || readPending || !latest || latest <= readAcknowledged || list.scrollHeight - list.scrollTop - list.clientHeight > 100) return;
    const messageId = latest;
    readPending = true;
    try {
      const data = new FormData(); data.append("message_id", String(messageId));
      const response = await fetch(`/chat/api/${id}/read/`, {method: "POST", headers: {"X-CSRFToken": token}, body: data});
      if (response.ok) readAcknowledged = Math.max(readAcknowledged, messageId);
    } catch (_) { /* Retry when the conversation is next updated. */ }
    finally { readPending = false; }
  }
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (sending || recording || requestingMicrophone || (!input.value.trim() && !fileInput.files.length && !voiceFile)) return;
    const uploading = fileInput.files.length > 0 || !!voiceFile;
    const startedAt = Date.now();
    const data = new FormData(form);
    if (replyingTo) data.append("reply_to", replyingTo.dataset.messageId);
    if (voiceFile) data.set("attachment", voiceFile);
    sending = true; updateComposer();
    window.Loader?.showButton(sendButton, uploading ? "Uploading file..." : "Sending...");
    status.textContent = uploading ? "Uploading file..." : "Sending...";
    status.classList.add("is-loading");
    try {
      const r = await fetch(form.action, {
        method: "POST",
        headers: { "X-CSRFToken": token },
        body: data,
      });
      const out = await r.json();
      if (!r.ok)
        throw Error(
          Object.values(out.errors || {})
            .flat()
            .join(" "),
        );
      add(out.message);
      markRead();
      input.value = "";
      clearReply();
      fileInput.value = ""; fileStatus.hidden = true; clearVoice(); status.textContent = "";
    } catch (err) {
      status.textContent =
        err.message || "Message could not be sent. Please retry.";
    } finally {
      const remaining = 1000 - (Date.now() - startedAt);
      if (remaining > 0) await new Promise((resolve) => setTimeout(resolve, remaining));
      window.Loader?.hideButton(sendButton);
      status.classList.remove("is-loading");
      sending = false;
      updateComposer();
    }
  });
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      form.requestSubmit();
    }
  });
  list.scrollTop = list.scrollHeight;
  list.addEventListener("scroll", markRead, {passive: true});
  window.addEventListener("focus", () => { markRead(); poll(); });
  markRead();
  poll();
  setInterval(poll, 3000);
  document.addEventListener("visibilitychange", poll);
});
