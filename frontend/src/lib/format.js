export function fileSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export function number(n) {
  return new Intl.NumberFormat().format(n ?? 0);
}

export function percent(x, digits = 0) {
  return `${((x ?? 0) * 100).toFixed(digits)}%`;
}

export function duration(ms) {
  if (ms == null) return "–";
  return ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`;
}

const rtf = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });

export function relativeTime(iso) {
  if (!iso) return "never";
  const diff = (new Date(iso).getTime() - Date.now()) / 1000;
  const abs = Math.abs(diff);
  if (abs < 60) return "just now";
  if (abs < 3600) return rtf.format(Math.round(diff / 60), "minute");
  if (abs < 86400) return rtf.format(Math.round(diff / 3600), "hour");
  if (abs < 86400 * 7) return rtf.format(Math.round(diff / 86400), "day");
  return new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

/** Group conversations into Today / Yesterday / Previous 7 days / Older. */
export function groupByRecency(items, key = "updated_at") {
  const startOfToday = new Date();
  startOfToday.setHours(0, 0, 0, 0);
  const day = 86400000;
  const groups = { Today: [], Yesterday: [], "Previous 7 days": [], Older: [] };
  for (const item of items) {
    const t = new Date(item[key]).getTime();
    if (t >= startOfToday.getTime()) groups.Today.push(item);
    else if (t >= startOfToday.getTime() - day) groups.Yesterday.push(item);
    else if (t >= startOfToday.getTime() - 7 * day) groups["Previous 7 days"].push(item);
    else groups.Older.push(item);
  }
  return Object.entries(groups).filter(([, list]) => list.length);
}
