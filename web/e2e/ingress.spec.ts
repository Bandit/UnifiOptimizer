import { test, expect, type Route, type Request } from '@playwright/test';

/**
 * Home Assistant Ingress: the dashboard served under the Supervisor's proxy
 * path. Self-contained: the document request under the prefix is answered with
 * the dev server's index.html plus the `<base href>` the daemon writes
 * (netadmin/server/ingress.py), and every `/api/*` call is mocked. Guards that
 * the app builds every URL under the prefix: API calls, the /ws socket, router
 * links, and a reload of a deep link. A single call to Home Assistant's root
 * `/api/...` would mean a blank or broken panel in the sidebar.
 */

const BASE = 'http://localhost:5173';
const PREFIX = '/api/hassio_ingress/e2e-Token_1';

function pathOf(url: string): string {
  return new URL(url).pathname;
}

/** The mocked daemon: just enough for the Changes and Issues pages. */
function answer(route: Route, path: string) {
  if (path.startsWith('/api/setup/status')) {
    return route.fulfill({ json: { configured: true, controller_connected: true } });
  }
  if (path.startsWith('/api/issues')) return route.fulfill({ json: { issues: [], count: 0 } });
  if (path.startsWith('/api/changes')) return route.fulfill({ json: { changes: [], count: 0 } });
  if (path.startsWith('/api/analytics/change-outcomes')) {
    return route.fulfill({ json: { now: 0, window_s: 0, coverage: {}, changes: [] } });
  }
  return route.fulfill({ json: {} });
}

/** A request for the daemon's API (not one of the dev server's /src/api/ modules). */
const isApi = (path: string, base: string) => path.startsWith(`${base}/api/`);

async function serveUnderIngress(page: import('@playwright/test').Page): Promise<string[]> {
  const strays: string[] = [];
  // The app's own API calls, which must all carry the prefix.
  await page.route(
    (url) => isApi(url.pathname, PREFIX),
    (route: Route) => answer(route, pathOf(route.request().url()).slice(PREFIX.length)),
  );
  // Anything aimed at Home Assistant's own /api root is a bug: record and refuse.
  await page.route(
    (url) => url.pathname.startsWith('/api/') && !url.pathname.startsWith(`${PREFIX}/`),
    (route: Route) => {
      strays.push(pathOf(route.request().url()));
      return route.fulfill({ status: 404, json: { detail: 'not under the ingress prefix' } });
    },
  );
  // Page loads under the prefix get index.html with the daemon's <base href>.
  await page.route(
    (url) => url.pathname.startsWith(`${PREFIX}`) && !url.pathname.startsWith(`${PREFIX}/api/`),
    async (route: Route) => {
      if (route.request().resourceType() !== 'document') return route.continue();
      const res = await route.fetch({ url: `${BASE}/` });
      const body = (await res.text()).replace('<head>', `<head>\n    <base href="${PREFIX}/" />`);
      return route.fulfill({ response: res, body, headers: { 'content-type': 'text/html' } });
    },
  );
  return strays;
}

test('the dashboard works under the Home Assistant Ingress path', async ({ page }) => {
  const strays = await serveUnderIngress(page);
  const apiCalls: string[] = [];
  page.on('request', (r: Request) => {
    // The page loads themselves are under the prefix too, which starts /api/.
    const path = pathOf(r.url());
    if (r.resourceType() !== 'document' && path.startsWith('/api/')) apiCalls.push(path);
  });
  const sockets: string[] = [];
  page.on('websocket', (ws) => sockets.push(ws.url()));

  await page.goto(`${BASE}${PREFIX}/changes`);
  await expect(page.getByText('No settings changes seen yet')).toBeVisible();

  // Sidebar navigation stays under the prefix.
  await page.locator('a[data-nav="/issues"]').click();
  await expect(page).toHaveURL(`${BASE}${PREFIX}/issues`);
  await expect(page.locator('a[data-nav="/issues"]')).toHaveAttribute('href', `${PREFIX}/issues`);

  // A reload of a deep link lands back on the same page.
  await page.goto(`${BASE}${PREFIX}/changes`);
  await expect(page.getByText('No settings changes seen yet')).toBeVisible();

  expect(apiCalls.length).toBeGreaterThan(0);
  expect(apiCalls.filter((p) => !isApi(p, PREFIX))).toEqual([]);
  expect(strays).toEqual([]);
  await expect.poll(() => sockets.some((u) => new URL(u).pathname === `${PREFIX}/ws`)).toBe(true);
});

test('on its own port the dashboard still lives at the root', async ({ page }) => {
  const calls: string[] = [];
  page.on('request', (r: Request) => {
    const path = pathOf(r.url());
    if (path.startsWith('/api/')) calls.push(path);
  });
  await page.route(
    (url) => isApi(url.pathname, ''),
    (route: Route) => answer(route, pathOf(route.request().url())),
  );
  await page.goto(`${BASE}/changes`);
  await expect(page.getByText('No settings changes seen yet')).toBeVisible();
  await expect(page.locator('a[data-nav="/issues"]')).toHaveAttribute('href', '/issues');
  expect(calls.length).toBeGreaterThan(0);
  expect(calls.filter((p) => p.startsWith('/api/hassio_ingress/'))).toEqual([]);
});
