import { useCallback, useEffect, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Expand } from 'lucide-react'

import { api } from '../../lib/api'
import { apiUrl } from '../../lib/apiUrl'
import { LowLatencyPlayer } from '../../components/player/LowLatencyPlayer'

export type TheaterMode = 'live' | 'oraculis'

/**
 * Full-size theater viewer: low-latency public stream (WHEP → LL-HLS → HLS
 * ladder) or the ORACULIS vision-pipeline MJPEG feed for tracked cams.
 * Real browser fullscreen (button or `F`); ESC closes when not fullscreen.
 */
export function StreamTheater({
  title,
  place,
  cid,
  oraculisCameraId,
  initialMode = 'live',
  onClose,
}: {
  title: string
  place?: string
  cid: string
  oraculisCameraId?: string | null
  initialMode?: TheaterMode
  onClose: () => void
}) {
  const [mode, setMode] = useState<TheaterMode>(initialMode)
  const [isFullscreen, setIsFullscreen] = useState(false)
  const stageRef = useRef<HTMLDivElement>(null)

  const { data: ladder } = useQuery({
    queryKey: ['stream-ladder', cid],
    queryFn: () => api.publiccamStream(cid),
    staleTime: 60_000,
    retry: 1,
  })

  const toggleFullscreen = useCallback(() => {
    if (document.fullscreenElement) {
      void document.exitFullscreen()
    } else {
      void stageRef.current?.requestFullscreen().catch(() => {})
    }
  }, [])

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.target instanceof HTMLInputElement || event.target instanceof HTMLTextAreaElement) return
      if (event.key === 'Escape' && !document.fullscreenElement) onClose()
      if (event.key.toLowerCase() === 'f') toggleFullscreen()
    }
    const onFullscreenChange = () => setIsFullscreen(Boolean(document.fullscreenElement))
    window.addEventListener('keydown', onKey)
    document.addEventListener('fullscreenchange', onFullscreenChange)
    return () => {
      window.removeEventListener('keydown', onKey)
      document.removeEventListener('fullscreenchange', onFullscreenChange)
    }
  }, [onClose, toggleFullscreen])

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/85 p-4 backdrop-blur-sm" onClick={onClose}>
      <div
        className="card animate-fade-slide-in w-full max-w-5xl overflow-hidden !rounded-2xl"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-3 border-b hairline px-4 py-2.5">
          <div className="min-w-0">
            <div className="truncate text-sm font-semibold text-slate-100">{title}</div>
            <div className="truncate text-[10px] text-slate-500">{place || 'Unknown location'}</div>
          </div>
          <div className="flex items-center gap-2">
            <button onClick={toggleFullscreen} title="Fullscreen (F)" className="btn !px-2 !py-1">
              <Expand size={12} />
              {isFullscreen ? 'Exit' : 'Fullscreen'}
            </button>
            <button onClick={onClose} className="btn-ghost !px-2 !py-1 text-slate-400 hover:text-slate-200" aria-label="Close">
              ✕
            </button>
          </div>
        </div>

        <div ref={stageRef} className="relative flex h-[70vh] items-center justify-center bg-black">
          {mode === 'live' ? (
            <LowLatencyPlayer ladder={ladder ?? null} />
          ) : oraculisCameraId ? (
            <img
              src={apiUrl(`/api/v1/cameras/${oraculisCameraId}/stream.mjpg`)}
              alt={title}
              className="max-h-full max-w-full object-contain"
            />
          ) : (
            <div className="text-xs text-slate-600">Live stream unavailable.</div>
          )}
          {mode === 'oraculis' && (
            <span className="pointer-events-none absolute left-2 top-2 rounded-md bg-black/70 px-2 py-0.5 text-[10px] font-bold tracking-widest text-sky-300 backdrop-blur">
              ORACULIS PIPELINE · LIVE
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2 border-t hairline px-4 py-2.5">
          <button
            onClick={() => setMode('live')}
            disabled={!ladder || (ladder.mode === 'still' && !ladder.source_url)}
            className={mode === 'live' ? 'btn-accent' : 'btn'}
          >
            Live video
          </button>
          {oraculisCameraId && (
            <button onClick={() => setMode('oraculis')} className={mode === 'oraculis' ? 'btn-accent' : 'btn'}>
              ORACULIS feed
            </button>
          )}
          <span className="flex-1" />
          <span className="text-[10px] text-slate-600">F = fullscreen · ESC = close</span>
        </div>
      </div>
    </div>
  )
}
