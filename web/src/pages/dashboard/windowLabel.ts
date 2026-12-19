/** Compact window phrase ("24h", "7d", "45m") for captions — derived from the
 *  actual query span rather than a hardcoded "24h", so a future window change
 *  never leaves stale text behind. Exported so the dashboard headline card
 *  (same SLE_WINDOW_S span) captions itself with the identical phrase. */
export function windowLabel(seconds: number): string {
  if (seconds >= 86_400 && seconds % 86_400 === 0) {
    const days = seconds / 86_400;
    return days === 1 ? '24h' : `${days}d`;
  }
  if (seconds >= 3_600) return `${Math.round(seconds / 3_600)}h`;
  return `${Math.round(Math.max(1, seconds / 60))}m`;
}
