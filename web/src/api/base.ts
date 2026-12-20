/**
 * The address this app is served under, so every URL it builds lands on it.
 *
 * On its own port the app lives at the site root and this is "". Inside Home
 * Assistant's sidebar (Ingress) it lives under the Supervisor's proxy path,
 * "/api/hassio_ingress/<token>", and an absolute "/api/..." would hit Home
 * Assistant instead. The daemon writes the path into index.html as
 * `<base href>` (netadmin/server/ingress.py); the Vite dev server writes none,
 * so dev is "" too.
 */
export function readBasePath(doc: Document | undefined = globalThis.document): string {
  const href = doc?.querySelector('base[href]')?.getAttribute('href');
  if (!href) return '';
  try {
    return new URL(href, 'http://x').pathname.replace(/\/+$/, '');
  } catch {
    return '';
  }
}

/** "" at the site root, else e.g. "/api/hassio_ingress/abc123". No trailing slash. */
export const APP_BASE = readBasePath();

/** True inside Home Assistant's sidebar panel. */
export const IN_INGRESS = APP_BASE.startsWith('/api/hassio_ingress/');

/**
 * Prefix for every `/api/...` request. VITE_API_URL still wins for a dev split
 * (UI on one origin, daemon on another).
 */
export const API_BASE: string = (import.meta.env.VITE_API_URL as string | undefined) ?? APP_BASE;
