import { html, useEffect, useMemo, useState } from "../vendor/htm-preact-3.1.1.js";
import { listHospitals } from "./api.js";
import { Banner, Icon, PageTitle, plural } from "./ui.js";

const PAGE = 50;
const FILTERS = [
  ["all", "All"],
  ["active", "Active"],
  ["inactive", "Inactive"],
];

export function DirectoryPage({ batch }) {
  const [hospitals, setHospitals] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("all");
  const [shown, setShown] = useState(PAGE);

  const load = async () => {
    setLoading(true);
    try {
      setHospitals((await listHospitals()).sort((a, b) => b.id - a.id));
      setError(null);
    } catch (failure) {
      setError(failure.message);
    }
    setLoading(false);
  };
  useEffect(() => void load(), []);
  useEffect(() => setShown(PAGE), [query, filter, batch]);

  const matches = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return (hospitals ?? []).filter(
      (hospital) =>
        (!batch || hospital.creation_batch_id === batch) &&
        (filter === "all" || hospital.active === (filter === "active")) &&
        (!needle ||
          [hospital.name, hospital.address, hospital.phone, String(hospital.id)].some((value) =>
            value?.toLowerCase().includes(needle),
          )),
    );
  }, [hospitals, query, filter, batch]);

  const filtered = query.trim() || filter !== "all" || batch;

  return html`
    <div class="page-head">
      <${PageTitle} title="Hospital directory" />
      <p class="lede" aria-live="polite">
        ${hospitals ? `${plural(matches.length, "hospital")}${filtered ? ` of ${hospitals.length}` : ""}` : loading ? "Loading hospitals. This can take up to a minute if the directory is asleep." : ""}
      </p>
    </div>

    <div class="toolbar">
      <div class="search">
        <label class="visually-hidden" for="search">Search hospitals</label>
        <${Icon} name="search" />
        <input id="search" type="search" placeholder="Name, address, phone or ID" value=${query} onInput=${(event) => setQuery(event.target.value)} />
      </div>
      <fieldset class="segments">
        <legend class="visually-hidden">Filter by status</legend>
        ${FILTERS.map(
          ([value, label]) => html`<label key=${value}>
            <input type="radio" name="status" value=${value} checked=${filter === value} onChange=${() => setFilter(value)} />
            <span>${label}</span>
          </label>`,
        )}
      </fieldset>
      <button type="button" class="button" disabled=${loading} onClick=${load}>
        <${Icon} name="refresh" /> ${loading ? "Loading" : "Refresh"}
      </button>
    </div>

    ${batch && html`<p class="scope">Showing batch <code>${batch}</code> <a class="text-link" href="#/directory">Show every hospital</a></p>`}
    ${error && html`<${Banner} title="The directory didn't load">${error}<//>`}

    ${!hospitals &&
    loading &&
    html`<div class="skeleton" aria-hidden="true">${Array.from({ length: 6 }, (_, index) => html`<div key=${index}><span></span><span></span></div>`)}</div>`}
    ${matches.length > 0 &&
    html`<table class="table">
      <caption class="visually-hidden">Hospitals</caption>
      <thead><tr><th scope="col" class="col-row">ID</th><th scope="col">Hospital</th><th scope="col" class="col-phone">Phone</th><th scope="col" class="col-batch">Batch</th><th scope="col">Status</th></tr></thead>
      <tbody>
        ${matches.slice(0, shown).map(
          (hospital) => html`<tr key=${hospital.id}>
            <td class="col-row">${hospital.id}</td>
            <td><span class="strong">${hospital.name}</span><span class="sub">${hospital.address}</span></td>
            <td class="col-phone">${hospital.phone || "None"}</td>
            <td class="col-batch">${hospital.creation_batch_id ? html`<a href="#/directory?batch=${hospital.creation_batch_id}" title=${hospital.creation_batch_id}><code>${hospital.creation_batch_id.slice(0, 8)}</code></a>` : "None"}</td>
            <td><span class="badge badge-${hospital.active ? "ok" : "quiet"}">${hospital.active ? "Active" : "Inactive"}</span></td>
          </tr>`,
        )}
      </tbody>
    </table>`}
    ${matches.length > shown &&
    html`<button type="button" class="button add-row" onClick=${() => setShown(shown + PAGE)}>Show ${Math.min(PAGE, matches.length - shown)} more</button>`}
    ${hospitals &&
    matches.length === 0 &&
    html`<div class="blank">
      <h2>${filtered ? "No hospitals match" : "The directory is empty"}</h2>
      <p>${filtered ? "Try a different search or status." : "Hospitals appear here after an import."}</p>
      ${!filtered && html`<a class="button button-primary" href="#/">Import hospitals</a>`}
    </div>`}
  `;
}
