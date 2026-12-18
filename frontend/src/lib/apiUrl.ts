/** Backend origin for split deployments (Vercel frontend + hosted backend).
 *
 * `VITE_API_BASE_URL` is inlined at build time. When empty (local dev, Docker
 * same-origin nginx), `apiUrl()` returns the path unchanged so the Vite proxy /
 * nginx continues to handle `/api`.
 */

const rawBase = import.meta.env.VITE_API_BASE_URL ?? ''

export const API_BASE = rawBase.replace(/\/+$/, '')

/** Turn an app-absolute API path ('/api/v1/...') into a full URL when a base is set. */
export function apiUrl(path: string): string {
  return API_BASE ? `${API_BASE}${path}` : path
}
