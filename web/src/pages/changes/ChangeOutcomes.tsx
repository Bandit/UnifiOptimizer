import { Card, EmptyState, Skeleton, exactLocal } from '../../components/ui';
import {
  getChangeOutcomes,
  useAsync,
  type ChangeOutcome,
  type MetricStatus,
  type OutcomeMetric,
  type OutcomeStatus,
} from '../../api';

/**
 * Changes seen on the controller (most made in the UniFi UI, not by the fix
 * engine), each with what happened after it: event rates and radio
 * satisfaction for the changed radios and the whole network, before (the same
 * hours a week earlier where possible) against after, and a verdict at a day,
 * three days and a week. Backed by netadmin/analytics/change_outcomes.py.
 */

const VERDICT: Record<OutcomeStatus, { label: string; color: string; fill: string }> = {
  better: { label: 'Better', color: 'var(--sev-healthy)', fill: 'var(--sev-healthy-fill)' },
  worse: { label: 'Worse', color: 'var(--sev-p1)', fill: 'var(--sev-p1-fill)' },
  mixed: { label: 'Mixed', color: 'var(--sev-p2)', fill: 'var(--sev-p2-fill)' },
  no_change: { label: 'No clear change', color: 'var(--sev-neutral)', fill: 'var(--sev-neutral-fill)' },
  insufficient: { label: 'Not enough data', color: 'var(--sev-neutral)', fill: 'var(--sev-neutral-fill)' },
  too_early: { label: 'Too early', color: 'var(--sev-neutral)', fill: 'var(--sev-neutral-fill)' },
};

const METRIC_STATUS: Record<MetricStatus, { label: string; color: string }> = {
  better: { label: 'better', color: 'var(--sev-healthy)' },
  worse: { label: 'worse', color: 'var(--sev-p1)' },
  no_change: { label: 'no change', color: 'var(--fg-muted)' },
  insufficient: { label: 'too few', color: 'var(--fg-subtle)' },
  none: { label: 'none', color: 'var(--fg-subtle)' },
  up: { label: 'up', color: 'var(--fg-muted)' },
  down: { label: 'down', color: 'var(--fg-muted)' },
};

const CHECKPOINT_LABEL: Record<number, string> = { 86400: '1 day', 259200: '3 days', 604800: '1 week' };

function VerdictPill({ status }: { status: OutcomeStatus }) {
  const v = VERDICT[status];
  return (
    <span
      className="t-caption px-2 py-0.5 rounded-full whitespace-nowrap"
      style={{ color: v.color, background: v.fill }}
    >
      {v.label}
    </span>
  );
}

function fmtRate(v: number | null | undefined): string {
  if (v == null) return '–';
  return v >= 10 ? v.toFixed(0) : v.toFixed(1);
}

function MetricRow({ m }: { m: OutcomeMetric }) {
  const isSatisfaction = m.key === 'satisfaction';
  const before = isSatisfaction ? fmtRate(m.before_mean) : `${fmtRate(m.before_per_h)}/h`;
  const after = isSatisfaction ? fmtRate(m.after_mean) : `${fmtRate(m.after_per_h)}/h`;
  const counts = isSatisfaction ? '' : ` (${m.before_count ?? 0} → ${m.after_count ?? 0})`;
  const s = METRIC_STATUS[m.status];
  return (
    <tr>
      <td className="py-1 pr-3" style={{ color: 'var(--fg)' }}>
        {m.label}
        {m.basis === 'adjacent' && (
          <span className="t-caption" style={{ color: 'var(--fg-subtle)' }} title="Compared with the hours just before the change">
            {' '}
            *
          </span>
        )}
      </td>
      <td className="py-1 pr-3 tnum text-right" style={{ color: 'var(--fg-muted)' }}>
        {m.before ? before : '–'}
      </td>
      <td className="py-1 pr-3 tnum text-right" style={{ color: 'var(--fg)' }}>
        {after}
        <span className="t-caption" style={{ color: 'var(--fg-subtle)' }}>
          {counts}
        </span>
      </td>
      <td className="py-1 pr-3 tnum text-right" style={{ color: 'var(--fg-muted)' }}>
        {m.change_pct == null ? '' : `${m.change_pct > 0 ? '+' : ''}${m.change_pct}%`}
      </td>
      <td className="py-1 text-right t-caption" style={{ color: s.color }}>
        {s.label}
      </td>
    </tr>
  );
}

function OutcomeCard({ c }: { c: ChangeOutcome }) {
  const adjacent = c.scopes.some((s) => s.metrics.some((m) => m.basis === 'adjacent'));
  // The asterisk legend says what the adjacent-baseline note says.
  const notes = c.confounders.filter((n) => n.kind !== 'adjacent_baseline');
  return (
    <Card className="mb-3">
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <div className="t-caption tnum" style={{ color: 'var(--fg-subtle)' }}>
            {exactLocal(c.start_ts)}
            {c.origin === 'automatic' && ' · automatic channel change'}
            {` · measured over ${c.after.hours} h`}
          </div>
          <div className="t-body mt-0.5" style={{ color: 'var(--fg)' }}>
            {c.summary}
          </div>
        </div>
        <VerdictPill status={c.verdict.status} />
      </div>

      {c.checkpoints.length > 0 && (
        <div className="flex flex-wrap gap-3 mt-2 t-caption" style={{ color: 'var(--fg-muted)' }}>
          {c.checkpoints.map((cp) => (
            <span key={cp.after_s}>
              After {CHECKPOINT_LABEL[cp.after_s] ?? `${Math.round(cp.after_s / 3600)} h`}:{' '}
              <span style={{ color: VERDICT[cp.verdict.status].color }}>
                {VERDICT[cp.verdict.status].label}
              </span>
            </span>
          ))}
        </div>
      )}

      {c.scopes.map((scope) => (
        <div key={scope.kind} className="mt-3">
          <div className="t-label mb-1" style={{ color: 'var(--fg-muted)' }}>
            {scope.label}
          </div>
          <div className="overflow-x-auto">
            <table className="w-full t-secondary">
              <thead>
                <tr className="t-caption" style={{ color: 'var(--fg-subtle)' }}>
                  <th className="text-left font-normal pr-3">Metric</th>
                  <th className="text-right font-normal pr-3">Before</th>
                  <th className="text-right font-normal pr-3">After</th>
                  <th className="text-right font-normal pr-3">Change</th>
                  <th className="text-right font-normal" />
                </tr>
              </thead>
              <tbody>
                {scope.metrics.map((m) => (
                  <MetricRow key={m.key} m={m} />
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ))}

      {c.clients.length > 0 && (
        <div className="mt-3 t-secondary" style={{ color: 'var(--fg-muted)' }}>
          <span className="t-label">Signal moved: </span>
          {c.clients.slice(0, 6).map((cl, i) => (
            <span key={cl.entity_id}>
              {i > 0 && ', '}
              <span style={{ color: cl.edge && cl.change_db < 0 ? 'var(--sev-p1)' : 'var(--fg)' }}>
                {cl.name ?? `client ${cl.entity_id}`}
              </span>{' '}
              <span className="tnum">
                {cl.before_median_dbm} → {cl.after_median_dbm} dBm
              </span>
            </span>
          ))}
        </div>
      )}

      {notes.length > 0 && (
        <ul className="mt-3 t-caption list-disc pl-4" style={{ color: 'var(--fg-subtle)' }}>
          {notes.map((n) => (
            <li key={n.kind}>{n.text}</li>
          ))}
        </ul>
      )}
      {adjacent && (
        <div className="mt-2 t-caption" style={{ color: 'var(--fg-subtle)' }}>
          * Compared with the hours just before the change: there was no clean window a week
          earlier on record, so the time of day may differ.
        </div>
      )}
    </Card>
  );
}

export function ChangeOutcomesSection() {
  const { data, loading, error, reload } = useAsync(getChangeOutcomes, []);
  return (
    <section className="mb-8">
      <h3 className="t-section mb-1" style={{ color: 'var(--fg)' }}>
        What happened after
      </h3>
      <p className="t-secondary mb-3" style={{ color: 'var(--fg-muted)' }}>
        Changes to radio power, channel, width and minimum RSSI, Wi-Fi network settings and
        firmware, wherever they were made. Each is compared with the same hours a week
        earlier where possible, for the changed radios and the whole network.
      </p>
      {loading ? (
        <Card>
          <Skeleton className="h-6 w-full mb-3" />
          <Skeleton className="h-6 w-2/3" />
        </Card>
      ) : error ? (
        <Card>
          <EmptyState
            variant="no-data"
            title="Couldn't load change outcomes"
            description={
              error.status === 0
                ? 'The API is unreachable. Is the daemon running?'
                : `The change outcomes endpoint returned ${error.status}.`
            }
            action={{ label: 'Retry', onClick: reload }}
          />
        </Card>
      ) : !data || data.changes.length === 0 ? (
        <Card>
          <EmptyState
            variant="no-data"
            title="No settings changes seen yet"
            description="When a radio, Wi-Fi network or firmware changes, it appears here with what happened afterwards."
          />
        </Card>
      ) : (
        data.changes.map((c) => <OutcomeCard key={c.id} c={c} />)
      )}
    </section>
  );
}
