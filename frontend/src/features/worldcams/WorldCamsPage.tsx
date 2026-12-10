import { useCallback, useEffect, useRef, useState } from 'react'
import maplibregl from 'maplibre-gl'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import 'maplibre-gl/dist/maplibre-gl.css'

import { api, type WorldcamFeature, type WorldcamStats } from '../../lib/api'
import { CAMERA_COLOR } from '../../lib/constants'

const CARTO_DARK_STYLE = 'https://basemaps.cartocdn.com/gl/dark-matter-gl-style.json'
const DEMO_TILES_STYLE = 'https://demotiles.maplibre.org/style.json'

/** Globe bubbles stay dense worldwide; zoomed-in views load every cam in view. */
const GLOBAL_LIMIT = 12000
const BBOX_ZOOM_THRESHOLD = 4.5

const CLUSTER_COLOR = '#0ea5e9' // sky — "camera bubble" look
const CLUSTER_COLOR_DENSE = '#38bdf8'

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
        '#7dd3fc',
      ],
      'circle-radius': ['step', ['get', 'point_count'], 14, 25, 19, 100, 26, 750, 34],
      'circle-opacity': 0.82,
      'circle-stroke-width': 2,
      'circle-stroke-color': '#082f49',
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
    paint: { 'text-color': '#082f49' },
  })

  map.addLayer({
    id: 'wc-points',
    type: 'circle',
    source: 'worldcams',
    filter: ['!', ['has', 'point_count']],
    paint: {
      'circle-radius': ['case', ['==', ['get', 'tr'], 1], 8, 4],
      'circle-color': ['case', ['==', ['get', 'tr'], 1], CAMERA_COLOR, CLUSTER_COLOR_DENSE],
      'circle-opacity': 0.9,
      'circle-stroke-width': 1.5,
      'circle-stroke-color': '#082f49',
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

  const [selected, setSelected] = useState<WorldcamFeature | null>(null)
  const [searchInput, setSearchInput] = useState('')
  const [search, setSearch] = useState('')
  const [liveOnly, setLiveOnly] = useState(true)

  const queryClient = useQueryClient()

  const { data: stats, refetch: refetchStats } = useQuery({
    queryKey: ['worldcam-stats'],
    queryFn: api.worldcamStats,
    refetchInterval: (query) => (query.state.data?.sync_running ? 5_000 : 30_000),
  })

  const [geoData, setGeoData] = useState<GeoJSON.FeatureCollection<GeoJSON.Point>>(emptyFC)
  const [total, setTotal] = useState(0)

  // Debounce search input
  useEffect(() => {
    const t = setTimeout(() => setSearch(searchInput.trim()), 400)
    return () => clearTimeout(t)
  }, [searchInput])

  // Debounced data fetch: global top set at low zoom, full viewport at high zoom.
  const fetchData = useCallback(
    async (map: maplibregl.Map) => {
      const zoom = map.getZoom()
      const params: Record<string, string | number | boolean> = {
        limit: GLOBAL_LIMIT,
        live_only: liveOnly,
      }
      if (search) params.search = search
      if (zoom >= BBOX_ZOOM_THRESHOLD) {
        const b = map.getBounds()
        const west = Math.max(-180, b.getWest())
        const east = Math.min(180, b.getEast())
        params.bbox = `${west.toFixed(3)},${b.getSouth().toFixed(3)},${east.toFixed(3)},${b.getNorth().toFixed(3)}`
        params.limit = 25000
      }
      try {
        const data = await api.worldcams(params)
        setGeoData(featureToGeoJSON(data.features))
        setTotal(data.total)
      } catch {
        /* transient network error — keep the previous layer */
      }
    },
    [liveOnly, search],
  )

  // Init map once
  useEffect(() => {
    if (!containerRef.current || mapRef.current) return
    const map = new maplibregl.Map({
      container: containerRef.current,
      style: CARTO_DARK_STYLE,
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
        setSelected({ ...feature, properties: props } as unknown as WorldcamFeature)
      })

      for (const layer of ['wc-clusters', 'wc-points']) {
        map.on('mouseenter', layer, () => {
          map.getCanvas().style.cursor = 'pointer'
        })
        map.on('mouseleave', layer, () => {
          map.getCanvas().style.cursor = ''
        })
      }

      void fetchData(map)
    })

    let fetchTimer: ReturnType<typeof setTimeout> | null = null
    const scheduleFetch = () => {
      if (!readyRef.current) return
      if (fetchTimer) clearTimeout(fetchTimer)
      fetchTimer = setTimeout(() => void fetchData(map), 500)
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

  const invalidateCameras = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: ['cameras'] })
    void refetchStats()
  }, [queryClient, refetchStats])

  return (
    <div className="relative h-full overflow-hidden rounded-xl border border-slate-800">
      <div ref={containerRef} className="h-full w-full" />

      {/* Toolbar: search + filters + sync */}
      <div className="absolute left-3 top-3 flex max-w-[calc(100%-5rem)] items-center gap-2 rounded-lg border border-slate-800 bg-[#0a1020]/90 px-2.5 py-2">
        <input
          value={searchInput}
          onChange={(e) => setSearchInput(e.target.value)}
          placeholder="Search city or place…"
          className="w-44 rounded border border-slate-700 bg-[#0a1020] px-2 py-1 text-xs text-slate-200 placeholder-slate-500 focus:border-sky-500 focus:outline-none"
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
        <SyncButton stats={stats} onDone={invalidateCameras} />
      </div>

      {/* Catalog counter */}
      <div className="pointer-events-none absolute bottom-3 left-3 rounded-lg border border-slate-800 bg-[#0a1020]/90 px-3 py-2 text-[10px] text-slate-400">
        <span className="font-semibold text-sky-300">{total.toLocaleString()}</span> cams on globe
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
    <div className="absolute right-3 top-3 w-72 overflow-hidden rounded-lg border border-slate-800 bg-[#0a1020]/95 shadow-xl">
      {p.t ? (
        <img src={p.t} alt={p.n} className="h-40 w-full bg-slate-900 object-cover" loading="lazy" />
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
          {p.p && (
            <a
              href={p.p}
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
