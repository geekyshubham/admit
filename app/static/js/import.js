import { html, useEffect, useMemo, useRef, useState } from "../vendor/htm-preact-3.1.1.js";
import { startImport, validateCsv } from "./api.js";
import { COLUMNS, isBlank, toCsvFile } from "./csv.js";
import { recentImports, remember } from "./history.js";
import { transition } from "./motion.js";
import { Badge, Banner, Dial, Icon, PageTitle, Stage, asset, formatWhen, plural } from "./ui.js";

const MAX_BYTES = 256 * 1024;
const EXAMPLE_ROWS = `\nGeneral Hospital,"123 Main St",555-1234\nHarbour Clinic,"9 Pier St",`;
const RECENT_LABELS = {
  completed: ["Active", "ok", "active"],
  failed: ["Not finished", "bad", "alert"],
  discarded: ["Discarded", "quiet", "trash"],
};

let nextKey = 1;
const newRow = (values = {}) => ({
  key: nextKey++,
  name: values.name ?? "",
  address: values.address ?? "",
  phone: values.phone ?? "",
  issue: null,
});

export function ImportPage({ sample, onTour }) {
  const [draft, setDraft] = useState(null);
  const show = (next) =>
    transition(() => {
      setDraft(next);
      window.scrollTo(0, 0);
    });
  return draft
    ? html`<${Review} draft=${draft} onReset=${() => show(null)} />`
    : html`<${Upload} sample=${sample} onReady=${show} onTour=${onTour} />`;
}

function Upload({ sample, onReady, onTour }) {
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState(null);
  const input = useRef();
  const recent = useMemo(recentImports, []);

  const read = async (file) => {
    if (!file || busy) return;
    setProblem(null);
    if (file.size > MAX_BYTES) {
      setProblem({ title: file.name, messages: ["The file is over 256 KB. An import holds up to 20 hospitals."] });
      return;
    }
    setBusy(true);
    try {
      const report = await validateCsv(file, file.name);
      if (report.rows.length && report.total_rows === report.rows.length) {
        onReady({ filename: file.name, report });
        return;
      }
      setProblem({ title: file.name, messages: report.errors.map((issue) => issue.message) });
    } catch (error) {
      setProblem({ title: "The file wasn't checked", messages: [error.message] });
    }
    setBusy(false);
  };

  const useSample = async () => {
    try {
      const response = await fetch(asset("sample.csv"));
      read(new File([await response.blob()], "sample.csv", { type: "text/csv" }));
    } catch {
      setProblem({ title: "The sample didn't load", messages: ["Check your connection and try again."] });
    }
  };

  useEffect(() => {
    if (sample) useSample();
  }, []);

  const drop = (event) => {
    event.preventDefault();
    setDragging(false);
    read(event.dataTransfer.files[0]);
  };

  const swallow = (event) => {
    event.preventDefault();
    setDragging(true);
  };

  return html`
    <div
      class="drop"
      aria-busy=${busy}
      onDragOver=${swallow}
      onDragLeave=${(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setDragging(false);
      }}
      onDrop=${drop}
    >
      <${Stage}
        tone=${dragging ? "over" : ""}
        dial=${html`<${Dial} mode=${busy ? "busy" : dragging ? "open" : "enter"}>
          <${Icon} name=${busy ? "scan" : "upload"} />
          <strong class="dial-word">${busy ? "Checking" : dragging ? "Let go" : "Drop CSV"}</strong>
          <span class="dial-note">20 rows max</span>
        <//>`}
      >
        <${PageTitle} title="Import hospitals" />
        <p class="lede">Upload a CSV, check it, then create every hospital in one batch. They go live together or not at all.</p>
        <div class="actions">
          <input
            ref=${input}
            id="file"
            class="visually-hidden"
            type="file"
            accept=".csv,text/csv"
            disabled=${busy}
            onChange=${(event) => {
              read(event.target.files[0]);
              event.target.value = "";
            }}
          />
          <label for="file" class="button button-primary"><${Icon} name="upload" /> Choose a file</label>
          <button type="button" class="button" disabled=${busy} onClick=${useSample}><${Icon} name="sample" /> Use sample data</button>
          <button type="button" class="button button-quiet" id="tour-start" disabled=${busy} onClick=${onTour}><${Icon} name="play" /> How it works</button>
        </div>
      <//>
    </div>

    ${problem &&
    html`<${Banner} title=${problem.title}>
      <ul class="plain">${problem.messages.map((message) => html`<li>${message}</li>`)}</ul>
    <//>`}

    <section class="format" aria-labelledby="format-title">
      <div>
        <h2 id="format-title">File format</h2>
        <p class="section-note">One hospital per line, with a header. Every problem is shown before anything is created.</p>
        <a class="text-link" href=${asset("template.csv")} download="hospitals-template.csv"><${Icon} name="download" /> Download the template</a>
        <pre class="code" tabindex="0" aria-label="Example CSV"><code><b>name,address,phone</b>${EXAMPLE_ROWS}</code></pre>
      </div>
      <dl class="rules">
        <div><dt><${Icon} name="hospital" /><code>name</code></dt><dd>Required, up to 200 characters</dd></div>
        <div><dt><${Icon} name="address" /><code>address</code></dt><dd>Required, up to 300 characters. Put it in quotes if it has commas</dd></div>
        <div><dt><${Icon} name="phone" /><code>phone</code></dt><dd>Optional, 3 to 20 digits. An extension such as x12 is fine</dd></div>
        <div><dt><${Icon} name="file" /><code>file</code></dt><dd>Up to 20 hospitals and 256 KB, saved as UTF-8</dd></div>
      </dl>
    </section>

    ${recent.length > 0 &&
    html`<section aria-labelledby="recent-title" class="recent">
      <h2 id="recent-title">Recent imports</h2>
      <ul class="sheet recent-list">
        ${recent.map((entry) => {
          const [label, tone, icon] = RECENT_LABELS[entry.status] ?? ["In progress", "busy", "clock"];
          return html`<li key=${entry.id}>
            <a href="#/batches/${entry.id}">
              <span class="recent-name"><${Icon} name="file" /> ${entry.filename ?? "Untitled file"}</span>
              <span class="recent-meta">${plural(entry.total, "hospital")}</span>
              <time class="recent-meta" datetime=${entry.at}>${formatWhen(entry.at)}</time>
              <${Badge} tone=${tone} icon=${icon}>${label}<//>
            </a>
          </li>`;
        })}
      </ul>
    </section>`}
  `;
}

function rowsFrom(report) {
  const rows = report.rows.map(newRow);
  for (const issue of report.errors) {
    if (issue.row && !issue.column) rows[issue.row - 1].issue = issue.message;
  }
  return rows;
}

function collectIssues(rows, sent, report) {
  const cells = new Map(rows.map((row) => [row.key, {}]));
  const notes = new Map();
  const file = [];
  for (const issue of report.errors) {
    const key = issue.row && sent[issue.row - 1];
    if (key && issue.column && cells.has(key)) cells.get(key)[issue.column] = issue.message;
    else if (!issue.row && issue.code !== "no_rows" && issue.code !== "empty_file") file.push(issue.message);
  }
  for (const issue of report.warnings) {
    const key = issue.row && sent[issue.row - 1];
    if (key) notes.set(key, `Same name and address as row ${rowNumberOf(rows, sent, issue)}`);
  }
  for (const row of rows) {
    if (isBlank(row)) cells.set(row.key, { name: "Add a name.", address: "Add an address." });
    if (row.issue) cells.get(row.key).row = row.issue;
  }
  return { cells, notes, file };
}

function rowNumberOf(rows, sent, issue) {
  const original = Number(issue.message.match(/row (\d+)/)?.[1]);
  return rows.findIndex((row) => row.key === sent[original - 1]) + 1;
}

function Review({ draft, onReset }) {
  const [rows, setRows] = useState(() => rowsFrom(draft.report));
  const [checked, setChecked] = useState(() => ({
    report: draft.report,
    sent: rows.map((row) => row.key),
    rows,
  }));
  const [error, setError] = useState(null);
  const [starting, setStarting] = useState(false);
  const submission = useRef({});
  const list = useRef();
  const focusLast = useRef(false);
  const ignored = draft.report.warnings.filter((issue) => !issue.row);
  const limit = draft.report.max_rows;

  useEffect(() => {
    if (rows === checked.rows) return undefined;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      const filled = rows.filter((row) => !isBlank(row));
      try {
        const report = await validateCsv(toCsvFile(filled, draft.filename), draft.filename, controller.signal);
        setChecked({ report, sent: filled.map((row) => row.key), rows });
        setError(null);
      } catch (failure) {
        if (failure.name !== "AbortError") setError(failure.message);
      }
    }, 350);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [rows, checked]);

  useEffect(() => {
    if (!focusLast.current) return;
    focusLast.current = false;
    list.current?.querySelector("li:last-child input")?.focus();
  }, [rows]);

  const { cells, notes, file } = useMemo(
    () => collectIssues(rows, checked.sent, checked.report),
    [rows, checked],
  );
  const problemRows = rows.filter((row) => Object.keys(cells.get(row.key)).length > 0);
  const stale = rows !== checked.rows;
  const ready = !stale && rows.length > 0 && problemRows.length === 0 && file.length === 0;

  const edit = (key, column, value) =>
    setRows((current) =>
      current.map((row) => (row.key === key ? { ...row, [column]: value, issue: null } : row)),
    );

  const remove = (key) => {
    const index = rows.findIndex((row) => row.key === key);
    setRows(rows.filter((row) => row.key !== key));
    requestAnimationFrame(() => {
      const buttons = list.current?.querySelectorAll(".row-remove") ?? [];
      buttons[Math.min(index, buttons.length - 1)]?.focus();
    });
  };

  const add = () => {
    focusLast.current = true;
    setRows([...rows, newRow()]);
  };

  const showFirstProblem = () => {
    const target =
      list.current?.querySelector('input[aria-invalid="true"]') ?? list.current?.querySelector(".row-problem input");
    target?.focus();
    target?.scrollIntoView({ block: "center" });
  };

  const start = async () => {
    setStarting(true);
    setError(null);
    const csv = toCsvFile(rows, draft.filename);
    if (submission.current.rows !== rows) submission.current = { rows, key: crypto.randomUUID() };
    try {
      const batch = await startImport(csv, draft.filename, submission.current.key);
      remember(batch);
      location.hash = `#/batches/${batch.batch_id}`;
    } catch (failure) {
      setError(failure.message);
      setStarting(false);
    }
  };

  const summary = file.length
    ? file[0]
    : problemRows.length
      ? `${plural(problemRows.length, "row")} ${problemRows.length === 1 ? "needs" : "need"} fixing before you can import.`
      : rows.length
        ? "Everything checks out."
        : "Add at least one hospital.";

  return html`
    <${Stage}
      compact
      dial=${html`<${Dial} states=${rows.map((row) => (Object.keys(cells.get(row.key)).length ? "problem" : "ready"))}>
        <strong class="dial-number"><span key=${rows.length} class="roll">${rows.length}</span></strong>
        <span class="dial-note">of ${limit} max</span>
      <//>`}
    >
      <${PageTitle} title="Check your hospitals" />
      <p class="lede" aria-live="polite">${summary}</p>
      <p class="filename"><${Icon} name="file" /> ${draft.filename}</p>
      <div class="actions">
        ${problemRows.length > 0
          ? html`<button type="button" class="button button-primary" onClick=${showFirstProblem}>
              Go to the first problem
            </button>`
          : html`<button type="button" class="button button-primary" disabled=${!ready || starting} onClick=${start}>
              ${starting ? "Starting import" : `Import ${plural(rows.length, "hospital")}`}
            </button>`}
        <button type="button" class="button" disabled=${starting} onClick=${onReset}>Choose another file</button>
      </div>
    <//>

    ${error && html`<${Banner}>${error}<//>`}
    ${ignored.map((issue) => html`<${Banner} tone="note">${issue.message}<//>`)}

    <${ReviewSheet} list=${list}>
      ${rows.map(
        (row, index) => html`<${EditableRow}
          key=${row.key}
          row=${row}
          number=${index + 1}
          issues=${cells.get(row.key)}
          note=${notes.get(row.key)}
          locked=${starting}
          onEdit=${edit}
          onRemove=${remove}
        />`,
      )}
    <//>
    ${rows.length < limit &&
    html`<button type="button" class="button add-row" disabled=${starting} onClick=${add}>
      <${Icon} name="plus" /> Add a hospital
    </button>`}
  `;
}

export const ReviewSheet = ({ list, children }) => html`
  <div class="sheet review-sheet">
    <div class="grid-head" aria-hidden="true"><span>Row</span><span>Name</span><span>Address</span><span>Phone</span></div>
    <ol class="grid" ref=${list}>${children}</ol>
  </div>
`;

export function EditableRow({ row, number, issues, note, locked, onEdit, onRemove }) {
  const hasProblem = Object.keys(issues).length > 0;
  return html`
    <li class="grid-row ${hasProblem ? "row-problem" : ""}" style=${{ "--i": Math.min(number, 20) }}>
      <span class="row-number">${number}</span>
      ${COLUMNS.map((column) => {
        const messageId = `issue-${row.key}-${column}`;
        return html`<div class="cell cell-${column}">
          <label for="cell-${row.key}-${column}">
            <span class="cell-label">${column[0].toUpperCase() + column.slice(1)}</span>
            <span class="visually-hidden"> for row ${number}</span>
          </label>
          <input
            id="cell-${row.key}-${column}"
            type=${column === "phone" ? "tel" : "text"}
            autocomplete="off"
            value=${row[column]}
            readonly=${locked}
            placeholder=${column === "phone" ? "None" : ""}
            aria-invalid=${issues[column] ? "true" : null}
            aria-describedby=${issues[column] ? messageId : null}
            onInput=${(event) => onEdit(row.key, column, event.target.value)}
          />
          ${issues[column] && html`<span class="cell-issue" id=${messageId}>${issues[column]}</span>`}
        </div>`;
      })}
      <button type="button" class="icon-button row-remove" disabled=${locked} aria-label="Remove row ${number}" title="Remove row" onClick=${() => onRemove(row.key)}>
        <${Icon} name="close" />
      </button>
      ${issues.row && html`<p class="row-message row-message-bad">${issues.row}</p>`}
      ${note && html`<p class="row-message">${note}. You can still import both.</p>`}
    </li>
  `;
}
