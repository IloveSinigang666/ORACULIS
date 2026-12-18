import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { RadioTower, Video, X } from 'lucide-react'

import { api, type WorldcamFeature } from '../../lib/api'
import { useNearbyCams } from '../../stores/nearbyCams'
import { StreamTheater } from './StreamTheater'
/**
 * "See it live" — the feature no other world-cam site has: given any event
 * (quake, weather alert, …), list the nearest live cams and watch them in the
 * low-latency theater with one click.
 */
export function NearbyCamsPanel() {
  const target = useNearbyCams((s) => s.target)
  const close = useNearbyCams((s) => s.close)
  const [theater, setTheater] = useTheaterState()

  const { data, isFetching } = useQuery({
    queryKey: ['nearby-cams', target?.lat, target?.lon],
    queryFn: () => api.worldcamsNearest(target!.lat, target!.lon, 6),
    enabled: target !== null,
    staleTime: 60_000,
  })
  const cams: WorldcamFeature[] = data?.features ?? []

  if (!target) return null

  return (
    <>
      <div className="card animate-fade-slide-in fixed bottom-4 right-4 z-40 w-80 overflow-hidden">
        <div className="flex items-center gap-2 border-b hairline px-3 py-2">
          <RadioTower size={13} className="text-sky-300" />
          <div className="min-w-0 flex-1">
            <div className="text-[11px] font-semibold text-slate-200">Nearest live cams</div>
            <div className="truncate text-[10px] text-slate-500">{target.label}</div>
          </div>
          <button onClick={close} className="btn-ghost !p-1 text-slate-500 hover:text-slate-200" aria-label="Close">
            <X size={13} />
          </button>
        </div>

        <div className="max-h-72 overflow-y-auto">
          {isFetching && cams.length === 0 && (
            <div className="px-3 py-6 text-center text-[11px] text-slate-500">Scanning the globe…</div>
          )}
          {!isFetching && cams.length === 0 && (
            <div className="px-3 py-6 text-center text-[11px] text-slate-500">
              No live cams within range of this event.
            </div>
          )}
          <ul className="divide-y divide-white/[0.05]">
            {cams.map((cam) => (
              <li key={cam.properties.cid} className="flex items-center gap-2 px-3 py-2 transition-colors hover:bg-white/[0.03]">
                <div className="min-w-0 flex-1">
                  <div className="truncate text-xs text-slate-200">{cam.properties.n}</div>
                  <div className="truncate text-[10px] text-slate-500">
                    {cam.properties.dist_km != null ? `${cam.properties.dist_km} km · ` : ''}
                    {cam.properties.c || cam.properties.src}
                  </div>
                </div>
                <button onClick={() => setTheater(cam)} className="btn-accent !px-2 !py-1 !text-[10px]">
                  <Video size={11} />
                  Watch
                </button>
              </li>
            ))}
          </ul>
        </div>
      </div>

      {theater && (
        <StreamTheater
          title={theater.properties.n}
          place={theater.properties.c}
          cid={theater.properties.cid}
          onClose={() => setTheater(null)}
        />
      )}
    </>
  )
}

function useTheaterState(): [WorldcamFeature | null, (cam: WorldcamFeature | null) => void] {
  return useState<WorldcamFeature | null>(null)
}
