document.addEventListener("DOMContentLoaded", () => {
  const video = document.querySelector("#landing-video");
  if (!video) return;
  const background = video.parentElement;
  video.addEventListener("playing", () => background.classList.add("is-playing"));
  video.addEventListener("error", () => background.classList.remove("is-playing"));
  const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
  function updatePlayback() {
    if (motion.matches) {
      background.classList.remove("is-playing");
      video.pause();
      video.removeAttribute("src");
      video.load();
      return;
    }
    if (!video.getAttribute("src")) video.src = video.dataset.src;
    video.play().catch(() => { /* The page background remains as a fallback. */ });
  }
  motion.addEventListener("change", updatePlayback);
  updatePlayback();
});
