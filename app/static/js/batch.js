import { html, useEffect, useRef, useState } from "../vendor/htm-preact-3.1.1.js";
import { discardBatch, followBatch, isSettled, resumeBatch } from "./api.js";
import { remember } from "./history.js";
import { Badge, Banner, CopyButton, Dial, Dialog, Icon, PageTitle, Stage, plural } from "./ui.js";

const STEPS = [
  ["connecting", "Connect", "connect"],
  ["creating", "Create", "hospital"],
  ["verifying", "Verify", "verify"],
  ["activating", "Activate", "activate"],
];

const ROW_STATUS = {
  pending: ["Waiting", "quiet", "clock"],
  creating: ["Creating", "busy", "loading"],
  unconfirmed: ["Checking", "warn", "scan"],
  created: ["Created", "busy", "check"],
  created_and_activated: ["Active", "ok", "active"],
  failed: ["Not created", "bad", "close"],
};

const RUNNING_TITLES = {
  queued: "Starting the import",
  connecting: "Reaching the directory",
  creating: "Creating hospitals",
  verifying: "Verifying records",
  activating: "Activating the batch",
  discarding: "Discarding the batch",
};

export function describe(batch) {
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

  const running = !isSettled(batch);

  return html`
    <${Stage}
      tone=${done ? "live" : ""}
      footer=${html`<${Steps} batch=${batch} />`}
      dial=${html`<${Dial}
        mode=${done ? "live" : running ? "running" : ""}
        states=${batch.status === "discarded" ? [] : batch.hospitals.map((row) => row.status)}
        label="${created} of ${plural(batch.total_hospitals, "hospital")} created"
      >
        <strong class="dial-number"><span key=${created} class="roll">${created}</span></strong>
        <span class="dial-note">of ${batch.total_hospitals} ${done ? "live" : "created"}</span>
      <//>`}
    >
      <${PageTitle} title=${title} />
      <p class="lede">${lede}</p>
      <p class="visually-hidden" aria-live="polite">${title}</p>
      ${batch.status === "failed" &&
      html`<div class="actions">
        <button type="button" class="button button-primary" disabled=${busy} onClick=${() => act(resumeBatch, () => setRun(run + 1))}>
          <${Icon} name="resume" /> Resume import
        </button>
        <button type="button" class="button" disabled=${busy} onClick=${() => setConfirming(true)}>
          <${Icon} name="trash" /> Discard batch
        </button>
      </div>`}
      ${done &&
      html`<div class="actions">
        <a class="button button-primary" href="#/directory?batch=${batch.batch_id}"><${Icon} name="hospital" /> View in the directory</a>
        <a class="button" href="#/"><${Icon} name="upload" /> Import another file</a>
      </div>`}
      ${batch.status === "discarded" &&
      html`<div class="actions"><a class="button button-primary" href="#/"><${Icon} name="upload" /> Import another file</a></div>`}
    <//>
    ${error && html`<${Banner}>${error}<//>`}

    <dl class="facts">
      <div><dt><${Icon} name="clock" /> Time</dt><dd><${Elapsed} batch=${batch} /></dd></div>
      <div><dt><${Icon} name="file" /> File</dt><dd>${batch.filename ?? "Untitled file"}</dd></div>
      <div><dt><${Icon} name="hash" /> Batch ID</dt><dd class="copy"><code>${batch.batch_id}</code><${CopyButton} value=${batch.batch_id} what="batch ID" /></dd></div>
    </dl>

    <${BatchTable} batch=${batch} />

    <${Dialog} open=${confirming} onClose=${() => setConfirming(false)} labelledby="discard-title">
      <h2 id="discard-title">Discard this batch?</h2>
      <p>${created ? `The ${plural(created, "hospital")} already created will be removed from the directory.` : "No hospitals were created, so there's nothing to remove."} You can't undo this.</p>
      <div class="actions">
        <button type="button" class="button button-danger" disabled=${busy} onClick=${() => act(discardBatch).then(() => setConfirming(false))}>Discard batch</button>
        <button type="button" class="button" onClick=${() => setConfirming(false)}>Keep batch</button>
      </div>
    <//>
  `;
}

export const BatchTable = ({ batch }) => html`
  <div class="sheet">
    <table class="table">
      <caption class="visually-hidden">Hospitals in this batch</caption>
      <thead><tr><th scope="col" class="col-row">Row</th><th scope="col">Hospital</th><th scope="col" class="col-id">Directory ID</th><th scope="col">Status</th></tr></thead>
      <tbody>
        ${batch.hospitals.map((row) => {
          const discarded = batch.status === "discarded";
          const [label, tone, icon] = discarded ? ["Removed", "quiet", "trash"] : ROW_STATUS[row.status];
          return html`<tr key=${row.row} style=${{ "--i": row.row }}>
            <td class="col-row">${row.row}</td>
            <td><span class="strong">${row.name}</span>${row.error && html`<span class="sub sub-bad">${row.error}</span>`}</td>
            <td class="col-id">${discarded ? "None" : (row.hospital_id ?? (isSettled(batch) ? "None" : ""))}</td>
            <td><${Badge} tone=${tone} icon=${icon}>${label}<//></td>
          </tr>`;
        })}
      </tbody>
    </table>
  </div>
`;

export function Steps({ batch }) {
  const lastRunning = useRef(0);
  const index = STEPS.findIndex(([status]) => status === batch.status);
  if (index >= 0) lastRunning.current = index;
  if (batch.status === "discarded" || batch.status === "discarding") return null;
  const done = batch.status === "completed";
  const failed = batch.status === "failed";
  const reached = failed ? (batch.failed_hospitals ? 1 : 3) : lastRunning.current;
  return html`
    <ol class="steps">
      ${STEPS.map(([status, label, icon], position) => {
        const state =
          done || position < reached ? "done" : position > reached ? "todo" : failed ? "failed" : "current";
        return html`<li key=${status} class="step step-${state}" aria-current=${state === "current" ? "step" : null}>
          <span class="step-mark">${state === "done" ? html`<${Icon} name="check" />` : state === "failed" ? html`<${Icon} name="close" />` : html`<${Icon} name=${icon} />`}</span>
          <span>${label}</span>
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
