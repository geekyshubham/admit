import { html, useEffect, useRef, useState } from "../vendor/htm-preact-3.1.1.js";
import { discardBatch, followBatch, isSettled, resumeBatch } from "./api.js";
import { remember } from "./history.js";
import { Banner, Dial, Dialog, Icon, PageTitle, plural } from "./ui.js";

const STEPS = [
  ["connecting", "Reach the directory"],
  ["creating", "Create each hospital"],
  ["verifying", "Verify the records"],
  ["activating", "Activate the batch"],
];

const ROW_STATUS = {
  pending: ["Waiting", "quiet"],
  creating: ["Creating", "busy"],
  unconfirmed: ["Checking", "warn"],
  created: ["Created", "busy"],
  created_and_activated: ["Active", "ok"],
  failed: ["Not created", "bad"],
};

const RUNNING_TITLES = {
  queued: "Starting the import",
  connecting: "Reaching the directory",
  creating: "Creating hospitals",
  verifying: "Verifying records",
  activating: "Activating the batch",
  discarding: "Discarding the batch",
};

function describe(batch) {
  const { status, total_hospitals: total, failed_hospitals: failed } = batch;
  if (status === "completed") {
    return [
      total === 1 ? "1 hospital is live" : `${total} hospitals are live`,
      `Created and activated in ${batch.processing_time_seconds.toFixed(1)} seconds.`,
    ];
  }
  if (status === "discarded") return ["Batch discarded", "Its hospitals were removed from the directory."];
  if (status === "failed") {
    return failed
      ? [
          `${plural(failed, "hospital")} not created`,
          "Nothing is live yet. Resume to retry only what's missing, or discard the batch.",
        ]
      : ["The batch isn't active yet", `${batch.message} Resume to try again.`];
  }
  const lede =
    status === "connecting"
      ? "The directory sleeps when it's idle. Waking it can take up to a minute."
      : "You can leave this page. The import keeps running.";
  return [RUNNING_TITLES[status], lede];
}

export function BatchPage({ id }) {
  const [batch, setBatch] = useState(null);
  const [error, setError] = useState(null);
  const [missing, setMissing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [run, setRun] = useState(0);

  const accept = (next) => {
    setBatch(next);
    setError(null);
    remember(next);
  };

  useEffect(
    () =>
      followBatch(id, accept, (failure) => {
        if (failure.status === 404 || failure.status === 422) setMissing(true);
        else setError(failure.message);
      }),
    [id, run],
  );

  const act = async (action, after) => {
    setBusy(true);
    setError(null);
    try {
      accept(await action(id));
      after?.();
    } catch (failure) {
      setError(failure.message);
    }
    setBusy(false);
  };

  if (missing) {
    return html`<div class="empty">
      <${PageTitle} title="Batch not found" />
      <p class="lede">Batches are kept for 24 hours, or until the service restarts. Hospitals that were activated are still in the directory.</p>
      <div class="actions">
        <a class="button button-primary" href="#/">Import a file</a>
        <a class="button" href="#/directory">Open the directory</a>
      </div>
    </div>`;
  }
  if (!batch) {
    return html`<div class="empty"><${PageTitle} title="Loading batch" />${error && html`<${Banner}>${error}<//>`}</div>`;
  }

  const [title, lede] = describe(batch);
  const done = batch.status === "completed";
  const created = batch.processed_hospitals;

  return html`
    <div class="batch">
      <div class="batch-side">
        <${Dial}
          states=${batch.hospitals.map((row) => row.status)}
          label="${created} of ${plural(batch.total_hospitals, "hospital")} created"
        >
          <strong class="dial-number ${done ? "is-live" : ""}">${created}</strong>
          <span class="dial-note">of ${batch.total_hospitals} ${done ? "live" : "created"}</span>
        <//>
        <${Steps} batch=${batch} />
      </div>

      <div class="batch-main">
        <${PageTitle} title=${title} />
        <p class="lede">${lede}</p>
        <p class="visually-hidden" aria-live="polite">${title}</p>

        ${batch.status === "failed" &&
        html`<div class="actions">
          <button type="button" class="button button-primary" disabled=${busy} onClick=${() => act(resumeBatch, () => setRun(run + 1))}>
            Resume import
          </button>
          <button type="button" class="button button-danger" disabled=${busy} onClick=${() => setConfirming(true)}>
            Discard batch
          </button>
        </div>`}
        ${done &&
        html`<div class="actions">
          <a class="button button-primary" href="#/directory?batch=${batch.batch_id}">View in the directory</a>
          <a class="button" href="#/">Import another file</a>
        </div>`}
        ${batch.status === "discarded" &&
        html`<div class="actions"><a class="button button-primary" href="#/">Import another file</a></div>`}
        ${error && html`<${Banner}>${error}<//>`}

        <dl class="facts">
          <div><dt>Time</dt><dd><${Elapsed} batch=${batch} /></dd></div>
          <div><dt>File</dt><dd>${batch.filename ?? "Untitled file"}</dd></div>
          <div><dt>Batch ID</dt><dd><${CopyId} value=${batch.batch_id} /></dd></div>
        </dl>

        <table class="table">
          <caption class="visually-hidden">Hospitals in this batch</caption>
          <thead><tr><th scope="col" class="col-row">Row</th><th scope="col">Hospital</th><th scope="col" class="col-id">Directory ID</th><th scope="col">Status</th></tr></thead>
          <tbody>
            ${batch.hospitals.map((row) => {
              const [label, tone] = ROW_STATUS[row.status];
              const discarded = batch.status === "discarded";
              return html`<tr key=${row.row}>
                <td class="col-row">${row.row}</td>
                <td><span class="strong">${row.name}</span>${row.error && html`<span class="sub sub-bad">${row.error}</span>`}</td>
                <td class="col-id">${discarded ? "None" : (row.hospital_id ?? (isSettled(batch) ? "None" : ""))}</td>
                <td><span class="badge badge-${discarded ? "quiet" : tone}">${discarded ? "Removed" : label}</span></td>
              </tr>`;
            })}
          </tbody>
        </table>
      </div>
    </div>

    <${Dialog} open=${confirming} onClose=${() => setConfirming(false)} labelledby="discard-title">
      <h2 id="discard-title">Discard this batch?</h2>
      <p>${created ? `The ${plural(created, "hospital")} already created will be removed from the directory.` : "No hospitals were created, so there's nothing to remove."} You can't undo this.</p>
      <div class="actions">
        <button type="button" class="button button-danger-solid" disabled=${busy} onClick=${() => act(discardBatch).then(() => setConfirming(false))}>Discard batch</button>
        <button type="button" class="button" onClick=${() => setConfirming(false)}>Keep batch</button>
      </div>
    <//>
  `;
}

function Steps({ batch }) {
  const lastRunning = useRef(0);
  const index = STEPS.findIndex(([status]) => status === batch.status);
  if (index >= 0) lastRunning.current = index;
  if (batch.status === "discarded" || batch.status === "discarding") return null;
  const done = batch.status === "completed";
  const failed = batch.status === "failed";
  const reached = failed ? (batch.failed_hospitals ? 1 : 3) : lastRunning.current;
  return html`
    <ol class="steps">
      ${STEPS.map(([status, label], position) => {
        const state =
          done || position < reached ? "done" : position > reached ? "todo" : failed ? "failed" : "current";
        return html`<li key=${status} class="step step-${state}" aria-current=${state === "current" ? "step" : null}>
          <span class="step-mark">${state === "done" ? html`<${Icon} name="check" />` : state === "failed" ? html`<${Icon} name="close" />` : position + 1}</span>
          ${label}
          ${state === "done" && html`<span class="visually-hidden"> (done)</span>`}
          ${state === "failed" && html`<span class="visually-hidden"> (failed)</span>`}
        </li>`;
      })}
    </ol>
  `;
}

function Elapsed({ batch }) {
  const [now, setNow] = useState(() => performance.now());
  const received = useRef({});
  if (received.current.batch !== batch) received.current = { batch, at: performance.now() };
  const settled = isSettled(batch);
  useEffect(() => {
    if (settled) return undefined;
    const timer = setInterval(() => setNow(performance.now()), 100);
    return () => clearInterval(timer);
  }, [settled]);
  const extra = settled ? 0 : Math.max(0, now - received.current.at) / 1000;
  return html`<span class="number">${(batch.processing_time_seconds + extra).toFixed(1)} s</span>`;
}

function CopyId({ value }) {
  const [state, setState] = useState("idle");
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value);
      setState("copied");
    } catch {
      setState("failed");
    }
    setTimeout(() => setState("idle"), 2000);
  };
  const label = { idle: "Copy", copied: "Copied", failed: "Select it to copy" }[state];
  return html`<span class="copy"><code>${value}</code><button type="button" class="copy-button" aria-label="${label} batch ID" onClick=${copy}><${Icon} name=${state === "copied" ? "check" : "copy"} /><span aria-live="polite">${label}</span></button></span>`;
}
