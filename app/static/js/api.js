export class ApiError extends Error {
  constructor(status, body) {
    super(body?.error?.message ?? "Something went wrong. Try again.");
    this.status = status;
    this.code = body?.error?.code;
  }
}

async function request(path, options) {
  let response;
  try {
    response = await fetch(path, options);
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new ApiError(0, {
      error: { code: "offline", message: "Can't reach the server. Check your connection and try again." },
    });
  }
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, body);
  return body;
}

function form(file, name) {
  const data = new FormData();
  data.append("file", file, name);
  return data;
}

export const validateCsv = (file, name, signal) =>
  request("/hospitals/bulk/validate", { method: "POST", body: form(file, name), signal });

export const startImport = (file, name, key) =>
  request("/hospitals/bulk?wait=false", {
    method: "POST",
    body: form(file, name),
    headers: { "Idempotency-Key": key },
  });

export const getBatch = (id) => request(`/hospitals/bulk/${encodeURIComponent(id)}`);
export const resumeBatch = (id) =>
  request(`/hospitals/bulk/${encodeURIComponent(id)}/resume?wait=false`, { method: "POST" });
export const discardBatch = (id) =>
  request(`/hospitals/bulk/${encodeURIComponent(id)}`, { method: "DELETE" });
export function listHospitals({ page, size, query, filter, batch }, signal) {
  const params = new URLSearchParams({ page, page_size: size });
  if (query.trim()) params.set("q", query.trim());
  if (filter !== "all") params.set("active", filter === "active");
  if (batch) params.set("batch_id", batch);
  return request(`/hospitals?${params}`, { signal });
}
export const directoryStatus = () => request("/health/directory");

const SETTLED = new Set(["completed", "failed", "discarded"]);
export const isSettled = (batch) => SETTLED.has(batch.status);

export function followBatch(id, onUpdate, onError) {
  let stopped = false;
  let finished = false;
  let timer;
  const socketUrl = new URL(`/hospitals/bulk/${encodeURIComponent(id)}/ws`, location.href);
  socketUrl.protocol = location.protocol === "https:" ? "wss:" : "ws:";
  const socket = new WebSocket(socketUrl);

  const accept = (batch) => {
    if (stopped) return;
    finished = isSettled(batch);
    onUpdate(batch);
  };

  const poll = async () => {
    if (stopped || finished) return;
    try {
      accept(await getBatch(id));
    } catch (error) {
      if (stopped) return;
      onError(error);
      if (error.status === 404 || error.status === 422) return;
    }
    if (!stopped && !finished) timer = setTimeout(poll, 1500);
  };

  socket.onmessage = (event) => accept(JSON.parse(event.data));
  socket.onclose = poll;

  return () => {
    stopped = true;
    clearTimeout(timer);
    socket.close();
  };
}
