import { useEffect, useRef, useState } from 'react'
import maplibregl from 'maplibre-gl'
import { useQuery } from '@tanstack/react-query'
import 'maplibre-gl/dist/maplibre-gl.css'

import { api, type CameraInfo, type EventItem } from '../../lib/api'
import { CAMERA_COLOR, eventTypeLabel, severityColor } from '../../lib/constants'
import { useEventsStore } from '../../stores/events'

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

export function MapPanel() {
  const containerRef = useRef<HTMLDivElement>(null)
  const mapRef = useRef<maplibregl.Map | null>(null)
  const readyRef = useRef(false)
  const fallbackRef = useRef(false)

  const events = useEventsStore((s) => s.events)
  const [basemap, setBasemap] = useState<'grey' | 'light' | 'satellite'>('grey')
  const [globe, setGlobe] = useState(false)
  const [heatmap, setHeatmap] = useState(false)

  const { data: cameras } = useQuery({
    queryKey: ['cameras'],
    queryFn: api.cameras,
    refetchInterval: 15_000,
  })

  const camerasRef = useRef<CameraInfo[]>([])
  camerasRef.current = cameras ?? []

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
      </div>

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
