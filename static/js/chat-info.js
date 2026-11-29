document.addEventListener("DOMContentLoaded", () => {
  const layout = document.querySelector("[data-conversation]");
  const panel = document.querySelector("#chat-info-panel");
  if (!layout || !panel) return;
  const content = document.querySelector("#chat-info-content");
  const close = document.querySelector("#chat-info-close");
  const avatar = document.querySelector(".chat-info-avatar");
  const searchTrigger = document.querySelector(".chat-search-trigger");
  const panelTitle = document.querySelector("#chat-info-title");
  const triggers = [avatar, document.querySelector(".group-members-link")].filter(Boolean);
  let controller;
  let searchController, searchTimer, searchRevision = 0, mode = null;
  let lastTrigger = avatar;

  function closePanel(restoreFocus = true) {
    if (controller) controller.abort();
    if (searchController) searchController.abort();
    clearTimeout(searchTimer); searchRevision++;
    panel.hidden = true;
    layout.classList.remove("info-open");
    avatar.setAttribute("aria-expanded", "false");
    searchTrigger?.setAttribute("aria-expanded", "false");
    mode = null;
    if (restoreFocus) lastTrigger.focus();
  }

  function renderPage(html) {
    const page = new DOMParser().parseFromString(html, "text/html");
    const card = page.querySelector(".group-card");
    if (!card) throw new Error("Unable to load chat information.");
    content.replaceChildren(card);
    const alert = page.querySelector(".alert");
    if (alert) {
      const notice = document.createElement("p");
      notice.className = "chat-info-notice";
      notice.setAttribute("role", "status");
      notice.textContent = alert.firstChild?.textContent?.trim() || "Changes saved.";
      content.prepend(notice);
    }
    window.initChatInfoControls?.(content);
    if (window.lucide) window.lucide.createIcons();
    card.querySelectorAll('form[method="post"]').forEach((form) => {
      form.addEventListener("submit", async (event) => {
        if (event.defaultPrevented) return;
        event.preventDefault();
        const submitter = event.submitter;
        const formData = new FormData(form);
        if (submitter?.name) formData.append(submitter.name, submitter.value);
        if (submitter) submitter.disabled = true;
        try {
          const response = await fetch(form.action, {method: "POST", body: formData, credentials: "same-origin"});
          if (!response.ok) throw new Error("Could not update chat information. Please try again.");
          const nextPage = await response.text();
          const parsed = new DOMParser().parseFromString(nextPage, "text/html");
          if (parsed.querySelector(".group-card")) renderPage(nextPage);
          else window.location.assign(response.url);
        } catch (error) {
          const notice = document.createElement("p"); notice.className = "chat-info-notice";
          notice.setAttribute("role", "alert"); notice.textContent = error.message || "Something went wrong.";
          content.prepend(notice);
        } finally { if (submitter) submitter.disabled = false; }
      });
    });
  }

  async function openPanel(trigger) {
    lastTrigger = trigger;
    if (searchController) searchController.abort();
    clearTimeout(searchTimer); searchRevision++;
    mode = "info"; panelTitle.textContent = "Chat info";
    searchTrigger?.setAttribute("aria-expanded", "false");
    panel.hidden = false;
    layout.classList.add("info-open");
    avatar.setAttribute("aria-expanded", "true");
    content.textContent = "Loading chat information…";
    close.focus();
    if (controller) controller.abort();
    controller = new AbortController();
    try {
      const response = await fetch(avatar.href, {signal: controller.signal, credentials: "same-origin"});
      if (!response.ok) throw new Error("Could not load chat information.");
      renderPage(await response.text());
    } catch (error) {
      if (error.name === "AbortError") return;
      content.replaceChildren();
      const message = document.createElement("p"); message.textContent = "Could not load chat information. ";
      const fallback = document.createElement("a"); fallback.href = avatar.href; fallback.textContent = "Open the info page";
      message.append(fallback); content.append(message);
    }
  }
  triggers.forEach((trigger) => trigger.addEventListener("click", (event) => {
    if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (!panel.hidden && mode === "info") closePanel(); else openPanel(trigger);
  }));
  function openSearch(trigger) {
    if (controller) controller.abort();
    if (searchController) searchController.abort();
    clearTimeout(searchTimer); searchRevision++;
    lastTrigger = searchTrigger || trigger;
    mode = "search"; panelTitle.textContent = "Search messages";
    panel.hidden = false; layout.classList.add("info-open");
    avatar.setAttribute("aria-expanded", "false");
    searchTrigger?.setAttribute("aria-expanded", "true");
    content.replaceChildren();
    const form = document.createElement("form"); form.className = "chat-search-form"; form.setAttribute("role", "search");
    const input = document.createElement("input"); input.type = "search"; input.maxLength = 200; input.placeholder = "Search this chat..."; input.setAttribute("aria-label", "Search messages");
    const feedback = document.createElement("p"); feedback.className = "chat-search-feedback"; feedback.setAttribute("role", "status"); feedback.setAttribute("aria-live", "polite"); feedback.textContent = "Type a word or phrase to search this conversation.";
    const results = document.createElement("div"); results.className = "chat-search-results";
    form.append(input); content.append(form, feedback, results);
    function runSearch() {
      clearTimeout(searchTimer);
      if (searchController) searchController.abort();
      const revision = ++searchRevision;
      const query = input.value.trim();
      results.replaceChildren();
      if (!query) { feedback.textContent = "Type a word or phrase to search this conversation."; return; }
      feedback.textContent = "Searching…";
      searchTimer = setTimeout(async () => {
        searchController = new AbortController();
        try {
          const response = await fetch(`/chat/api/${encodeURIComponent(layout.dataset.conversation)}/search/?q=${encodeURIComponent(query)}`, {signal: searchController.signal, credentials: "same-origin", cache: "no-store"});
          if (!response.ok || response.redirected) throw new Error();
          const data = await response.json();
          if (revision !== searchRevision || mode !== "search") return;
          feedback.textContent = data.results.length ? `${data.results.length} ${data.results.length === 1 ? "result" : "results"}${data.results.length === 100 ? " (showing latest 100)" : ""}` : "No messages match your search.";
          for (const result of data.results) {
            const button = document.createElement("button"); button.type = "button"; button.className = "chat-search-result";
            const header = document.createElement("span"); header.className = "chat-search-result-header";
            const sender = document.createElement("strong"); sender.textContent = result.sender;
            const time = document.createElement("small"); time.textContent = result.time;
            const text = document.createElement("span"); text.className = "chat-search-result-text"; text.textContent = result.content;
            header.append(sender, time); button.append(header, text);
            button.addEventListener("click", () => {
              const message = document.querySelector(`#message-list [data-message-id="${result.id}"]`);
              if (!message || message.dataset.deleted === "true") { feedback.textContent = "This message is no longer available. Refresh the conversation and try again."; return; }
              closePanel(false);
              message.setAttribute("tabindex", "-1");
              message.focus({preventScroll: true});
              message.scrollIntoView({behavior: "smooth", block: "center"});
              message.classList.add("search-highlight");
              setTimeout(() => message.classList.remove("search-highlight"), 2500);
            });
            results.append(button);
          }
        } catch (error) { if (error.name !== "AbortError" && revision === searchRevision) feedback.textContent = "Search is unavailable. Check your connection and try again."; }
      }, 180);
    }
    form.addEventListener("submit", (event) => { event.preventDefault(); runSearch(); });
    input.addEventListener("input", runSearch);
    input.focus();
  }
  searchTrigger?.addEventListener("click", (event) => {
    if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (!panel.hidden && mode === "search") closePanel(); else openSearch(searchTrigger);
  });
  content.addEventListener("click", (event) => {
    const link = event.target.closest("a[data-chat-search]");
    if (!link || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault(); openSearch(searchTrigger || link);
  });
  close.addEventListener("click", () => closePanel());
  document.addEventListener("keydown", (event) => { if (event.key === "Escape" && !panel.hidden) closePanel(); });
});
