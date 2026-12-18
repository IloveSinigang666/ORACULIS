import { useEffect, useRef, useState } from 'react'
import maplibregl from 'maplibre-gl'
import { useQuery } from '@tanstack/react-query'
import 'maplibre-gl/dist/maplibre-gl.css'

import { api, type CameraInfo, type EventItem, type GeoLayerInfo } from '../../lib/api'
import { apiUrl } from '../../lib/apiUrl'
import { CAMERA_COLOR, eventTypeLabel, severityColor } from '../../lib/constants'
import { selectDisplayedEvents, useEventsStore } from '../../stores/events'

const SEVERITY_WEIGHT: Record<string, number> = {
  info: 0.2,
  minor: 0.4,
  moderate: 0.6,
  severe: 0.8,
  critical: 1,
}

const DEMO_TILES_STYLE = 'https://demotiles.maplibre.org/style.json'

// Greyscale basemap family (Esri Canvas, free raster tiles with attribution).
// Dark gray is the default: charcoal, not pitch black — matches the UI theme.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
function esriGrayStyle(name: 'dark' | 'light'): any {
  const variant = name === 'dark' ? 'Dark' : 'Light'
  return {
    version: 8,
    name: `oraculis-${variant.toLowerCase()}-gray`,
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

// Offline basemap (#56): the same Esri Canvas layers proxied + disk-cached by
// the backend (`/api/v1/geo/tiles/...`). Viewed areas keep working with no
// network; uncached tiles simply fail and MapLibre retains the last frame.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
function cachedGrayStyle(): any {
  const tile = (layer: 'base' | 'labels', variant: 'dark' | 'light') => ({
    type: 'raster',
    tiles: [apiUrl(`/api/v1/geo/tiles/${variant}/${layer}/{z}/{x}/{y}.png`)],
    tileSize: 256,
    maxzoom: 16,
  })
  return {
    version: 8,
    name: 'oraculis-offline-cache',
    sources: {
      base: { ...tile('base', 'dark'), attribution: 'Esri — cached locally' },
      labels: tile('labels', 'dark'),
    },
    layers: [
      { id: 'cached-base', type: 'raster', source: 'base' },
      { id: 'cached-labels', type: 'raster', source: 'labels' },
    ],
  }
}

// Satellite basemap: Esri World Imagery desaturated to greyscale (theme) —
// raster-saturation -1 keeps it monochrome, brightness lifted so it is not
// a black void at night.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const SATELLITE_STYLE: any = {
  version: 8,
  name: 'oraculis-satellite',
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
  offline: cachedGrayStyle(),
}

// Imported GeoJSON layers (#55): tag each feature with its layer colour so a
// single paint expression renders every layer correctly.
function layerData(layer: GeoLayerInfo): GeoJSON.FeatureCollection {
  const data = layer.data ?? { type: 'FeatureCollection', features: [] }
  return {
    type: 'FeatureCollection',
    features: (data.features ?? []).map((feature) => ({
      ...feature,
      properties: { ...(feature.properties ?? {}), __color: layer.color },
    })),
  }
}

function addGeoLayers(map: maplibregl.Map, layers: GeoLayerInfo[]) {
  for (const layer of layers) {
    const sourceId = `geo-src-${layer.id}`
    if (!map.getSource(sourceId)) {
      map.addSource(sourceId, { type: 'geojson', data: layerData(layer) })
    }
    const suffix = layer.id.slice(0, 8)
    if (!map.getLayer(`geo-fill-${suffix}`)) {
      map.addLayer({
        id: `geo-fill-${suffix}`,
        type: 'fill',
        source: sourceId,
        filter: ['==', ['geometry-type'], 'Polygon'],
        paint: { 'fill-color': ['coalesce', ['get', '__color'], '#d4d4d4'], 'fill-opacity': 0.14 },
      })
    }
    if (!map.getLayer(`geo-line-${suffix}`)) {
      map.addLayer({
        id: `geo-line-${suffix}`,
        type: 'line',
        source: sourceId,
        filter: ['in', ['geometry-type'], ['literal', ['LineString', 'Polygon', 'MultiLineString', 'MultiPolygon']]],
        paint: { 'line-color': ['coalesce', ['get', '__color'], '#d4d4d4'], 'line-width': 1.5 },
      })
    }
    if (!map.getLayer(`geo-point-${suffix}`)) {
      map.addLayer({
        id: `geo-point-${suffix}`,
        type: 'circle',
        source: sourceId,
        filter: ['in', ['geometry-type'], ['literal', ['Point', 'MultiPoint']]],
        paint: {
          'circle-radius': 4,
          'circle-color': ['coalesce', ['get', '__color'], '#d4d4d4'],
          'circle-stroke-width': 1,
          'circle-stroke-color': '#141414',
        },
      })
    }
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

export function MapPanel() {
  const containerRef = useRef<HTMLDivElement>(null)
  const mapRef = useRef<maplibregl.Map | null>(null)
  const readyRef = useRef(false)
  const fallbackRef = useRef(false)

  const events = useEventsStore(selectDisplayedEvents)
  const [basemap, setBasemap] = useState<'grey' | 'light' | 'satellite' | 'offline'>('grey')
  const [globe, setGlobe] = useState(false)
  const [heatmap, setHeatmap] = useState(false)
  const [measureMode, setMeasureMode] = useState<'off' | 'distance' | 'area'>('off')
  const [measurePoints, setMeasurePoints] = useState<[number, number][]>([])
  const basemapRef = useRef(basemap)
  basemapRef.current = basemap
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

  // Imported GeoJSON layers (#55)
  const { data: geoLayers } = useQuery({
    queryKey: ['geo-layers'],
    queryFn: () => api.geoLayers(true),
    staleTime: 30_000,
  })
  const geoLayersRef = useRef<GeoLayerInfo[]>([])
  geoLayersRef.current = geoLayers ?? []

  // Init map once
  useEffect(() => {
    if (!containerRef.current || mapRef.current) return

    const map = new maplibregl.Map({
      container: containerRef.current,
      style: BASEMAPS.grey,
      center: [10, 25],
      zoom: 1.4,
      attributionControl: { compact: true },
    })
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right')
    mapRef.current = map

    map.on('error', () => {
      // Basemap unreachable -> fall back to the keyless demo tiles (once).
      // Skip when the user explicitly chose the offline cache: missing cache
      // tiles are expected with no network, and MapLibre keeps the viewport.
      if (basemapRef.current === 'offline') return
      if (!fallbackRef.current) {
        fallbackRef.current = true
        map.setStyle(DEMO_TILES_STYLE)
      }
    })

    map.on('load', () => {
      readyRef.current = true
      map.addSource('events', { type: 'geojson', data: toGeoJSON([]) })
      map.addLayer({
        id: 'events-circle',
        type: 'circle',
        source: 'events',
        paint: {
          'circle-radius': [
            'case',
            ['==', ['get', 'severity'], 'critical'], 9,
            ['==', ['get', 'severity'], 'severe'], 8,
            ['==', ['get', 'severity'], 'moderate'], 7,
            5,
          ],
          'circle-color': ['get', 'color'],
          'circle-opacity': 0.85,
          'circle-stroke-width': 1.5,
          'circle-stroke-color': '#141414',
        },
      })

      map.on('click', 'events-circle', (e) => {
        const feature = e.features?.[0]
        if (!feature) return
        const props = feature.properties as {
          title: string
          type: string
          severity: string
          occurred_at: string
        }
        new maplibregl.Popup({ offset: 12, closeButton: false })
          .setLngLat(e.lngLat)
          .setHTML(
            `<div style="font-family:ui-sans-serif,system-ui;max-width:260px">` +
              `<div style="font-size:11px;color:#94a3b8">${eventTypeLabel(props.type)} · ${props.severity}</div>` +
              `<div style="font-weight:600;color:#e2e8f0;margin:2px 0">${props.title}</div>` +
              `<div style="font-size:11px;color:#64748b">${new Date(props.occurred_at).toUTCString()}</div>` +
              `</div>`,
          )
          .addTo(map)
      })

      map.on('mouseenter', 'events-circle', () => {
        map.getCanvas().style.cursor = 'pointer'
      })
      map.on('mouseleave', 'events-circle', () => {
        map.getCanvas().style.cursor = ''
      })

      // Paint whatever is already in the store.
      ;(map.getSource('events') as maplibregl.GeoJSONSource).setData(
        toGeoJSON(useEventsStore.getState().events),
      )

      // Camera markers (Phase 2)
      map.addSource('cameras', { type: 'geojson', data: camerasToGeoJSON([]) })
      map.addLayer({
        id: 'cameras-circle',
        type: 'circle',
        source: 'cameras',
        paint: {
          'circle-radius': 7,
          'circle-color': CAMERA_COLOR,
          'circle-opacity': 0.9,
          'circle-stroke-width': 2,
          'circle-stroke-color': '#ffffff',
        },
      })
      map.on('click', 'cameras-circle', (e) => {
        const feature = e.features?.[0]
        if (!feature) return
        const props = feature.properties as { name: string; status: string; type: string }
        new maplibregl.Popup({ offset: 12, closeButton: false })
          .setLngLat(e.lngLat)
          .setHTML(
            `<div style="font-family:ui-sans-serif,system-ui;max-width:220px">` +
              `<div style="font-size:11px;color:#94a3b8">Camera · ${props.type}</div>` +
              `<div style="font-weight:600;color:#e2e8f0;margin:2px 0">${props.name}</div>` +
              `<div style="font-size:11px;color:${props.status === 'online' ? '#34d399' : '#fb923c'}">${props.status}</div>` +
              `</div>`,
          )
          .addTo(map)
      })
      map.on('mouseenter', 'cameras-circle', () => {
        map.getCanvas().style.cursor = 'pointer'
      })
      map.on('mouseleave', 'cameras-circle', () => {
        map.getCanvas().style.cursor = ''
      })

      // Paint cameras already fetched.
      ;(map.getSource('cameras') as maplibregl.GeoJSONSource).setData(
        camerasToGeoJSON(camerasRef.current),
      )

      // Imported GeoJSON layers (#55)
      addGeoLayers(map, geoLayersRef.current)

      // Measure tool layers (#48, #49)
      map.addSource('measure', { type: 'geojson', data: measureGeoJSON([]) })
      map.addLayer({
        id: 'measure-fill',
        type: 'fill',
        source: 'measure',
        filter: ['==', ['geometry-type'], 'Polygon'],
        paint: { 'fill-color': '#e5e5e5', 'fill-opacity': 0.12 },
      })
      map.addLayer({
        id: 'measure-line',
        type: 'line',
        source: 'measure',
        filter: ['==', ['geometry-type'], 'LineString'],
        paint: { 'line-color': '#f5f5f5', 'line-width': 2, 'line-dasharray': [2, 1.5] },
      })
      map.addSource('measure-vertices', { type: 'geojson', data: verticesGeoJSON([]) })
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

      // Clicking the map in measure mode drops a vertex.
      map.on('click', (e) => {
        if (measureModeRef.current === 'off') return
        setMeasurePoints((prev) => [...prev, [e.lngLat.lng, e.lngLat.lat]])
      })
      // Right-click or Esc finishes; layers persist until cleared.

      // Heatmap layer (#5) — hidden by default, toggled from the toolbar.
      map.addLayer(
        {
          id: 'events-heatmap',
          type: 'heatmap',
          source: 'events',
          layout: { visibility: 'none' },
          paint: {
            'heatmap-weight': ['interpolate', ['linear'], ['get', 'weight'], 0, 0.2, 4, 1],
            'heatmap-intensity': 0.9,
            'heatmap-radius': 30,
            'heatmap-opacity': 0.7,
          },
        },
        'events-circle',
      )
    })

    return () => {
      map.remove()
      mapRef.current = null
      readyRef.current = false
    }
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

  // Push imported GeoJSON layer updates into the map
  useEffect(() => {
    const map = mapRef.current
    if (!map || !readyRef.current || !geoLayers) return
    addGeoLayers(map, geoLayers)
    for (const layer of geoLayers) {
      ;(map.getSource(`geo-src-${layer.id}`) as maplibregl.GeoJSONSource | undefined)?.setData(
        layerData(layer),
      )
    }
  }, [geoLayers])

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

  const measurement =
    measureMode === 'distance'
      ? `${pathLengthKm(measurePoints).toFixed(2)} km`
      : measureMode === 'area'
        ? `${ringAreaKm2(measurePoints).toFixed(2)} km²`
        : null

  // Basemap switcher (#43, #46)
  useEffect(() => {
    const map = mapRef.current
    if (!map || !readyRef.current) return
    map.setStyle(BASEMAPS[basemap])
    // re-add our layers after style change
    map.once('styledata', () => {
      readyRef.current = true
      if (!map.getSource('events')) map.addSource('events', { type: 'geojson', data: toGeoJSON(useEventsStore.getState().events) })
      if (!map.getSource('cameras')) map.addSource('cameras', { type: 'geojson', data: camerasToGeoJSON(camerasRef.current) })
      if (!map.getLayer('events-circle')) {
        map.addLayer({
          id: 'events-circle',
          type: 'circle',
          source: 'events',
          paint: {
            'circle-radius': 5,
            'circle-color': ['get', 'color'],
            'circle-opacity': 0.85,
            'circle-stroke-width': 1.5,
            'circle-stroke-color': '#141414',
          },
        })
      }
      if (!map.getLayer('cameras-circle')) {
        map.addLayer({
          id: 'cameras-circle',
          type: 'circle',
          source: 'cameras',
          paint: {
            'circle-radius': 7,
            'circle-color': CAMERA_COLOR,
            'circle-opacity': 0.9,
            'circle-stroke-width': 2,
            'circle-stroke-color': '#ffffff',
          },
        })
      }
      if (!map.getLayer('events-heatmap')) {
        map.addLayer(
          {
            id: 'events-heatmap',
            type: 'heatmap',
            source: 'events',
            layout: { visibility: heatmap ? 'visible' : 'none' },
            paint: {
              'heatmap-weight': ['interpolate', ['linear'], ['get', 'weight'], 0, 0.2, 4, 1],
              'heatmap-intensity': 0.9,
              'heatmap-radius': 30,
              'heatmap-opacity': 0.7,
            },
          },
          'events-circle',
        )
      }
      addGeoLayers(map, geoLayersRef.current)
      if (!map.getSource('measure')) map.addSource('measure', { type: 'geojson', data: measureGeoJSON([]) })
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
      if (!map.getSource('measure-vertices'))
        map.addSource('measure-vertices', { type: 'geojson', data: verticesGeoJSON([]) })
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
      ;(map.getSource('measure') as maplibregl.GeoJSONSource | undefined)?.setData(
        measureGeoJSON(measurePointsRef.current),
      )
      ;(map.getSource('measure-vertices') as maplibregl.GeoJSONSource | undefined)?.setData(
        verticesGeoJSON(measurePointsRef.current),
      )
    })
  }, [basemap, heatmap])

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

  return (
    <div className="relative h-full overflow-hidden rounded-xl border border-slate-800">
      <div ref={containerRef} className="h-full w-full" />

      {/* Map toolbar (#2, #5, #43) */}
      <div className="absolute left-3 top-3 flex items-center gap-2 rounded-lg border border-slate-800 bg-[#1b1b1b]/90 px-2 py-1.5">
        {(['grey', 'light', 'satellite', 'offline'] as const).map((name) => (
          <button
            key={name}
            onClick={() => setBasemap(name)}
            title={name === 'offline' ? 'Disk-cached tiles (#56) — works without internet' : undefined}
            className={`rounded px-2 py-0.5 text-[10px] capitalize ${
              basemap === name ? 'bg-sky-500/20 text-sky-300' : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            {name}
          </button>
        ))}
        <span className="h-4 w-px bg-slate-700" />
        <button
          onClick={() => setGlobe((v) => !v)}
          className={`rounded px-2 py-0.5 text-[10px] ${
            globe ? 'bg-sky-500/20 text-sky-300' : 'text-slate-400 hover:text-slate-200'
          }`}
        >
          Globe
        </button>
        <button
          onClick={() => setHeatmap((v) => !v)}
          className={`rounded px-2 py-0.5 text-[10px] ${
            heatmap ? 'bg-sky-500/20 text-sky-300' : 'text-slate-400 hover:text-slate-200'
          }`}
        >
          Heatmap
        </button>
        <span className="h-4 w-px bg-slate-700" />
        {(['distance', 'area'] as const).map((mode) => (
          <button
            key={mode}
            onClick={() => {
              setMeasureMode((m) => (m === mode ? 'off' : mode))
              setMeasurePoints([])
            }}
            className={`rounded px-2 py-0.5 text-[10px] ${
              measureMode === mode
                ? 'bg-slate-200 text-slate-900'
                : 'text-slate-400 hover:text-slate-200'
            }`}
            title={mode === 'distance' ? 'Click points for path length (#48)' : 'Click a polygon for area (#49)'}
          >
            {mode === 'distance' ? 'Measure km' : 'Measure km²'}
          </button>
        ))}
        {measurement && (
          <span className="rounded bg-slate-200/10 px-2 py-0.5 text-[10px] text-slate-200">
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
            className="rounded px-1.5 py-0.5 text-[10px] text-slate-500 hover:text-slate-300"
            title="Clear (Esc)"
          >
            ✕
          </button>
        )}
      </div>

      {measureMode !== 'off' && (
        <div className="pointer-events-none absolute left-1/2 top-3 -translate-x-1/2 rounded-lg border border-slate-800 bg-[#1b1b1b]/90 px-3 py-1.5 text-[10px] text-slate-400">
          Measure {measureMode}: click points · right-click clears · Esc exits
        </div>
      )}

      <div className="pointer-events-none absolute bottom-3 left-3 rounded-lg border border-slate-800 bg-[#1b1b1b]/90 px-3 py-2">
        <div className="mb-1 text-[10px] uppercase tracking-widest text-slate-500">Severity</div>
        <div className="flex items-center gap-3 text-[10px] text-slate-400">
          {Object.entries({
            info: 'Info',
            minor: 'Minor',
            moderate: 'Moderate',
            severe: 'Severe',
            critical: 'Critical',
          }).map(([key, label]) => (
            <span key={key} className="flex items-center gap-1">
              <span className="h-2 w-2 rounded-full" style={{ background: severityColor(key) }} />
              {label}
            </span>
          ))}
        </div>
      </div>
    </div>
  )
}
