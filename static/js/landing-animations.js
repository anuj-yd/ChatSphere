document.addEventListener("DOMContentLoaded", () => {
  const page = document.querySelector(".landing-page");
  if (!page || !window.matchMedia || !Element.prototype.animate) return;
  const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
  page.querySelectorAll(".landing-faq-list details").forEach((item) => {
    const summary = item.querySelector("summary");
    let animation = null;
    let expanded = item.open;
    summary.addEventListener("click", (event) => {
      if (motion.matches) { if (animation) { animation.cancel(); animation = null; item.style.height = ""; item.style.overflow = ""; item.open = expanded; } expanded = !item.open; return; }
      event.preventDefault();
      const start = item.getBoundingClientRect().height;
      if (animation) animation.cancel();
      expanded = !expanded;
      item.open = true;
      item.style.overflow = "hidden";
      const borders = item.offsetHeight - item.clientHeight;
      const end = (expanded ? item.scrollHeight : summary.offsetHeight) + borders;
      animation = item.animate([{height: `${start}px`}, {height: `${end}px`}], {duration: 300, easing: "cubic-bezier(.22,1,.36,1)"});
      animation.onfinish = () => { item.open = expanded; item.style.overflow = ""; animation = null; };
    });
  });
  if (motion.matches) return;
  const reveal = (element, delay = 0) => element.animate(
    [{opacity: 0, transform: "translateY(22px)"}, {opacity: 1, transform: "translateY(0)"}],
    {duration: 550, delay, easing: "cubic-bezier(.22,1,.36,1)"}
  );
  [page.querySelector(".landing-copy"), page.querySelector(".landing-art")].filter(Boolean).forEach((element, index) => reveal(element, index * 100));
  if (!("IntersectionObserver" in window)) return;
  const observer = new IntersectionObserver((entries) => {
    entries.forEach((entry) => {
      if (!entry.isIntersecting) return;
      observer.unobserve(entry.target);
      reveal(entry.target);
    });
  }, {threshold: 0.12});
  page.querySelectorAll(".landing-section-heading, .landing-feature, .landing-schedule-copy, .landing-schedule-demo, .landing-step, .landing-story-image, .landing-story-copy, .landing-faq-intro, .landing-faq-list, .landing-cta, .landing-contact-copy, .landing-contact-card").forEach((element) => observer.observe(element));
});
