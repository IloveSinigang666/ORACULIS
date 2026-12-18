/** Backend origin for split deployments (Vercel frontend + hosted backend).
 *
 * `VITE_API_BASE_URL` is inlined at build time. When empty (local dev, Docker
 * same-origin nginx), `apiUrl()` returns the path unchanged so the Vite proxy /
 * nginx continues to handle `/api`.
 */

const rawBase = (import.meta.env.VITE_API_BASE_URL ?? '').trim()

// Accept a bare host (e.g. "api.example.com") — assume HTTPS for non-local hosts.
const withScheme =
  rawBase && !/^https?:\/\//i.test(rawBase)
    ? `${/^localhost\b|^127\./.test(rawBase) ? 'http' : 'https'}://${rawBase}`
    : rawBase

export const API_BASE = withScheme.replace(/\/+$/, '')

/** Turn an app-absolute API path ('/api/v1/...') into a full URL when a base is set. */
export function apiUrl(path: string): string {
  return API_BASE ? `${API_BASE}${path}` : path
}
