import { useEffect, useRef } from 'react'
import maplibregl from 'maplibre-gl'
import { useQuery } from '@tanstack/react-query'
import 'maplibre-gl/dist/maplibre-gl.css'

import { api, type CameraInfo, type EventItem } from '../../lib/api'
import { CAMERA_COLOR, eventTypeLabel, severityColor } from '../../lib/constants'
import { useEventsStore } from '../../stores/events'

const CARTO_DARK_STYLE = 'https://basemaps.cartocdn.com/gl/dark-matter-gl-style.json'
const DEMO_TILES_STYLE = 'https://demotiles.maplibre.org/style.json'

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
      style: CARTO_DARK_STYLE,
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
          'circle-stroke-color': '#0f172a',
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

  return (
    <div className="relative h-full overflow-hidden rounded-xl border border-slate-800">
      <div ref={containerRef} className="h-full w-full" />
      <div className="pointer-events-none absolute bottom-3 left-3 rounded-lg border border-slate-800 bg-[#0a1020]/90 px-3 py-2">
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
