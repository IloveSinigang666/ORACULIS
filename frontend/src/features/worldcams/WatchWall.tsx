import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { LayoutGrid, Maximize2, X } from 'lucide-react'

import { api, type WorldcamFeature } from '../../lib/api'
import { LowLatencyPlayer } from '../../components/player/LowLatencyPlayer'
import { StreamTheater } from './StreamTheater'

type Layout = 1 | 2 | 3

const LAYOUT_CLASS: Record<Layout, string> = {
  1: 'grid-cols-1',
  2: 'grid-cols-1 sm:grid-cols-2',
  3: 'grid-cols-2 lg:grid-cols-3',
}

/**
 * Multi-cam watch wall: a glass dock with live low-latency tiles for tracked
 * cams. Every tile rides the same WHEP → LL-HLS → HLS ladder as the theater;
 * clicking one expands it to full size. (The multi-view feature big world-cam
 * sites gate behind a paywall.)
 */
export function WatchWall({
  open,
  onClose,
  onToggle,
}: {
  open: boolean
  onClose: () => void
  onToggle: () => void
}) {
  const [layout, setLayout] = useState<Layout>(2)
  const [theater, setTheater] = useState<WorldcamFeature | null>(null)

  const { data } = useQuery({
    queryKey: ['worldcams-tracked'],
    queryFn: () => api.worldcams({ tracked_only: true, live_only: false, limit: 24 }),
    refetchInterval: 30_000,
    enabled: open,
  })
  const cams = data?.features ?? []

  return (
    <>
      {/* Dock toggle */}
      <button
        onClick={onToggle}
        className={`absolute bottom-14 right-3 z-10 flex items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-medium shadow-lg backdrop-blur-xl transition-colors ${
          open
            ? 'border-sky-400/40 bg-sky-400/15 text-sky-300'
            : 'border-white/[0.08] bg-black/45 text-slate-300 hover:text-white'
        }`}
      >
        <LayoutGrid size={13} />
        Watch wall{cams.length > 0 ? ` · ${cams.length}` : ''}
      </button>

      {/* Dock */}
      {open && (
        <div className="animate-fade-slide-in absolute bottom-0 left-0 right-0 z-10 max-h-[46vh] overflow-hidden rounded-t-2xl border-t border-white/[0.08] bg-[#121212]/90 shadow-[0_-20px_60px_-20px_rgba(0,0,0,0.8)] backdrop-blur-2xl">
          <div className="flex items-center gap-3 border-b hairline px-4 py-2">
            <span className="text-[10px] font-bold uppercase tracking-widest text-slate-400">
              Watch wall — tracked live cams
            </span>
            <div className="flex items-center rounded-lg bg-white/[0.05] p-0.5">
              {([1, 2, 3] as const).map((n) => (
                <button
                  key={n}
                  onClick={() => setLayout(n)}
                  className={`rounded-[6px] px-2 py-0.5 text-[10px] font-medium transition-colors ${
                    layout === n ? 'bg-sky-400/20 text-sky-300' : 'text-slate-400 hover:text-slate-200'
                  }`}
                >
                  {n === 1 ? '1×1' : n === 2 ? '2×2' : '3×2'}
                </button>
              ))}
            </div>
            <span className="flex-1" />
            <button onClick={onClose} className="btn-ghost !p-1 text-slate-500 hover:text-slate-200" aria-label="Close wall">
              <X size={13} />
            </button>
          </div>

          <div className="max-h-[calc(46vh-40px)] overflow-y-auto p-3">
            {cams.length === 0 ? (
              <div className="px-2 py-6 text-center text-xs text-slate-500">
                No tracked cams yet — shift-click cams on the globe and hit <span className="text-slate-300">Track all</span>,
                or use <span className="text-slate-300">Track live cam</span> in a cam panel.
              </div>
            ) : (
              <div className={`grid gap-2 ${LAYOUT_CLASS[layout]}`}>
                {cams.map((cam) => (
                  <WatchTile key={cam.properties.cid} cam={cam} onExpand={() => setTheater(cam)} />
                ))}
              </div>
            )}
          </div>
        </div>
      )}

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

function WatchTile({ cam, onExpand }: { cam: WorldcamFeature; onExpand: () => void }) {
  const { data: ladder } = useQuery({
    queryKey: ['stream-ladder', cam.properties.cid],
    queryFn: () => api.publiccamStream(cam.properties.cid),
    staleTime: 60_000,
    retry: 1,
  })

  return (
    <div className="group relative overflow-hidden rounded-xl border border-white/[0.07] bg-black">
      <div className="aspect-video">
        <LowLatencyPlayer ladder={ladder ?? null} badgePosition="right" />
      </div>
      <div className="pointer-events-none absolute inset-x-0 bottom-0 flex items-end justify-between gap-2 bg-gradient-to-t from-black/85 to-transparent px-2 pb-1.5 pt-6">
        <div className="min-w-0">
          <div className="truncate text-[11px] font-semibold text-slate-100">{cam.properties.n}</div>
          <div className="truncate text-[9px] text-slate-400">{cam.properties.c}</div>
        </div>
        <button
          onClick={onExpand}
          title="Expand to theater"
          className="pointer-events-auto rounded-md bg-black/60 p-1 text-slate-300 opacity-0 backdrop-blur transition-opacity hover:text-white group-hover:opacity-100"
        >
          <Maximize2 size={12} />
        </button>
      </div>
    </div>
  )
}
