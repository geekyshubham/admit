import { html, useEffect, useRef, useState } from "../vendor/htm-preact-3.1.1.js";
import { ICONS, LOGOS } from "./icons.js";

export const plural = (count, one, many = `${one}s`) => `${count} ${count === 1 ? one : many}`;
export const asset = (path) => new URL(`../${path}`, import.meta.url).href;

export const REPOSITORY = "https://github.com/geekyshubham/admit";

export const Icon = ({ name }) => html`
  <svg class="icon icon-${name}" viewBox="0 0 24 24" aria-hidden="true" focusable="false">${ICONS[name]}</svg>
`;

export const Logo = ({ name }) => html`
  <svg class="logo" viewBox="0 0 24 24" aria-hidden="true" focusable="false">${LOGOS[name]}</svg>
`;

export const Mark = () => html`
  <svg class="mark" viewBox="0 0 32 32" aria-hidden="true" focusable="false">
    <rect class="mark-tile" width="32" height="32" rx="9" />
    <path class="mark-cross" d="M13.500 5h5a2.500 2.500 0 0 1 2.500 2.500V11h3.500a2.500 2.500 0 0 1 2.500 2.500v5a2.500 2.500 0 0 1-2.500 2.500H21v3.500a2.500 2.500 0 0 1-2.500 2.500h-5a2.500 2.500 0 0 1-2.500-2.500V21H7.500A2.500 2.500 0 0 1 5 18.500v-5A2.500 2.500 0 0 1 7.500 11H11V7.500A2.500 2.500 0 0 1 13.500 5z" />
    <path class="mark-check" d="m10.800 16.300 3.700 3.700 6.900-7.500" />
  </svg>
`;

export const External = ({ href, children, ...rest }) => html`
  <a href=${href} target="_blank" rel="noopener noreferrer" ...${rest}>${children}<span class="visually-hidden"> (opens in a new tab)</span></a>
`;

export const Banner = ({ tone = "error", title, children }) => html`
  <div class="banner banner-${tone}" role=${tone === "error" ? "alert" : "status"}>
    <${Icon} name="alert" />
    <div>${title && html`<strong>${title}</strong>`}<div>${children}</div></div>
  </div>
`;

export const Badge = ({ tone, icon, children }) => html`<span class="badge badge-${tone}" key=${children}>${icon && html`<${Icon} name=${icon} />`}${children}</span>`;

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
      ([key, label, logo]) => html`<label key=${key}>
        <input type="radio" name=${name} value=${key} checked=${value === key} onChange=${() => onChange(key)} />
        <span>${logo && html`<${Logo} name=${logo} />`}${label}</span>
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
