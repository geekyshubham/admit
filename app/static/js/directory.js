import { html, useEffect, useRef, useState } from "../vendor/htm-preact-3.1.1.js";
import { listHospitals } from "./api.js";
import { Badge, Banner, Icon, PageTitle, Segments, Select, plural } from "./ui.js";

const SIZES = [20, 50, 100];
const FILTERS = [
  ["all", "All"],
  ["active", "Active"],
  ["inactive", "Inactive"],
];

function readView(params) {
  const page = Number(params.get("page"));
  const size = Number(params.get("size"));
  const filter = params.get("status");
  return {
    page: Number.isInteger(page) && page > 0 ? page : 1,
    size: SIZES.includes(size) ? size : SIZES[0],
    query: params.get("q") ?? "",
    filter: FILTERS.some(([value]) => value === filter) ? filter : "all",
    batch: params.get("batch"),
  };
}

function viewUrl({ page, size, query, filter, batch }) {
  const params = new URLSearchParams();
  if (batch) params.set("batch", batch);
  if (query.trim()) params.set("q", query.trim());
  if (filter !== "all") params.set("status", filter);
  if (size !== SIZES[0]) params.set("size", size);
  if (page > 1) params.set("page", page);
  const search = params.toString();
  return `#/directory${search ? `?${search}` : ""}`;
}

export function DirectoryPage({ params }) {
  const [view, setView] = useState(() => readView(params));
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);
  const [reload, setReload] = useState(0);
  const lastQuery = useRef(view.query);
  const top = useRef();
  const { page, size, query, filter, batch } = view;

  const change = (next) => setView((current) => ({ ...current, page: 1, ...next }));

  const goTo = (target) => {
    change({ page: target });
    top.current?.scrollIntoView({ block: "start" });
  };

  useEffect(() => {
    history.replaceState(null, "", viewUrl(view));
    const controller = new AbortController();
    const typing = lastQuery.current !== query;
    lastQuery.current = query;
    setLoading(true);
    const timer = setTimeout(
      async () => {
        try {
          const next = await listHospitals(view, controller.signal);
          if (next.pages && page > next.pages) {
            change({ page: next.pages });
            return;
          }
          setResult(next);
          setError(null);
        } catch (failure) {
          if (failure.name === "AbortError") return;
          setError(failure.message);
        }
        setLoading(false);
      },
      typing ? 250 : 0,
    );
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [page, size, query, filter, batch, reload]);

  const filtered = Boolean(query.trim() || filter !== "all" || batch);

  return html`
    <div class="page-head">
      <${PageTitle} title="Hospital directory" />
      <p class="lede" aria-live="polite">${summarise(result, loading)}</p>
    </div>

    <div class="toolbar" ref=${top}>
      <div class="search">
        <label class="visually-hidden" for="search">Search hospitals</label>
        <${Icon} name="search" />
        <input id="search" type="search" maxlength="200" placeholder="Name, address, phone or ID" value=${query} onInput=${(event) => change({ query: event.target.value })} />
      </div>
      <${Segments} legend="Filter by status" name="status" options=${FILTERS} value=${filter} onChange=${(value) => change({ filter: value })} />
      <button type="button" class="button" disabled=${loading} onClick=${() => setReload(reload + 1)}>
        <${Icon} name="refresh" /> Refresh
      </button>
    </div>

    ${batch && html`<p class="scope">Showing batch <code>${batch}</code> <a class="text-link" href="#/directory">Show every hospital</a></p>`}
    ${error && html`<${Banner} title="The directory didn't load">${error}<//>`}

    ${!result &&
    loading &&
    html`<div class="sheet skeleton" aria-hidden="true">${Array.from({ length: 6 }, (_, index) => html`<div key=${index}><span></span><span></span></div>`)}</div>`}
    ${result?.items.length > 0 &&
    html`<div class="sheet"><table class="table ${loading ? "table-busy" : ""}" aria-busy=${loading}>
        <caption class="visually-hidden">Hospitals</caption>
        <thead><tr><th scope="col" class="col-row">ID</th><th scope="col">Hospital</th><th scope="col" class="col-phone">Phone</th><th scope="col" class="col-batch">Batch</th><th scope="col">Status</th></tr></thead>
        <tbody>
          ${result.items.map(
            (hospital, index) => html`<tr key=${hospital.id} style=${{ "--i": index }}>
              <td class="col-row">${hospital.id}</td>
              <td><span class="strong">${hospital.name}</span><span class="sub">${hospital.address}</span></td>
              <td class="col-phone">${hospital.phone || html`<span class="none">None</span>`}</td>
              <td class="col-batch">${hospital.creation_batch_id ? html`<a href="#/directory?batch=${hospital.creation_batch_id}" title=${hospital.creation_batch_id}><code>${hospital.creation_batch_id.slice(0, 8)}</code></a>` : html`<span class="none">None</span>`}</td>
              <td><${Badge} tone=${hospital.active ? "ok" : "quiet"} icon=${hospital.active ? "active" : "inactive"}>${hospital.active ? "Active" : "Inactive"}<//></td>
            </tr>`,
          )}
        </tbody>
      </table></div>
      <${Pager} page=${result.page} pages=${result.pages} total=${result.total} size=${size} onPage=${goTo} onSize=${(value) => change({ size: value })} />`}
    ${result?.total === 0 &&
    html`<div class="blank">
      <${Icon} name=${filtered ? "search" : "hospital"} />
      <h2>${filtered ? "No hospitals match" : "The directory is empty"}</h2>
      <p>${filtered ? "Try a different search or status." : "Hospitals appear here after an import."}</p>
      ${!filtered && html`<a class="button button-primary" href="#/"><${Icon} name="upload" /> Import hospitals</a>`}
    </div>`}
  `;
}

function summarise(result, loading) {
  if (!result) return loading ? "Loading hospitals. This can take up to a minute if the directory is asleep." : "";
  if (!result.items.length) return "0 hospitals";
  const first = (result.page - 1) * result.page_size + 1;
  return `Showing ${first} to ${first + result.items.length - 1} of ${plural(result.total, "hospital")}`;
}

function pageNumbers(page, pages) {
  const wanted = [1, page - 1, page, page + 1, pages].filter((number) => number >= 1 && number <= pages);
  return [...new Set(wanted)].flatMap((number, index, all) =>
    index > 0 && number - all[index - 1] > 1 ? ["gap", number] : [number],
  );
}

function Pager({ page, pages, total, size, onPage, onSize }) {
  if (total <= SIZES[0]) return null;
  const step = (label, target) => {
    const blocked = target < 1 || target > pages;
    return html`<button type="button" class="button" aria-disabled=${blocked ? "true" : null} onClick=${() => blocked || onPage(target)}>${label === "Previous" && html`<${Icon} name="previous" />`}${label}${label === "Next" && html`<${Icon} name="next" />`}</button>`;
  };
  return html`
    <div class="pager">
      <label class="page-size">
        Rows per page
        <${Select} options=${SIZES.map((value) => [value, value])} value=${size} onChange=${(value) => onSize(Number(value))} />
      </label>
      ${pages > 1 &&
      html`<nav aria-label="Pages">
        ${step("Previous", page - 1)}
        <ol>
          ${pageNumbers(page, pages).map((number, index) =>
            number === "gap"
              ? html`<li key=${`gap-${index}`} class="page-gap" aria-hidden="true">…</li>`
              : html`<li key=${number}><button type="button" class="page-number" aria-label="Page ${number}" aria-current=${number === page ? "page" : null} onClick=${() => onPage(number)}>${number}</button></li>`,
          )}
        </ol>
        <span class="page-label">Page ${page} of ${pages}</span>
        ${step("Next", page + 1)}
      </nav>`}
    </div>
  `;
}
