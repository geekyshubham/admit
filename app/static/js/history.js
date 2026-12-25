const KEY = "admit.recent";
const LIMIT = 6;

export function recentImports() {
  try {
    const entries = JSON.parse(localStorage.getItem(KEY));
    return Array.isArray(entries) ? entries : [];
  } catch {
    return [];
  }
}

export function remember(batch) {
  const entry = {
    id: batch.batch_id,
    filename: batch.filename,
    total: batch.total_hospitals,
    failed: batch.failed_hospitals,
    status: batch.status,
    at: batch.created_at,
  };
  const others = recentImports().filter((item) => item.id !== entry.id);
  try {
    localStorage.setItem(KEY, JSON.stringify([entry, ...others].slice(0, LIMIT)));
  } catch {
    return;
  }
}
