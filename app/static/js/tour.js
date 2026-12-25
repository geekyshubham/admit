import { html, useEffect, useLayoutEffect, useRef, useState } from "../vendor/htm-preact-3.1.1.js";
import { BatchTable, Steps, describe } from "./batch.js";
import { EditableRow, ReviewSheet } from "./import.js";
import { calm } from "./motion.js";
import { Dial, Icon, Stage } from "./ui.js";

const KEY = "admit.tour";
const TICK = 50;
const GAP = 22;
const NAME = "Riverside Hospital";
const ROWS = [
  { key: "a", name: "Northgate General Hospital", address: "410 Northgate Ave, Springfield", phone: "555-0101" },
  { key: "b", name: NAME, address: "22 Quay Rd, Riverton", phone: "555-0102" },
  { key: "c", name: "St Alban Medical Centre", address: "7 Abbey Ln, Fairview", phone: "555-0103" },
  { key: "d", name: "Harbour View Clinic", address: "981 Pier St, Port Clement", phone: "" },
  { key: "e", name: "Lakeshore Heart Institute", address: "64 Shoreline Dr, Lakeshore", phone: "555-0105" },
];
const CREATED_AT = [1500, 900, 2100, 1800, 2700];

const STEPS = [
  {
    title: "Drop in a CSV",
    text: "One hospital per line, up to 20 of them. This is a demo, so nothing is created.",
    target: ".dial",
    round: true,
    lasts: 5600,
    cursor: (ms) => ({
      at: ".dial",
      x: ms < 300 ? -230 : 26,
      y: ms < 300 ? 190 : 34,
      file: ms < 1700,
      hidden: ms > 2100,
    }),
    scene: DropScene,
  },
  {
    title: "Fix mistakes on the spot",
    text: "A red row says what's wrong. Edit the cell and the row is checked again.",
    target: ".grid-row:nth-child(2)",
    lasts: 5600,
    cursor: (ms) => ({ at: ".grid-row:nth-child(2) .cell-name input", x: -40, y: 8, press: ms > 1000 && ms < 1250 }),
    scene: (ms) => ReviewScene(Math.max(0, Math.floor((ms - 1400) / 80))),
  },
  {
    title: "Import them together",
    text: "When every row is right, this button is ready. Nothing is created until you press it.",
    target: ".stage .button-primary",
    lasts: 4600,
    cursor: (ms) => ({ at: ".stage .button-primary", x: 40, y: 12, press: ms > 1500 && ms < 1800 }),
    scene: () => ReviewScene(NAME.length),
  },
  {
    title: "Watch them go live",
    text: "Each mark on the dial is one hospital. Once all are created and checked, the batch goes live at once.",
    target: ".stage",
    lasts: 8200,
    scene: BatchScene,
  },
  {
    title: "Find them any time",
    text: "Directory lists every hospital. API shows how to do the same from your own code.",
    target: ".top nav",
    lasts: 0,
    scene: () => BatchScene(Infinity),
  },
];

export function tourSeen() {
  try {
    return localStorage.getItem(KEY) !== null;
  } catch {
    return true;
  }
}

function markSeen() {
  try {
    localStorage.setItem(KEY, "done");
  } catch {
    return;
  }
}

function DropScene(ms) {
  const read = Math.max(0, Math.min(ROWS.length, Math.floor((ms - 2500) / 200)));
  const [mode, word] =
    ms < 900 ? ["", "Drop CSV"] : ms < 1700 ? ["open", "Let go"] : ms < 2500 ? ["busy", "Checking"] : ["", null];
  const states = ROWS.slice(0, read).map((_, index) => (index === 1 ? "problem" : "ready"));
  return html`
    <${Stage}
      tone=${mode === "open" ? "over" : ""}
      dial=${html`<${Dial} mode=${mode} states=${states}>
        ${word
          ? html`<${Icon} name=${mode === "busy" ? "scan" : "upload"} /><strong class="dial-word">${word}</strong><span class="dial-note">20 rows max</span>`
          : html`<strong class="dial-number"><span key=${read} class="roll">${read}</span></strong><span class="dial-note">of 20 max</span>`}
      <//>`}
    >
      <h1>Import hospitals</h1>
      <p class="lede">Upload a CSV, check it, then create every hospital in one batch. They go live together or not at all.</p>
      <div class="actions">
        <span class="button button-primary"><${Icon} name="upload" /> Choose a file</span>
        <span class="button"><${Icon} name="sample" /> Use sample data</span>
      </div>
    <//>
  `;
}

function ReviewScene(typed) {
  const fixed = typed >= NAME.length;
  const rows = ROWS.map((row) => (row.key === "b" ? { ...row, name: NAME.slice(0, typed) } : row));
  return html`
    <${Stage}
      compact
      dial=${html`<${Dial} states=${rows.map((row) => (row.key === "b" && !fixed ? "problem" : "ready"))}>
        <strong class="dial-number">${rows.length}</strong>
        <span class="dial-note">of 20 max</span>
      <//>`}
    >
      <h1>Check your hospitals</h1>
      <p class="lede">${fixed ? "Everything checks out." : "1 row needs fixing before you can import."}</p>
      <p class="filename"><${Icon} name="file" /> hospitals.csv</p>
      <div class="actions">
        <button type="button" class="button button-primary">${fixed ? `Import ${rows.length} hospitals` : "Go to the first problem"}</button>
        <button type="button" class="button">Choose another file</button>
      </div>
    <//>
    <${ReviewSheet}>
      ${rows.map(
        (row, index) => html`<${EditableRow}
          key=${row.key}
          row=${row}
          number=${index + 1}
          issues=${row.key === "b" && !fixed ? { name: "Add a name." } : {}}
          locked
        />`,
      )}
    <//>
  `;
}

function BatchScene(ms) {
  const status = ms < 500 ? "connecting" : ms < 3000 ? "creating" : ms < 3900 ? "verifying" : ms < 4800 ? "activating" : "completed";
  const done = status === "completed";
  const hospitals = ROWS.map((row, index) => {
    const created = ms >= CREATED_AT[index];
    return {
      row: index + 1,
      name: row.name,
      hospital_id: created ? 101 + index : null,
      status: done ? "created_and_activated" : created ? "created" : ms < 500 ? "pending" : "creating",
    };
  });
  const created = hospitals.filter((row) => row.hospital_id).length;
  const batch = { status, hospitals, total_hospitals: ROWS.length, failed_hospitals: 0, processing_time_seconds: 5.9 };
  const [title, lede] = describe(batch);
  return html`
    <${Stage}
      compact
      tone=${done ? "live" : ""}
      footer=${html`<${Steps} batch=${batch} />`}
      dial=${html`<${Dial} mode=${done ? "live" : "running"} states=${hospitals.map((row) => row.status)}>
        <strong class="dial-number"><span key=${created} class="roll">${created}</span></strong>
        <span class="dial-note">of ${ROWS.length} ${done ? "live" : "created"}</span>
      <//>`}
    >
      <h1>${title}</h1>
      <p class="lede">${lede}</p>
    <//>
    <div class="tour-table"><${BatchTable} batch=${batch} /></div>
  `;
}

export function Tour({ onEnd }) {
  const still = calm();
  const [{ step, ms }, setTime] = useState({ step: 0, ms: 0 });
  const [playing, setPlaying] = useState(!still);
  const spot = useRef();
  const card = useRef();
  const pointer = useRef();
  const heading = useRef();
  const current = STEPS[step];
  const last = step === STEPS.length - 1;
  const clock = still ? Infinity : ms;
  const cursor = still ? null : current.cursor?.(clock);

  const go = (next) => {
    if (next < 0 || next >= STEPS.length) return;
    setTime({ step: next, ms: 0 });
    setPlaying(!still);
  };
  const end = (sample = false) => {
    markSeen();
    onEnd(sample);
  };

  const place = () => {
    const target = document.querySelector(current.target);
    if (!target || !card.current) return;
    const box = target.getBoundingClientRect();
    const pad = current.round ? 6 : 8;
    Object.assign(spot.current.style, {
      width: `${box.width + pad * 2}px`,
      height: `${box.height + pad * 2}px`,
      transform: `translate(${box.left - pad}px, ${box.top - pad}px)`,
      borderRadius: current.round ? "50%" : `${Math.max(8, parseFloat(getComputedStyle(target).borderRadius)) + pad}px`,
    });
    const { offsetWidth: width, offsetHeight: height } = card.current;
    if (matchMedia("(max-width: 680px)").matches) {
      card.current.style.transform = "";
    } else {
      const below = box.bottom + pad + GAP;
      const above = box.top - pad - GAP - height;
      const top = below + height <= innerHeight - 16 ? below : above >= 16 ? above : innerHeight - height - 16;
      const left = Math.max(24, Math.min(innerWidth - width - 24, box.left + box.width / 2 - width / 2));
      card.current.style.transform = `translate(${left}px, ${top}px)`;
    }
    const held = cursor && document.querySelector(cursor.at)?.getBoundingClientRect();
    if (held) {
      const x = held.left + held.width / 2 + cursor.x;
      const y = held.top + held.height / 2 + cursor.y;
      pointer.current.style.transform = `translate(${Math.max(8, x)}px, ${y}px)`;
    }
  };

  useLayoutEffect(() => {
    const target = document.querySelector(current.target);
    if (!target || target.closest(".top")) return;
    window.scrollTo(0, 0);
    const box = target.getBoundingClientRect();
    const header = document.querySelector(".top").offsetHeight;
    const sheet = matchMedia("(max-width: 680px)").matches ? card.current.offsetHeight : 0;
    const room = innerHeight - header - sheet;
    if (box.bottom > innerHeight - sheet) window.scrollTo(0, box.top - header - Math.max(16, (room - box.height) / 2));
  }, [step]);

  useLayoutEffect(place);

  useEffect(() => {
    addEventListener("resize", place);
    addEventListener("scroll", place, { passive: true });
    return () => {
      removeEventListener("resize", place);
      removeEventListener("scroll", place);
    };
  });

  useEffect(() => {
    heading.current.focus({ preventScroll: true });
  }, []);

  useEffect(() => {
    if (!playing) return undefined;
    const timer = setInterval(
      () =>
        setTime((time) => {
          const next = time.ms + TICK;
          if (next < STEPS[time.step].lasts || time.step === STEPS.length - 1) return { ...time, ms: next };
          return { step: time.step + 1, ms: 0 };
        }),
      TICK,
    );
    return () => clearInterval(timer);
  }, [playing, last]);

  useEffect(() => {
    const press = (event) => {
      if (event.key === "Escape") end();
      if (event.key === "ArrowRight") go(step + 1);
      if (event.key === "ArrowLeft") go(step - 1);
    };
    addEventListener("keydown", press);
    return () => removeEventListener("keydown", press);
  });

  return html`
    <main class="wrap tour-scene" inert>${current.scene(clock)}</main>
    <div class="tour">
      <div class="tour-spot" ref=${spot} onClick=${() => go(step + 1)}></div>
      <div class="tour-cursor ${!cursor || cursor.hidden ? "tour-cursor-away" : ""} ${cursor?.press ? "tour-cursor-press" : ""}" ref=${pointer} aria-hidden="true">
        ${cursor?.file && html`<span class="tour-file"><${Icon} name="file" /> hospitals.csv</span>`}
        <svg viewBox="0 0 24 24"><path d="M5 3l14 8.500-6.300 1.300L9.500 19z" /></svg>
      </div>
      <section class="tour-card" ref=${card} role="dialog" aria-modal="true" aria-labelledby="tour-title" aria-describedby="tour-text">
        <div class="tour-top">
          <span class="tour-progress" aria-hidden="true">
            ${STEPS.map((item, index) => {
              const share = index < step || last ? 1 : index > step ? 0 : still ? 1 : Math.min(1, ms / item.lasts);
              return html`<i key=${index}><b style=${{ transform: `scaleX(${share})` }}></b></i>`;
            })}
          </span>
          <button type="button" class="copy-button" onClick=${() => end()}>${last ? "Close" : "Skip"}</button>
        </div>
        <div class="tour-copy" key=${step} aria-live="polite">
          <h2 id="tour-title" tabindex="-1" ref=${heading}><span class="visually-hidden">Step ${step + 1} of ${STEPS.length}: </span>${current.title}</h2>
          <p id="tour-text">${current.text}</p>
        </div>
        <div class="actions">
          <button type="button" class="button" disabled=${step === 0} onClick=${() => go(step - 1)}>Back</button>
          ${last
            ? html`<button type="button" class="button button-primary" onClick=${() => end(true)}>Try sample data</button>`
            : html`<button type="button" class="button button-primary" onClick=${() => go(step + 1)}>Next</button>`}
          ${!still &&
          !last &&
          html`<button type="button" class="icon-button tour-pause" aria-label=${playing ? "Pause" : "Play"} title=${playing ? "Pause" : "Play"} onClick=${() => setPlaying(!playing)}>
            <${Icon} name=${playing ? "pause" : "play"} />
          </button>`}
        </div>
      </section>
    </div>
  `;
}
