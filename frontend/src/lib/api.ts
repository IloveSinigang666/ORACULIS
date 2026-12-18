/** Typed API client for the ORACULIS backend (same-origin via Vite proxy / nginx). */

import { apiUrl } from './apiUrl'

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

/** Camera responses never expose the configured source (write-only on create/update). */
export interface CameraInfo {
  id: string
  key: string
  name: string
  camera_type: 'world' | 'rtsp'
  location_name: string | null
  lat: number | null
  lon: number | null
  enabled: boolean
  status: string
  last_frame_at: string | null
  last_error: string | null
  motion_enabled: boolean
  detect_enabled: boolean
  detection_classes: string[] | null
  privacy_masks: { x: number; y: number; w: number; h: number }[] | null
  motion_cooldown_sec: number
  detection_interval_sec: number
  target_fps: number
  record_enabled: boolean
  pre_event_seconds: number
  post_event_seconds: number
  enhance_enabled: boolean
  mediamtx_path: string | null
  running: boolean
}

export interface CameraStatus {
  camera_id: string
  status: string
  running: boolean
  stats: {
    measured_fps: number
    width: number | null
    height: number | null
    obstruction: string | boolean | null
    drops: number
  } | null
  mediamtx: { enabled: boolean; webrtc_url: string | null }
}

export interface RecordingInfo {
  id: string
  camera_id: string
  trigger: string
  started_at: string
  duration_sec: number
  size_bytes: number
}

export interface PrivacyMask {
  x: number
  y: number
  w: number
  h: number
}

export interface CameraCreatePayload {
  name: string
  camera_type: 'world' | 'rtsp'
  source: string
  lat?: number | null
  lon?: number | null
  enabled?: boolean
  motion_enabled?: boolean
  detect_enabled?: boolean
  motion_cooldown_sec?: number
  detection_interval_sec?: number
  target_fps?: number
  privacy_masks?: PrivacyMask[]
  record_enabled?: boolean
  enhance_enabled?: boolean
  mediamtx_path?: string
}

// Live public camera catalog (agency HLS streams only).
// `cid` is the canonical id used for detail/track calls.
export interface WorldcamFeature {
  type: 'Feature'
  id?: number | string
  properties: {
    id: number | null
    cid: string
    src: string // caltrans | cars511 | …
    n: string // title
    c: string // route/place
    s: string | null // active | inactive
    v: number
    mk?: string // media: always hls
    at?: string // attribution
    stream?: string | null // HLS stream URL (detail responses only)
    camera_id?: string | null // ORACULIS camera when tracked (detail only)
    dist_km?: number // nearest-cam responses only
    tr: 0 | 1 // tracked
  }
  geometry: { type: 'Point'; coordinates: [number, number] }
}

export interface WorldcamListResponse {
  total: number
  type: 'FeatureCollection'
  features: WorldcamFeature[]
}

// Server-side cluster feature (GET /worldcams/clusters): a bubble with `cnt`
// cams, or an individual slim point when a cell holds a single cam.
export interface WorldcamClusterFeature {
  type: 'Feature'
  id?: number | string | null
  properties:
    | ({ cnt: number; lab: string } & Record<string, never>)
    | WorldcamFeature['properties']
  geometry: { type: 'Point'; coordinates: [number, number] }
}

export interface WorldcamClusterResponse {
  total: number
  type: 'FeatureCollection'
  features: WorldcamClusterFeature[]
}

// Playback ladder for one public cam (GET /publiccams/{cid}/stream):
// webrtc (sub-second WHEP via MediaMTX) -> bridge LL-HLS -> direct HLS -> still.
export interface StreamLadder {
  mode: 'webrtc' | 'hls' | 'still'
  cid: string
  attribution: string | null
  source_url: string | null
  still_url: string | null
  whep_url: string | null
  hls_url: string | null
  webrtc: boolean
}

export interface NearbyCamsResponse {
  total: number
  type: 'FeatureCollection'
  features: WorldcamFeature[]
}

// Notifications (ntfy + webhooks)
export interface NotificationChannelInfo {
  id: string
  key: string
  name: string
  kind: 'ntfy' | 'webhook'
  target: string
  has_secret: boolean
  min_severity: number
  enabled: boolean
  delivery_count: number
  failure_count: number
  last_success_at: string | null
  last_error: string | null
  created_at: string
}

export interface NotificationDeliveryInfo {
  id: string
  channel: string
  status: string
  attempts: number
  detail: string | null
  alert_id: string | null
  created_at: string
}

async function getJson<T>(url: string): Promise<T> {
  const response = await fetch(apiUrl(url))
  if (!response.ok) throw new Error(`GET ${url} -> ${response.status}`)
  return (await response.json()) as T
}

async function postJson<T>(url: string): Promise<T> {
  const response = await fetch(apiUrl(url), { method: 'POST' })
  if (!response.ok) throw new Error(`POST ${url} -> ${response.status}`)
  return (await response.json()) as T
}

async function sendJson<T>(method: 'POST' | 'PATCH' | 'DELETE', url: string, body?: unknown): Promise<T> {
  const response = await fetch(apiUrl(url), {
    method,
    headers: body !== undefined ? { 'Content-Type': 'application/json' } : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  })
  if (!response.ok) throw new Error(`${method} ${url} -> ${response.status}`)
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

  // Notifications
  notifyChannels: () => getJson<NotificationChannelInfo[]>('/api/v1/notify/channels'),
  createNotifyChannel: (payload: {
    name: string
    kind: 'ntfy' | 'webhook'
    target: string
    secret?: string | null
    min_severity?: number
    enabled?: boolean
  }) => sendJson<NotificationChannelInfo>('POST', '/api/v1/notify/channels', payload),
  updateNotifyChannel: (id: string, patch: Partial<{ name: string; target: string; secret: string; min_severity: number; enabled: boolean }>) =>
    sendJson<NotificationChannelInfo>('PATCH', `/api/v1/notify/channels/${id}`, patch),
  deleteNotifyChannel: (id: string) =>
    sendJson<{ deleted: boolean }>('DELETE', `/api/v1/notify/channels/${id}`),
  testNotifyChannel: (id: string) =>
    postJson<{ delivered: boolean; detail: string }>(`/api/v1/notify/channels/${id}/test`),
  notifyDeliveries: () => getJson<NotificationDeliveryInfo[]>('/api/v1/notify/deliveries?limit=50'),
  notifyStats: () =>
    getJson<{ channels: number; enabled: number; sent: number; failed: number }>('/api/v1/notify/stats'),

  // Cameras (live streams)
  cameras: () => getJson<CameraInfo[]>('/api/v1/cameras'),
  createCamera: (payload: CameraCreatePayload) =>
    sendJson<CameraInfo>('POST', '/api/v1/cameras', payload),
  updateCamera: (id: string, patch: Partial<CameraCreatePayload>) =>
    sendJson<CameraInfo>('PATCH', `/api/v1/cameras/${id}`, patch),
  deleteCamera: (id: string) => sendJson<{ deleted: boolean }>('DELETE', `/api/v1/cameras/${id}`),
  startCamera: (id: string) => postJson<CameraInfo>(`/api/v1/cameras/${id}/start`),
  stopCamera: (id: string) => postJson<CameraInfo>(`/api/v1/cameras/${id}/stop`),
  cameraStatus: (id: string) => getJson<CameraStatus>(`/api/v1/cameras/${id}/status`),
  recordings: (id: string) => getJson<RecordingInfo[]>(`/api/v1/cameras/${id}/recordings`),
  recordNow: (id: string, seconds = 10) =>
    postJson<{ recording: boolean }>(`/api/v1/cameras/${id}/record?seconds=${seconds}`),
  recordingUrl: (cameraId: string, recordingId: string) =>
    apiUrl(`/api/v1/cameras/${cameraId}/recordings/${recordingId}/download`),

  // Live public camera catalog
  worldcamClusters: (params: Record<string, string | number | boolean> = {}) => {
    const qs = new URLSearchParams(
      Object.entries(params).map(([key, value]) => [key, String(value)]),
    ).toString()
    return getJson<WorldcamClusterResponse>(`/api/v1/worldcams/clusters${qs ? `?${qs}` : ''}`)
  },
  worldcams: (params: Record<string, string | number | boolean> = {}) => {
    const qs = new URLSearchParams(
      Object.entries(params).map(([k, v]) => [k, String(v)]),
    ).toString()
    return getJson<WorldcamListResponse>(`/api/v1/worldcams${qs ? `?${qs}` : ''}`)
  },
  publiccamDetail: (canonical: string) =>
    getJson<WorldcamFeature>(`/api/v1/publiccams/${encodeURIComponent(canonical)}`),
  publiccamStream: (canonical: string) =>
    getJson<StreamLadder>(`/api/v1/publiccams/${encodeURIComponent(canonical)}/stream`),
  worldcamsNearest: (lat: number, lon: number, limit = 6) =>
    getJson<NearbyCamsResponse>(
      `/api/v1/worldcams/nearest?lat=${lat}&lon=${lon}&limit=${limit}`,
    ),
  trackPubliccam: (canonical: string) =>
    postJson<{ tracked: boolean; camera: CameraInfo }>(
      `/api/v1/publiccams/${encodeURIComponent(canonical)}/track`,
    ),
  untrackPubliccam: (canonical: string) =>
    sendJson<{ tracked: boolean }>(
      'DELETE',
      `/api/v1/publiccams/${encodeURIComponent(canonical)}/track`,
    ),
  publiccamSources: () =>
    getJson<
      {
        key: string
        name: string
        licence_kind: string
        attribution: string
        enabled: boolean
        interval_s: number
        run_count: number
        last_run_at: string | null
        last_duration_ms: number | null
        last_ok_at: string | null
        last_error: string | null
        camera_count: number
        online_count: number
        live_count: number
        duplicates_hidden: number
      }[]
    >('/api/v1/publiccams/sources'),
  syncPubliccamSource: (key: string) =>
    postJson<{ started: boolean; source: string }>(
      `/api/v1/publiccams/sources/${encodeURIComponent(key)}/sync`,
    ),
}
