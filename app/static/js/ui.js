import { html, useEffect, useRef, useState } from "../vendor/htm-preact-3.1.1.js";

export const plural = (count, one, many = `${one}s`) => `${count} ${count === 1 ? one : many}`;
export const asset = (path) => new URL(`../${path}`, import.meta.url).href;

const ICONS = {
  check: html`<path d="m5 12.500 4.500 4.500L19 7.500" />`,
  alert: html`<path d="M12 8v5M12 16.500v.01M12 3.500 2.500 20h19z" />`,
  close: html`<path d="M6.500 6.500l11 11M17.500 6.500l-11 11" />`,
  plus: html`<path d="M12 5v14M5 12h14" />`,
  copy: html`<path d="M9 9h10v10H9zM5 15V5h10" />`,
  search: html`<path d="M10.500 17a6.500 6.500 0 1 0 0-13 6.500 6.500 0 0 0 0 13zM15.500 15.500 20 20" />`,
  refresh: html`<path d="M19.500 12a7.500 7.500 0 1 1-2.200-5.300L20 9.500M20 4.500v5h-5" />`,
  chevron: html`<path d="m7 10 5 5 5-5" />`,
  file: html`<path d="M6 3.500h8l4 4v13H6zM14 3.500v4h4M9 12.500h6M9 16h6" />`,
  play: html`<path d="M7.500 5v14l11-7z" />`,
  pause: html`<path d="M8.500 5.500v13M15.500 5.500v13" />`,
  sun: html`<path d="M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM12 2.500v2M12 19.500v2M2.500 12h2M19.500 12h2M5.300 5.300l1.400 1.400M17.300 17.300l1.400 1.400M5.300 18.700l1.400-1.400M17.300 6.700l1.400-1.400" />`,
  moon: html`<path d="M19.500 14.500A8 8 0 0 1 9.500 4.500a8 8 0 1 0 10 10z" />`,
};

export const Icon = ({ name }) => html`
  <svg class="icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">${ICONS[name]}</svg>
`;

export const Mark = () => html`
  <svg class="mark" viewBox="0 0 32 32" aria-hidden="true" focusable="false">
    <rect width="32" height="32" rx="8" />
    <path class="mark-rows" d="M7 10h11M7 16h7M7 22h4" />
    <path class="mark-check" d="m15.500 21 3.500 3.500 7-8.500" />
  </svg>
`;

export const Banner = ({ tone = "error", title, children }) => html`
  <div class="banner banner-${tone}" role=${tone === "error" ? "alert" : "status"}>
    <${Icon} name="alert" />
    <div>${title && html`<strong>${title}</strong>`}<div>${children}</div></div>
  </div>
`;

export const Badge = ({ tone, children }) => html`<span class="badge badge-${tone}" key=${children}>${children}</span>`;

export const Select = ({ options, value, onChange, ...rest }) => html`
  <span class="select">
    <select ...${rest} value=${value} onChange=${(event) => onChange(event.target.value)}>
      ${options.map(([key, label]) => html`<option key=${key} value=${key} selected=${String(key) === String(value)}>${label}</option>`)}
    </select>
    <${Icon} name="chevron" />
  </span>
`;

export const Segments = ({ legend, name, options, value, onChange }) => html`
  <fieldset class="segments">
    <legend class="visually-hidden">${legend}</legend>
    ${options.map(
      ([key, label]) => html`<label key=${key}>
        <input type="radio" name=${name} value=${key} checked=${value === key} onChange=${() => onChange(key)} />
        <span>${label}</span>
      </label>`,
    )}
  </fieldset>
`;

export function CopyButton({ value, what }) {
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
  return html`<button type="button" class="copy-button" aria-label="${label} ${what}" onClick=${copy}>
    <${Icon} name=${state === "copied" ? "check" : "copy"} /><span aria-live="polite">${label}</span>
  </button>`;
}

export function PageTitle({ children, title }) {
  const heading = useRef();
  useEffect(() => {
    document.title = `${title} · Admit`;
  }, [title]);
  useEffect(() => {
    if (document.body.dataset.navigated) heading.current?.focus({ preventScroll: true });
  }, []);
  return html`<h1 ref=${heading} tabindex="-1">${children ?? title}</h1>`;
}

const SLOTS = 20;
const TICK_CLASS = {
  ready: "tick-ready",
  problem: "tick-failed",
  pending: "tick-ready",
  creating: "tick-creating",
  unconfirmed: "tick-creating",
  created: "tick-created",
  created_and_activated: "tick-active",
  failed: "tick-failed",
};

export function Dial({ states = [], label, children, mode = "" }) {
  const slots = Math.max(SLOTS, Math.min(states.length, 100));
  return html`
    <div class="dial ${mode && `dial-${mode}`}">
      <svg viewBox="-112 -112 224 224" role=${label ? "img" : null} aria-label=${label} aria-hidden=${label ? null : "true"}>
        <circle class="bezel" r="108" pathLength="400" />
        <circle class="pulse" r="100" />
        ${Array.from(
          { length: slots },
          (_, index) => html`
            <g key=${index} transform="rotate(${(index * 360) / slots})">
              <line class="tick ${TICK_CLASS[states[index]] ?? ""}" style=${{ "--i": index }} x1="0" x2="0" y1="-70" y2="-100" />
            </g>
          `,
        )}
      </svg>
      <div class="dial-centre">${children}</div>
    </div>
  `;
}

export const Stage = ({ tone = "", compact, children, dial, footer }) => html`
  <section class="stage ${tone && `stage-${tone}`} ${compact ? "stage-compact" : ""}">
    <div class="stage-body">
      <div class="stage-text">${children}</div>
      ${dial}
    </div>
    ${footer}
  </section>
`;

export function Dialog({ open, onClose, labelledby, children }) {
  const dialog = useRef();
  useEffect(() => {
    if (open && !dialog.current.open) dialog.current.showModal();
    if (!open && dialog.current.open) dialog.current.close();
  }, [open]);
  return html`
    <dialog ref=${dialog} aria-labelledby=${labelledby} onClose=${onClose}>${children}</dialog>
  `;
}

export function formatWhen(iso) {
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(
    new Date(iso),
  );
}
