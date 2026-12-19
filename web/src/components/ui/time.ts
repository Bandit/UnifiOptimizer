/** Time formatting shared by <RelativeTime> and anything else that needs the
 *  same stamps. Kept out of RelativeTime.tsx so that file exports only a
 *  component (react-refresh/only-export-components). */

function two(n: number): string {
  return n < 10 ? `0${n}` : String(n);
}

export function clockLocal(ts: number): string {
  const d = new Date(ts * 1000);
  return `${two(d.getHours())}:${two(d.getMinutes())}:${two(d.getSeconds())}`;
}

export function relative(ts: number, nowMs: number): string {
  const s = Math.max(0, Math.round(nowMs / 1000 - ts));
  if (s < 5) return 'just now';
  if (s < 60) return `${s}s ago`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m ago`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h}h ago`;
  const days = Math.floor(h / 24);
  return `${days}d ago`;
}

export function iso(ts: number): string {
  return new Date(ts * 1000).toLocaleString();
}

function sameLocalDay(a: Date, b: Date): boolean {
  return (
    a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate()
  );
}

/** Absolute wall-clock: "HH:MM" today, else "Mon D, HH:MM". */
export function atLocal(ts: number): string {
  const d = new Date(ts * 1000);
  const hm = `${two(d.getHours())}:${two(d.getMinutes())}`;
  if (sameLocalDay(d, new Date())) return hm;
  return `${d.toLocaleString(undefined, { month: 'short' })} ${d.getDate()}, ${hm}`;
}

/** Exact wall-clock with seconds: "HH:MM:SS" today, else "Mon D, HH:MM:SS" —
 * a past instant that keeps its date once it's not today (an issue can span
 * midnight, so the lifecycle trail must not silently drop it). Shared by
 * mode="exact" and mode="as-of", and reusable wherever else the app needs the
 * same "24-hour, dated once stale" stamp (e.g. the timeline). */
export function exactLocal(ts: number): string {
  const d = new Date(ts * 1000);
  if (sameLocalDay(d, new Date())) return clockLocal(ts);
  return `${d.toLocaleString(undefined, { month: 'short' })} ${d.getDate()}, ${clockLocal(ts)}`;
}
