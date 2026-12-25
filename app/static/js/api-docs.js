import { html, useEffect, useMemo, useState } from "../vendor/htm-preact-3.1.1.js";
import { Banner, CopyButton, Icon, PageTitle, Segments, Select, asset } from "./ui.js";

const LANGUAGES = [
  ["curl", "cURL", "curl"],
  ["python", "Python", "python"],
  ["javascript", "JavaScript", "javascript"],
];
const GUIDES = [
  ["quick-start", "Quick start", "start"],
  ["csv-rules", "CSV rules", "file"],
  ["limits", "Limits", "limits"],
  ["errors", "Errors", "alert"],
];
const SHOWN_HEADERS = ["x-request-id", "ratelimit-remaining", "retry-after", "location"];
const EXAMPLE_ID = "72d3489a-b092-469e-83e4-578146b7eba6";

const slug = (text) => text.toLowerCase().replace(/[^a-z0-9]+/g, "-");

function readSpec(spec) {
  const operations = Object.entries(spec.paths).flatMap(([path, methods]) =>
    Object.entries(methods).map(([method, operation]) => ({
      ...operation,
      path,
      method: method.toUpperCase(),
      id: slug(operation.summary),
      parameters: operation.parameters ?? [],
      upload: Boolean(operation.requestBody?.content?.["multipart/form-data"]),
    })),
  );
  return {
    operations,
    groups: spec.tags.map((tag) => ({
      ...tag,
      operations: operations.filter((operation) => operation.tags.includes(tag.name)),
    })),
  };
}

export function ApiPage({ section }) {
  const [spec, setSpec] = useState(null);
  const [failed, setFailed] = useState(false);
  const [language, setLanguage] = useState("curl");
  const [active, setActive] = useState(section ?? "quick-start");

  useEffect(() => {
    fetch("/openapi.json")
      .then((response) => (response.ok ? response.json() : Promise.reject(new Error("failed"))))
      .then(setSpec)
      .catch(() => setFailed(true));
  }, []);

  useEffect(() => {
    if (!spec) return undefined;
    if (section) document.getElementById(section)?.scrollIntoView();
    const visible = new Set();
    const sections = [...document.querySelectorAll(".doc")];
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => visible[entry.isIntersecting ? "add" : "delete"](entry.target.id));
        const first = sections.find((item) => visible.has(item.id));
        if (first) setActive(first.id);
      },
      { rootMargin: "-180px 0px -50% 0px" },
    );
    sections.forEach((item) => observer.observe(item));
    return () => observer.disconnect();
  }, [spec]);

  const reference = useMemo(() => spec && readSpec(spec), [spec]);

  if (!spec) {
    return html`<div class="page-head">
      <${PageTitle} title="API reference" />
      ${failed ? html`<${Banner}>The reference didn't load. Refresh the page to try again.<//>` : html`<p class="lede">Loading the reference.</p>`}
    </div>`;
  }

  const show = (id) => {
    history.replaceState(null, "", `#/api/${id}`);
    setActive(id);
    const target = document.getElementById(id);
    target?.scrollIntoView();
    target?.querySelector("h2, h3")?.focus({ preventScroll: true });
  };
  const link = (id, label, method, icon) => html`<li key=${id}>
    <a href="#/api/${id}" aria-current=${active === id ? "true" : null} onClick=${(event) => {
      event.preventDefault();
      show(id);
    }}>
      <span>${icon && html`<${Icon} name=${icon} />`}${label}</span>${method && html`<${Method} name=${method} />`}
    </a>
  </li>`;

  const sections = [
    ...GUIDES,
    ...reference.groups.flatMap((group) => [
      ...group.operations.map((operation) => [operation.id, operation.summary]),
      ...(group.name === "Bulk import" ? [["live", spec["x-websocket"].summary]] : []),
    ]),
  ];

  return html`
    <div class="docs">
      <div class="docs-jump">
        <label for="docs-jump">Jump to</label>
        <${Select} id="docs-jump" options=${sections} value=${active} onChange=${show} />
      </div>
      <nav class="docs-nav" aria-label="API reference">
        <h2>Guide</h2>
        <ul>
          ${GUIDES.map(([id, label, icon]) => link(id, label, null, icon))}
        </ul>
        ${reference.groups.map(
          (group) => html`<h2>${group.name}</h2>
            <ul>
              ${group.operations.map((operation) => link(operation.id, operation.summary, operation.method))}
              ${group.name === "Bulk import" && link("live", spec["x-websocket"].summary, "WS")}
            </ul>`,
        )}
      </nav>

      <div class="docs-main">
        <div class="page-head">
          <${PageTitle} title="API reference" />
          <p class="lede">${spec.info.description}</p>
          <p class="docs-links"><a class="text-link" href="/openapi.json" download="admit-openapi.json"><${Icon} name="download" /> Download the OpenAPI file</a></p>
        </div>
        <${QuickStart} language=${language} onLanguage=${setLanguage} />
        <${CsvRules} rules=${spec["x-csv-rules"]} />
        <${Limits} limits=${spec["x-limits"]} />
        <${Errors} errors=${spec["x-errors"]} />
        ${reference.groups.map(
          (group) => html`<div class="docs-group" key=${group.name}>
            <h2>${group.name}</h2>
            <p class="section-note">${group.description}</p>
            ${group.operations.map(
              (operation) => html`<${Operation} key=${operation.id} operation=${operation} spec=${spec} language=${language} onLanguage=${setLanguage} />`,
            )}
            ${group.name === "Bulk import" && html`<${Live} socket=${spec["x-websocket"]} />`}
          </div>`,
        )}
      </div>
    </div>
  `;
}

const Method = ({ name }) => html`<span class="method method-${name.toLowerCase()}">${name}</span>`;

const LanguagePicker = ({ name, language, onLanguage }) => html`
  <${Segments} legend="Code language" name="language-${name}" options=${LANGUAGES} value=${language} onChange=${onLanguage} />
`;

function CodePanel({ title, code, json, children }) {
  return html`<div class="panel">
    <div class="panel-head"><span>${title}</span><${CopyButton} value=${code} what=${title.toLowerCase()} /></div>
    ${children}
    <pre tabindex="0" aria-label=${title}><code>${json ? highlight(code) : code}</code></pre>
  </div>`;
}

function highlight(source) {
  const parts = [];
  const pattern = /("(?:\\.|[^"\\])*")(\s*:)?|\b(true|false|null)\b|(-?\d+(?:\.\d+)?)/g;
  let last = 0;
  for (const match of source.matchAll(pattern)) {
    parts.push(source.slice(last, match.index));
    const kind = match[2] ? "key" : match[1] ? "string" : match[3] ? "word" : "number";
    parts.push(html`<span class="json-${kind}">${match[1] ?? match[0]}</span>`, match[2] ?? "");
    last = match.index + match[0].length;
  }
  parts.push(source.slice(last));
  return parts;
}

function QuickStart({ language, onLanguage }) {
  const operation = { method: "POST", path: "/hospitals/bulk", parameters: [], upload: true };
  return html`<section class="doc doc-split" id="quick-start">
    <div>
      <h2 tabindex="-1">Quick start</h2>
      <p>Send a CSV as the <code class="chip">file</code> field of a form. The response arrives when every hospital is live.</p>
      <dl class="rules">
        <div><dt>Base URL</dt><dd class="copy"><code>${location.origin}</code><${CopyButton} value=${location.origin} what="base URL" /></dd></div>
        <div><dt>Sign-in</dt><dd>None. Anyone who has a batch ID can use that batch</dd></div>
        <div><dt>Format</dt><dd>Requests with files use multipart form data. Every response is JSON</dd></div>
      </dl>
    </div>
    <div>
      <${LanguagePicker} name="quick" language=${language} onLanguage=${onLanguage} />
      <${CodePanel} title="Request" code=${sample(operation, language)} />
    </div>
  </section>`;
}

const CsvRules = ({ rules }) => html`<section class="doc" id="csv-rules">
  <h2 tabindex="-1">CSV rules</h2>
  <p>Import and validate run the same checks, and report every problem at once. The first line must be a header.</p>
  <div class="sheet"><table class="table">
    <thead><tr><th scope="col">Rule</th><th scope="col" class="col-code">Code if it fails</th></tr></thead>
    <tbody>${rules.map(({ code, rule }) => html`<tr key=${code} class="row-stack"><td>${rule}</td><td class="col-code"><code>${code}</code></td></tr>`)}</tbody>
  </table></div>
  <p class="section-note">These only warn: <code class="chip">duplicate_row</code> for a repeated name and address, and <code class="chip">ignored_columns</code> for extra columns.</p>
</section>`;

const Limits = ({ limits }) => html`<section class="doc" id="limits">
  <h2 tabindex="-1">Limits</h2>
  <p>Per-minute limits apply to each client address and refill steadily. Responses carry <code class="chip">RateLimit-Limit</code>, <code class="chip">RateLimit-Remaining</code> and <code class="chip">RateLimit-Reset</code>. When you're refused, wait for <code class="chip">Retry-After</code> seconds.</p>
  <div class="sheet"><table class="table">
    <thead><tr><th scope="col">What</th><th scope="col" class="col-limit">Limit</th></tr></thead>
    <tbody>${limits.map(({ name, limit }) => html`<tr key=${name}><td>${name}</td><td class="col-limit">${limit}</td></tr>`)}</tbody>
  </table></div>
</section>`;

const Errors = ({ errors }) => html`<section class="doc" id="errors">
  <h2 tabindex="-1">Errors</h2>
  <p>Every error has the same shape: an <code class="chip">error</code> object with <code class="chip">code</code>, <code class="chip">message</code>, <code class="chip">request_id</code> and <code class="chip">details</code>. Codes don't change, so check those rather than the message.</p>
  <div class="sheet"><table class="table">
    <thead><tr><th scope="col" class="col-status">Status</th><th scope="col">Code and cause</th></tr></thead>
    <tbody>${errors.map(({ code, status, when }) => html`<tr key=${code}><td class="col-status"><${Status} code=${status} /></td><td class="cell-left"><code class="strong">${code}</code><span class="sub">${when}</span></td></tr>`)}</tbody>
  </table></div>
</section>`;

const Status = ({ code }) => {
  const tone = code < 300 ? "ok" : code < 500 ? "warn" : "bad";
  return html`<span class="badge badge-${tone}">${code}</span>`;
};

function Operation({ operation, spec, language, onLanguage }) {
  const [trying, setTrying] = useState(false);
  const responses = Object.entries(operation.responses).filter(([, response]) => response.content);
  const [shown, setShown] = useState(responses[0][0]);
  const response = operation.responses[shown];
  const content = response.content["application/json"];
  const example = content.example ?? Object.values(content.examples ?? {})[0]?.value ?? exampleFor(content.schema, spec);
  const codes = Object.keys(content.examples ?? {});
  const body = resolve(operation.responses["200"].content["application/json"].schema, spec);

  return html`<section class="doc operation" id=${operation.id}>
    <h3 tabindex="-1">${operation.summary}</h3>
    <p class="endpoint"><${Method} name=${operation.method} /><code>${operation.path}</code><${CopyButton} value=${location.origin + operation.path} what="URL" /></p>
    <div class="doc-split">
      <div>
        ${operation.description.split("\n\n").map((paragraph) => html`<p key=${paragraph}>${paragraph}</p>`)}
        ${operation.upload && html`<${Fields} title="Form field" rows=${[{ name: "file", type: "file", required: true, description: "The CSV to read. Its header is name,address,phone." }]} />`}
        ${operation.parameters.length > 0 && html`<${Fields} title="Parameters" rows=${operation.parameters.map(describeParameter)} />`}
        ${body?.properties &&
        html`<details class="disclosure">
          <summary>Response fields<${Icon} name="chevron" /></summary>
          <${FieldList} rows=${describeSchema(body, spec)} />
        </details>`}
        <button type="button" class="button" aria-expanded=${trying} onClick=${() => setTrying(!trying)}><${Icon} name=${trying ? "close" : "play"} /> ${trying ? "Close" : "Try it"}</button>
      </div>
      <div class="doc-code">
        <${LanguagePicker} name=${operation.id} language=${language} onLanguage=${onLanguage} />
        <${CodePanel} title="Request" code=${sample(operation, language)} />
        <${CodePanel} title="Response" json code=${JSON.stringify(example, null, 2)}>
          <div class="panel-bar">
            <label class="visually-hidden" for="status-${operation.id}">Response status</label>
            <${Select} id="status-${operation.id}" options=${responses.map(([status]) => [status, status])} value=${shown} onChange=${setShown} />
            <span>${codes.length > 1 ? codes.join(" or ") : response.description}</span>
          </div>
        <//>
      </div>
    </div>
    ${trying && html`<${TryIt} operation=${operation} />`}
  </section>`;
}

const Fields = ({ title, rows }) => html`<h4>${title}</h4><${FieldList} rows=${rows} />`;

const FieldList = ({ rows }) => html`
  <dl class="fields">
    ${rows.map(
      (row) => html`<div key=${row.name} class=${row.depth ? "field-nested" : ""}>
        <dt><code>${row.name}</code><span class="field-type">${row.type}</span>${row.required && html`<span class="field-required">required</span>`}</dt>
        ${(row.description || row.values) && html`<dd>${row.description} ${row.values && html`<span class="field-values">${row.values.map((value) => html`<code class="chip" key=${value}>${value}</code>`)}</span>`}</dd>`}
      </div>`,
    )}
  </dl>
`;

function resolve(schema, spec) {
  if (!schema?.$ref) return schema;
  return spec.components.schemas[schema.$ref.split("/").pop()];
}

const withoutNull = (schema) => schema.anyOf?.find((option) => option.type !== "null") ?? schema;

function typeName(schema, spec) {
  const inner = resolve(withoutNull(schema), spec) ?? {};
  const optional = schema.anyOf?.some((option) => option.type === "null") ? " or null" : "";
  if (inner.type === "array") return `list${optional}`;
  if (inner.type === "integer") return `whole number${optional}`;
  if (inner.format === "uuid") return `UUID${optional}`;
  if (inner.format === "date-time") return `date and time${optional}`;
  return `${{ string: "text", boolean: "true or false" }[inner.type] ?? inner.type ?? "any"}${optional}`;
}

function describeParameter(parameter) {
  const schema = withoutNull(parameter.schema);
  const range = [
    schema.minimum !== undefined && `From ${schema.minimum} to ${schema.maximum}.`,
    schema.minLength && `${schema.minLength} to ${schema.maxLength} characters.`,
    parameter.schema.default !== undefined && parameter.schema.default !== "" && `Default ${parameter.schema.default}.`,
  ].filter(Boolean);
  return {
    name: parameter.name,
    type: `${typeName(parameter.schema, {})}, in ${parameter.in}`,
    required: parameter.required,
    description: [parameter.description, ...range].filter(Boolean).join(" "),
  };
}

function describeSchema(schema, spec, prefix = "", depth = 0) {
  return Object.entries(schema.properties).flatMap(([name, property]) => {
    const inner = resolve(withoutNull(property), spec);
    const row = {
      name: prefix + name,
      type: typeName(property, spec),
      description: property.description ?? inner.description,
      values: inner.enum,
      depth,
    };
    const item = inner.type === "array" && resolve(inner.items, spec);
    return item?.properties && depth < 2 ? [row, ...describeSchema(item, spec, `${prefix}${name}[].`, depth + 1)] : [row];
  });
}

function exampleFor(schema, spec) {
  const resolved = resolve(schema, spec);
  if (!resolved) return {};
  if (resolved.properties) {
    return Object.fromEntries(Object.entries(resolved.properties).map(([name, property]) => [name, exampleFor(property, spec)]));
  }
  if (resolved.type === "array") return [];
  if (resolved.type === "object") return { status: "ok" };
  return { string: "text", integer: 1, boolean: true }[resolved.type] ?? null;
}

function sample(operation, language) {
  const url = location.origin + operation.path.replace("{batch_id}", EXAMPLE_ID);
  const { method, upload } = operation;
  if (language === "curl") {
    const verb = method === "GET" || (method === "POST" && upload) ? "" : ` -X ${method}`;
    return `curl${verb} ${upload ? "-F file=@hospitals.csv \\\n  " : ""}${url}`;
  }
  if (language === "python") {
    const call = `requests.${method.toLowerCase()}(\n    "${url}",${upload ? "\n    files={\"file\": file}," : ""}\n    timeout=120,\n)`;
    const tail = "response.raise_for_status()\nprint(response.json())";
    return upload
      ? `import requests\n\nwith open("hospitals.csv", "rb") as file:\n    response = ${call.replaceAll("\n", "\n    ")}\n${tail}`
      : `import requests\n\nresponse = ${call}\n${tail}`;
  }
  const options = [method !== "GET" && `method: "${method}"`, upload && "body"].filter(Boolean).join(", ");
  const setup = upload ? 'const body = new FormData();\nbody.append("file", input.files[0]);\n\n' : "";
  return `${setup}const response = await fetch(\n  "${url}"${options ? `,\n  { ${options} }` : ""},\n);\nconst result = await response.json();`;
}

function TryIt({ operation }) {
  const [values, setValues] = useState({});
  const [file, setFile] = useState(null);
  const [result, setResult] = useState(null);
  const [sending, setSending] = useState(false);
  const changes = operation.method !== "GET" && operation.path !== "/hospitals/bulk/validate";
  const set = (key, value) => setValues((current) => ({ ...current, [key]: value }));

  const loadSample = async () => {
    const response = await fetch(asset("sample.csv"));
    setFile(new File([await response.blob()], "sample.csv", { type: "text/csv" }));
  };

  const send = async (event) => {
    event.preventDefault();
    setSending(true);
    let path = operation.path;
    const query = new URLSearchParams();
    const headers = {};
    for (const parameter of operation.parameters) {
      const value = values[parameter.name]?.trim();
      if (!value) continue;
      if (parameter.in === "path") path = path.replace(`{${parameter.name}}`, encodeURIComponent(value));
      if (parameter.in === "query") query.set(parameter.name, value);
      if (parameter.in === "header") headers[parameter.name] = value;
    }
    const options = { method: operation.method, headers };
    if (operation.upload) {
      options.body = new FormData();
      if (file) options.body.append("file", file, file.name);
    }
    const started = performance.now();
    try {
      const response = await fetch(`${path}${query.size ? `?${query}` : ""}`, options);
      const text = await response.text();
      let body = text;
      try {
        body = JSON.stringify(JSON.parse(text), null, 2);
      } catch {
        body = text;
      }
      setResult({
        status: response.status,
        ms: Math.round(performance.now() - started),
        headers: SHOWN_HEADERS.filter((header) => response.headers.has(header)).map((header) => [header, response.headers.get(header)]),
        body,
      });
    } catch {
      setResult({ error: "The request didn't go through. Check your connection and try again." });
    }
    setSending(false);
  };

  return html`<form class="try" onSubmit=${send}>
    ${operation.upload &&
    html`<div class="try-field">
      <span class="try-label" id="try-file-${operation.id}">file</span>
      <div class="try-file">
        <input id="try-input-${operation.id}" class="visually-hidden" type="file" accept=".csv,text/csv" aria-labelledby="try-file-${operation.id}" onChange=${(event) => setFile(event.target.files[0] ?? null)} />
        <label class="button" for="try-input-${operation.id}"><${Icon} name="file" /> Choose a file</label>
        <button type="button" class="button" onClick=${loadSample}>Use sample data</button>
        <span class="try-filename">${file?.name ?? "No file chosen"}</span>
      </div>
    </div>`}
    ${operation.parameters.length > 0 &&
    html`<div class="try-grid">
      ${operation.parameters.map((parameter) => {
        const id = `try-${operation.id}-${parameter.name}`;
        const schema = withoutNull(parameter.schema);
        return html`<div class="try-field" key=${parameter.name}>
          <label class="try-label" for=${id}>${parameter.name}</label>
          ${schema.type === "boolean"
            ? html`<${Select} id=${id} options=${[["", "Default"], ["true", "true"], ["false", "false"]]} value=${values[parameter.name] ?? ""} onChange=${(value) => set(parameter.name, value)} />`
            : html`<input id=${id} class="input" type=${schema.type === "integer" ? "number" : "text"} min=${schema.minimum} max=${schema.maximum} required=${parameter.required} value=${values[parameter.name] ?? ""} placeholder=${parameter.schema.default ?? ""} onInput=${(event) => set(parameter.name, event.target.value)} />`}
        </div>`;
      })}
    </div>`}
    <div class="actions">
      <button type="submit" class="button button-primary" disabled=${sending}>${sending ? "Sending" : "Send request"}</button>
      ${changes && html`<span class="section-note">This changes the live directory.</span>`}
    </div>
    <div aria-live="polite">
      ${result?.error && html`<${Banner}>${result.error}<//>`}
      ${result?.status &&
      html`<div class="try-result">
        <p class="try-meta"><${Status} code=${result.status} /><span>${result.ms} ms</span>${result.headers.map(([key, value]) => html`<span key=${key}><code>${key}: ${value}</code></span>`)}</p>
        <${CodePanel} title="Live response" json code=${result.body} />
      </div>`}
    </div>
  </form>`;
}

function Live({ socket }) {
  const origin = location.origin.replace(/^http/, "ws");
  const code = `const socket = new WebSocket(\n  "${origin}${socket.path.replace("{batch_id}", EXAMPLE_ID)}",\n);\nsocket.onmessage = (event) => {\n  const batch = JSON.parse(event.data);\n  console.log(batch.status, batch.processed_hospitals);\n};`;
  return html`<section class="doc operation" id="live">
    <h3 tabindex="-1">${socket.summary}</h3>
    <p class="endpoint"><${Method} name="WS" /><code>${socket.path}</code><${CopyButton} value=${origin + socket.path} what="URL" /></p>
    <div class="doc-split">
      <div>
        <p>${socket.description}</p>
        <p>Can't use WebSockets? Request the batch every second or two instead.</p>
        <${Fields} title="Close codes" rows=${socket.close_codes.map(({ code: value, meaning }) => ({ name: String(value), type: "", description: meaning }))} />
      </div>
      <div class="doc-code">
        <${CodePanel} title="JavaScript" code=${code} />
        <${CodePanel} title="Message" json code=${JSON.stringify(socket.example, null, 2)} />
      </div>
    </div>
  </section>`;
}
