// Motion's framework-independent API keeps the Django frontend lightweight.
import { animate, stagger } from "https://cdn.jsdelivr.net/npm/motion@12/+esm";

const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

function entrance(elements, options = {}) {
  if (reducedMotion.matches || !elements.length) return;
  animate(
    elements,
    { opacity: [0, 1], transform: ["translateY(10px)", "translateY(0)"] },
    { duration: 0.32, ease: "easeOut", ...options },
  );
}

function startAnimations() {
  entrance([...document.querySelectorAll(".auth section:not(.auth-card-entering), .welcome > div, .page")]);
  entrance(document.querySelectorAll(".side-heading, .new-group, .conversation-item"), {
    delay: stagger(0.035),
  });
  entrance(document.querySelectorAll(".empty-main, .conversation header, .composer"));

  const list = document.querySelector("#message-list");
  if (!list) return;
  const observer = new MutationObserver((records) => {
    for (const record of records) {
      for (const node of record.addedNodes) {
        if (node instanceof HTMLElement && node.classList.contains("message")) {
          entrance([node], { duration: 0.2 });
        }
      }
    }
  });
  observer.observe(list, { childList: true });
}

if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", startAnimations, { once: true });
} else {
  startAnimations();
}
