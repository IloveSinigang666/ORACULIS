import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import Hls from 'hls.js'

import type { StreamLadder } from '../../lib/api'
import { WhepPlayer } from './WhepPlayer'

/**
 * Playback ladder for public agency streams:
 *
 *   1. WHEP (WebRTC via MediaMTX)   — sub-second, preferred
 *   2. MediaMTX LL-HLS              — ~1-2s
 *   3. Direct agency HLS            — 6-20s (always worked, tuned buffers)
 *   4. Still frame                  — snapshot-only cams
 *
 * Each tier steps down automatically on fatal errors or stalls, and the live
 * latency is measured and shown as a badge with a "jump to live" catch-up.
 */

type Stage = 'whep' | 'bridge-hls' | 'source-hls' | 'still' | 'failed'

function stagesFor(ladder: StreamLadder): Stage[] {
  const stages: Stage[] = []
  if (ladder.whep_url && ladder.webrtc) stages.push('whep')
  if (ladder.hls_url) stages.push('bridge-hls')
  if (ladder.source_url) stages.push('source-hls')
  if (ladder.still_url) stages.push('still')
  return stages
}

function latencyTone(seconds: number): string {
  if (seconds < 1.6) return 'text-emerald-300 bg-emerald-400/10'
  if (seconds < 5) return 'text-sky-300 bg-sky-400/10'
  return 'text-amber-300 bg-amber-400/10'
}

interface HlsStageProps {
  src: string
  onFatal: () => void
  onLatency: (seconds: number | null) => void
  registerControls: (controls: { jumpToLive: () => void } | null) => void
}

/** hls.js stage with tuned low-latency buffers, fatal-error step-down, latency. */
function HlsStage({ src, onFatal, onLatency, registerControls }: HlsStageProps) {
  const videoRef = useRef<HTMLVideoElement>(null)
  const hlsRef = useRef<Hls | null>(null)

  useEffect(() => {
    const video = videoRef.current
    if (!video) return

    if (!Hls.isSupported()) {
      // Safari plays HLS natively.
      video.src = src
      return () => {
        video.removeAttribute('src')
        video.load()
      }
    }

    const hls = new Hls({
      lowLatencyMode: true,
      backBufferLength: 30,
      maxLiveSyncPlaybackRate: 1.5,
      liveSyncDurationCount: 2,
      maxBufferLength: 8,
      manifestLoadingTimeOut: 8_000,
      fragLoadingTimeOut: 12_000,
    })
    let fatal = false
    hls.on(Hls.Events.ERROR, (_event, data) => {
      if (!data.fatal || fatal) return
      fatal = true
      onFatal()
    })
    hls.loadSource(src)
    hls.attachMedia(video)

    // Stall watchdog: no playback progress for 12s counts as dead.
    let stallTimer: ReturnType<typeof setTimeout> | null = null
    const armStall = () => {
      if (stallTimer) clearTimeout(stallTimer)
      stallTimer = setTimeout(() => {
        if (!fatal && video.readyState < 3) onFatal()
      }, 12_000)
    }
    const clearStall = () => {
      if (stallTimer) clearTimeout(stallTimer)
      stallTimer = null
    }
    video.addEventListener('playing', clearStall)
    video.addEventListener('timeupdate', clearStall)
    video.addEventListener('waiting', armStall)
    video.addEventListener('stalled', armStall)
    armStall()

    const latencyTimer = setInterval(() => {
      const latency = (hls as unknown as { latency?: number }).latency
      onLatency(typeof latency === 'number' && latency > 0 ? latency : null)
    }, 2_000)

    registerControls({
      jumpToLive: () => {
        const live = hls.liveSyncPosition
        if (live !== null && Number.isFinite(live)) {
          video.currentTime = live
          void video.play().catch(() => undefined)
        } else if (video.buffered.length > 0) {
          video.currentTime = video.buffered.end(video.buffered.length - 1) - 0.5
        }
      },
    })

    return () => {
      clearInterval(latencyTimer)
      clearStall()
      registerControls(null)
      video.removeEventListener('playing', clearStall)
      video.removeEventListener('timeupdate', clearStall)
      video.removeEventListener('waiting', armStall)
      video.removeEventListener('stalled', armStall)
      hls.destroy()
      hlsRef.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [src])

  return <video ref={videoRef} autoPlay muted playsInline controls className="h-full w-full" />
}

export function LowLatencyPlayer({
  ladder,
  className,
  badgePosition = 'left',
}: {
  ladder: StreamLadder | null
  className?: string
  badgePosition?: 'left' | 'right'
}) {
  const [stageIndex, setStageIndex] = useState(0)
  const [latency, setLatency] = useState<number | null>(null)
  const [needsCatchUp, setNeedsCatchUp] = useState(false)
  const controlsRef = useRef<{ jumpToLive: () => void } | null>(null)

  const stages = useMemo(() => (ladder ? stagesFor(ladder) : []), [ladder])

  // Reset the ladder whenever the stream changes.
  useEffect(() => {
    setStageIndex(0)
    setLatency(null)
    setNeedsCatchUp(false)
  }, [ladder?.cid])

  const stepDown = useCallback(() => {
    setLatency(null)
    setStageIndex((i) => i + 1)
  }, [])

  const stage: Stage = stages[stageIndex] ?? (stages.length > 0 ? 'failed' : 'still')
  useEffect(() => {
    if (stages.length > 0 && stageIndex >= stages.length) setStageIndex(stages.length)
  }, [stages.length, stageIndex])

  const registerControls = useCallback(
    (controls: { jumpToLive: () => void } | null) => {
      controlsRef.current = controls
    },
    [],
  )

  const stageSrc =
    ladder &&
    (stage === 'whep'
      ? ladder.whep_url
      : stage === 'bridge-hls'
        ? ladder.hls_url
        : stage === 'source-hls'
          ? ladder.source_url
          : null)

  return (
    <div className={`relative h-full w-full ${className ?? ''}`}>
      {stage === 'whep' && stageSrc && (
        <WhepPlayer
          url={stageSrc}
          onFailure={stepDown}
          onLatency={(value) => {
            setLatency(value)
            setNeedsCatchUp(false)
          }}
          className="h-full w-full"
        />
      )}
      {(stage === 'bridge-hls' || stage === 'source-hls') && stageSrc && (
        <HlsStage
          src={stageSrc}
          onFatal={stepDown}
          onLatency={(value) => {
            setLatency(value)
            setNeedsCatchUp(value !== null && value > 6)
          }}
          registerControls={registerControls}
        />
      )}
      {stage === 'still' && ladder?.still_url && (
        <img
          src={ladder.still_url}
          alt="Camera snapshot"
          className="h-full w-full object-cover"
          referrerPolicy="no-referrer"
        />
      )}
      {stage === 'failed' && (
        <div className="flex h-full w-full items-center justify-center bg-black">
          <span className="text-xs text-slate-500">stream unavailable</span>
        </div>
      )}

      {/* Live latency badge + catch-up */}
      {stage !== 'failed' && (latency !== null || stage === 'whep') && (
        <div
          className={`pointer-events-none absolute top-2 ${badgePosition === 'left' ? 'left-2' : 'right-2'} flex items-center gap-1.5`}
        >
          <span
            className={`pointer-events-auto flex items-center gap-1.5 rounded-md px-1.5 py-0.5 font-mono text-[10px] font-semibold backdrop-blur-md ${latencyTone(latency ?? 0.5)}`}
          >
            <span className="relative flex h-1.5 w-1.5">
              <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-current opacity-60" />
              <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-current" />
            </span>
            {latency !== null ? `${latency.toFixed(1)}s live` : 'LIVE'}
          </span>
          {needsCatchUp && (
            <button
              onClick={() => controlsRef.current?.jumpToLive()}
              className="pointer-events-auto rounded-md bg-amber-400/15 px-1.5 py-0.5 text-[10px] font-semibold text-amber-300 backdrop-blur-md hover:bg-amber-400/25"
            >
              Jump to live
            </button>
          )}
        </div>
      )}
    </div>
  )
}
