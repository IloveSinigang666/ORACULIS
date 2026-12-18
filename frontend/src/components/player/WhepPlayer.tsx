import { useEffect, useRef } from 'react'

/**
 * Minimal WHEP (WebRTC-HTTP Egress Protocol) player for MediaMTX.
 *
 * Sub-second live playback; reports an estimated latency from WebRTC stats
 * (de-jitter buffer + half the RTT) and signals `onFailure` so the parent
 * ladder can step down to LL-HLS / direct HLS.
 */
export function WhepPlayer({
  url,
  onFailure,
  onLatency,
  className,
}: {
  url: string
  onFailure?: () => void
  onLatency?: (latencySeconds: number | null) => void
  className?: string
}) {
  const videoRef = useRef<HTMLVideoElement>(null)
  const onFailureRef = useRef(onFailure)
  onFailureRef.current = onFailure

  useEffect(() => {
    const video = videoRef.current
    if (!video) return

    const pc = new RTCPeerConnection()
    pc.addTransceiver('video', { direction: 'recvonly' })
    pc.addTransceiver('audio', { direction: 'recvonly' })

    let failed = false
    let latencyTimer: ReturnType<typeof setInterval> | null = null
    const fail = () => {
      if (failed) return
      failed = true
      if (latencyTimer) clearInterval(latencyTimer)
      onFailureRef.current?.()
    }
    // Handshake must complete quickly; a stuck ICE is a failure signal.
    const connectTimer = setTimeout(() => {
      if (pc.connectionState !== 'connected') fail()
    }, 8_000)

    pc.ontrack = (event) => {
      video.srcObject = event.streams[0] ?? null
    }
    pc.onconnectionstatechange = () => {
      if (pc.connectionState === 'failed') fail()
    }

    // Stall watchdog: no decoded frames for 12s counts as dead (a healthy
    // stream fires timeupdate constantly, cancelling the timer).
    let stallTimer: ReturnType<typeof setTimeout> | null = null
    const armStall = () => {
      if (stallTimer) clearTimeout(stallTimer)
      stallTimer = setTimeout(() => {
        if (!failed && video.readyState < 3) fail()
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

    let stopped = false
    ;(async () => {
      try {
        const offer = await pc.createOffer()
        await pc.setLocalDescription(offer)
        await new Promise<void>((resolve) => {
          if (pc.iceGatheringState === 'complete') return resolve()
          pc.addEventListener('icegatheringstatechange', () => {
            if (pc.iceGatheringState === 'complete') resolve()
          })
        })
        if (stopped) return
        const response = await fetch(url, {
          method: 'POST',
          headers: { 'Content-Type': 'application/sdp' },
          body: pc.localDescription?.sdp,
        })
        if (!response.ok) throw new Error(`WHEP ${response.status}`)
        await pc.setRemoteDescription({ type: 'answer', sdp: await response.text() })

        // Latency estimate: de-jitter delay + half RTT (rough but honest).
        latencyTimer = setInterval(async () => {
          if (failed) return
          try {
            const stats = await pc.getStats()
            let deJitter: number | null = null
            let rtt: number | null = null
            stats.forEach((report) => {
              if (
                report.type === 'inbound-rtp' &&
                report.kind === 'video' &&
                typeof report.jitterBufferDelay === 'number' &&
                typeof report.jitterBufferEmittedCount === 'number' &&
                report.jitterBufferEmittedCount > 0
              ) {
                deJitter = report.jitterBufferDelay / report.jitterBufferEmittedCount
              }
              if (report.type === 'candidate-pair' && report.state === 'succeeded') {
                const candidate = stats.get(report.nominatedPairId ?? report.remoteCandidateId)
                if (candidate && typeof candidate.currentRoundTripTime === 'number') {
                  rtt = candidate.currentRoundTripTime
                } else if (typeof (report as { currentRoundTripTime?: number }).currentRoundTripTime === 'number') {
                  rtt = (report as { currentRoundTripTime: number }).currentRoundTripTime
                }
              }
            })
            if (deJitter !== null || rtt !== null) {
              onLatency?.((deJitter ?? 0) + (rtt ?? 0) / 2)
            }
          } catch {
            /* stats are best-effort */
          }
        }, 2_000)
      } catch (e) {
        if (!stopped) {
          console.warn('WHEP connect failed:', String(e))
          fail()
        }
      }
    })()

    return () => {
      stopped = true
      clearTimeout(connectTimer)
      clearStall()
      if (latencyTimer) clearInterval(latencyTimer)
      video.removeEventListener('playing', clearStall)
      video.removeEventListener('timeupdate', clearStall)
      video.removeEventListener('waiting', armStall)
      video.removeEventListener('stalled', armStall)
      pc.close()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [url])

  return <video ref={videoRef} autoPlay playsInline muted controls className={className} />
}
