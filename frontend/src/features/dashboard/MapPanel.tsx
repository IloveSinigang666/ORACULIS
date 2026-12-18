import { useEffect, useRef, useState } from 'react'
import maplibregl from 'maplibre-gl'
import { useQuery } from '@tanstack/react-query'
import { Flame, Globe2, Ruler, Scan, X } from 'lucide-react'
import 'maplibre-gl/dist/maplibre-gl.css'

import { api, type CameraInfo, type EventItem } from '../../lib/api'
import { applyAtmosphere, BASEMAPS, DEMO_TILES_STYLE, type BasemapName } from '../../lib/basemaps'
import { CAMERA_COLOR, eventTypeLabel, severityColor } from '../../lib/constants'
import { useNearbyCams } from '../../stores/nearbyCams'
import { selectDisplayedEvents, useEventsStore } from '../../stores/events'

const SEVERITY_WEIGHT: Record<string, number> = {
  info: 0.2,
  minor: 0.4,
  moderate: 0.6,
  severe: 0.8,
  critical: 1,
}

// --- Measurement helpers (#48 distance, #49 area) -------------------------

const EARTH_RADIUS_M = 6378137

function haversineKm(a: [number, number], b: [number, number]): number {
  const [lon1, lat1] = a.map((deg) => (deg * Math.PI) / 180) as [number, number]
  const [lon2, lat2] = b.map((deg) => (deg * Math.PI) / 180) as [number, number]
  const dLat = lat2 - lat1
  const dLon = lon2 - lon1
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(lat1) * Math.cos(lat2) * Math.sin(dLon / 2) ** 2
  return 2 * EARTH_RADIUS_M * Math.asin(Math.min(1, Math.sqrt(h))) / 1000
}

function pathLengthKm(points: [number, number][]): number {
  let total = 0
  for (let i = 1; i < points.length; i++) total += haversineKm(points[i - 1], points[i])
  return total
}

/** Geodesic ring area (km²) — spherical excess, same formulation as turf.area. */
function ringAreaKm2(points: [number, number][]): number {
  if (points.length < 3) return 0
  const coords =
    points[0][0] === points[points.length - 1][0] && points[0][1] === points[points.length - 1][1]
      ? points
      : [...points, points[0]]
  let total = 0
  for (let i = 0; i < coords.length - 1; i++) {
    const [lon1, lat1] = coords[i]
    const [lon2, lat2] = coords[i + 1]
    total += ((lon2 - lon1) * Math.PI) / 180 * (2 + Math.sin((lat1 * Math.PI) / 180) + Math.sin((lat2 * Math.PI) / 180))
  }
  return Math.abs((total * EARTH_RADIUS_M * EARTH_RADIUS_M) / 2) / 1_000_000
}

function measureGeoJSON(points: [number, number][]): GeoJSON.FeatureCollection {
  const features: GeoJSON.Feature[] = []
  if (points.length >= 2) {
    features.push({
      type: 'Feature',
      properties: {},
      geometry: { type: 'LineString', coordinates: points },
    })
  }
  if (points.length >= 3) {
    features.push({
      type: 'Feature',
      properties: {},
      geometry: { type: 'Polygon', coordinates: [[...points, points[0]]] },
    })
  }
  return { type: 'FeatureCollection', features }
}

function verticesGeoJSON(points: [number, number][]): GeoJSON.FeatureCollection<GeoJSON.Point> {
  return {
    type: 'FeatureCollection',
    features: points.map((p) => ({
      type: 'Feature',
      properties: {},
      geometry: { type: 'Point', coordinates: p },
    })),
  }
}

function camerasToGeoJSON(cameras: CameraInfo[]): GeoJSON.FeatureCollection<GeoJSON.Point> {
  const located = cameras.filter(
    (c): c is CameraInfo & { lat: number; lon: number } => c.lat !== null && c.lon !== null,
  )
  return {
    type: 'FeatureCollection',
    features: located.map((c) => ({
      type: 'Feature',
      properties: { name: c.name, status: c.status, type: c.camera_type },
      geometry: { type: 'Point', coordinates: [c.lon, c.lat] },
    })),
  }
}

function toGeoJSON(events: EventItem[]): GeoJSON.FeatureCollection<GeoJSON.Point> {
  const located = events.filter(
    (e): e is EventItem & { lat: number; lon: number } => e.lat !== null && e.lon !== null,
  )
  return {
    type: 'FeatureCollection',
    features: located.map((e) => ({
      type: 'Feature',
      properties: {
        title: e.title,
        type: e.type,
        severity: e.severity,
        occurred_at: e.occurred_at,
        color: severityColor(e.severity),
        weight: SEVERITY_WEIGHT[e.severity] ?? 0.2,
      },
      geometry: { type: 'Point', coordinates: [e.lon, e.lat] },
    })),
  }
}

// --- Event layer paint expressions ----------------------------------------
// Severity-driven sizes that scale with zoom: halo (soft glow) + core dot +
// animated pulse ring for critical events.

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function severitySize(critical: number, severe: number, other: number): any {
  return [
    'case',
    ['==', ['get', 'severity'], 'critical'], critical,
    ['==', ['get', 'severity'], 'severe'], severe,
    other,
  ]
}

const EVENT_CORE_COLOR = ['get', 'color']
const EVENT_STROKE = '#0c0c0c'

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function eventCoreLayer(): any {
  return {
    id: 'events-circle',
    type: 'circle',
    source: 'events',
    paint: {
      'circle-radius': [
        'interpolate',
        ['linear'],
        ['zoom'],
        1,
        severitySize(8, 7, 5.5),
        8,
        severitySize(16, 14, 10),
      ],
      'circle-color': EVENT_CORE_COLOR,
      'circle-opacity': 0.95,
      'circle-stroke-width': 1.5,
      'circle-stroke-color': EVENT_STROKE,
    },
  }
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function eventHaloLayer(): any {
  return {
    id: 'events-halo',
    type: 'circle',
    source: 'events',
    paint: {
      'circle-radius': [
        'interpolate',
        ['linear'],
        ['zoom'],
        1,
        severitySize(19, 16, 11),
        8,
        severitySize(38, 32, 22),
      ],
      'circle-color': ['get', 'color'],
      'circle-blur': 1,
      'circle-opacity': 0.32,
    },
  }
}

// Animated ring layer for critical events — radius/opacity driven by rAF.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
function eventPulseLayer(): any {
  return {
    id: 'events-pulse',
    type: 'circle',
    source: 'events',
    filter: ['==', ['get', 'severity'], 'critical'],
    paint: {
      'circle-radius': 10,
      'circle-color': '#ef4444',
      'circle-blur': 0.6,
      'circle-opacity': 0,
      'circle-stroke-width': 1.5,
      'circle-stroke-color': '#ef4444',
      'circle-stroke-opacity': 0,
    },
  }
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function cameraCoreLayer(): any {
  return {
    id: 'cameras-circle',
    type: 'circle',
    source: 'cameras',
    paint: {
      'circle-radius': ['interpolate', ['linear'], ['zoom'], 1, 6, 8, 12],
      'circle-color': CAMERA_COLOR,
      'circle-opacity': 0.95,
      'circle-stroke-width': 2,
      'circle-stroke-color': '#0c0c0c',
    },
  }
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function cameraHaloLayer(): any {
  return {
    id: 'cameras-halo',
    type: 'circle',
    source: 'cameras',
    paint: {
      'circle-radius': ['interpolate', ['linear'], ['zoom'], 1, 12, 8, 22],
      'circle-color': CAMERA_COLOR,
      'circle-blur': 1,
      'circle-opacity': 0.2,
    },
  }
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function heatmapLayer(visible: boolean): any {
  return {
    id: 'events-heatmap',
    type: 'heatmap',
    source: 'events',
    layout: { visibility: visible ? 'visible' : 'none' },
    paint: {
      'heatmap-weight': ['interpolate', ['linear'], ['get', 'weight'], 0, 0.2, 4, 1],
      'heatmap-intensity': 1.1,
      'heatmap-color': [
        'interpolate',
        ['linear'],
        ['heatmap-density'],
        0,
        'rgba(8,10,12,0)',
        0.2,
        'rgba(34,211,238,0.22)',
        0.4,
        'rgba(250,204,21,0.45)',
        0.6,
        'rgba(249,115,22,0.62)',
        0.8,
        'rgba(239,68,68,0.8)',
        1,
        'rgba(239,68,68,0.92)',
      ],
      'heatmap-radius': ['interpolate', ['linear'], ['zoom'], 0, 18, 4, 32, 10, 55],
      'heatmap-opacity': 0.75,
    },
  }
}

/**
 * Re-add every ORACULIS layer after (re)loading a style. Idempotent — used on
 * first load and after every basemap switch.
 */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
function ensureLayers(map: maplibregl.Map, opts: { heatmapVisible: boolean; events: EventItem[]; cameras: CameraInfo[] }): void {
  if (!map.getSource('events')) {
    map.addSource('events', { type: 'geojson', data: toGeoJSON(opts.events) })
  }
  if (!map.getSource('cameras')) {
    map.addSource('cameras', { type: 'geojson', data: camerasToGeoJSON(opts.cameras) })
  }
  if (!map.getSource('measure')) {
    map.addSource('measure', { type: 'geojson', data: measureGeoJSON([]) })
  }
  if (!map.getSource('measure-vertices')) {
    map.addSource('measure-vertices', { type: 'geojson', data: verticesGeoJSON([]) })
  }

  if (!map.getLayer('events-halo')) map.addLayer(eventHaloLayer())
  if (!map.getLayer('events-pulse')) map.addLayer(eventPulseLayer())
  if (!map.getLayer('events-circle')) map.addLayer(eventCoreLayer())
  if (!map.getLayer('cameras-halo')) map.addLayer(cameraHaloLayer())
  if (!map.getLayer('cameras-circle')) map.addLayer(cameraCoreLayer())
  if (!map.getLayer('events-heatmap')) {
    map.addLayer(heatmapLayer(opts.heatmapVisible), 'events-halo')
  }
  if (!map.getLayer('measure-fill')) {
    map.addLayer({
      id: 'measure-fill',
      type: 'fill',
      source: 'measure',
      filter: ['==', ['geometry-type'], 'Polygon'],
      paint: { 'fill-color': '#e5e5e5', 'fill-opacity': 0.12 },
    })
  }
  if (!map.getLayer('measure-line')) {
    map.addLayer({
      id: 'measure-line',
      type: 'line',
      source: 'measure',
      filter: ['==', ['geometry-type'], 'LineString'],
      paint: { 'line-color': '#f5f5f5', 'line-width': 2, 'line-dasharray': [2, 1.5] },
    })
  }
  if (!map.getLayer('measure-vertex')) {
    map.addLayer({
      id: 'measure-vertex',
      type: 'circle',
      source: 'measure-vertices',
      paint: {
        'circle-radius': 4.5,
        'circle-color': '#ffffff',
        'circle-stroke-width': 2,
        'circle-stroke-color': '#3a3a3a',
      },
    })
  }
}

function eventPopupHTML(props: {
  title: string
  type: string
  severity: string
  occurred_at: string
  color: string
}): string {
  return (
    `<div style="--popup-accent:${props.color};font-family:ui-sans-serif,system-ui;max-width:260px">` +
    `<div style="font-size:11px;color:#94a3b8">${eventTypeLabel(props.type)} · ${props.severity}</div>` +
    `<div style="font-weight:600;color:#e2e8f0;margin:2px 0">${props.title}</div>` +
    `<div style="font-size:11px;color:#64748b">${new Date(props.occurred_at).toUTCString()}</div>` +
    `<button data-cam-locate class="oraculis-popup-action">▶ See it live</button>` +
    `</div>`
  )
}

function cameraPopupHTML(props: { name: string; status: string; type: string }): string {
  const statusColor = props.status === 'online' ? '#34d399' : '#fb923c'
  return (
    `<div style="--popup-accent:${statusColor};font-family:ui-sans-serif,system-ui;max-width:220px">` +
    `<div style="font-size:11px;color:#94a3b8">Camera · ${props.type}</div>` +
    `<div style="font-weight:600;color:#e2e8f0;margin:2px 0">${props.name}</div>` +
    `<div style="font-size:11px;color:${statusColor}">${props.status}</div>` +
    `</div>`
  )
}

const PULSE_PERIOD_MS = 1_800
const BREATHE_PERIOD_MS = 3_200

export function MapPanel() {
  const containerRef = useRef<HTMLDivElement>(null)
  const mapRef = useRef<maplibregl.Map | null>(null)
  const readyRef = useRef(false)
  const fallbackRef = useRef(false)

  const events = useEventsStore(selectDisplayedEvents)
  const [basemap, setBasemap] = useState<BasemapName>('dark')
  const [globe, setGlobe] = useState(false)
  const [heatmap, setHeatmap] = useState(false)
  const [measureMode, setMeasureMode] = useState<'off' | 'distance' | 'area'>('off')
  const [measurePoints, setMeasurePoints] = useState<[number, number][]>([])
  const basemapRef = useRef(basemap)
  basemapRef.current = basemap
  const heatmapRef = useRef(heatmap)
  heatmapRef.current = heatmap
  // The once-registered map click handler reads the mode through a ref.
  const measureModeRef = useRef(measureMode)
  measureModeRef.current = measureMode
  const measurePointsRef = useRef(measurePoints)
  measurePointsRef.current = measurePoints

  const { data: cameras } = useQuery({
    queryKey: ['cameras'],
    queryFn: api.cameras,
    refetchInterval: 15_000,
  })

  const camerasRef = useRef<CameraInfo[]>([])
  camerasRef.current = cameras ?? []
  const eventsRef = useRef<EventItem[]>([])
  eventsRef.current = events

  // Init map once
  useEffect(() => {
    if (!containerRef.current || mapRef.current) return

    const map = new maplibregl.Map({
      container: containerRef.current,
      style: BASEMAPS[basemapRef.current],
      center: [10, 25],
      zoom: 1.4,
      attributionControl: { compact: true },
    })
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right')
    map.addControl(new maplibregl.ScaleControl({ unit: 'metric' }), 'bottom-right')
    mapRef.current = map

    map.on('error', () => {
      // Basemap unreachable -> fall back to the keyless demo tiles (once).
      if (!fallbackRef.current) {
        fallbackRef.current = true
        map.setStyle(DEMO_TILES_STYLE)
      }
    })

    map.on('load', () => {
      readyRef.current = true
      applyAtmosphere(map)
      ensureLayers(map, {
        heatmapVisible: heatmapRef.current,
        events: eventsRef.current,
        cameras: camerasRef.current,
      })

      map.on('click', 'events-circle', (e) => {
        const feature = e.features?.[0]
        if (!feature) return
        const props = feature.properties as {
          title: string
          type: string
          severity: string
          occurred_at: string
          color: string
        }
        const popup = new maplibregl.Popup({ offset: 12, closeButton: false })
          .setLngLat(e.lngLat)
          .setHTML(eventPopupHTML(props))
          .addTo(map)
        // Event ↔ cam correlation: "See it live" opens the nearest-cams panel.
        popup.getElement()?.querySelector('[data-cam-locate]')?.addEventListener('click', () => {
          useNearbyCams
            .getState()
            .open(e.lngLat.lat, e.lngLat.lng, props.title)
          popup.remove()
        })
      })

      map.on('mouseenter', 'events-circle', () => {
        map.getCanvas().style.cursor = 'pointer'
      })
      map.on('mouseleave', 'events-circle', () => {
        map.getCanvas().style.cursor = ''
      })

      map.on('click', 'cameras-circle', (e) => {
        const feature = e.features?.[0]
        if (!feature) return
        const props = feature.properties as { name: string; status: string; type: string }
        new maplibregl.Popup({ offset: 12, closeButton: false })
          .setLngLat(e.lngLat)
          .setHTML(cameraPopupHTML(props))
          .addTo(map)
      })
      map.on('mouseenter', 'cameras-circle', () => {
        map.getCanvas().style.cursor = 'pointer'
      })
      map.on('mouseleave', 'cameras-circle', () => {
        map.getCanvas().style.cursor = ''
      })

      // Clicking the map in measure mode drops a vertex.
      map.on('click', (e) => {
        if (measureModeRef.current === 'off') return
        setMeasurePoints((prev) => [...prev, [e.lngLat.lng, e.lngLat.lat]])
      })
      // Right-click or Esc finishes; layers persist until cleared.
    })

    return () => {
      map.remove()
      mapRef.current = null
      readyRef.current = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // Push store updates into the map layer
  useEffect(() => {
    const map = mapRef.current
    if (!map || !readyRef.current) return
    const source = map.getSource('events') as maplibregl.GeoJSONSource | undefined
    source?.setData(toGeoJSON(events))
  }, [events])

  // Push camera updates into the map layer
  useEffect(() => {
    const map = mapRef.current
    if (!map || !readyRef.current || !cameras) return
    const source = map.getSource('cameras') as maplibregl.GeoJSONSource | undefined
    source?.setData(camerasToGeoJSON(cameras))
  }, [cameras])

  // Push measure vertices into the map layers
  useEffect(() => {
    const map = mapRef.current
    if (!map || !readyRef.current) return
    ;(map.getSource('measure') as maplibregl.GeoJSONSource | undefined)?.setData(
      measureGeoJSON(measurePoints),
    )
    ;(map.getSource('measure-vertices') as maplibregl.GeoJSONSource | undefined)?.setData(
      verticesGeoJSON(measurePoints),
    )
  }, [measurePoints])

  // Esc exits measure mode and clears; right-click clears the sketch.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      setMeasureMode('off')
      setMeasurePoints([])
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  useEffect(() => {
    const map = mapRef.current
    if (!map || !readyRef.current) return
    const onContextMenu = () => setMeasurePoints([])
    map.on('contextmenu', onContextMenu)
    return () => {
      map.off('contextmenu', onContextMenu)
    }
  }, [])

  // Animation loop: critical-event pulse rings + camera halo breathing.
  useEffect(() => {
    let raf = 0
    const tick = (now: number) => {
      const map = mapRef.current
      if (map && readyRef.current) {
        const pulseT = (now % PULSE_PERIOD_MS) / PULSE_PERIOD_MS
        if (map.getLayer('events-pulse')) {
          map.setPaintProperty('events-pulse', 'circle-radius', 9 + pulseT * 20)
          map.setPaintProperty('events-pulse', 'circle-stroke-opacity', 0.6 * (1 - pulseT))
          map.setPaintProperty('events-pulse', 'circle-opacity', 0.25 * (1 - pulseT))
        }
        const breatheT = (now % BREATHE_PERIOD_MS) / BREATHE_PERIOD_MS
        if (map.getLayer('cameras-halo')) {
          map.setPaintProperty(
            'cameras-halo',
            'circle-opacity',
            0.16 + 0.16 * (0.5 - 0.5 * Math.cos(breatheT * Math.PI * 2)),
          )
        }
      }
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [])

  const measurement =
    measureMode === 'distance'
      ? `${pathLengthKm(measurePoints).toFixed(2)} km`
      : measureMode === 'area'
        ? `${ringAreaKm2(measurePoints).toFixed(2)} km²`
        : null

  // Basemap switcher (#43, #46) — swap style, then restore our layers + sky.
  useEffect(() => {
    const map = mapRef.current
    if (!map || !readyRef.current) return
    map.setStyle(BASEMAPS[basemap])
    map.once('styledata', () => {
      readyRef.current = true
      applyAtmosphere(map)
      ensureLayers(map, {
        heatmapVisible: heatmapRef.current,
        events: eventsRef.current,
        cameras: camerasRef.current,
      })
    })
  }, [basemap])

  // Globe projection toggle (#2)
  useEffect(() => {
    const map = mapRef.current
    if (!map || !readyRef.current) return
    try {
      ;(map as unknown as { setProjection: (p: { type: string }) => void }).setProjection({
        type: globe ? 'globe' : 'mercator',
      })
    } catch {
      // older MapLibre without globe support
    }
  }, [globe])

  // Heatmap visibility toggle (#5)
  useEffect(() => {
    const map = mapRef.current
    if (!map || !readyRef.current) return
    if (map.getLayer('events-heatmap')) {
      map.setLayoutProperty('events-heatmap', 'visibility', heatmap ? 'visible' : 'none')
    }
  }, [heatmap])

  // Live per-severity counts for the legend.
  const severityCounts = Object.keys(SEVERITY_WEIGHT).map((severity) => ({
    severity,
    count: events.filter((e) => e.severity === severity).length,
  }))

  return (
    <div className="relative h-full overflow-hidden rounded-2xl border border-white/[0.07] shadow-[0_20px_60px_-20px_rgba(0,0,0,0.8)]">
      <div ref={containerRef} className="h-full w-full" />

      {/* Subtle vignette so panels float above the map */}
      <div className="pointer-events-none absolute inset-0 rounded-2xl shadow-[inset_0_0_90px_rgba(0,0,0,0.42)]" />

      {/* Map toolbar (#2, #5, #43) */}
      <div className="absolute left-3 top-3 flex max-w-[calc(100%-5.5rem)] flex-wrap items-center gap-1.5 rounded-2xl border border-white/[0.08] bg-black/45 px-1.5 py-1 shadow-lg backdrop-blur-xl">
        {/* Basemap segmented control */}
        <div className="flex items-center rounded-lg bg-white/[0.05] p-0.5">
          {(['dark', 'light', 'satellite'] as const).map((name) => (
            <button
              key={name}
              onClick={() => setBasemap(name)}
              className={`rounded-[6px] px-2 py-0.5 text-[10px] font-medium capitalize transition-colors ${
                basemap === name
                  ? 'bg-sky-400/20 text-sky-300'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              {name}
            </button>
          ))}
        </div>
        <span className="h-4 w-px bg-white/10" />
        <button
          onClick={() => setGlobe((v) => !v)}
          title="Globe projection"
          className={`rounded-lg p-1.5 transition-colors ${
            globe ? 'bg-sky-400/20 text-sky-300' : 'text-slate-400 hover:bg-white/[0.06] hover:text-slate-200'
          }`}
        >
          <Globe2 size={13} />
        </button>
        <button
          onClick={() => setHeatmap((v) => !v)}
          title="Heatmap"
          className={`rounded-lg p-1.5 transition-colors ${
            heatmap ? 'bg-sky-400/20 text-sky-300' : 'text-slate-400 hover:bg-white/[0.06] hover:text-slate-200'
          }`}
        >
          <Flame size={13} />
        </button>
        <span className="h-4 w-px bg-white/10" />
        {(
          [
            ['distance', <Ruler key="r" size={13} />, 'Measure distance (km)'],
            ['area', <Scan key="a" size={13} />, 'Measure area (km²)'],
          ] as const
        ).map(([mode, icon, title]) => (
          <button
            key={mode}
            onClick={() => {
              setMeasureMode((m) => (m === mode ? 'off' : mode))
              setMeasurePoints([])
            }}
            className={`rounded-lg p-1.5 transition-colors ${
              measureMode === mode
                ? 'bg-white/15 text-white'
                : 'text-slate-400 hover:bg-white/[0.06] hover:text-slate-200'
            }`}
            title={title}
          >
            {icon}
          </button>
        ))}
        {measurement && (
          <span className="rounded-md bg-white/[0.07] px-2 py-0.5 font-mono text-[10px] text-slate-200">
            {measurement}
            {measureMode === 'distance' && measurePoints.length > 2 && (
              <span className="text-slate-500"> · {measurePoints.length} pts</span>
            )}
          </span>
        )}
        {(measurePoints.length > 0 || measureMode !== 'off') && (
          <button
            onClick={() => {
              setMeasureMode('off')
              setMeasurePoints([])
            }}
            className="rounded-lg p-1.5 text-slate-500 transition-colors hover:bg-white/[0.06] hover:text-slate-300"
            title="Clear (Esc)"
          >
            <X size={13} />
          </button>
        )}
      </div>

      {measureMode !== 'off' && (
        <div className="pointer-events-none absolute left-1/2 top-3 -translate-x-1/2 rounded-lg border border-white/[0.08] bg-black/45 px-3 py-1.5 text-[10px] text-slate-400 backdrop-blur-xl">
          Measure {measureMode}: click points · right-click clears · Esc exits
        </div>
      )}

      <div className="pointer-events-none absolute bottom-3 left-3 rounded-xl border border-white/[0.08] bg-black/45 px-3 py-2 backdrop-blur-xl">
        <div className="mb-1 text-[10px] font-semibold uppercase tracking-widest text-slate-500">
          Severity
        </div>
        <div className="flex items-center gap-3 text-[10px] text-slate-400">
          {severityCounts.map(({ severity, count }) => (
            <span key={severity} className="flex items-center gap-1.5">
              <span
                className="h-2 w-2 rounded-full"
                style={{
                  background: severityColor(severity),
                  boxShadow: `0 0 6px ${severityColor(severity)}`,
                }}
              />
              {count > 0 ? (
                <span className="font-mono text-slate-300">{count}</span>
              ) : null}
            </span>
          ))}
        </div>
      </div>
    </div>
  )
}
