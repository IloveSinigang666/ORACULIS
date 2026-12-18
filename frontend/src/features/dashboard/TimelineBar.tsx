import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import { api, type EventItem } from '../../lib/api'
import { useEventsStore } from '../../stores/events'

/** Historical event timeline (#9): histogram + brush scrubber + playback. */

const RANGES: { key: string; label: string; hours: number }[] = [
  { key: '1h', label: '1H', hours: 1 },
  { key: '6h', label: '6H', hours: 6 },
  { key: '24h', label: '24H', hours: 24 },
  { key: '7d', label: '7D', hours: 24 * 7 },
]

const BUCKETS = 48
/** Playback window width, as a fraction of the visible range. */
const PLAY_WINDOW_FRACTION = 0.08
const PLAY_DURATION_MS = 14_000

interface Bucket {
  start: number
  end: number
  count: number
}

function bucketize(events: EventItem[], rangeStartMs: number, rangeEndMs: number): Bucket[] {
  const span = Math.max(1, rangeEndMs - rangeStartMs)
  const width = span / BUCKETS
  const buckets: Bucket[] = Array.from({ length: BUCKETS }, (_, i) => ({
    start: rangeStartMs + i * width,
    end: rangeStartMs + (i + 1) * width,
    count: 0,
  }))
  for (const event of events) {
    const t = new Date(event.occurred_at).getTime()
    const idx = Math.floor((t - rangeStartMs) / width)
    if (idx >= 0 && idx < BUCKETS) buckets[idx].count += 1
  }
  return buckets
}

export function TimelineBar() {
  const [rangeKey, setRangeKey] = useState('24h')
  const [loading, setLoading] = useState(false)
  const [window_, setWindow] = useState<{ start: number; end: number } | null>(null)
  const [playing, setPlaying] = useState(false)
  const histogramRef = useRef<HTMLDivElement>(null)
  const dragRef = useRef<{ startPct: number } | null>(null)
  const playRef = useRef<number | null>(null)

  const upsertMany = useEventsStore((s) => s.upsertMany)
  const setTimelineWindow = useEventsStore((s) => s.setTimelineWindow)

  const rangeHours = RANGES.find((r) => r.key === rangeKey)?.hours ?? 24
  const rangeEndMs = useMemo(() => Date.now(), [rangeKey])
  const rangeStartMs = rangeEndMs - rangeHours * 3_600_000

  // Load history into the store (map + feed show it; live stream keeps merging).
  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setPlaying(false)
    setWindow(null)
    const since = new Date(rangeEndMs - rangeHours * 3_600_000).toISOString()
    api
      .events({ since, limit: 1000 })
      .then((data) => {
        if (cancelled) return
        upsertMany(data.items)
      })
      .catch(() => undefined)
      .finally(() => !cancelled && setLoading(false))
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rangeKey])

  const displayed = useEventsStore((s) => s.events)
  const buckets = useMemo(
    () => bucketize(displayed, rangeStartMs, rangeEndMs),
    [displayed, rangeStartMs, rangeEndMs],
  )
  const maxCount = Math.max(1, ...buckets.map((b) => b.count))
  const inRange = displayed.filter((e) => {
    const t = new Date(e.occurred_at).getTime()
    return t >= rangeStartMs && t <= rangeEndMs
  })

  // Push the selected (or playing) window into the display override.
  useEffect(() => {
    if (!window_) {
      setTimelineWindow(null)
      return
    }
    setTimelineWindow(
      displayed.filter((e) => {
        const t = new Date(e.occurred_at).getTime()
        return t >= window_.start && t <= window_.end
      }),
    )
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [window_, displayed])

  // Clear the override when unmounting (leaving the dashboard).
  useEffect(() => () => setTimelineWindow(null), [setTimelineWindow])

  const pctToTime = useCallback(
    (pct: number) => rangeStartMs + (Math.min(100, Math.max(0, pct)) / 100) * (rangeEndMs - rangeStartMs),
    [rangeStartMs, rangeEndMs],
  )

  const pointToPct = useCallback((clientX: number) => {
    const el = histogramRef.current
    if (!el) return 0
    const rect = el.getBoundingClientRect()
    return ((clientX - rect.left) / rect.width) * 100
  }, [])

  const onPointerDown = (e: React.PointerEvent) => {
    if (playing) return
    const pct = pointToPct(e.clientX)
    dragRef.current = { startPct: pct }
    setWindow({ start: pctToTime(pct), end: pctToTime(pct) })
    ;(e.target as HTMLElement).setPointerCapture?.(e.pointerId)
  }

  const onPointerMove = (e: React.PointerEvent) => {
    const drag = dragRef.current
    if (!drag) return
    const pct = pointToPct(e.clientX)
    const a = pctToTime(Math.min(drag.startPct, pct))
    const b = pctToTime(Math.max(drag.startPct, pct))
    setWindow({ start: a, end: b })
  }

  // Playback: slide a window across the range.
  useEffect(() => {
    if (!playing) {
      if (playRef.current !== null) {
        cancelAnimationFrame(playRef.current)
        playRef.current = null
      }
      return
    }
    const span = rangeEndMs - rangeStartMs
    const width = span * PLAY_WINDOW_FRACTION
    const startMs = performance.now()
    const tick = (now: number) => {
      const t = Math.min(1, (now - startMs) / PLAY_DURATION_MS)
      const wStart = rangeStartMs + t * (span - width)
      setWindow({ start: wStart, end: wStart + width })
      if (t < 1) {
        playRef.current = requestAnimationFrame(tick)
      } else {
        setPlaying(false)
        playRef.current = null
      }
    }
    playRef.current = requestAnimationFrame(tick)
    return () => {
      if (playRef.current !== null) cancelAnimationFrame(playRef.current)
      playRef.current = null
    }
  }, [playing, rangeStartMs, rangeEndMs])

  const clearBrush = () => {
    setPlaying(false)
    setWindow(null)
  }

  const fmtTime = (ms: number) =>
    new Date(ms).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
  const fmtDay = (ms: number) => new Date(ms).toLocaleDateString([], { month: 'short', day: 'numeric' })

  const rangeLabel =
    rangeHours >= 24
      ? `${fmtDay(rangeStartMs)} – ${fmtDay(rangeEndMs)}`
      : `${fmtTime(rangeStartMs)} – ${fmtTime(rangeEndMs)}`

  return (
    <div className="card px-4 py-2.5">
      <div className="mb-1.5 flex items-center gap-3">
        <span className="text-[10px] font-semibold uppercase tracking-widest text-slate-500">
          Timeline
        </span>
        <div className="flex items-center rounded-lg bg-white/[0.05] p-0.5">
          {RANGES.map((r) => (
            <button
              key={r.key}
              onClick={() => {
                setRangeKey(r.key)
                setPlaying(false)
              }}
              className={`rounded-[6px] px-1.5 py-0.5 text-[10px] font-medium transition-colors ${
                rangeKey === r.key
                  ? 'bg-sky-400/20 text-sky-300'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              {r.label}
            </button>
          ))}
        </div>

        <span className="text-[10px] tabular-nums text-slate-500">
          {loading ? 'loading…' : `${inRange.length} events · ${rangeLabel}`}
        </span>

        <div className="ml-auto flex items-center gap-2">
          {window_ && (
            <span className="text-[10px] tabular-nums text-slate-400">
              {fmtTime(window_.start)} → {fmtTime(window_.end)}
            </span>
          )}
          <button
            onClick={() => setPlaying((v) => !v)}
            className={playing ? 'btn-primary !py-1' : 'btn !py-1'}
          >
            {playing ? '❚❚ Pause' : '▶ Replay'}
          </button>
          {window_ && !playing && (
            <button onClick={clearBrush} className="btn !py-1">
              Live
            </button>
          )}
        </div>
      </div>

      {/* Histogram + brush */}
      <div
        ref={histogramRef}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={() => (dragRef.current = null)}
        className="relative h-14 cursor-crosshair touch-none select-none"
        title="Drag to scrub a time window — the map and feed replay it"
      >
        <div className="flex h-full items-end gap-px">
          {buckets.map((b, i) => {
            const height = (b.count / maxCount) * 100
            return (
              <div
                key={i}
                className="flex-1 rounded-t-[2px] bg-gradient-to-t from-slate-600/60 to-slate-400/50 transition-colors hover:to-sky-300/70"
                style={{ height: `${Math.max(height, b.count > 0 ? 6 : 1.5)}%` }}
              />
            )
          })}
        </div>
        {window_ && (
          <div
            className="pointer-events-none absolute inset-y-0 border-x border-sky-400/70 bg-sky-400/10 shadow-[0_0_16px_rgba(34,211,238,0.25)]"
            style={{
              left: `${((window_.start - rangeStartMs) / (rangeEndMs - rangeStartMs)) * 100}%`,
              width: `${((window_.end - window_.start) / (rangeEndMs - rangeStartMs)) * 100}%`,
            }}
          />
        )}
      </div>
    </div>
  )
}
