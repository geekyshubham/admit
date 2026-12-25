(() => {
  let saved = null;
  try {
    saved = localStorage.getItem("admit.theme");
  } catch {
    saved = null;
  }
  const system = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  document.documentElement.dataset.theme = saved === "dark" || saved === "light" ? saved : system;
})();
