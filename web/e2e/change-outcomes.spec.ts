import { test, expect, type Route } from '@playwright/test';

/**
 * Changes → "What happened after". Self-contained: every `/api/*` call is
 * mocked with page.route, so it needs no daemon, no controller and no
 * auth-setup. Guards that each settings change renders its summary, its
 * verdict, the before/after rates per scope, the clients whose signal moved
 * and the notes that could muddy the result, above the fix ledger.
 */

const BASE = 'http://localhost:5173';
const NOW = Math.floor(Date.now() / 1000);
const CHANGE = NOW - 2 * 86400;
const api = (suffix: string) => new RegExp(`^https?://[^/]+/api/${suffix}`);

function metric(key: string, label: string, over: Record<string, unknown> = {}) {
  return {
    key,
    label,
    better: 'lower',
    status: 'no_change',
    basis: 'matched',
    before: { start_ts: CHANGE - 7 * 86400, end_ts: CHANGE - 5 * 86400 },
    before_count: 20,
    after_count: 20,
    before_per_h: 0.4,
    after_per_h: 0.4,
    change_pct: 0,
    p_value: 1,
    ...over,
  };
}

const verdict = (status: string) => ({ status, better: [], worse: [], guardrails_worse: [] });

const OUTCOMES = {
  now: NOW,
  window_s: 30 * 86400,
  coverage: { events_since_ts: NOW - 20 * 86400, failures_since_ts: NOW - 20 * 86400 },
  changes: [
    {
      id: `c${CHANGE}`,
      start_ts: CHANGE,
      end_ts: CHANGE,
      origin: 'settings',
      summary: 'Hallway AP 5 GHz: power Auto → Custom, custom power 20 dBm',
      changes: [],
      after: { start_ts: CHANGE, end_ts: NOW, hours: 48 },
      verdict: { status: 'better', better: ['failed_connections'], worse: [], guardrails_worse: [] },
      scopes: [
        {
          kind: 'radios',
          label: 'Hallway AP 5 GHz',
          metrics: [
            metric('failed_connections', 'Failed connections', {
              status: 'better',
              before_count: 30,
              after_count: 2,
              before_per_h: 0.63,
              after_per_h: 0.04,
              change_pct: -93,
            }),
            metric('disconnects', 'Disconnects', { basis: 'adjacent' }),
          ],
        },
        { kind: 'network', label: 'Whole network', metrics: [metric('roams', 'Roams', { better: null })] },
      ],
      clients: [
        { entity_id: 7, name: 'Mower', before_median_dbm: -70, after_median_dbm: -79, change_db: -9, edge: true },
      ],
      checkpoints: [{ after_s: 86400, verdict: verdict('better') }],
      confounders: [{ kind: 'adjacent_baseline', text: 'Some numbers are compared with the hours just before.' }],
    },
  ],
};

test('Changes shows what happened after each settings change, above the fix ledger', async ({ page }) => {
  await page.route(api(''), (r: Route) => r.fulfill({ json: {} }));
  await page.route(api('setup/status$'), (r: Route) =>
    r.fulfill({ json: { configured: true, controller_connected: true } }),
  );
  await page.route(api('issues'), (r: Route) => r.fulfill({ json: { issues: [], count: 0 } }));
  await page.route(api('changes'), (r: Route) => r.fulfill({ json: { changes: [], count: 0 } }));
  await page.route(api('analytics/change-outcomes'), (r: Route) => r.fulfill({ json: OUTCOMES }));

  await page.goto(`${BASE}/changes`);

  await expect(page.getByRole('heading', { name: 'What happened after' })).toBeVisible();
  await expect(page.getByText('Hallway AP 5 GHz: power Auto → Custom, custom power 20 dBm')).toBeVisible();
  await expect(page.getByText('Better', { exact: true })).toHaveCount(2); // verdict and 1-day checkpoint
  await expect(page.getByText('After 1 day:')).toBeVisible();
  const row = page.getByRole('row', { name: /Failed connections/ });
  await expect(row).toContainText('0.6/h');
  await expect(row).toContainText('(30 → 2)');
  await expect(row).toContainText('-93%');
  await expect(page.getByText('Whole network', { exact: true })).toBeVisible();
  await expect(page.getByText('-70 → -79 dBm')).toBeVisible();
  await expect(page.getByText(/^\* Compared with the hours just before the change/)).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Applied by UnifiOptimizer' })).toBeVisible();
});

test('Changes says so when no settings change has been seen', async ({ page }) => {
  await page.route(api(''), (r: Route) => r.fulfill({ json: {} }));
  await page.route(api('setup/status$'), (r: Route) =>
    r.fulfill({ json: { configured: true, controller_connected: true } }),
  );
  await page.route(api('issues'), (r: Route) => r.fulfill({ json: { issues: [], count: 0 } }));
  await page.route(api('changes'), (r: Route) => r.fulfill({ json: { changes: [], count: 0 } }));
  await page.route(api('analytics/change-outcomes'), (r: Route) =>
    r.fulfill({ json: { ...OUTCOMES, changes: [] } }),
  );

  await page.goto(`${BASE}/changes`);
  await expect(page.getByText('No settings changes seen yet')).toBeVisible();
});
