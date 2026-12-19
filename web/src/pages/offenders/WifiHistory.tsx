import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Card } from '../../components/ui/Card';
import { DataTable, type Column } from '../../components/ui/DataTable';
import { EmptyState } from '../../components/ui/EmptyState';
import { MetricTile } from '../../components/ui/MetricTile';
import { RelativeTime } from '../../components/ui/RelativeTime';
import { exactLocal } from '../../components/ui/time';
import { Skeleton } from '../../components/ui/Skeleton';
import {
  getWifiHistory,
  type HistoryClient,
  type HistoryRecommendation,
  type HistoryRef,
  type WifiHistoryResponse,
} from '../shared/api';
import { usePageAsync } from '../shared/hooks';
import { windowPhrase } from '../shared/format';

/**
 * Wi-Fi history — the live detectors' roam and disconnect rules replayed over
 * every stored event (backend: netadmin/analytics/wifi_history.py).
 *
 * The live detectors judge only the last hour, so the days of history the first
 * event catch-up backfills would otherwise never be judged. This view lists every
 * hour in which a rule would have fired, per client, and the site-wide picture of
 * where roams land — which is usually what points at the radio to fix. It is
 * analysis, not issues: nothing here opens, resolves or alerts.
 */

/** Episodes shown per rule before "Show earlier"; the latest ones, which matter most. */
const EPISODES_COLLAPSED = 8;

const BAND: Record<string, string> = { ng: '2.4 GHz', na: '5 GHz', '6e': '6 GHz' };
const band = (radio: string | null) => (radio ? BAND[radio] ?? radio : '—');

function RefLink({ r, kind }: { r: HistoryRef | null; kind: 'device' | 'client' }) {
  if (!r) return <span style={{ color: 'var(--fg-subtle)' }}>—</span>;
  const label = r.name || r.mac || '—';
  if (r.entity_id == null) {
    return (
      <span title={r.mac ?? undefined} style={{ color: 'var(--fg-muted)' }}>
        {label}
      </span>
    );
  }
  return (
    <Link
      to={kind === 'device' ? `/devices/${r.entity_id}` : `/clients/${r.entity_id}`}
      title={r.mac ?? undefined}
      className="hover:underline"
      style={{ color: 'var(--fg)' }}
    >
      {label}
    </Link>
  );
}

function Pct({ share }: { share: number | null }) {
  if (share == null) return <span style={{ color: 'var(--fg-subtle)' }}>—</span>;
  const pct = Math.round(share * 100);
  const hot = share >= 0.2;
  return (
    <span className="tnum" style={{ color: hot ? 'var(--sev-p2)' : 'var(--fg-muted)' }}>
      {pct}%
    </span>
  );
}

function Num({ n, hot = false }: { n: number; hot?: boolean }) {
  return (
    <span
      className="tnum"
      style={{ color: n === 0 ? 'var(--fg-subtle)' : hot ? 'var(--sev-p2)' : 'var(--fg)' }}
    >
      {n}
    </span>
  );
}

function SectionTitle({ title, note }: { title: string; note?: string }) {
  return (
    <div className="flex flex-col gap-0.5 mb-2">
      <h3 className="t-section" style={{ color: 'var(--fg)' }}>
        {title}
      </h3>
      {note && (
        <span className="t-caption" style={{ color: 'var(--fg-muted)' }}>
          {note}
        </span>
      )}
    </div>
  );
}

export function WifiHistoryPanel({ windowS }: { windowS: number }) {
  const { data, loading, error } = usePageAsync(() => getWifiHistory(windowS), [windowS], {
    pollMs: 300_000,
  });

  if (error) {
    return (
      <EmptyState
        variant="no-data"
        title="Could not load Wi-Fi history"
        description="The daemon may still be starting, or the API is unreachable."
      />
    );
  }
  if (loading && !data) {
    return (
      <div className="flex flex-col gap-2 pt-2">
        {[0, 1, 2, 3].map((i) => (
          <Skeleton key={i} className="h-10 w-full" />
        ))}
      </div>
    );
  }
  if (!data || data.events.roams + data.events.disconnects === 0) {
    return (
      <EmptyState
        variant="no-data"
        title="No Wi-Fi events stored yet"
        description={`No client roams or disconnects in the last ${windowPhrase(windowS)}. They arrive with the event catch-up every 5 minutes; the first one backfills everything the controller kept.`}
      />
    );
  }
  return <WifiHistoryBody data={data} />;
}

function WifiHistoryBody({ data }: { data: WifiHistoryResponse }) {
  const th = data.thresholds;
  const s = data.summary;
  const [selected, setSelected] = useState<string | null>(null);
  const keyOf = (c: HistoryClient) =>
    c.client.entity_id != null ? `e${c.client.entity_id}` : `m${c.client.mac}`;
  const flagged = data.clients.filter(
    (c) => c.roam_quality_episodes + c.pingpong_episodes + c.flaky_episodes > 0,
  );
  const focus =
    data.clients.find((c) => keyOf(c) === selected) ?? (selected == null ? flagged[0] : undefined);

  const clientCols: Column<HistoryClient>[] = useMemo(
    () => [
      {
        key: 'client',
        header: 'Client',
        sortAccessor: (c) => (c.client.name || c.client.mac || '').toLowerCase(),
        render: (c) => <RefLink r={c.client} kind="client" />,
      },
      {
        key: 'rq',
        header: <span title={`Hours with ${th.min_bad_roams}+ roams that landed ${th.worse_than_db}+ dB worse`}>Bad-roam hours</span>,
        numeric: true,
        width: 124,
        sortAccessor: (c) => c.roam_quality_episodes,
        render: (c) => <Num n={c.roam_quality_episodes} hot />,
      },
      {
        key: 'pp',
        header: <span title={`Hours with ${th.suspicious_rate_per_h}+ roams, or a ${th.burst_min_roams}-roam burst between two APs`}>Ping-pong hours</span>,
        numeric: true,
        width: 128,
        sortAccessor: (c) => c.pingpong_episodes,
        render: (c) => <Num n={c.pingpong_episodes} hot />,
      },
      {
        key: 'fl',
        header: <span title="Hours whose disconnects reach the flaky-client weight">Flaky hours</span>,
        numeric: true,
        width: 104,
        sortAccessor: (c) => c.flaky_episodes,
        render: (c) => <Num n={c.flaky_episodes} hot />,
      },
      {
        key: 'roams',
        header: <span title="Roams, and how many landed worse">Roams (bad)</span>,
        numeric: true,
        width: 116,
        sortAccessor: (c) => c.roams,
        render: (c) => (
          <span className="tnum" style={{ color: 'var(--fg-muted)' }}>
            {c.roams}
            {c.bad_roams > 0 && <span style={{ color: 'var(--sev-p2)' }}> ({c.bad_roams})</span>}
          </span>
        ),
      },
      {
        key: 'disc',
        header: <span title="Disconnects, and how many came within 10 minutes of a bad roam">Disconnects</span>,
        numeric: true,
        width: 116,
        sortAccessor: (c) => c.disconnects,
        render: (c) => (
          <span className="tnum" style={{ color: 'var(--fg-muted)' }}>
            {c.disconnects}
            {c.disconnects_after_bad_roam > 0 && (
              <span style={{ color: 'var(--sev-p2)' }}> ({c.disconnects_after_bad_roam})</span>
            )}
          </span>
        ),
      },
    ],
    [th],
  );

  return (
    <div className="flex flex-col gap-4">
      <span className="t-secondary" style={{ color: 'var(--fg-muted)' }}>
        The live detectors judge only the last hour. This replays their rules over every stored
        event{data.first_event_ts != null && (
          <>
            {' '}from {exactLocal(data.first_event_ts)} to {exactLocal(data.last_event_ts ?? data.first_event_ts)}
          </>
        )}
        : {data.events.roams} roams and {data.events.disconnects} disconnects. Nothing here opens or
        alerts.
      </span>

      <div className="grid gap-3" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))' }}>
        <MetricTile
          label={`Of ${s.judged_roams} roams, landed ${th.worse_than_db}+ dB worse`}
          value={s.judged_roams ? s.bad_roams : null}
        />
        <MetricTile label={`Landing at ${th.weak_signal_dbm} dBm or weaker`} value={s.weak_landings} />
        <MetricTile label="Clients with bad-roam hours" value={s.clients_with_roam_quality} />
        <MetricTile label="Clients ping-ponging" value={s.clients_with_pingpong} />
        <MetricTile label="Flaky clients" value={s.clients_with_flaky} />
      </div>

      <Recommendations recs={data.recommendations ?? []} />

      <Card>
        <SectionTitle
          title="Where roams land"
          note="Each AP radio clients roamed onto, and the share that left them on a much weaker signal. A radio that takes many roams and leaves clients worse off usually reaches further than it serves well: lower its transmit power (see Recommendations)."
        />
        <DataTable
          columns={[
            { key: 'ap', header: 'AP', render: (r) => <RefLink r={r.ap} kind="device" />, sortAccessor: (r) => r.ap?.name ?? '' },
            { key: 'band', header: 'Band', width: 96, render: (r) => band(r.radio), sortAccessor: (r) => r.radio ?? '' },
            { key: 'roams', header: 'Roams', numeric: true, width: 88, sortAccessor: (r) => r.roams, render: (r) => <Num n={r.roams} /> },
            { key: 'bad', header: 'Landed worse', numeric: true, width: 120, sortAccessor: (r) => r.bad_roams, render: (r) => <Num n={r.bad_roams} hot /> },
            { key: 'share', header: 'Share', numeric: true, width: 80, sortAccessor: (r) => r.bad_share, render: (r) => <Pct share={r.bad_share} /> },
            { key: 'weak', header: <span title={`Roams that landed at ${th.weak_signal_dbm} dBm or weaker`}>Weak landings</span>, numeric: true, width: 128, sortAccessor: (r) => r.weak_landings, render: (r) => <Num n={r.weak_landings} /> },
          ]}
          rows={data.landing}
          rowKey={(r) => `${r.ap?.mac}|${r.radio}`}
          initialSort={{ key: 'bad', dir: 'desc' }}
        />
      </Card>

      <Card>
        <SectionTitle
          title="Clients"
          note="Hours in which a live detector rule would have fired. Select a client to see when."
        />
        <DataTable
          columns={clientCols}
          rows={data.clients}
          rowKey={keyOf}
          onRowActivate={(c) => setSelected(keyOf(c))}
          initialSort={{ key: 'rq', dir: 'desc' }}
        />
      </Card>

      {focus && <ClientEpisodes key={keyOf(focus)} c={focus} worseDb={th.worse_than_db} />}

      <div className="grid gap-4" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))' }}>
        <Card>
          <SectionTitle title="Roam paths" note="Which APs clients move between." />
          <DataTable
            columns={[
              { key: 'from', header: 'From', render: (r) => <RefLink r={r.from_ap} kind="device" /> },
              { key: 'to', header: 'To', render: (r) => <RefLink r={r.to_ap} kind="device" /> },
              { key: 'roams', header: 'Roams', numeric: true, width: 80, sortAccessor: (r) => r.roams, render: (r) => <Num n={r.roams} /> },
              { key: 'share', header: 'Worse', numeric: true, width: 72, sortAccessor: (r) => r.bad_share, render: (r) => <Pct share={r.bad_share} /> },
            ]}
            rows={data.paths}
            rowKey={(r) => `${r.from_ap?.mac}>${r.to_ap?.mac}`}
            initialSort={{ key: 'roams', dir: 'desc' }}
          />
        </Card>
        <Card>
          <SectionTitle title="Disconnects" note="The AP and band clients were last on." />
          <DataTable
            columns={[
              { key: 'ap', header: 'AP', render: (r) => <RefLink r={r.ap} kind="device" /> },
              { key: 'band', header: 'Band', width: 88, render: (r) => band(r.radio) },
              { key: 'n', header: 'Count', numeric: true, width: 80, sortAccessor: (r) => r.disconnects, render: (r) => <Num n={r.disconnects} /> },
              { key: 'weak', header: <span title={`Disconnected at ${th.weak_signal_dbm} dBm or weaker`}>Weak</span>, numeric: true, width: 72, sortAccessor: (r) => r.weak, render: (r) => <Num n={r.weak} /> },
            ]}
            rows={data.disconnects_at}
            rowKey={(r) => `${r.ap?.mac}|${r.radio}`}
            initialSort={{ key: 'n', dir: 'desc' }}
          />
        </Card>
      </div>

      {data.band_changes.length > 0 && (
        <span className="t-caption" style={{ color: 'var(--fg-subtle)' }}>
          Band changes on roam:{' '}
          {data.band_changes
            .filter((b) => b.from_radio !== b.to_radio)
            .map((b) => `${band(b.from_radio)} → ${band(b.to_radio)} ×${b.roams}`)
            .join(' · ') || 'none'}
          {' · '}
          <RelativeTime ts={data.end_ts} mode="as-of" />
        </span>
      )}
    </div>
  );
}

const PRIORITY_STYLE: Record<HistoryRecommendation['priority'], { label: string; color: string }> = {
  high: { label: 'High', color: 'var(--sev-p2)' },
  medium: { label: 'Medium', color: 'var(--sev-p3)' },
  low: { label: 'Low', color: 'var(--fg-muted)' },
};

function Recommendations({ recs }: { recs: HistoryRecommendation[] }) {
  return (
    <Card>
      <SectionTitle
        title="Recommendations"
        note="What to change, worked out from this history. Make one change at a time and check back after a few days: this page will show whether roams improved."
      />
      {recs.length === 0 ? (
        <span className="t-body" style={{ color: 'var(--fg-muted)' }}>
          Nothing stands out: no radio leaves clients much worse off and no client is bouncing or
          dropping often enough to act on.
        </span>
      ) : (
        <ol className="flex flex-col gap-3">
          {recs.map((r, i) => {
            const p = PRIORITY_STYLE[r.priority] ?? PRIORITY_STYLE.low;
            return (
              <li
                key={i}
                className="flex flex-col gap-1 pl-3"
                style={{ borderLeft: `3px solid ${p.color}` }}
              >
                <div className="flex items-baseline gap-2">
                  <span className="t-caption tnum shrink-0" style={{ color: p.color }}>
                    {p.label}
                  </span>
                  <span className="t-body" style={{ color: 'var(--fg)', fontWeight: 600 }}>
                    {r.title}
                  </span>
                </div>
                <span className="t-secondary" style={{ color: 'var(--fg-muted)' }}>
                  {r.why}
                </span>
                <span className="t-secondary" style={{ color: 'var(--fg)' }}>
                  {r.how}
                </span>
              </li>
            );
          })}
        </ol>
      )}
    </Card>
  );
}

function ClientEpisodes({ c, worseDb }: { c: HistoryClient; worseDb: number }) {
  const span = (a: number, b: number) =>
    a === b ? exactLocal(a) : `${exactLocal(a)} – ${exactLocal(b).split(', ').pop()}`;
  const none = c.roam_quality.length + c.pingpong.length + c.flaky.length === 0;
  return (
    <Card>
      <SectionTitle
        title={`${c.client.name || c.client.mac}`}
        note={`${c.roams} roams (${c.judged_roams} with the controller's before/after signal), ${c.disconnects} disconnects, busiest hour ${c.max_roams_per_hour} roams.`}
      />
      {none ? (
        <span className="t-body" style={{ color: 'var(--fg-muted)' }}>
          No hour reached a detector rule.
        </span>
      ) : (
        <div className="flex flex-col gap-3">
          {c.roam_quality.length > 0 && (
            <EpisodeList
              title={`Bad-roam hours (${c.roam_quality_episodes})`}
              items={c.roam_quality.map((e) => ({
                when: span(e.start_ts, e.end_ts),
                what: `${e.bad_roams} roams landed ${worseDb}+ dB worse; worst ${e.worst.from_rssi} → ${e.worst.to_rssi} dBm onto ${e.worst.to_ap?.name ?? '?'} ${band(e.worst.radio)}`,
              }))}
              more={c.roam_quality_episodes - c.roam_quality.length}
            />
          )}
          {c.pingpong.length > 0 && (
            <EpisodeList
              title={`Ping-pong hours (${c.pingpong_episodes})`}
              items={c.pingpong.map((e) => ({
                when: span(e.start_ts, e.end_ts),
                what:
                  e.level === 'burst'
                    ? `${e.roams} roams seconds apart between two APs`
                    : `${e.roams} roams in the hour (${e.level})`,
              }))}
              more={c.pingpong_episodes - c.pingpong.length}
            />
          )}
          {c.flaky.length > 0 && (
            <EpisodeList
              title={`Flaky hours (${c.flaky_episodes})`}
              items={c.flaky.map((e) => ({
                when: span(e.start_ts, e.end_ts),
                what: `${e.disconnects} disconnects`,
              }))}
              more={c.flaky_episodes - c.flaky.length}
            />
          )}
        </div>
      )}
    </Card>
  );
}

function EpisodeList({
  title,
  items,
  more,
}: {
  title: string;
  items: { when: string; what: string }[];
  more: number;
}) {
  const [all, setAll] = useState(false);
  const shown = all ? items : items.slice(-EPISODES_COLLAPSED);
  const hidden = items.length - shown.length;
  return (
    <div className="flex flex-col gap-1">
      <span className="t-caption" style={{ color: 'var(--fg-muted)' }}>
        {title}
      </span>
      {hidden > 0 && (
        <button
          type="button"
          onClick={() => setAll(true)}
          className="t-caption self-start cursor-pointer hover:underline"
          style={{ color: 'var(--accent)' }}
        >
          Show {hidden} earlier
        </button>
      )}
      <ul className="flex flex-col gap-0.5">
        {shown.map((it, i) => (
          <li key={i} className="t-body flex gap-3">
            <span className="tnum shrink-0" style={{ color: 'var(--fg-muted)', width: 220 }}>
              {it.when}
            </span>
            <span style={{ color: 'var(--fg)' }}>{it.what}</span>
          </li>
        ))}
      </ul>
      {more > 0 && (all || hidden === 0) && (
        <span className="t-caption" style={{ color: 'var(--fg-subtle)' }}>
          {more} earlier not listed
        </span>
      )}
    </div>
  );
}
