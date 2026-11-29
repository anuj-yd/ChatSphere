document.addEventListener("DOMContentLoaded", () => {
  const form = document.querySelector("#people-search");
  const input = form?.querySelector('input[name="query"]');
  const results = document.querySelector("#people-results");
  const status = document.querySelector("#people-search-status");
  if (!form || !input || !results || !status) return;

  let timer;
  let controller;
  let revision = 0;

  async function search(query, currentRevision) {
    controller = new AbortController();
    const url = new URL(form.action || window.location.href, window.location.origin);
    if (query) url.searchParams.set("query", query);
    else url.searchParams.delete("query");
    results.setAttribute("aria-busy", "true");
    try {
      const response = await fetch(url, {signal: controller.signal, credentials: "same-origin"});
      if (!response.ok || response.redirected) throw new Error("Search unavailable");
      const documentResult = new DOMParser().parseFromString(await response.text(), "text/html");
      const updated = documentResult.querySelector("#people-results");
      if (!updated) throw new Error("Search unavailable");
      if (currentRevision !== revision) return;
      results.replaceChildren(...updated.childNodes);
      const count = results.querySelectorAll("article").length;
      status.textContent = count ? `${count} ${count === 1 ? "person" : "people"} found.` : "No people found.";
    } catch (error) {
      if (error.name !== "AbortError" && currentRevision === revision) {
        status.textContent = "Could not update results. Please use the Search button to try again.";
      }
    } finally {
      if (currentRevision === revision) results.removeAttribute("aria-busy");
    }
  }

  input.addEventListener("input", () => {
    clearTimeout(timer);
    if (controller) controller.abort();
    const currentRevision = ++revision;
    const query = input.value.trim();
    status.textContent = "Searching…";
    timer = setTimeout(() => search(query, currentRevision), 180);
  });
});
