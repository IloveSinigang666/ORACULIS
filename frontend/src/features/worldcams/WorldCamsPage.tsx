import { useCallback, useEffect, useRef, useState } from 'react'
import maplibregl from 'maplibre-gl'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Search, X } from 'lucide-react'
import 'maplibre-gl/dist/maplibre-gl.css'

import { api, type WorldcamFeature } from '../../lib/api'
import { applyAtmosphere, applyGlobe, DEMO_TILES_STYLE, getBasemap, type BasemapName } from '../../lib/basemaps'
import { LowLatencyPlayer } from '../../components/player/LowLatencyPlayer'
import { StreamTheater, type TheaterMode } from './StreamTheater'
import { WatchWall } from './WatchWall'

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

// Server-clustered layers (zoomed-out mode): the backend aggregates ~60k cams
// into ~45px grid bubbles so the globe paints in ~100 ms.
function addServerClusterLayers(map: maplibregl.Map) {
  map.addSource('worldcams-server', { type: 'geojson', data: emptyFC() })

  map.addLayer({
    id: 'wc-sclusters',
    type: 'circle',
    source: 'worldcams-server',
    filter: ['has', 'cnt'],
    paint: {
      'circle-color': [
        'step',
        ['get', 'cnt'],
        CLUSTER_COLOR,
        100,
        CLUSTER_COLOR_DENSE,
        750,
        CLUSTER_COLOR_TOP,
      ],
      'circle-radius': ['step', ['get', 'cnt'], 14, 25, 19, 100, 26, 750, 34],
      'circle-opacity': 0.85,
      'circle-stroke-width': 2,
      'circle-stroke-color': POINT_STROKE,
    },
  })

  map.addLayer({
    id: 'wc-scluster-count',
    type: 'symbol',
    source: 'worldcams-server',
    filter: ['has', 'cnt'],
    layout: {
      'text-field': ['get', 'lab'],
      'text-font': ['DIN Off Pro Bold', 'Noto Sans Bold'],
      'text-size': 12,
    },
    paint: { 'text-color': '#1a1a1a' },
  })

  map.addLayer({
    id: 'wc-spoints',
    type: 'circle',
    source: 'worldcams-server',
    filter: ['!', ['has', 'cnt']],
    paint: {
      'circle-radius': ['case', ['==', ['get', 'tr'], 1], 8, 4],
      'circle-color': ['case', ['==', ['get', 'tr'], 1], '#ffffff', CLUSTER_COLOR_DENSE],
      'circle-opacity': 0.9,
      'circle-stroke-width': 1.5,
      'circle-stroke-color': POINT_STROKE,
    },
  })
}

const SERVER_LAYERS = ['wc-sclusters', 'wc-scluster-count', 'wc-spoints']
const CLIENT_LAYERS = ['wc-clusters', 'wc-cluster-count', 'wc-points']

function setLayersVisible(map: maplibregl.Map, layerIds: string[], visible: boolean) {
  for (const id of layerIds) {
    if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', visible ? 'visible' : 'none')
  }
}

function applyLayerMode(map: maplibregl.Map, serverMode: boolean) {
  setLayersVisible(map, SERVER_LAYERS, serverMode)
  setLayersVisible(map, CLIENT_LAYERS, !serverMode)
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
  const [basemap, setBasemap] = useState<BasemapName>('dark')
  const [sourcesOpen, setSourcesOpen] = useState(false)
  const [wallOpen, setWallOpen] = useState(false)
  const [selection, setSelection] = useState<WorldcamFeature[]>([])
  const [trackProgress, setTrackProgress] = useState<{ done: number; total: number } | null>(null)

  const queryClient = useQueryClient()

  const [geoData, setGeoData] = useState<GeoJSON.FeatureCollection<GeoJSON.Point>>(emptyFC)
  const [serverData, setServerData] = useState<GeoJSON.FeatureCollection<GeoJSON.Point>>(emptyFC)
  const [total, setTotal] = useState(0)
  const [loadingProgress, setLoadingProgress] = useState<{ loaded: number; total: number } | null>(
    null,
  )
  const serverModeRef = useRef(true)
  const [serverMode, setServerMode] = useState(true)

  // Debounce search input
  useEffect(() => {
    const t = setTimeout(() => setSearch(searchInput.trim()), 400)
    return () => clearTimeout(t)
  }, [searchInput])

  // Debounced data fetch. Zoomed out: one tiny server-clustered request
  // (~100 ms). Zoomed in: the complete viewport in pages of PAGE_SIZE.
  const fetchData = useCallback(
    async (map: maplibregl.Map) => {
      const seq = ++fetchSeq.current
      const zoom = map.getZoom()
      const serverMode = zoom < BBOX_ZOOM_THRESHOLD
      serverModeRef.current = serverMode
      setServerMode(serverMode)
      if (map.getLayer('wc-sclusters')) applyLayerMode(map, serverMode)

      const params: Record<string, string | number | boolean> = { live_only: liveOnly }
      if (search) params.search = search

      if (serverMode) {
        try {
          const data = await api.worldcamClusters({
            ...params,
            zoom: Math.max(0, Math.min(22, Math.round(zoom))),
          })
          if (seq !== fetchSeq.current) return
          setServerData({
            type: 'FeatureCollection',
            features: data.features as unknown as GeoJSON.Feature<GeoJSON.Point>[],
          })
          setTotal(data.total)
        } catch {
          /* transient network error — keep the previous layer */
        }
        return
      }

      const b = map.getBounds()
      const west = Math.max(-180, b.getWest())
      const east = Math.min(180, b.getEast())
      params.bbox = `${west.toFixed(3)},${b.getSouth().toFixed(3)},${east.toFixed(3)},${b.getNorth().toFixed(3)}`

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
      style: getBasemap('dark'),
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
      applyGlobe(map)
      applyAtmosphere(map)
      addGlobeLayers(map)
      addServerClusterLayers(map)
      applyLayerMode(map, serverModeRef.current)

      map.on('click', 'wc-sclusters', (e) => {
        const feature = e.features?.[0]
        const coords = (feature?.geometry as GeoJSON.Point | undefined)?.coordinates
        if (!coords) return
        // Server clusters don't carry leaves — zoom toward the bubble; once the
        // viewport crosses the threshold the detailed layer takes over.
        map.easeTo({
          center: coords as [number, number],
          zoom: Math.min(map.getZoom() + 1.5, BBOX_ZOOM_THRESHOLD + 1.5),
          duration: 700,
        })
      })

      map.on('click', 'wc-spoints', (e) => {
        const feature = e.features?.[0]
        if (!feature) return
        const props = feature.properties as unknown as WorldcamFeature['properties']
        setSelected({ ...feature, properties: props } as unknown as WorldcamFeature)
      })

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
            const exists = prev.some((f) => f.properties.cid === props.cid)
            return exists
              ? prev.filter((f) => f.properties.cid !== props.cid)
              : [...prev, cast]
          })
          return
        }
        setSelected(cast)
      })

      for (const layer of ['wc-clusters', 'wc-points', 'wc-sclusters', 'wc-spoints']) {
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

  // Push fetched features into the cluster layers
  useEffect(() => {
    const map = mapRef.current
    if (!map || !readyRef.current) return
    ;(map.getSource('worldcams') as maplibregl.GeoJSONSource | undefined)?.setData(geoData)
  }, [geoData])

  useEffect(() => {
    const map = mapRef.current
    if (!map || !readyRef.current) return
    ;(map.getSource('worldcams-server') as maplibregl.GeoJSONSource | undefined)?.setData(serverData)
  }, [serverData])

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
    map.setStyle(getBasemap(basemap))
    map.once('styledata', () => {
      readyRef.current = true
      applyGlobe(map)
      applyAtmosphere(map)
      if (!map.getSource('worldcams')) {
        addGlobeLayers(map)
        ;(map.getSource('worldcams') as maplibregl.GeoJSONSource | undefined)?.setData(geoData)
      }
      if (!map.getSource('worldcams-server')) {
        addServerClusterLayers(map)
        ;(map.getSource('worldcams-server') as maplibregl.GeoJSONSource | undefined)?.setData(serverData)
      }
      applyLayerMode(map, serverModeRef.current)
    })
  }, [basemap, geoData, serverData])

  const invalidateCameras = useCallback(() => {
    void queryClient.invalidateQueries({ queryKey: ['cameras'] })
    // Refresh the globe layer so tracked points flip to white immediately.
    const map = mapRef.current
    if (map && readyRef.current) void fetchData(map)
  }, [queryClient, fetchData])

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
          await api.trackPubliccam(cams[i].properties.cid)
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
    <div className="relative h-full overflow-hidden rounded-2xl border border-white/[0.07] shadow-[0_20px_60px_-20px_rgba(0,0,0,0.8)]">
      <div ref={containerRef} className="h-full w-full" />

      {/* Subtle vignette so panels float above the globe */}
      <div className="pointer-events-none absolute inset-0 rounded-2xl shadow-[inset_0_0_90px_rgba(0,0,0,0.42)]" />

      {/* Toolbar: search + filters + basemap + sources */}
      <div className="absolute left-3 top-3 flex max-w-[calc(100%-5.5rem)] flex-wrap items-center gap-1.5 rounded-2xl border border-white/[0.08] bg-black/45 px-1.5 py-1 shadow-lg backdrop-blur-xl">
        <label className="flex items-center gap-1.5 rounded-lg bg-white/[0.05] px-2 py-1">
          <Search size={12} className="shrink-0 text-slate-500" />
          <input
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder="Search city or place…"
            className="w-36 bg-transparent text-xs text-slate-200 placeholder-slate-500 focus:outline-none"
          />
          {searchInput && (
            <button onClick={() => setSearchInput('')} className="text-slate-500 hover:text-slate-300" aria-label="Clear search">
              <X size={11} />
            </button>
          )}
        </label>
        <button
          onClick={() => setLiveOnly((v) => !v)}
          className={`rounded-lg px-2 py-1 text-[10px] font-medium transition-colors ${
            liveOnly ? 'bg-sky-400/20 text-sky-300' : 'text-slate-400 hover:bg-white/[0.06] hover:text-slate-200'
          }`}
        >
          Active only
        </button>
        <span className="h-4 w-px bg-white/10" />
        <div className="flex items-center rounded-lg bg-white/[0.05] p-0.5">
          {(['dark', 'light', 'satellite'] as const).map((name) => (
            <button
              key={name}
              onClick={() => setBasemap(name)}
              className={`rounded-[6px] px-2 py-0.5 text-[10px] font-medium capitalize transition-colors ${
                basemap === name ? 'bg-sky-400/20 text-sky-300' : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              {name}
            </button>
          ))}
        </div>
        <span className="h-4 w-px bg-white/10" />
        <button
          onClick={() => setSourcesOpen((v) => !v)}
          className={`rounded-lg px-2 py-1 text-[10px] font-medium transition-colors ${
            sourcesOpen ? 'bg-sky-400/20 text-sky-300' : 'text-slate-400 hover:bg-white/[0.06] hover:text-slate-200'
          }`}
        >
          Sources
        </button>
        <span className="hidden text-[10px] text-slate-600 xl:inline">shift-click: multi-select</span>
      </div>

      {/* Public camera source registry */}
      {sourcesOpen && <SourcesPanel />}

      {/* Selection action bar (camera wall) */}
      {selection.length > 0 && (
        <div className="absolute bottom-14 left-1/2 flex -translate-x-1/2 items-center gap-3 rounded-xl border border-white/[0.1] bg-black/60 px-3 py-2 shadow-xl backdrop-blur-xl">
          <span className="text-xs text-slate-200">
            {trackProgress
              ? `Tracking ${trackProgress.done}/${trackProgress.total}…`
              : `${selection.filter((f) => f.properties.tr !== 1).length} of ${selection.length} untracked`}
          </span>
          <button
            onClick={() => trackAll.mutate(selection.filter((f) => f.properties.tr !== 1))}
            disabled={trackAll.isPending}
            className="btn-primary !py-1"
          >
            Track all
          </button>
          <button
            onClick={() => setSelection([])}
            disabled={trackAll.isPending}
            className="btn !py-1"
          >
            Clear
          </button>
        </div>
      )}

      {/* Catalog counter */}
      <div className="pointer-events-none absolute bottom-3 left-3 rounded-xl border border-white/[0.08] bg-black/45 px-3 py-2 text-[10px] text-slate-400 backdrop-blur-xl">
        {total === 0 ? (
          <span>Loading cams…</span>
        ) : serverMode ? (
          <>
            <span className="font-semibold text-sky-300">{total.toLocaleString()}</span> cams on
            globe <span className="text-slate-600">(clustered)</span>
          </>
        ) : (
          <>
            <span className="font-semibold text-sky-300">
              {geoData.features.length.toLocaleString()}
            </span>
            {geoData.features.length < total ? (
              <> of {total.toLocaleString()} cams loaded{loadingProgress ? '…' : ''}</>
            ) : (
              <> cams in view</>
            )}
          </>
        )}
        {search && <span className="ml-2 text-amber-400">filtered: "{search}"</span>}
      </div>

      {/* Multi-cam watch wall */}
      <WatchWall open={wallOpen} onToggle={() => setWallOpen((v) => !v)} onClose={() => setWallOpen(false)} />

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
  const queryClient = useQueryClient()
  const [tracking, setTracking] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [viewer, setViewer] = useState<TheaterMode | null>(null)

  const { data: detail } = useQuery({
    queryKey: ['publiccam-detail', p.cid],
    queryFn: () => api.publiccamDetail(p.cid),
    staleTime: 60_000,
  })
  const { data: ladder } = useQuery({
    queryKey: ['stream-ladder', p.cid],
    queryFn: () => api.publiccamStream(p.cid),
    staleTime: 60_000,
    retry: 1,
  })
  const d = detail?.properties
  const streamUrl = d?.stream ?? null
  const cameraId = d?.camera_id ?? null
  const tracked = (d?.tr ?? p.tr) === 1
  const canTrack = !tracked && Boolean(streamUrl)
  const canWatch = Boolean(ladder && (ladder.mode !== 'still' || ladder.source_url))

  const refreshDetail = () => {
    void queryClient.invalidateQueries({ queryKey: ['publiccam-detail', p.cid] })
    void queryClient.invalidateQueries({ queryKey: ['stream-ladder', p.cid] })
    onTracked()
  }

  const track = useMutation({
    mutationFn: () => api.trackPubliccam(p.cid),
    onMutate: () => {
      setTracking(true)
      setError(null)
    },
    onSuccess: refreshDetail,
    onError: (e) => setError(e instanceof Error ? e.message : 'Track failed'),
    onSettled: () => setTracking(false),
  })

  const untrack = useMutation({
    mutationFn: () => api.untrackPubliccam(p.cid),
    onSuccess: refreshDetail,
  })

  return (
    <div className="absolute right-3 top-3 w-72 overflow-hidden rounded-2xl border border-white/[0.08] bg-[#141414]/92 shadow-xl backdrop-blur-xl">
      <div className="relative h-40 bg-black">
        {canWatch ? (
          <LowLatencyPlayer ladder={ladder ?? null} badgePosition="right" />
        ) : (
          <div className="flex h-full items-center justify-center text-xs text-slate-600">
            loading live stream…
          </div>
        )}
      </div>
      <div className="space-y-2 p-3">
        <div className="flex items-start justify-between gap-2">
          <div className="text-sm font-semibold text-slate-100">{p.n}</div>
          <button onClick={onClose} className="text-slate-500 hover:text-slate-300" aria-label="Close">
            ✕
          </button>
        </div>
        <div className="text-xs text-slate-400">{p.c || 'Unknown location'}</div>
        <div className="flex flex-wrap items-center gap-2 text-[10px]">
          <span className={`chip ${p.s === 'active' ? 'bg-emerald-500/15 text-emerald-300' : 'bg-white/[0.06] text-slate-400'}`}>
            {p.s ?? 'unknown'}
          </span>
          <span className="chip bg-sky-400/15 text-sky-300">live video</span>
          <span className="chip bg-white/[0.06] text-slate-400">{p.src}</span>
          {(d?.at || p.at) && (
            <span className="truncate text-slate-600" title={d?.at ?? p.at}>
              {d?.at ?? p.at}
            </span>
          )}
          {tracked && (
            <span className="chip bg-white/10 text-slate-200">tracked</span>
          )}
        </div>

        {error && <div className="text-[10px] text-red-400">{error}</div>}

        <div className="flex gap-2 pt-1">
          {tracked ? (
            <button
              onClick={() => untrack.mutate()}
              disabled={untrack.isPending}
              className="btn flex-1"
            >
              {untrack.isPending ? 'Removing…' : 'Untrack'}
            </button>
          ) : (
            <button
              onClick={() => track.mutate()}
              disabled={tracking || !canTrack}
              title={canTrack ? 'Run YOLO detection on this live stream' : 'Waiting for live stream URL'}
              className="btn-accent flex-1"
            >
              {tracking ? 'Tracking…' : canTrack ? 'Track live cam' : 'Live only'}
            </button>
          )}
          {canWatch && (
            <button onClick={() => setViewer('live')} className="btn-accent">
              Live video
            </button>
          )}
          {tracked && cameraId && (
            <button onClick={() => setViewer('oraculis')} className="btn">
              ORACULIS feed
            </button>
          )}
        </div>
        {tracked && (
          <div className="text-[10px] leading-relaxed text-slate-500">
            Pipeline active: this cam runs continuous live motion + YOLO detection on the Cameras
            page and its events join the intelligence feed.
          </div>
        )}
      </div>
      {viewer && (
        <StreamTheater
          title={p.n}
          place={p.c}
          cid={p.cid}
          oraculisCameraId={cameraId}
          initialMode={viewer}
          onClose={() => setViewer(null)}
        />
      )}
    </div>
  )
}

/** Ingest registry: per-source stats + manual sync (mirrors the scheduler). */
function SourcesPanel() {
  const queryClient = useQueryClient()
  const { data: sources } = useQuery({
    queryKey: ['publiccam-sources'],
    queryFn: api.publiccamSources,
    refetchInterval: 15_000,
  })
  const sync = useMutation({
    mutationFn: api.syncPubliccamSource,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['publiccam-sources'] }),
  })

  return (
    <div className="absolute left-3 top-14 z-10 w-96 rounded-lg border border-slate-800 bg-[#1b1b1b]/95 p-3 text-xs shadow-xl">
      <div className="mb-2 flex items-center justify-between">
        <span className="text-[10px] font-bold uppercase tracking-widest text-slate-500">
          Public camera sources
        </span>
        <span className="text-[10px] text-slate-600">attribution-licensed agency feeds</span>
      </div>
      <ul className="space-y-2">
        {sources?.map((source) => (
          <li key={source.key} className="rounded border border-slate-800/70 px-2.5 py-2">
            <div className="flex items-center gap-2">
              <span
                className={`h-1.5 w-1.5 rounded-full ${source.last_error ? 'bg-red-400' : source.camera_count > 0 ? 'bg-emerald-400' : 'bg-slate-600'}`}
              />
              <span className="min-w-0 flex-1 truncate text-slate-200">{source.name}</span>
              <span className="text-[10px] text-slate-500">
                {source.camera_count.toLocaleString()} cams
                {source.live_count > 0 && ` · ${source.live_count.toLocaleString()} video`}
              </span>
              <button
                onClick={() => sync.mutate(source.key)}
                disabled={sync.isPending}
                className="rounded bg-slate-800 px-2 py-0.5 text-[10px] text-slate-300 hover:bg-slate-700"
              >
                sync
              </button>
            </div>
            <div className="mt-1 flex flex-wrap gap-x-3 text-[10px] text-slate-600">
              <span>{source.online_count.toLocaleString()} online</span>
              <span>{source.duplicates_hidden.toLocaleString()} dupes hidden</span>
              {source.last_duration_ms != null && <span>{(source.last_duration_ms / 1000).toFixed(1)}s</span>}
              <span>{source.licence_kind}</span>
              {source.last_run_at && <span>ran {new Date(source.last_run_at).toLocaleTimeString()}</span>}
            </div>
            {source.last_error && (
              <div className="mt-1 truncate text-[10px] text-red-400">{source.last_error}</div>
            )}
          </li>
        ))}
        {sources?.length === 0 && (
          <li className="text-[11px] text-slate-600">
            Sources initialize on first sync — hit “sync” shortly after startup.
          </li>
        )}
      </ul>
    </div>
  )
}

