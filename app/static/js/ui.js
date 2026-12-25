import { html, useEffect, useRef } from "../vendor/htm-preact-3.1.1.js";

export const plural = (count, one, many = `${one}s`) => `${count} ${count === 1 ? one : many}`;

const ICONS = {
  check: html`<path d="m5 12.500 4.500 4.500L19 7.500" />`,
  alert: html`<path d="M12 8v5M12 16.500v.01M12 3.500 2.500 20h19z" />`,
  close: html`<path d="M6.500 6.500l11 11M17.500 6.500l-11 11" />`,
  plus: html`<path d="M12 5v14M5 12h14" />`,
  arrow: html`<path d="M5 12h14M13 6l6 6-6 6" />`,
  copy: html`<path d="M9 9h10v10H9zM5 15V5h10" />`,
  search: html`<path d="M10.500 17a6.500 6.500 0 1 0 0-13 6.500 6.500 0 0 0 0 13zM15.500 15.500 20 20" />`,
  refresh: html`<path d="M19.500 12a7.500 7.500 0 1 1-2.200-5.300L20 9.500M20 4.500v5h-5" />`,
};

export const Icon = ({ name }) => html`
  <svg class="icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">${ICONS[name]}</svg>
`;

export const Banner = ({ tone = "error", title, children }) => html`
  <div class="banner banner-${tone}" role=${tone === "error" ? "alert" : "status"}>
    <${Icon} name="alert" />
    <div>${title && html`<strong>${title}</strong>`}<div>${children}</div></div>
  </div>
`;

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

export function Dial({ states = [], label, children, open = false }) {
  const slots = Math.max(SLOTS, Math.min(states.length, 100));
  return html`
    <div class="dial ${open ? "dial-open" : ""}">
      <svg viewBox="-100 -100 200 200" role=${label ? "img" : null} aria-label=${label} aria-hidden=${label ? null : "true"}>
        ${Array.from(
          { length: slots },
          (_, index) => html`
            <g key=${index} transform="rotate(${(index * 360) / slots})">
              <line class="tick ${TICK_CLASS[states[index]] ?? ""}" x1="0" x2="0" y1="-70" y2="-100" />
            </g>
          `,
        )}
      </svg>
      <div class="dial-centre">${children}</div>
    </div>
  `;
}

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
