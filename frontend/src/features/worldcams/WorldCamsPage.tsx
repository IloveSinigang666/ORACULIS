import { useCallback, useEffect, useRef, useState } from 'react'
import maplibregl from 'maplibre-gl'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import 'maplibre-gl/dist/maplibre-gl.css'

import { api, type WorldcamFeature, type WorldcamStats } from '../../lib/api'

const DEMO_TILES_STYLE = 'https://demotiles.maplibre.org/style.json'

// Greyscale basemap family (Esri Canvas) — matches the UI theme: dark grey,
// not pitch black. Satellite comes desaturated via raster-saturation.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
function esriGrayStyle(name: 'dark' | 'light'): any {
  const variant = name === 'dark' ? 'Dark' : 'Light'
  return {
    version: 8,
    name: `oraculis-worldcams-${variant.toLowerCase()}-gray`,
    sources: {
      base: {
        type: 'raster',
        tiles: [
          `https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_${variant}_Gray_Base/MapServer/tile/{z}/{y}/{x}`,
        ],
        tileSize: 256,
        maxzoom: 16,
        attribution: 'Esri, HERE, Garmin, FAO, NOAA, USGS',
      },
      labels: {
        type: 'raster',
        tiles: [
          `https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_${variant}_Gray_Reference/MapServer/tile/{z}/{y}/{x}`,
        ],
        tileSize: 256,
        maxzoom: 16,
      },
    },
    layers: [
      { id: 'esri-gray-base', type: 'raster', source: 'base' },
      { id: 'esri-gray-labels', type: 'raster', source: 'labels' },
    ],
  }
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
const SATELLITE_STYLE: any = {
  version: 8,
  name: 'oraculis-worldcams-satellite',
  sources: {
    esri: {
      type: 'raster',
      tiles: [
        'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',
      ],
      tileSize: 256,
      attribution: 'Imagery © Esri, Maxar, Earthstar Geographics',
    },
  },
  layers: [
    {
      id: 'esri-satellite',
      type: 'raster',
      source: 'esri',
      paint: { 'raster-saturation': -1, 'raster-brightness-max': 1.05 },
    },
  ],
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
const BASEMAPS: Record<string, any> = {
  grey: esriGrayStyle('dark'),
  light: esriGrayStyle('light'),
  satellite: SATELLITE_STYLE,
}

/** Page size for the catalog scan: the globe loads every matching cam in pages. */
const PAGE_SIZE = 25000
const BBOX_ZOOM_THRESHOLD = 4.5

// Greyscale camera bubbles: light greys on the charcoal basemap —
// tracked cams read as bright white points.
const CLUSTER_COLOR = '#8f8f8f'
const CLUSTER_COLOR_DENSE = '#c2c2c2'
const CLUSTER_COLOR_TOP = '#e8e8e8'
const POINT_STROKE = '#262626'

function emptyFC(): GeoJSON.FeatureCollection<GeoJSON.Point> {
  return { type: 'FeatureCollection', features: [] }
}

function addGlobeLayers(map: maplibregl.Map) {
  map.addSource('worldcams', {
    type: 'geojson',
    data: emptyFC(),
    cluster: true,
    clusterRadius: 45,
    clusterMaxZoom: 12,
  })

  map.addLayer({
    id: 'wc-clusters',
    type: 'circle',
    source: 'worldcams',
    filter: ['has', 'point_count'],
    paint: {
      'circle-color': [
        'step',
        ['get', 'point_count'],
        CLUSTER_COLOR,
        100,
        CLUSTER_COLOR_DENSE,
        750,
        CLUSTER_COLOR_TOP,
      ],
      'circle-radius': ['step', ['get', 'point_count'], 14, 25, 19, 100, 26, 750, 34],
      'circle-opacity': 0.85,
      'circle-stroke-width': 2,
      'circle-stroke-color': POINT_STROKE,
    },
  })

  map.addLayer({
    id: 'wc-cluster-count',
    type: 'symbol',
    source: 'worldcams',
    filter: ['has', 'point_count'],
    layout: {
      'text-field': ['get', 'point_count_abbreviated'],
      'text-font': ['DIN Off Pro Bold', 'Noto Sans Bold'],
      'text-size': 12,
    },
    paint: { 'text-color': '#1a1a1a' },
  })

  map.addLayer({
    id: 'wc-points',
    type: 'circle',
    source: 'worldcams',
    filter: ['!', ['has', 'point_count']],
    paint: {
      'circle-radius': ['case', ['==', ['get', 'tr'], 1], 8, 4],
      'circle-color': ['case', ['==', ['get', 'tr'], 1], '#ffffff', CLUSTER_COLOR_DENSE],
      'circle-opacity': 0.9,
      'circle-stroke-width': 1.5,
      'circle-stroke-color': POINT_STROKE,
    },
  })
}

function featureToGeoJSON(features: WorldcamFeature[]): GeoJSON.FeatureCollection<GeoJSON.Point> {
  return { type: 'FeatureCollection', features }
}

export function WorldCamsPage() {
  const containerRef = useRef<HTMLDivElement>(null)
  const mapRef = useRef<maplibregl.Map | null>(null)
  const readyRef = useRef(false)
  const fetchSeq = useRef(0)

  const [selected, setSelected] = useState<WorldcamFeature | null>(null)
  const [searchInput, setSearchInput] = useState('')
  const [search, setSearch] = useState('')
  const [liveOnly, setLiveOnly] = useState(true)
  const [basemap, setBasemap] = useState<'grey' | 'light' | 'satellite'>('grey')
  const [selection, setSelection] = useState<WorldcamFeature[]>([])
  const [trackProgress, setTrackProgress] = useState<{ done: number; total: number } | null>(null)

  const queryClient = useQueryClient()

  const { data: stats, refetch: refetchStats } = useQuery({
    queryKey: ['worldcam-stats'],
    queryFn: api.worldcamStats,
    refetchInterval: (query) => (query.state.data?.sync_running ? 5_000 : 30_000),
  })

  const [geoData, setGeoData] = useState<GeoJSON.FeatureCollection<GeoJSON.Point>>(emptyFC)
  const [total, setTotal] = useState(0)
  const [loadingProgress, setLoadingProgress] = useState<{ loaded: number; total: number } | null>(
    null,
  )

  // Debounce search input
  useEffect(() => {
    const t = setTimeout(() => setSearch(searchInput.trim()), 400)
    return () => clearTimeout(t)
  }, [searchInput])

  // Debounced data fetch: every matching cam is loaded in pages of PAGE_SIZE —
  // the entire globe at low zoom, and the complete viewport at high zoom.
  const fetchData = useCallback(
    async (map: maplibregl.Map) => {
      const seq = ++fetchSeq.current
      const zoom = map.getZoom()
      const params: Record<string, string | number | boolean> = { live_only: liveOnly }
      if (search) params.search = search
      if (zoom >= BBOX_ZOOM_THRESHOLD) {
        const b = map.getBounds()
        const west = Math.max(-180, b.getWest())
        const east = Math.min(180, b.getEast())
        params.bbox = `${west.toFixed(3)},${b.getSouth().toFixed(3)},${east.toFixed(3)},${b.getNorth().toFixed(3)}`
      }

      const collected: WorldcamFeature[] = []
      let offset = 0
      try {
        setLoadingProgress({ loaded: 0, total: 0 })
        for (let page = 0; page < 8; page += 1) {
          const data = await api.worldcams({ ...params, limit: PAGE_SIZE, offset })
          if (seq !== fetchSeq.current) return
          collected.push(...data.features)
          offset += data.features.length
          setGeoData(featureToGeoJSON([...collected]))
          setTotal(data.total)
          setLoadingProgress({ loaded: collected.length, total: data.total })
          if (data.features.length === 0 || offset >= data.total) break
        }
      } catch {
        /* transient network error — keep the previous layer */
      } finally {
        if (seq === fetchSeq.current) setLoadingProgress(null)
      }
    },
    [liveOnly, search],
  )

  // Init map once
  useEffect(() => {
    if (!containerRef.current || mapRef.current) return
    const map = new maplibregl.Map({
      container: containerRef.current,
      style: BASEMAPS.grey,
      center: [10, 25],
      zoom: 1.6,
      attributionControl: { compact: true },
    })
    map.addControl(new maplibregl.NavigationControl({ showCompass: true }), 'top-right')
    mapRef.current = map

    map.on('error', () => {
      // Basemap unreachable -> keyless demo tiles (once)
      if (!readyRef.current) map.setStyle(DEMO_TILES_STYLE)
    })

    map.on('load', () => {
      readyRef.current = true
      try {
        map.setProjection({ type: 'globe' })
      } catch {
        /* older MapLibre without globe */
      }
      addGlobeLayers(map)

      map.on('click', 'wc-clusters', (e) => {
        const feature = e.features?.[0]
        const clusterId = feature?.properties?.cluster_id
        if (clusterId === undefined) return
        const source = map.getSource('worldcams') as maplibregl.GeoJSONSource
        void source.getClusterLeaves(clusterId as number, 400, 0).then((leaves) => {
          if (!leaves?.length) return
          const bounds = new maplibregl.LngLatBounds()
          for (const leaf of leaves) {
            bounds.extend((leaf.geometry as GeoJSON.Point).coordinates as [number, number])
          }
          map.fitBounds(bounds, { padding: 80, duration: 800, maxZoom: 14 })
        })
      })

      map.on('click', 'wc-points', (e) => {
        const feature = e.features?.[0]
        if (!feature) return
        const props = feature.properties as unknown as WorldcamFeature['properties']
        const cast = { ...feature, properties: props } as unknown as WorldcamFeature
        // Shift-click = multi-select for the camera wall (Track all).
        if (e.originalEvent instanceof MouseEvent && e.originalEvent.shiftKey) {
          setSelection((prev) => {
            const exists = prev.some((f) => f.properties.id === props.id)
            return exists
              ? prev.filter((f) => f.properties.id !== props.id)
              : [...prev, cast]
          })
          return
        }
        setSelected(cast)
      })

      for (const layer of ['wc-clusters', 'wc-points']) {
        map.on('mouseenter', layer, () => {
          map.getCanvas().style.cursor = 'pointer'
        })
        map.on('mouseleave', layer, () => {
          map.getCanvas().style.cursor = ''
        })
      }

      void fetchDataRef.current(map)
    })

    let fetchTimer: ReturnType<typeof setTimeout> | null = null
    const scheduleFetch = () => {
      if (!readyRef.current) return
      if (fetchTimer) clearTimeout(fetchTimer)
      fetchTimer = setTimeout(() => void fetchDataRef.current(map), 500)
    }
    map.on('moveend', scheduleFetch)

    return () => {
      if (fetchTimer) clearTimeout(fetchTimer)
      map.remove()
      mapRef.current = null
      readyRef.current = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Push fetched features into the cluster layer
  useEffect(() => {
    const map = mapRef.current
    if (!map || !readyRef.current) return
    ;(map.getSource('worldcams') as maplibregl.GeoJSONSource | undefined)?.setData(geoData)
  }, [geoData])

  // Refetch when filters change
  useEffect(() => {
    const map = mapRef.current
    if (!map || !readyRef.current) return
    void fetchData(map)
  }, [liveOnly, search, fetchData])

  // Basemap switcher — rebuild the cluster layers after the style swap.
  useEffect(() => {
    const map = mapRef.current
    if (!map || !readyRef.current) return
    map.setStyle(BASEMAPS[basemap])
    map.once('styledata', () => {
      readyRef.current = true
      if (!map.getSource('worldcams')) {
        addGlobeLayers(map)
        ;(map.getSource('worldcams') as maplibregl.GeoJSONSource | undefined)?.setData(geoData)
      }
      try {
        map.setProjection({ type: 'globe' })
      } catch {
        /* older MapLibre without globe */
      }
    })
  }, [basemap, geoData])

  const invalidateCameras = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: ['cameras'] })
    void refetchStats()
    // Refresh the globe layer so tracked points flip to white immediately.
    const map = mapRef.current
    if (map && readyRef.current) void fetchData(map)
  }, [queryClient, refetchStats, fetchData])

  // Latest fetchData for callbacks registered once at init (no stale closures).
  const fetchDataRef = useRef(fetchData)
  fetchDataRef.current = fetchData

  // Multi-select -> camera wall: sequentially register each selected cam.
  const trackAll = useMutation({
    mutationFn: async (cams: WorldcamFeature[]) => {
      let ok = 0
      let failed = 0
      for (let i = 0; i < cams.length; i++) {
        setTrackProgress({ done: i + 1, total: cams.length })
        try {
          await api.trackWorldcam(cams[i].properties.id)
          ok += 1
        } catch {
          failed += 1
        }
      }
      return { ok, failed }
    },
    onSuccess: ({ ok, failed }) => {
      invalidateCameras()
      setSelection([])
      setTrackProgress(null)
      if (failed > 0) console.warn(`Track all: ${ok} tracked, ${failed} failed`)
    },
    onError: () => setTrackProgress(null),
  })

  return (
    <div className="relative h-full overflow-hidden rounded-xl border border-slate-800">
      <div ref={containerRef} className="h-full w-full" />

      {/* Toolbar: search + filters + sync */}
      <div className="absolute left-3 top-3 flex max-w-[calc(100%-5rem)] items-center gap-2 rounded-lg border border-slate-800 bg-[#1b1b1b]/90 px-2.5 py-2">
        <input
          value={searchInput}
          onChange={(e) => setSearchInput(e.target.value)}
          placeholder="Search city or place…"
          className="w-44 rounded border border-slate-700 bg-[#1b1b1b] px-2 py-1 text-xs text-slate-200 placeholder-slate-500 focus:border-sky-500 focus:outline-none"
        />
        <button
          onClick={() => setLiveOnly((v) => !v)}
          className={`rounded px-2 py-0.5 text-[10px] ${
            liveOnly ? 'bg-sky-500/20 text-sky-300' : 'text-slate-400 hover:text-slate-200'
          }`}
        >
          Active only
        </button>
        <span className="h-4 w-px bg-slate-700" />
        {(['grey', 'light', 'satellite'] as const).map((name) => (
          <button
            key={name}
            onClick={() => setBasemap(name)}
            className={`rounded px-2 py-0.5 text-[10px] capitalize ${
              basemap === name ? 'bg-sky-500/20 text-sky-300' : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            {name}
          </button>
        ))}
        <span className="h-4 w-px bg-slate-700" />
        <SyncButton stats={stats} onDone={invalidateCameras} />
        <span className="h-4 w-px bg-slate-700" />
        <span className="text-[10px] text-slate-500">shift-click: multi-select</span>
      </div>

      {/* Selection action bar (camera wall) */}
      {selection.length > 0 && (
        <div className="absolute bottom-14 left-1/2 flex -translate-x-1/2 items-center gap-3 rounded-lg border border-slate-700 bg-[#1b1b1b]/95 px-3 py-2 shadow-xl">
          <span className="text-xs text-slate-200">
            {trackProgress
              ? `Tracking ${trackProgress.done}/${trackProgress.total}…`
              : `${selection.filter((f) => f.properties.tr !== 1).length} of ${selection.length} untracked`}
          </span>
          <button
            onClick={() => trackAll.mutate(selection.filter((f) => f.properties.tr !== 1))}
            disabled={trackAll.isPending}
            className="rounded bg-slate-200 px-2.5 py-1 text-xs font-medium text-slate-900 hover:bg-white disabled:opacity-50"
          >
            Track all
          </button>
          <button
            onClick={() => setSelection([])}
            disabled={trackAll.isPending}
            className="rounded border border-slate-700 px-2 py-1 text-xs text-slate-300 hover:bg-slate-800 disabled:opacity-50"
          >
            Clear
          </button>
        </div>
      )}

      {/* Catalog counter */}
      <div className="pointer-events-none absolute bottom-3 left-3 rounded-lg border border-slate-800 bg-[#1b1b1b]/90 px-3 py-2 text-[10px] text-slate-400">
        {total === 0 ? (
          <span>Loading cams…</span>
        ) : (
          <>
            <span className="font-semibold text-sky-300">
              {geoData.features.length.toLocaleString()}
            </span>
            {geoData.features.length < total ? (
              <> of {total.toLocaleString()} cams loaded{loadingProgress ? '…' : ''}</>
            ) : (
              <> cams on globe</>
            )}
          </>
        )}
        {stats && (
          <span className="ml-2 text-slate-500">
            · catalog {stats.catalog_total.toLocaleString()} · tracked {stats.tracked_total}
          </span>
        )}
        {search && <span className="ml-2 text-amber-400">filtered: "{search}"</span>}
      </div>

      {/* Selected cam panel */}
      {selected && (
        <CamPanel
          feature={selected}
          onClose={() => setSelected(null)}
          onTracked={invalidateCameras}
        />
      )}
    </div>
  )
}

function SyncButton({ stats, onDone }: { stats?: WorldcamStats; onDone: () => void }) {
  const mutation = useMutation({
    mutationFn: api.startWorldcamSync,
    onSuccess: () => onDone(),
  })
  const running = stats?.sync_running ?? false
  return (
    <button
      onClick={() => !running && mutation.mutate()}
      disabled={running || (stats && !stats.enabled)}
      className={`rounded px-2 py-0.5 text-[10px] ${
        running ? 'bg-emerald-500/15 text-emerald-300' : 'text-slate-400 hover:text-slate-200'
      } disabled:cursor-not-allowed`}
      title={
        stats?.last_sync_at ? `Last sweep: ${new Date(stats.last_sync_at).toUTCString()}` : 'Sweep catalog'
      }
    >
      {running ? 'Syncing…' : 'Sync catalog'}
    </button>
  )
}

function CamPanel({
  feature,
  onClose,
  onTracked,
}: {
  feature: WorldcamFeature
  onClose: () => void
  onTracked: () => void
}) {
  const p = feature.properties
  const [tracking, setTracking] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // List features are slimmed for the 60k-point globe; pull the detail
  // (thumbnail + player URL) for the panel when it opens.
  const { data: detail } = useQuery({
    queryKey: ['worldcam-detail', p.id],
    queryFn: () => api.worldcam(p.id),
    staleTime: 5 * 60_000,
  })
  const d = detail?.properties
  const thumbnail = d?.t ?? p.t ?? null
  const playerUrl = d?.p ?? p.p ?? null

  const track = useMutation({
    mutationFn: () => api.trackWorldcam(p.id),
    onMutate: () => {
      setTracking(true)
      setError(null)
    },
    onSuccess: () => onTracked(),
    onError: (e) => setError(e instanceof Error ? e.message : 'Track failed'),
    onSettled: () => setTracking(false),
  })

  const untrack = useMutation({
    mutationFn: () => api.untrackWorldcam(p.id),
    onSuccess: () => onTracked(),
  })

  const tracked = p.tr === 1
  return (
    <div className="absolute right-3 top-3 w-72 overflow-hidden rounded-lg border border-slate-800 bg-[#1b1b1b]/95 shadow-xl">
      {thumbnail ? (
        <img src={thumbnail} alt={p.n} className="h-40 w-full bg-slate-900 object-cover" loading="lazy" />
      ) : (
        <div className="flex h-40 items-center justify-center bg-slate-900 text-xs text-slate-600">
          no preview
        </div>
      )}
      <div className="space-y-2 p-3">
        <div className="flex items-start justify-between gap-2">
          <div className="text-sm font-semibold text-slate-100">{p.n}</div>
          <button onClick={onClose} className="text-slate-500 hover:text-slate-300" aria-label="Close">
            ✕
          </button>
        </div>
        <div className="text-xs text-slate-400">{p.c || 'Unknown location'}</div>
        <div className="flex flex-wrap items-center gap-2 text-[10px]">
          <span className={`rounded px-1.5 py-0.5 ${p.s === 'active' ? 'bg-emerald-500/15 text-emerald-300' : 'bg-slate-800 text-slate-400'}`}>
            {p.s ?? 'unknown'}
          </span>
          <span className="text-slate-500">{p.v.toLocaleString()} views</span>
          {tracked && (
            <span className="rounded bg-violet-500/15 px-1.5 py-0.5 text-violet-300">tracked</span>
          )}
        </div>

        {error && <div className="text-[10px] text-red-400">{error}</div>}

        <div className="flex gap-2 pt-1">
          {tracked ? (
            <button
              onClick={() => untrack.mutate()}
              disabled={untrack.isPending}
              className="flex-1 rounded border border-slate-700 px-2 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
            >
              {untrack.isPending ? 'Removing…' : 'Untrack'}
            </button>
          ) : (
            <button
              onClick={() => track.mutate()}
              disabled={tracking}
              className="flex-1 rounded bg-sky-500/20 px-2 py-1.5 text-xs font-medium text-sky-300 hover:bg-sky-500/30"
            >
              {tracking ? 'Tracking…' : 'Track this'}
            </button>
          )}
          {playerUrl && (
            <a
              href={playerUrl}
              target="_blank"
              rel="noreferrer"
              className="rounded border border-slate-700 px-2 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
            >
              Live view ↗
            </a>
          )}
        </div>
        {tracked && (
          <div className="text-[10px] leading-relaxed text-slate-500">
            Pipeline active: this cam now runs YOLO detection on the Cameras page and its events join
            the intelligence feed.
          </div>
        )}
      </div>
    </div>
  )
}
