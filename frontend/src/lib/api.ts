/** Typed API client for the ORACULIS backend (same-origin via Vite proxy / nginx). */

export interface EventItem {
  id: string
  source_key: string
  type: string
  severity: string
  title: string
  description: string | null
  lat: number | null
  lon: number | null
  occurred_at: string
  ingested_at: string
  confidence: number | null
  simulated: boolean
}

export interface EventListResponse {
  total: number
  items: EventItem[]
}

export interface DashboardStats {
  events_total: number
  events_24h: number
  sources_total: number
  sources_online: number
  alerts_open: number
  last_event_at: string | null
}

export interface SourceInfo {
  id: string
  key: string
  name: string
  source_type: string
  enabled: boolean
  poll_interval: number | null
  last_success_at: string | null
  last_error: string | null
  last_error_at: string | null
  consecutive_failures: number
  online: boolean
}

export interface AlertInfo {
  id: string
  rule_id: string
  event_id: string | null
  severity: string
  message: string
  acknowledged: boolean
  created_at: string
}

async function getJson<T>(url: string): Promise<T> {
  const response = await fetch(url)
  if (!response.ok) throw new Error(`GET ${url} -> ${response.status}`)
  return (await response.json()) as T
}

async function postJson<T>(url: string): Promise<T> {
  const response = await fetch(url, { method: 'POST' })
  if (!response.ok) throw new Error(`POST ${url} -> ${response.status}`)
  return (await response.json()) as T
}

export const api = {
  events: (params: Record<string, string | number> = {}) => {
    const qs = new URLSearchParams(
      Object.entries(params).map(([k, v]) => [k, String(v)]),
    ).toString()
    return getJson<EventListResponse>(`/api/v1/events${qs ? `?${qs}` : ''}`)
  },
  stats: () => getJson<DashboardStats>('/api/v1/dashboard/stats'),
  sources: () => getJson<SourceInfo[]>('/api/v1/sources'),
  runSource: (key: string) => postJson<{ status: string; key: string }>(`/api/v1/sources/${key}/run`),
  alerts: (acknowledged?: boolean) =>
    getJson<AlertInfo[]>(`/api/v1/alerts${acknowledged === undefined ? '' : `?acknowledged=${acknowledged}`}`),
  acknowledgeAlert: (id: string) => postJson<AlertInfo>(`/api/v1/alerts/${id}/acknowledge`),
}
