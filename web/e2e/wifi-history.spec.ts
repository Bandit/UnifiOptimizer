import { test, expect, type Route } from '@playwright/test';

/**
 * Offenders → Wi-Fi history. Self-contained: every `/api/*` call is mocked with
 * page.route, so it needs no daemon, no controller and no auth-setup.
 *
 * Guards that the third surface fetches the replay for the selected window,
 * renders the landing radios, the per-client episode counts, and the episode
 * list of the client an operator selects.
 */

const BASE = 'http://localhost:5173';
const NOW = Math.floor(Date.now() / 1000);
const api = (suffix: string) => new RegExp(`^https?://[^/]+/api/${suffix}`);

const hall = { entity_id: 1, mac: '02:00:00:00:a0:01', name: 'Hallway AP' };
const attic = { entity_id: 2, mac: '02:00:00:00:a0:02', name: 'Attic AP' };

function client(name: string, id: number, over: Record<string, unknown> = {}) {
  return {
    client: { entity_id: id, mac: `02:00:00:00:00:${10 + id}`, name },
    roams: 0,
    judged_roams: 0,
    bad_roams: 0,
    max_roams_per_hour: 0,
    disconnects: 0,
    disconnects_after_bad_roam: 0,
    short_sessions: 0,
    connects: 0,
    roam_quality_episodes: 0,
    pingpong_episodes: 0,
    flaky_episodes: 0,
    roam_quality: [],
    pingpong: [],
    flaky: [],
    ...over,
  };
}

const HISTORY = {
  start_ts: NOW - 30 * 86400,
  end_ts: NOW,
  window_s: 30 * 86400,
  first_event_ts: NOW - 8 * 86400,
  last_event_ts: NOW - 60,
  thresholds: { worse_than_db: 10, min_bad_roams: 2, suspicious_rate_per_h: 5, burst_min_roams: 4, weak_signal_dbm: -75 },
  events: { roams: 120, disconnects: 40, connects: 38 },
  summary: {
    clients: 2,
    judged_roams: 120,
    bad_roams: 17,
    weak_landings: 9,
    clients_with_roam_quality: 1,
    clients_with_pingpong: 1,
    clients_with_flaky: 1,
  },
  clients: [
    client('Phone', 11, {
      roams: 90,
      judged_roams: 90,
      bad_roams: 15,
      max_roams_per_hour: 14,
      roam_quality_episodes: 3,
      pingpong_episodes: 2,
      roam_quality: [
        {
          start_ts: NOW - 86400,
          end_ts: NOW - 86000,
          bad_roams: 4,
          worst: { ts: NOW - 86100, from_rssi: -58, to_rssi: -84, delta_db: -26, from_ap: attic, to_ap: hall, radio: 'ng' },
        },
      ],
      pingpong: [{ start_ts: NOW - 7200, end_ts: NOW - 4000, roams: 14, level: 'definite' }],
    }),
    client('Mower', 12, {
      disconnects: 30,
      flaky_episodes: 1,
      flaky: [{ start_ts: NOW - 3 * 86400, end_ts: NOW - 3 * 86400 + 3000, disconnects: 12, weighted: 6 }],
    }),
  ],
  landing: [
    { ap: hall, radio: 'ng', roams: 50, bad_roams: 14, bad_share: 0.28, weak_landings: 8 },
    { ap: attic, radio: 'na', roams: 70, bad_roams: 3, bad_share: 0.043, weak_landings: 1 },
  ],
  paths: [{ from_ap: attic, to_ap: hall, roams: 50, bad_roams: 14, bad_share: 0.28 }],
  band_changes: [{ from_radio: 'na', to_radio: 'ng', roams: 40 }],
  disconnects_at: [{ ap: hall, radio: 'ng', disconnects: 30, weak: 12 }],
  recommendations: [
    {
      kind: 'lower_tx_power',
      priority: 'high',
      title: 'Lower the transmit power of Hallway AP 2.4 GHz',
      why: '14 of 50 roams onto it (28%) left the client 10+ dB weaker.',
      how: 'Step the 2.4 GHz transmit power down one level.',
      impact: 14,
      aps: [hall],
      clients: [],
    },
  ],
};

test('Wi-Fi history replays the stored events per client and per landing radio', async ({ page }) => {
  const asked: string[] = [];
  await page.route(api(''), (r: Route) => r.fulfill({ json: {} }));
  await page.route(api('setup/status$'), (r: Route) =>
    r.fulfill({ json: { configured: true, controller_connected: true } }),
  );
  await page.route(api('issues'), (r: Route) => r.fulfill({ json: { issues: [], count: 0 } }));
  await page.route(api('(devices|clients)/offenders'), (r: Route) =>
    r.fulfill({ json: { window_s: 86400, offenders: [], weights: {}, clients_in_window: 0 } }),
  );
  await page.route(api('analytics/wifi-history'), (r: Route) => {
    asked.push(new URL(r.request().url()).searchParams.get('window_s') ?? '');
    return r.fulfill({ json: HISTORY });
  });

  await page.goto(`${BASE}/offenders`);
  await page.getByRole('button', { name: 'Wi-Fi history' }).click();

  await expect(page.getByRole('heading', { name: 'Wi-Fi history' })).toBeVisible();
  await expect(page.getByText('Of 120 roams, landed 10+ dB worse')).toBeVisible();
  await expect(page.getByRole('combobox', { name: 'Window' })).toHaveValue(String(30 * 86400));
  await expect(page.getByRole('heading', { name: 'Recommendations' })).toBeVisible();
  await expect(page.getByText('Lower the transmit power of Hallway AP 2.4 GHz')).toBeVisible();
  await expect(page.getByText('Step the 2.4 GHz transmit power down one level.')).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Where roams land' })).toBeVisible();
  await expect(page.getByText('28%').first()).toBeVisible();
  await expect(page.getByText('2.4 GHz').first()).toBeVisible();

  // The most-flagged client is shown by default, with its worst roam.
  await expect(page.getByText('-58 → -84 dBm onto Hallway AP 2.4 GHz')).toBeVisible();
  await expect(page.getByText('14 roams in the hour (definite)')).toBeVisible();

  // Selecting another client switches the episode list.
  await page.getByRole('row', { name: /Mower/ }).click();
  await expect(page.getByText('12 disconnects')).toBeVisible();

  expect(asked.length).toBeGreaterThan(0);
  expect(asked.every((w) => /^\d+$/.test(w))).toBe(true);
});
