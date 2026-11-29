document.addEventListener("DOMContentLoaded", () => {
  const input = document.querySelector('#id_username');
  const indicator = document.querySelector('#username-availability');
  if (!input || !indicator) return;
  let timer, controller, revision = 0;
  input.setAttribute("aria-describedby", [input.getAttribute("aria-describedby"), "username-availability"].filter(Boolean).join(" "));
  function check() {
    clearTimeout(timer);
    controller?.abort();
    const current = ++revision;
    const username = input.value.trim();
    indicator.removeAttribute("data-state");
    if (!username) { indicator.textContent = ""; return; }
    indicator.textContent = "Checking availability…";
    timer = setTimeout(async () => {
      controller = new AbortController();
      const url = new URL(indicator.dataset.url, window.location.href);
      url.searchParams.set("username", username);
      try {
        const response = await fetch(url, {signal: controller.signal});
        if (!response.ok) throw new Error();
        const result = await response.json();
        if (current !== revision) return;
        indicator.dataset.state = result.valid && result.available ? "available" : "unavailable";
        indicator.textContent = !result.valid ? result.message : result.available ? "✓ Username is available" : "✕ Username is already taken";
      } catch (error) {
        if (error.name === "AbortError" || current !== revision) return;
        indicator.dataset.state = "error";
        indicator.textContent = "Could not check availability. Please try again.";
      }
    }, 350);
  }
  input.addEventListener("input", check);
  if (input.value.trim()) check();
});
