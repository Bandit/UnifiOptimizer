import { useEffect, useState } from 'react';
import { atLocal, exactLocal, iso, relative } from './time';

/**
 * Honest staleness labeling (docs §Interaction: "stale data labeled 'as of
 * HH:MM:SS', never presented as live"). Timestamps are epoch seconds (UTC in the
 * store); display is local time (global rule: store UTC, show local).
 *
 * - mode="as-of"    → "as of 14:23:07" (or "as of Jul 23, 14:23:07" when not
 *                     today) — a fixed capture time, does not tick. Stale data
 *                     can be more than a day old, so the date is never dropped
 *                     silently (Gitea #25).
 * - mode="relative" → "3m ago" — refreshes on an interval.
 * - mode="at"       → "14:23" (or "Jul 23, 14:23" when not today) — an absolute
 *                     wall-clock time, used for future targets like a snooze
 *                     deadline where "3m ago" / "as of" would read as the past.
 * - mode="exact"    → "14:23:07" (or "Jul 23, 14:23:07" when not today) — a
 *                     definitive historical instant, e.g. a lifecycle-trail
 *                     entry: the date matters there because an issue can span
 *                     midnight, unlike "at"'s always-recent future target.
 *
 * Every mode is 24-hour (never locale AM/PM) and, wherever a value can be more
 * than a day old, includes the date once it stops being today — one formatting
 * rule for the whole app instead of each page re-implementing its own clock.
 */

type Mode = 'as-of' | 'relative' | 'at' | 'exact';

interface Props {
  /** Epoch seconds. */
  ts: number | null | undefined;
  mode?: Mode;
  /** Text when ts is missing. */
  fallback?: string;
  className?: string;
  prefix?: string;
}

export function RelativeTime({
  ts,
  mode = 'as-of',
  fallback = 'unknown',
  className,
  prefix,
}: Props) {
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    if (mode !== 'relative') return;
    const t = setInterval(() => setNow(Date.now()), 15_000);
    return () => clearInterval(t);
  }, [mode]);

  if (ts == null || !Number.isFinite(ts)) {
    return <span className={className}>{fallback}</span>;
  }

  const text =
    mode === 'as-of'
      ? `as of ${exactLocal(ts)}`
      : mode === 'at'
        ? atLocal(ts)
        : mode === 'exact'
          ? exactLocal(ts)
          : relative(ts, now);

  return (
    <time
      dateTime={new Date(ts * 1000).toISOString()}
      title={iso(ts)}
      className={className}
    >
      {prefix}
      {text}
    </time>
  );
}
