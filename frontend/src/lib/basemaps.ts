import type maplibregl from 'maplibre-gl'

/**
 * Shared basemap styles for every map surface (dashboard MapPanel, WorldCams
 * globe, …).
 *
 * - "dark"      → Esri Dark Gray Canvas: refined dark cartography (keyless)
 * - "light"     → Esri Light Gray Canvas: clean light grey with labels
 * - "satellite" → Esri World Imagery, desaturated to the greyscale theme
 *
 * All keyless Esri raster endpoints; the map error handler falls back to the
 * MapLibre demo tiles when unreachable.
 *
 * (CARTO basemaps now return an "API KEY REQUIRED" image tile on
 * basemaps.cartocdn.com, so they are not usable without a key.)
 */

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type BasemapStyle = any

export type BasemapName = 'dark' | 'light' | 'satellite'

const ESRI_ATTRIBUTION = 'Esri, HERE, Garmin, FAO, NOAA, USGS'

function esriGrayStyle(variant: 'Dark' | 'Light', name: string): BasemapStyle {
  const base = `https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_${variant}_Gray_Base/MapServer/tile/{z}/{y}/{x}`
  const labels = `https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_${variant}_Gray_Reference/MapServer/tile/{z}/{y}/{x}`
  return {
    version: 8,
    name,
    sources: {
      base: {
        type: 'raster',
        tiles: [base],
        tileSize: 256,
        maxzoom: 16,
        attribution: ESRI_ATTRIBUTION,
      },
      labels: {
        type: 'raster',
        tiles: [labels],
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
export const SATELLITE_STYLE: any = {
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

// Keyless fallback when the basemap CDN is unreachable.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export const DEMO_TILES_STYLE: any = 'https://demotiles.maplibre.org/style.json'

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export const BASEMAPS: Record<BasemapName, any> = {
  dark: esriGrayStyle('Dark', 'oraculis-dark'),
  light: esriGrayStyle('Light', 'oraculis-light'),
  satellite: SATELLITE_STYLE,
}

export function getBasemap(name: BasemapName): BasemapStyle {
  return BASEMAPS[name] ?? BASEMAPS.dark
}

/**
 * Globe atmosphere (MapLibre v5): deep-space backdrop with a subtle cyan
 * horizon glow around the planet. Best-effort — older MapLibre builds without
 * `setSky` simply skip it.
 */
export function applyAtmosphere(map: maplibregl.Map): void {
  try {
    const sky = map as unknown as {
      setSky?: (style: Record<string, unknown>) => void
    }
    sky.setSky?.({
      'sky-color': '#04060a',
      'horizon-color': '#123a46',
      'fog-color': '#0c0e10',
      'fog-ground-blend': 0.55,
      'horizon-fog-blend': 0.6,
      'sky-horizon-blend': 0.6,
      'atmosphere-blend': ['interpolate', ['linear'], ['zoom'], 0, 1, 7, 0.8, 11, 0],
    })
  } catch {
    /* older MapLibre without sky support */
  }
}

/** Enable the globe projection (best-effort, like setSky). */
export function applyGlobe(map: maplibregl.Map): void {
  try {
    ;(map as unknown as { setProjection: (p: { type: string }) => void }).setProjection({
      type: 'globe',
    })
  } catch {
    /* older MapLibre without globe support */
  }
}
