/** GEOINT workspace — GeoJSON import/export (#54, #55) + offline map cache (#56). */

import { useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, type GeoLayerInfo } from '../../lib/api'
import { apiUrl } from '../../lib/apiUrl'

function Panel({ title, actions, children }: { title: string; actions?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-slate-800 bg-[#1b1b1b]">
      <div className="flex items-center justify-between border-b border-slate-800 px-4 py-2.5">
        <h2 className="text-sm font-semibold text-slate-200">{title}</h2>
        {actions}
      </div>
      <div className="p-4">{children}</div>
    </div>
  )
}

const inputCls = 'rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-slate-200'

export function GeointPage() {
  const queryClient = useQueryClient()
  const fileRef = useRef<HTMLInputElement>(null)
  const [name, setName] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [pendingFile, setPendingFile] = useState<File | null>(null)

  const { data: layers } = useQuery({
    queryKey: ['geo-layers'],
    queryFn: () => api.geoLayers(false),
  })
  const { data: stats } = useQuery({
    queryKey: ['geo-stats'],
    queryFn: api.geoStats,
    refetchInterval: 15_000,
  })

  const importLayer = useMutation({
    mutationFn: async () => {
      if (!pendingFile) throw new Error('Choose a .geojson file first')
      const text = await pendingFile.text()
      let data: GeoJSON.FeatureCollection
      try {
        data = JSON.parse(text) as GeoJSON.FeatureCollection
      } catch {
        throw new Error('File is not valid JSON')
      }
      return api.importGeoLayer({
        name: (name || pendingFile.name.replace(/\.(geo)?json$/i, '')).slice(0, 120),
        data,
      })
    },
    onSuccess: () => {
      setError(null)
      setName('')
      setPendingFile(null)
      if (fileRef.current) fileRef.current.value = ''
      queryClient.invalidateQueries({ queryKey: ['geo-layers'] })
      queryClient.invalidateQueries({ queryKey: ['geo-stats'] })
    },
    onError: (err: Error) => setError(err.message),
  })

  const removeLayer = useMutation({
    mutationFn: api.deleteGeoLayer,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['geo-layers'] })
      queryClient.invalidateQueries({ queryKey: ['geo-stats'] })
    },
  })

  const purgeTiles = useMutation({
    mutationFn: api.purgeGeoTiles,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['geo-stats'] })
      queryClient.invalidateQueries({ queryKey: ['geo-tile-stats'] })
    },
  })

  return (
    <div className="flex h-full flex-col">
      <header className="border-b border-slate-800 px-6 py-3">
        <h1 className="text-lg font-semibold text-slate-100">GEOINT Workspace</h1>
        <p className="text-xs text-slate-500">
          GeoJSON import/export (#54, #55) · offline raster tile cache (#56) · layers render on the Dashboard map
        </p>
      </header>

      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
        <div className="grid gap-4 lg:grid-cols-2">
          <Panel title="Import GeoJSON layer (#55)">
            <div className="space-y-2">
              <div className="flex flex-wrap items-center gap-2">
                <input
                  ref={fileRef}
                  type="file"
                  accept=".geojson,.json,application/geo+json,application/json"
                  onChange={(e) => {
                    const file = e.target.files?.[0] ?? null
                    setPendingFile(file)
                    if (file && !name) setName(file.name.replace(/\.(geo)?json$/i, '').slice(0, 120))
                  }}
                  className="text-xs text-slate-400 file:mr-2 file:rounded file:border-0 file:bg-slate-800 file:px-2 file:py-1 file:text-xs file:text-slate-200"
                />
                <input
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Layer name"
                  className={inputCls + ' flex-1'}
                />
                <button
                  onClick={() => importLayer.mutate()}
                  disabled={importLayer.isPending || !pendingFile}
                  className="rounded-md bg-slate-200 px-3 py-1 text-xs font-medium text-slate-900 hover:bg-white disabled:opacity-40"
                >
                  {importLayer.isPending ? 'Importing…' : 'Import'}
                </button>
              </div>
              <p className="text-[10px] text-slate-500">
                FeatureCollection only · up to {stats?.max_import_features ?? 5000} features · Points, lines,
                polygons
              </p>
              {error && <p className="text-[11px] text-red-400">{error}</p>}
            </div>
          </Panel>

          <Panel title="Export (#54)">
            <div className="grid gap-2 sm:grid-cols-2">
              <a
                href={api.geoEventExportUrl(24)}
                className="rounded-lg border border-slate-800 bg-slate-900/60 px-3 py-2 text-xs text-slate-300 hover:border-slate-600"
              >
                <div className="font-medium text-slate-200">Events · 24H</div>
                <div className="text-[10px] text-slate-500">GeoJSON FeatureCollection</div>
              </a>
              <a
                href={api.geoEventExportUrl(24 * 7)}
                className="rounded-lg border border-slate-800 bg-slate-900/60 px-3 py-2 text-xs text-slate-300 hover:border-slate-600"
              >
                <div className="font-medium text-slate-200">Events · 7D</div>
                <div className="text-[10px] text-slate-500">GeoJSON FeatureCollection</div>
              </a>
              <a
                href={api.geoCameraExportUrl()}
                className="rounded-lg border border-slate-800 bg-slate-900/60 px-3 py-2 text-xs text-slate-300 hover:border-slate-600"
              >
                <div className="font-medium text-slate-200">Cameras</div>
                <div className="text-[10px] text-slate-500">Located camera nodes</div>
              </a>
              <a
                href={apiUrl('/api/v1/events/export?format=csv&since_hours=24')}
                className="rounded-lg border border-slate-800 bg-slate-900/60 px-3 py-2 text-xs text-slate-300 hover:border-slate-600"
              >
                <div className="font-medium text-slate-200">Events · CSV</div>
                <div className="text-[10px] text-slate-500">Tabular export (#134)</div>
              </a>
            </div>
          </Panel>
        </div>

        <Panel title={`Imported layers (${layers?.length ?? 0})`}>
          {(!layers || layers.length === 0) && (
            <p className="text-xs text-slate-500">No layers yet — import a FeatureCollection above.</p>
          )}
          <ul className="divide-y divide-slate-800/60">
            {layers?.map((layer: GeoLayerInfo) => (
              <li key={layer.id} className="flex items-center gap-3 py-2 text-xs">
                <span className="h-2.5 w-2.5 rounded-full border border-slate-600" style={{ background: layer.color }} />
                <div className="min-w-0 flex-1">
                  <div className="truncate text-slate-200">{layer.name}</div>
                  <div className="truncate text-[10px] text-slate-500">
                    {layer.feature_count} features · {new Date(layer.created_at).toLocaleString()}
                  </div>
                </div>
                <a
                  href={apiUrl(`/api/v1/geo/layers/${layer.id}/export`)}
                  className="rounded bg-slate-800 px-2 py-0.5 text-[10px] text-slate-300 hover:bg-slate-700"
                >
                  export
                </a>
                <button
                  onClick={() => removeLayer.mutate(layer.id)}
                  className="rounded bg-red-900/40 px-2 py-0.5 text-[10px] text-red-300 hover:bg-red-900/60"
                >
                  delete
                </button>
              </li>
            ))}
          </ul>
        </Panel>

        <Panel
          title="Offline map cache (#56)"
          actions={
            <button
              onClick={() => purgeTiles.mutate()}
              disabled={purgeTiles.isPending || !stats?.tile_cache.tiles}
              className="rounded bg-slate-800 px-2 py-1 text-[10px] text-slate-300 hover:bg-slate-700 disabled:opacity-40"
            >
              {purgeTiles.isPending ? 'Purging…' : 'Purge cache'}
            </button>
          }
        >
          <div className="grid gap-3 sm:grid-cols-3">
            <div className="rounded-lg border border-slate-800 bg-slate-900/60 px-3 py-2">
              <div className="text-[10px] uppercase tracking-widest text-slate-500">Cached tiles</div>
              <div className="mt-1 text-2xl font-semibold text-slate-100">{stats?.tile_cache.tiles ?? 0}</div>
              <div className="text-[10px] text-slate-500">{stats?.tile_cache.size_mb ?? 0} MB on disk</div>
            </div>
            <div className="rounded-lg border border-slate-800 bg-slate-900/60 px-3 py-2">
              <div className="text-[10px] uppercase tracking-widest text-slate-500">Offline readiness</div>
              <div className={`mt-1 text-2xl font-semibold ${stats?.tile_cache.offline_ready ? 'text-emerald-400' : 'text-slate-500'}`}>
                {stats?.tile_cache.offline_ready ? 'READY' : 'EMPTY'}
              </div>
              <div className="text-[10px] text-slate-500">Browse with “Offline” basemap to warm</div>
            </div>
            <div className="rounded-lg border border-slate-800 bg-slate-900/60 px-3 py-2">
              <div className="text-[10px] uppercase tracking-widest text-slate-500">Imported features</div>
              <div className="mt-1 text-2xl font-semibold text-slate-100">{stats?.layer_features ?? 0}</div>
              <div className="text-[10px] text-slate-500">{stats?.layers ?? 0} layers</div>
            </div>
          </div>
          <p className="mt-3 text-[11px] leading-relaxed text-slate-500">
            The <span className="text-slate-300">Offline</span> basemap on the Dashboard proxies Esri Canvas tiles
            through <span className="font-mono text-slate-400">{apiUrl(stats?.tile_url_template ?? '/api/v1/geo/tiles/…')}</span>{' '}
            and stores each tile under <span className="font-mono text-slate-400">data/tiles</span>. Previously viewed
            areas remain available with no internet connection; uncached tiles return 503 and MapLibre keeps the last
            view.
          </p>
        </Panel>
      </div>
    </div>
  )
}
