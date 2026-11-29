window.initChatInfoControls = (root) => {
  const memberSearch = root.querySelector("#group-member-search");
  if (memberSearch) memberSearch.addEventListener("input", () => {
    const query = memberSearch.value.trim().toLowerCase();
    let visible = 0;
    root.querySelectorAll(".group-member-row").forEach((row) => {
      row.hidden = !row.querySelector(".group-member-name").textContent.toLowerCase().includes(query);
      if (!row.hidden) visible++;
    });
    root.querySelector("#group-member-empty").hidden = visible !== 0;
  });
  const shareGroup = root.querySelector("#share-group");
  if (shareGroup) shareGroup.addEventListener("click", async () => {
    const message = root.querySelector("#share-group-status");
    try {
      await navigator.clipboard.writeText(shareGroup.dataset.url);
      message.textContent = "Link copied. Only existing group members can open it.";
    } catch (_) {
      message.textContent = "Could not copy the link. You can copy the page address from your browser.";
    }
  });
  const groupIconInput = root.querySelector('.group-icon-form input[type="file"]');
  if (groupIconInput) groupIconInput.addEventListener("change", () => {
    root.querySelector(".group-icon-filename").textContent = groupIconInput.files[0]?.name || "";
  });
  root.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (!window.confirm(form.dataset.confirm)) event.preventDefault();
    });
  });
};

document.addEventListener("DOMContentLoaded", () => {
  if (window.lucide) lucide.createIcons();
  window.initChatInfoControls(document);
  const authCard = document.querySelector(".auth-screen .auth-card");
  if (authCard) {
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
    let entering = false;
    try { entering = sessionStorage.getItem("chatsphere-auth-transition") === "1"; sessionStorage.removeItem("chatsphere-auth-transition"); } catch (_) { /* Navigation still works without storage. */ }
    if (entering && !reducedMotion.matches) {
      authCard.classList.add("auth-card-entering");
      authCard.addEventListener("animationend", () => authCard.classList.remove("auth-card-entering"), {once: true});
    }
    let switching = false;
    document.querySelectorAll("[data-auth-switch]").forEach((link) => link.addEventListener("click", (event) => {
      if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || reducedMotion.matches) return;
      event.preventDefault();
      if (switching) return;
      switching = true;
      try { sessionStorage.setItem("chatsphere-auth-transition", "1"); } catch (_) { /* The destination still loads normally. */ }
      authCard.classList.remove("auth-card-entering");
      authCard.classList.add("auth-card-leaving");
      let navigated = false;
      const navigate = () => { if (!navigated) { navigated = true; window.location.assign(link.href); } };
      authCard.addEventListener("animationend", navigate, {once: true});
      window.setTimeout(navigate, 500);
    }));
    window.addEventListener("pageshow", () => { authCard.classList.remove("auth-card-leaving"); switching = false; });
  }
  const workspace = document.querySelector(".chat-layout");
  const sidebarPanel = workspace?.querySelector("[data-sidebar-panel]");
  const chatsLink = workspace?.querySelector("[data-sidebar-chats]");
  const callsLink = workspace?.querySelector("[data-sidebar-calls]");
  const scheduledLink = workspace?.querySelector("[data-sidebar-scheduled]");
  if (sidebarPanel && chatsLink && callsLink) {
    let chatsSidebar = sidebarPanel.querySelector(".sidebar:not([data-calls-sidebar])");
    let requestNumber = 0;
    callsLink.addEventListener("click", async (event) => {
      event.preventDefault();
      const current = ++requestNumber;
      workspace.classList.add("sidebar-visible");
      callsLink.setAttribute("aria-current", "page"); chatsLink.removeAttribute("aria-current"); scheduledLink?.removeAttribute("aria-current");
      try {
        const response = await fetch(callsLink.href, {headers: {"X-Requested-With": "XMLHttpRequest"}});
        if (!response.ok) throw new Error("Unable to load calls.");
        const html = await response.text();
        if (current !== requestNumber) return;
        const page = new DOMParser().parseFromString(html, "text/html");
        const calls = page.querySelector("[data-calls-sidebar]");
        if (!calls) throw new Error("Unable to load calls.");
        sidebarPanel.replaceChildren(calls);
        window.lucide?.createIcons();
      } catch (_) { if (current === requestNumber) window.location.assign(callsLink.href); }
    });
    chatsLink.addEventListener("click", (event) => {
      if (!chatsSidebar) return;
      event.preventDefault(); requestNumber++;
      sidebarPanel.replaceChildren(chatsSidebar);
      workspace.classList.add("sidebar-visible");
      chatsLink.setAttribute("aria-current", "page"); callsLink.removeAttribute("aria-current"); scheduledLink?.removeAttribute("aria-current");
    });
    scheduledLink?.addEventListener("click", async (event) => {
      event.preventDefault();
      const current = ++requestNumber;
      workspace.classList.add("sidebar-visible");
      scheduledLink.setAttribute("aria-current", "page"); callsLink.removeAttribute("aria-current"); chatsLink.removeAttribute("aria-current");
      try {
        const response = await fetch(scheduledLink.href, {headers: {"X-Requested-With": "XMLHttpRequest"}});
        if (!response.ok) throw new Error();
        const page = new DOMParser().parseFromString(await response.text(), "text/html");
        if (current !== requestNumber) return;
        const panel = page.querySelector("[data-scheduled-sidebar]");
        if (!panel) throw new Error();
        sidebarPanel.replaceChildren(panel);
        localizeScheduledTimes(sidebarPanel);
        window.lucide?.createIcons();
      } catch (_) { if (current === requestNumber) window.location.assign(scheduledLink.href); }
    });
    function localizeScheduledTimes(root) {
      root.querySelectorAll("[data-scheduled-time]").forEach((item) => {
        const value = new Date(item.dateTime);
        if (!Number.isNaN(value.getTime())) item.textContent = value.toLocaleString();
      });
    }
    localizeScheduledTimes(sidebarPanel);
    sidebarPanel.addEventListener("input", (event) => {
      if (event.target.id !== "calls-query") return;
      const query = event.target.value.trim().toLowerCase();
      const rows = [...sidebarPanel.querySelectorAll("[data-call-name]")];
      rows.forEach((row) => { row.hidden = !row.dataset.callName.toLowerCase().includes(query); });
      const empty = sidebarPanel.querySelector("[data-calls-no-results]");
      if (empty) empty.hidden = !query || rows.some((row) => !row.hidden);
    });
    sidebarPanel.addEventListener("submit", async (event) => {
      if (event.target.matches(".calls-search")) { event.preventDefault(); return; }
      if (event.target.matches("[data-delete-call-log]")) {
        event.preventDefault();
        const form = event.target, button = form.querySelector("button"), row = form.closest(".call-history-item");
        button.disabled = true;
        try {
          const response = await fetch(form.action, {method: "POST", headers: {"X-Requested-With": "XMLHttpRequest", "X-CSRFToken": form.querySelector('[name="csrfmiddlewaretoken"]').value}});
          if (!response.ok) throw new Error();
          document.querySelector(`#message-list [data-call-id="${row.dataset.callId}"]`)?.remove();
          row.remove();
        } catch (_) { button.disabled = false; sidebarPanel.querySelector("[data-call-delete-error]").textContent = "Could not delete this call. Please try again."; }
        return;
      }
      if (!event.target.matches("[data-cancel-scheduled]")) return;
      event.preventDefault();
      const form = event.target, button = form.querySelector("button");
      button.disabled = true;
      try {
        const response = await fetch(form.action, {method: "POST", headers: {"X-Requested-With": "XMLHttpRequest", "X-CSRFToken": form.querySelector('[name="csrfmiddlewaretoken"]').value}});
        if (!response.ok) throw new Error();
        form.closest(".scheduled-card").remove();
      } catch (_) { button.disabled = false; button.textContent = "Could not cancel · retry"; }
    });
    const separator = workspace.querySelector(".sidebar-resizer");
    const min = 220, max = 550;
    const saved = Number(localStorage.getItem("chatsphere-sidebar-width"));
    function setWidth(value, persist = false) {
      const available = workspace.clientWidth - (workspace.querySelector(".rail")?.offsetWidth || 70) - 280;
      const width = Math.round(Math.min(Math.max(min, available), max, Math.max(min, value)));
      workspace.style.setProperty("--sidebar-width", `${width}px`);
      separator.setAttribute("aria-valuenow", width);
      if (persist) localStorage.setItem("chatsphere-sidebar-width", width);
    }
    if (saved >= min && saved <= max) setWidth(saved);
    separator.addEventListener("pointerdown", (event) => {
      if (event.button !== 0) return;
      event.preventDefault(); separator.setPointerCapture(event.pointerId);
      const startX = event.clientX, startWidth = sidebarPanel.getBoundingClientRect().width;
      const move = (e) => setWidth(startWidth + e.clientX - startX);
      const finish = () => { separator.removeEventListener("pointermove", move); setWidth(Number(separator.getAttribute("aria-valuenow")), true); };
      separator.addEventListener("pointermove", move);
      separator.addEventListener("pointerup", finish, {once: true});
      separator.addEventListener("pointercancel", finish, {once: true});
    });
    separator.addEventListener("keydown", (event) => {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
      event.preventDefault();
      const current = sidebarPanel.getBoundingClientRect().width;
      setWidth(event.key === "Home" ? min : event.key === "End" ? max : current + (event.key === "ArrowRight" ? 10 : -10), true);
    });
  }
  const avatarInput = document.querySelector('.profile-edit-form input[type="file"][name="avatar"]');
  const avatarPreview = document.querySelector("#profile-photo-preview");
  if (avatarInput && avatarPreview) {
    const original = avatarPreview.innerHTML;
    let previewUrl = null;
    avatarInput.addEventListener("change", () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
      previewUrl = null;
      const file = avatarInput.files[0];
      if (!file || !["image/jpeg", "image/png", "image/webp"].includes(file.type)) {
        avatarPreview.innerHTML = original;
        return;
      }
      previewUrl = URL.createObjectURL(file);
      const image = document.createElement("img");
      image.src = previewUrl; image.alt = "Selected profile photo preview"; image.className = "avatar";
      avatarPreview.replaceChildren(image);
    });
    window.addEventListener("pagehide", () => { if (previewUrl) URL.revokeObjectURL(previewUrl); });
  }
  document.querySelectorAll("[data-dismiss-alert]").forEach((button) => {
    const alert = button.closest(".alert");
    const timer = window.setTimeout(() => alert.remove(), 30000);
    button.addEventListener("click", () => {
      window.clearTimeout(timer);
      alert.remove();
    });
  });
  const search = document.querySelector("#conversation-search");
  if (search) search.addEventListener("input", () => {
    const query = search.value.toLowerCase().trim();
    document.querySelectorAll(".conversation-item").forEach((item) => {
      item.hidden = !item.textContent.toLowerCase().includes(query);
    });
  });
  document.querySelectorAll('.auth input[type="password"]').forEach((input) => {
    const wrapper = document.createElement("div");
    wrapper.className = "password-wrap";
    input.parentNode.insertBefore(wrapper, input);
    wrapper.append(input);
    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "password-toggle";
    toggle.textContent = "Show";
    toggle.setAttribute("aria-label", "Show password");
    toggle.addEventListener("click", () => {
      const showing = input.type === "password";
      input.type = showing ? "text" : "password";
      toggle.textContent = showing ? "Hide" : "Show";
      toggle.setAttribute("aria-label", showing ? "Hide password" : "Show password");
    });
    wrapper.append(toggle);
  });
});
