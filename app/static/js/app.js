import { html, render, useEffect, useState } from "../vendor/htm-preact-3.1.1.js";
import { directoryStatus } from "./api.js";
import { ApiPage } from "./api-docs.js";
import { BatchPage } from "./batch.js";
import { DirectoryPage } from "./directory.js";
import { ImportPage } from "./import.js";
import { switchTheme, transition } from "./motion.js";
import { Tour, tourSeen } from "./tour.js";
import { Icon, Mark } from "./ui.js";

const STATUS_TEXT = {
  up: "Directory online",
  waking: "Directory waking up",
  down: "Directory not responding",
  unknown: "Checking directory",
};

let visit = 0;

function readRoute() {
  const [path, search] = location.hash.replace(/^#/, "").split("?");
  const batch = path.match(/^\/batches\/([\w-]+)$/);
  const docs = path.match(/^\/api(?:\/([\w-]+))?$/);
  if (batch) return { page: "batch", id: batch[1] };
  if (docs) return { page: "api", section: docs[1] };
  if (path === "/directory") return { page: "directory", params: new URLSearchParams(search) };
  return { page: "import" };
}

function useRoute() {
  const [route, setRoute] = useState(readRoute);
  const [initial] = useState(location.hash);
  useEffect(() => {
    let shown = initial;
    const update = () => {
      if (location.hash === shown) return;
      shown = location.hash;
      transition(() => {
        document.body.dataset.navigated = "true";
        visit += 1;
        setRoute(readRoute());
        window.scrollTo(0, 0);
      });
    };
    addEventListener("hashchange", update);
    update();
    return () => removeEventListener("hashchange", update);
  }, []);
  return route;
}

function DirectoryIndicator() {
  const [status, setStatus] = useState("unknown");
  useEffect(() => {
    let timer;
    const check = async () => {
      let next = "unknown";
      if (!document.hidden) {
        try {
          next = (await directoryStatus()).status;
        } catch {
          next = "down";
        }
        setStatus(next);
      }
      timer = setTimeout(check, next === "waking" || next === "unknown" ? 3000 : 45000);
    };
    check();
    return () => clearTimeout(timer);
  }, []);
  return html`<p class="indicator indicator-${status}" role="status">${STATUS_TEXT[status]}</p>`;
}

function ThemeButton() {
  const [theme, setTheme] = useState(document.documentElement.dataset.theme);
  const other = theme === "dark" ? "light" : "dark";
  return html`<button
    type="button"
    class="icon-button theme-button"
    aria-label="Switch to ${other} theme"
    title="Switch to ${other} theme"
    onClick=${(event) => setTheme(switchTheme(event.currentTarget))}
  >
    <${Icon} name=${theme === "dark" ? "sun" : "moon"} />
  </button>`;
}

function useFirstVisit(start) {
  useEffect(() => {
    if (readRoute().page !== "import" || tourSeen()) return undefined;
    const signals = ["pointerdown", "keydown", "dragenter", "hashchange"];
    const cancel = () => {
      clearTimeout(timer);
      signals.forEach((name) => removeEventListener(name, cancel));
    };
    const timer = setTimeout(() => {
      cancel();
      start();
    }, 1300);
    signals.forEach((name) => addEventListener(name, cancel));
    return cancel;
  }, []);
}

function App() {
  const route = useRoute();
  const [tour, setTour] = useState("off");
  const touring = tour === "on" && route.page === "import";
  useFirstVisit(() => setTour("on"));

  const endTour = (sample) => {
    setTour(sample ? "sample" : "off");
    window.scrollTo(0, 0);
    if (!sample) setTimeout(() => document.getElementById("tour-start")?.focus({ preventScroll: true }));
  };
  const current = (page) => (route.page === page ? "page" : null);
  return html`
    <a class="skip" href="#main" onClick=${(event) => {
      event.preventDefault();
      document.getElementById("main").focus();
    }}>Skip to content</a>
    <header class="top" inert=${touring}>
      <div class="wrap top-inner">
        <a class="brand" href="#/" aria-label="Admit home"><${Mark} /><span>Admit</span></a>
        <nav aria-label="Main">
          <a href="#/" aria-current=${current("import") ?? (route.page === "batch" ? "true" : null)}>Import</a>
          <a href="#/directory" aria-current=${current("directory")}>Directory</a>
          <a href="#/api" aria-current=${current("api")}>API</a>
        </nav>
        <${DirectoryIndicator} />
        <${ThemeButton} />
      </div>
    </header>
    ${touring && html`<${Tour} onEnd=${endTour} />`}
    <main id="main" class="wrap" tabindex="-1" hidden=${touring}>
      ${route.page === "import" && !touring && html`<${ImportPage} sample=${tour === "sample"} onTour=${() => setTour("on")} />`}
      ${route.page === "batch" && html`<${BatchPage} key=${route.id} id=${route.id} />`}
      ${route.page === "directory" && html`<${DirectoryPage} key=${visit} params=${route.params} />`}
      ${route.page === "api" && html`<${ApiPage} section=${route.section} />`}
    </main>
  `;
}

render(html`<${App} />`, document.getElementById("root"));
