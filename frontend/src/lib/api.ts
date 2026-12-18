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

export interface CameraInfo {
  id: string
  key: string
  name: string
  camera_type: 'webcam' | 'rtsp' | 'file'
  source: string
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
  camera_type: string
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

// World camera catalog (Windy Webcams) — merged view with public agency cams.
// List responses are slimmed (no media URLs) to keep the 60k+ point globe
// fast; detail endpoints always include them. `src` routes detail/track calls:
// 'windy' -> /worldcams/{id}, agency sources -> /publiccams/{cid}.
export interface WorldcamFeature {
  type: 'Feature'
  id: number | string
  properties: {
    id: number | null // Windy webcam_id (null for public cams)
    cid: string // canonical 'windy:123' | 'caltrans:d7-1069'
    src: string // windy | caltrans | cars511 | …
    n: string // title
    c: string // "City, Country" | route/place
    s: string | null // active | inactive
    v: number // view count (0 for public cams)
    mk?: string // media: still | snapshot | hls
    at?: string // attribution (public cams)
    t?: string | null // thumbnail URL (detail responses only)
    pr?: string | null // higher-res preview still (detail responses only)
    p?: string | null // player (24h timelapse embed) URL (Windy detail only)
    stream?: string | null // HLS stream URL (public cams with video)
    camera_id?: string | null // ORACULIS camera when tracked (detail only)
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
  id?: number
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

export interface WorldcamStats {
  enabled: boolean
  catalog_total: number
  active_total: number
  tracked_total: number
  cells_done: number
  cells_pending: number
  sync_running: boolean
  last_sync_at: string | null
  last_result: { requests_used: number; cams_upserted: number; aborted: string | null }
}

// Notifications (Phase 6: #111 ntfy, #112 webhooks)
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

// Admin observability (Phase 6)
export interface AdminMetrics {
  uptime_seconds: number
  total: number
  by_status: Record<string, number>
  by_method: Record<string, number>
  top_paths: { path: string; count: number; errors: number; avg_ms: number; max_ms: number }[]
  last_request_at: number | null
}

export interface AdminJob {
  id: string
  name: string
  trigger: string
  next_run_at: string | null
  pending: boolean
}

export interface AdminSystem {
  cpu_percent: number
  cpu_cores: number
  memory_percent: number
  memory_used_gb: number
  memory_total_gb: number
  disk_percent: number
  disk_free_gb: number
  process: { cpu_percent: number; rss_mb: number; threads: number }
  gpu: {
    name: string
    utilization_percent: number
    memory_used_mb: number
    memory_total_mb: number
    temperature_c: number
  } | null
}

// GEOINT layers + offline tile cache (#54–#56)
export interface GeoLayerInfo {
  id: string
  name: string
  description: string | null
  color: string
  feature_count: number
  created_at: string
  data?: GeoJSON.FeatureCollection
}

export interface GeoTileStats {
  tiles: number
  size_mb: number
  styles: Record<string, number>
  root: string
  offline_ready: boolean
}

export interface GeoStats {
  layers: number
  layer_features: number
  tile_cache: GeoTileStats
  max_import_features: number
  tile_styles: string[]
  tile_url_template: string
}

// AI Engine (Phase 3)
export interface AIStatus {
  ollama_available: boolean
  base_url: string
  chat_model: string
  embed_model: string
  semantic_search: boolean
  engine: string
}

export interface AISearchResponse {
  engine: string
  filters: Record<string, unknown>
  fts_used: boolean
  semantic_used: boolean
  total: number
  items: EventItem[]
  semantic_items: EventItem[]
}

export interface AISummaryResponse {
  engine: string
  summary: string
  stats: Record<string, unknown>
}

export interface ReportInfo {
  id: string
  title: string
  engine: string
  event_count: number
  created_at: string
  content_md?: string
}

export interface AIChatResponse {
  engine: string
  message: string
}

export interface ReliabilityInfo {
  formula: string
  sources: Record<string, { score: number; consecutive_failures: number; events_24h: number }>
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

  // Notifications (Phase 6)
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

  // Admin observability (Phase 6)
  adminSystem: () => getJson<AdminSystem>('/api/v1/admin/system'),
  adminMetrics: () => getJson<AdminMetrics>('/api/v1/admin/metrics'),
  adminJobs: () => getJson<AdminJob[]>('/api/v1/admin/jobs'),
  runAdminJob: (id: string) =>
    postJson<{ triggered: boolean; id: string }>(`/api/v1/admin/jobs/${encodeURIComponent(id)}/run`),
  adminLogs: (limit = 100, level = 'INFO') =>
    getJson<{ level: string; count: number; lines: string[] }>(`/api/v1/admin/logs?limit=${limit}&level=${level}`),
  adminConfig: () =>
    getJson<{ environment: string; version: string; database: string; values: Record<string, unknown> }>(
      '/api/v1/admin/config',
    ),
  adminModules: () =>
    getJson<{ key: string; name: string; phase: number; enabled: boolean; sources?: Record<string, boolean> }[]>(
      '/api/v1/admin/modules',
    ),
  adminPlugins: () =>
    getJson<{ file: string; key: string; name: string; version: string; description: string; enabled: boolean }[]>(
      '/api/v1/admin/plugins',
    ),
  adminModels: () =>
    getJson<{ name: string; size_mb: number; sha256: string; loaded: boolean; modified_at: string }[]>(
      '/api/v1/admin/models',
    ),
  adminConnectivity: () =>
    getJson<{ internet: boolean; mode: string; tile_cache: GeoTileStats; checked_at: string }>(
      '/api/v1/admin/connectivity',
    ),

  // Cameras (Phase 2)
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

  // World camera catalog (Windy Webcams)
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
  worldcam: (webcamId: number) => getJson<WorldcamFeature>(`/api/v1/worldcams/${webcamId}`),
  publiccamDetail: (canonical: string) =>
    getJson<WorldcamFeature>(`/api/v1/publiccams/${encodeURIComponent(canonical)}`),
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
  worldcamStats: () => getJson<WorldcamStats>('/api/v1/worldcams/stats'),
  startWorldcamSync: () => postJson<{ started: boolean; running: boolean }>('/api/v1/worldcams/sync'),
  trackWorldcam: (webcamId: number) =>
    postJson<{ tracked: boolean; camera: CameraInfo }>(`/api/v1/worldcams/${webcamId}/track`),
  untrackWorldcam: (webcamId: number) =>
    sendJson<{ tracked: boolean }>('DELETE', `/api/v1/worldcams/${webcamId}/track`),

  // GEOINT layers + offline tiles (#54–#56)
  geoLayers: (includeData = false) =>
    getJson<GeoLayerInfo[]>(`/api/v1/geo/layers${includeData ? '?include_data=true' : ''}`),
  geoLayer: (id: string) => getJson<GeoLayerInfo>(`/api/v1/geo/layers/${id}`),
  importGeoLayer: (payload: {
    name: string
    description?: string | null
    color?: string
    data: GeoJSON.FeatureCollection
  }) => sendJson<{ id: string; name: string; feature_count: number }>('POST', '/api/v1/geo/layers', payload),
  deleteGeoLayer: (id: string) =>
    sendJson<{ deleted: boolean; id: string }>('DELETE', `/api/v1/geo/layers/${id}`),
  geoStats: () => getJson<GeoStats>('/api/v1/geo/stats'),
  geoTileStats: () => getJson<GeoTileStats>('/api/v1/geo/tiles/stats'),
  purgeGeoTiles: () => sendJson<{ purged_tiles: number }>('DELETE', '/api/v1/geo/tiles'),
  geoEventExportUrl: (hours = 24) =>
    apiUrl(`/api/v1/geo/export/events?since_hours=${hours}&download=true`),
  geoCameraExportUrl: () => apiUrl('/api/v1/geo/export/cameras?download=true'),

  // AI engine (Phase 3)
  aiStatus: () => getJson<AIStatus>('/api/v1/ai/status'),
  aiSearch: (query: string, limit = 20) =>
    sendJson<AISearchResponse>('POST', '/api/v1/ai/search', { query, limit }),
  aiSummarize: (sinceHours = 24, type?: string) =>
    sendJson<AISummaryResponse>('POST', '/api/v1/ai/summarize', {
      since_hours: sinceHours,
      type: type ?? null,
    }),
  aiGenerateReport: (title: string | null, sinceHours = 24) =>
    sendJson<{ id: string; title: string; engine: string; event_count: number }>(
      'POST',
      '/api/v1/ai/report',
      { title, since_hours: sinceHours },
    ),
  aiReports: () => getJson<ReportInfo[]>('/api/v1/ai/reports'),
  aiReport: (id: string) => getJson<ReportInfo>(`/api/v1/ai/reports/${id}`),
  aiChat: (messages: { role: string; content: string }[]) =>
    sendJson<AIChatResponse>('POST', '/api/v1/ai/chat', { messages }),
  aiReliability: () => getJson<ReliabilityInfo>('/api/v1/ai/reliability'),
  aiAnalyzeAnomalies: () =>
    sendJson<{ anomalies: unknown[]; persisted: number }>('POST', '/api/v1/ai/analyze/anomalies'),
  aiAnalyzeCorrelations: () =>
    sendJson<{ groups: unknown[]; persisted: number }>('POST', '/api/v1/ai/analyze/correlations'),

  // Investigation workspace (Phase 6: #114–#126)
  cases: () => getJson<CaseInfo[]>('/api/v1/cases'),
  caseDetail: (id: string) => getJson<CaseDetail>(`/api/v1/cases/${id}`),
  createCase: (payload: { title: string; severity?: string; description?: string }) =>
    sendJson<CaseInfo>('POST', '/api/v1/cases', payload),
  closeCase: (id: string) => postJson<{ status: string }>(`/api/v1/cases/${id}/close`),
  addCaseNote: (id: string, content: string, author?: string) =>
    sendJson<unknown>('POST', `/api/v1/cases/${id}/notes`, { content, author: author ?? null }),
  attachCaseEvent: (id: string, eventId: string, note?: string) =>
    sendJson<unknown>('POST', `/api/v1/cases/${id}/events`, { event_id: eventId, note: note ?? null }),
  caseTimeline: (id: string) =>
    getJson<{ case: string; entries: CaseTimelineEntry[] }>(`/api/v1/cases/${id}/timeline`),
  caseGraph: (id: string) => getJson<CaseGraph>(`/api/v1/cases/${id}/graph`),
  generateCaseReport: (id: string) =>
    postJson<{ id: string; title: string; content_md: string }>(`/api/v1/cases/${id}/report`),
  caseExportUrl: (id: string, format: 'json' | 'csv' | 'md' | 'pdf') =>
    apiUrl(`/api/v1/cases/${id}/export?format=${format}`),
  caseEvidence: (id: string) => getJson<CaseEvidence[]>(`/api/v1/cases/${id}/evidence`),
  uploadCaseEvidence: async (id: string, file: File) => {
    const body = new FormData()
    body.append('file', file)
    const response = await fetch(apiUrl(`/api/v1/cases/${id}/evidence`), { method: 'POST', body })
    if (!response.ok) throw new Error(`Upload failed (${response.status})`)
    return (await response.json()) as { id: string; filename: string; sha256: string }
  },
  verifyCaseEvidence: (id: string, evidenceId: string) =>
    postJson<{ ok: boolean; expected: string; actual: string }>(
      `/api/v1/cases/${id}/evidence/${evidenceId}/verify`,
    ),
  deleteCaseEvidence: (id: string, evidenceId: string) =>
    sendJson<{ deleted: boolean }>('DELETE', `/api/v1/cases/${id}/evidence/${evidenceId}`),

  // Bookmarks + correlation graph (Phase 6: #115, #119)
  bookmarks: () => getJson<BookmarkInfo[]>('/api/v1/bookmarks'),
  bookmarkEvent: (eventId: string, note?: string) =>
    sendJson<BookmarkInfo>('POST', `/api/v1/bookmarks/${eventId}`, { note: note ?? null }),
  removeBookmark: (eventId: string) =>
    sendJson<{ deleted: boolean }>('DELETE', `/api/v1/bookmarks/${eventId}`),
  graphOverview: () =>
    getJson<{ groups: CorrelationGroup[]; generated_at: string }>('/api/v1/graph/overview'),

  // Backups + data management (Phase 6: #132, #141)
  adminBackups: () => getJson<BackupInfo[]>('/api/v1/admin/backups'),
  createBackup: () => postJson<BackupInfo>('/api/v1/admin/backups'),
  deleteBackup: (name: string) =>
    sendJson<{ deleted: boolean }>('DELETE', `/api/v1/admin/backups/${encodeURIComponent(name)}`),
  adminData: () =>
    getJson<{
      retention_days: number
      counts: Record<string, number>
      backup_dir: string
    }>('/api/v1/admin/data'),
  purgeData: (payload: { scope: string; older_than_days: number; confirm: boolean }) =>
    sendJson<{ purged: Record<string, number> }>('POST', '/api/v1/admin/data/purge', payload),
}

export interface CaseInfo {
  id: string
  key: string
  title: string
  status: string
  severity: string
  created_at: string
}

export interface CaseTimelineEntry {
  kind: string
  at: string
  title: string
  detail: string
  id?: string
  severity?: string
}

export interface CaseDetail extends CaseInfo {
  description: string | null
  events?: { id: string; title: string; severity: string; occurred_at: string }[]
  notes?: { content: string; author: string | null; created_at: string }[]
}

export interface CaseEvidence {
  id: string
  filename: string
  content_type: string | null
  size_bytes: number
  sha256: string
  encrypted: boolean
  created_at: string
}

export interface CaseGraph {
  nodes: { id: string; label: string; kind: string; severity: string; type?: string }[]
  edges: { from: string; to: string; kind: string }[]
}

export interface BookmarkInfo {
  id: string
  event_id: string
  note: string | null
  created_at: string
  event: { title: string; type: string; severity: string; occurred_at: string | null }
}

export interface CorrelationGroup {
  id: string
  types: string[]
  sources: string[]
  nodes: { id: string; label: string; kind: string; severity: string; type?: string; source_key?: string }[]
  edges: { from: string; to: string; kind: string }[]
}

export interface BackupInfo {
  name: string
  size_bytes: number
  created_at?: string
  modified_at?: string
  pruned?: number
}
