(() => {
  window.updateMessageReceipt = (element, messageId, receipt) => {
    if (!element || !receipt || !messageId) {
      if (element) element.hidden = true;
      return;
    }
    const seen = !!receipt.last_read_id && Number(receipt.last_read_id) >= Number(messageId);
    const double = seen || receipt.online;
    element.textContent = double ? "✓✓" : "✓";
    element.classList.toggle("receipt-seen", seen);
    const label = seen ? (receipt.is_group ? "Seen by all members" : "Seen") : receipt.online ? (receipt.is_group ? "All other members recently active" : "Recipient online") : "Sent";
    element.setAttribute("aria-label", label);
    element.title = label;
    element.hidden = false;
  };

  document.addEventListener("DOMContentLoaded", () => {
    const token = document.querySelector('#call-csrf [name="csrfmiddlewaretoken"]')?.value;
    if (!token) return;
    let heartbeatBusy = false, sidebarBusy = false;
    async function heartbeat() {
      if (document.hidden || heartbeatBusy) return;
      heartbeatBusy = true;
      try { await fetch("/accounts/heartbeat/", {method: "POST", headers: {"X-CSRFToken": token}, credentials: "same-origin"}); }
      catch (_) { /* Presence will be refreshed on the next heartbeat. */ }
      finally { heartbeatBusy = false; }
    }
    async function updateSidebar() {
      if (document.hidden || sidebarBusy || !document.querySelector(".conversation-item")) return;
      sidebarBusy = true;
      try {
        const response = await fetch("/chat/api/conversations/", {credentials: "same-origin", cache: "no-store"});
        if (!response.ok || response.redirected) return;
        const data = await response.json();
        for (const item of data.conversations) {
          const row = document.querySelector(`.conversation-item[data-conversation-id="${item.id}"]`);
          if (!row) continue;
          const text = row.querySelector(".preview-text");
          if (text) text.textContent = item.preview;
          window.updateMessageReceipt(row.querySelector(".preview-receipt"), item.last_message_mine ? item.last_message_id : null, item.receipt);
        }
      } catch (_) { /* Existing previews remain visible while offline. */ }
      finally { sidebarBusy = false; }
    }
    heartbeat(); updateSidebar();
    setInterval(heartbeat, 15000);
    setInterval(updateSidebar, 3000);
    document.addEventListener("visibilitychange", () => { if (!document.hidden) { heartbeat(); updateSidebar(); } });
  });
})();
