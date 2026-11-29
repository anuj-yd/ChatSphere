(() => {
  const buttonStates = new WeakMap();
  const minimumDisplayMs = 1000;
  const navigationKey = "chatter-loading-start";
  let pendingNavigation;
  const overlay = () => document.querySelector("#page-loader");
  const template = () => document.querySelector("#hourglass-template");

  window.Loader = {
    show(message = "Getting things ready...", delay = 180) {
      clearTimeout(pendingNavigation);
      const reveal = () => {
        const layer = overlay();
        if (!layer) return;
        document.querySelector("#page-loader-message").textContent = message;
        layer.hidden = false;
        document.body.setAttribute("aria-busy", "true");
      };
      if (delay > 0) pendingNavigation = setTimeout(reveal, delay);
      else reveal();
    },
    hide() {
      clearTimeout(pendingNavigation);
      if (overlay()) overlay().hidden = true;
      document.body.removeAttribute("aria-busy");
    },
    showButton(button, message = "Loading...") {
      if (!button || buttonStates.has(button) || !template()) return;
      buttonStates.set(button, { html: button.innerHTML, width: button.style.minWidth, label: button.getAttribute("aria-label") });
      button.style.minWidth = `${button.getBoundingClientRect().width}px`;
      button.replaceChildren(template().content.cloneNode(true));
      const text = document.createElement("span");
      text.className = "visually-hidden";
      text.textContent = message;
      button.append(text);
      button.disabled = true;
      button.setAttribute("aria-busy", "true");
      button.setAttribute("aria-label", message);
    },
    hideButton(button) {
      const state = buttonStates.get(button);
      if (!state) return;
      button.innerHTML = state.html;
      button.style.minWidth = state.width;
      button.disabled = false;
      button.removeAttribute("aria-busy");
      if (state.label === null) button.removeAttribute("aria-label");
      else button.setAttribute("aria-label", state.label);
      buttonStates.delete(button);
      if (window.lucide) window.lucide.createIcons();
    },
  };

  const messageFor = (path) => {
    if (path.includes("/accounts/login")) return "Signing you in...";
    if (path.includes("/accounts/register")) return "Creating your account...";
    if (path.includes("/accounts/logout")) return "See you soon!";
    if (path.includes("/accounts/profile/edit")) return "Saving your changes...";
    if (path.includes("/chat/group/create")) return "Bringing everyone together...";
    if (path.includes("/chat/discover")) return "Finding your people...";
    if (path.includes("/chat/conversation")) return "Opening your conversation...";
    if (path === "/chat/") return "Getting your conversations ready...";
    return "Getting things ready...";
  };
  document.addEventListener("submit", (event) => {
    const form = event.target;
    if (event.defaultPrevented || form.id === "message-form" || form.action.includes("/theme/") || form.method.toLowerCase() === "get") return;
    if (form.dataset.submitting === "true") { event.preventDefault(); return; }
    form.dataset.submitting = "true";
    try { sessionStorage.setItem(navigationKey, String(Date.now())); } catch (_) { /* Storage is optional. */ }
    const button = event.submitter || form.querySelector('button[type="submit"], button:not([type])');
    window.Loader.showButton(button, messageFor(new URL(form.action).pathname));
    window.Loader.show(messageFor(new URL(form.action).pathname), 0);
  });
  document.addEventListener("click", (event) => {
    const link = event.target.closest("a[href]");
    if (!link || event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || link.target || link.hasAttribute("download")) return;
    const url = new URL(link.href, location.href);
    if (url.origin !== location.origin || (url.pathname === location.pathname && url.search === location.search)) return;
    window.Loader.show(messageFor(url.pathname));
  });
  window.addEventListener("pageshow", () => {
    let remaining = 0;
    try {
      const started = Number(sessionStorage.getItem(navigationKey));
      sessionStorage.removeItem(navigationKey);
      if (started && Date.now() - started < minimumDisplayMs) {
        remaining = Math.max(0, minimumDisplayMs - (Date.now() - started));
      }
    } catch (_) { /* The page still works without session storage. */ }
    if (remaining) {
      window.Loader.show("Getting things ready...", 0);
      setTimeout(() => window.Loader.hide(), remaining);
    } else {
      window.Loader.hide();
    }
    document.querySelectorAll('form[data-submitting="true"]').forEach((form) => {
      delete form.dataset.submitting;
      form.querySelectorAll("button").forEach((button) => window.Loader.hideButton(button));
    });
  });
})();
