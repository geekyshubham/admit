import { html, render, useEffect, useState } from "../vendor/htm-preact-3.1.1.js";
import { directoryStatus } from "./api.js";
import { BatchPage } from "./batch.js";
import { DirectoryPage } from "./directory.js";
import { ImportPage } from "./import.js";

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
  if (batch) return { page: "batch", id: batch[1] };
  if (path === "/directory") return { page: "directory", params: new URLSearchParams(search) };
  return { page: "import" };
}

function useRoute() {
  const [route, setRoute] = useState(readRoute);
  useEffect(() => {
    const update = () => {
      document.body.dataset.navigated = "true";
      visit += 1;
      setRoute(readRoute());
      window.scrollTo(0, 0);
    };
    addEventListener("hashchange", update);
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

function App() {
  const route = useRoute();
  const current = (page) => (route.page === page ? "page" : null);
  return html`
    <a class="skip" href="#main" onClick=${(event) => {
      event.preventDefault();
      document.getElementById("main").focus();
    }}>Skip to content</a>
    <header class="top">
      <div class="wrap top-inner">
        <a class="brand" href="#/" aria-label="Admit home">
          <img src="/static/favicon.svg" alt="" width="30" height="30" /><span>Admit</span>
        </a>
        <nav aria-label="Main">
          <a href="#/" aria-current=${current("import") ?? (route.page === "batch" ? "true" : null)}>Import</a>
          <a href="#/directory" aria-current=${current("directory")}>Directory</a>
          <a href="/docs">API docs</a>
        </nav>
        <${DirectoryIndicator} />
      </div>
    </header>
    <main id="main" class="wrap" tabindex="-1">
      ${route.page === "import" && html`<${ImportPage} />`}
      ${route.page === "batch" && html`<${BatchPage} key=${route.id} id=${route.id} />`}
      ${route.page === "directory" && html`<${DirectoryPage} key=${visit} params=${route.params} />`}
    </main>
  `;
}

render(html`<${App} />`, document.getElementById("root"));
