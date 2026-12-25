export const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const settle = () => new Promise((resolve) => setTimeout(resolve));

export function transition(update) {
  if (!document.startViewTransition || calm() || document.hidden) {
    update();
    return;
  }
  const change = document.startViewTransition(async () => {
    update();
    await settle();
  });
  change.ready.catch(() => {});
}

export function switchTheme(origin) {
  const root = document.documentElement;
  const next = root.dataset.theme === "dark" ? "light" : "dark";
  const apply = () => {
    root.dataset.theme = next;
    try {
      localStorage.setItem("admit.theme", next);
    } catch {
      return;
    }
  };
  if (!document.startViewTransition || calm()) {
    apply();
    return next;
  }
  const { left, top, width, height } = origin.getBoundingClientRect();
  const x = left + width / 2;
  const y = top + height / 2;
  const radius = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
  root.classList.add("theme-shift");
  const change = document.startViewTransition(apply);
  change.ready
    .then(() =>
      root.animate(
        { clipPath: [`circle(0 at ${x}px ${y}px)`, `circle(${radius}px at ${x}px ${y}px)`] },
        { duration: 520, easing: "cubic-bezier(0.22, 1, 0.36, 1)", pseudoElement: "::view-transition-new(root)" },
      ),
    )
    .catch(() => {});
  change.finished.finally(() => root.classList.remove("theme-shift"));
  return next;
}
