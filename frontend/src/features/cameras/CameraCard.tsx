import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import {
  api,
  type CameraCreatePayload,
  type CameraInfo,
  type PrivacyMask,
} from '../../lib/api'
import { apiUrl } from '../../lib/apiUrl'

const STATUS_STYLES: Record<string, string> = {
  online: 'bg-emerald-500/10 text-emerald-400',
  offline: 'bg-orange-500/10 text-orange-400',
  error: 'bg-red-500/10 text-red-400',
  stopped: 'bg-slate-500/10 text-slate-400',
}

/** Continuous MJPEG live stream with automatic reconnect when it drops. */
function LiveMjpeg({ cameraId, name }: { cameraId: string; name: string }) {
  const [nonce, setNonce] = useState(0)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    if (!failed) return
    const timer = setTimeout(() => {
      setFailed(false)
      setNonce((n) => n + 1)
    }, 3000)
    return () => clearTimeout(timer)
  }, [failed])

  return (
    <>
      <img
        key={nonce}
        src={apiUrl(`/api/v1/cameras/${cameraId}/stream.mjpg?n=${nonce}`)}
        alt={name}
        className="h-full w-full object-contain"
        onLoad={() => setFailed(false)}
        onError={() => setFailed(true)}
      />
      {failed && (
        <div className="pointer-events-none absolute inset-0 flex items-center justify-center text-xs text-slate-500">
          stream unavailable — reconnecting…
        </div>
      )}
    </>
  )
}

/** Minimal WHEP player for MediaMTX WebRTC (sub-second live view). */
function WhepPlayer({ url }: { url: string }) {
  const videoRef = useRef<HTMLVideoElement>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const video = videoRef.current
    if (!video) return
    const pc = new RTCPeerConnection()
    pc.addTransceiver('video', { direction: 'recvonly' })
    pc.addTransceiver('audio', { direction: 'recvonly' })
    pc.ontrack = (event) => {
      video.srcObject = event.streams[0]
    }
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
        const response = await fetch(url, {
          method: 'POST',
          headers: { 'Content-Type': 'application/sdp' },
          body: pc.localDescription?.sdp,
        })
        if (!response.ok) throw new Error(`WHEP ${response.status}`)
        await pc.setRemoteDescription({
          type: 'answer',
          sdp: await response.text(),
        })
      } catch (e) {
        if (!stopped) setError(String(e))
      }
    })()
    return () => {
      stopped = true
      pc.close()
    }
  }, [url])

  if (error) return <div className="p-4 text-xs text-red-400">WebRTC: {error}</div>
  return <video ref={videoRef} autoPlay playsInline className="h-full w-full object-contain" />
}

interface Props {
  camera: CameraInfo
}

export function CameraCard({ camera }: Props) {
  const queryClient = useQueryClient()
  const [showMasks, setShowMasks] = useState(false)
  const [showRecordings, setShowRecordings] = useState(false)
  const [playing, setPlaying] = useState<'mjpeg' | 'webrtc'>('mjpeg')
  const [maskDraft, setMaskDraft] = useState<PrivacyMask>({ x: 0, y: 0, w: 0.25, h: 0.25 })

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ['cameras'] })

  const { data: status } = useQuery({
    queryKey: ['camera-status', camera.id],
    queryFn: () => api.cameraStatus(camera.id),
    refetchInterval: 5000,
    enabled: camera.running,
  })

  const { data: recordings } = useQuery({
    queryKey: ['recordings', camera.id],
    queryFn: () => api.recordings(camera.id),
    refetchInterval: 10_000,
    enabled: showRecordings,
  })

  const start = useMutation({ mutationFn: () => api.startCamera(camera.id), onSuccess: invalidate })
  const stop = useMutation({ mutationFn: () => api.stopCamera(camera.id), onSuccess: invalidate })
  const remove = useMutation({ mutationFn: () => api.deleteCamera(camera.id), onSuccess: invalidate })
  const update = useMutation({
    mutationFn: (patch: Partial<CameraCreatePayload>) => api.updateCamera(camera.id, patch),
    onSuccess: invalidate,
  })
  const recordNow = useMutation({ mutationFn: () => api.recordNow(camera.id), onSuccess: invalidate })

  const masks = camera.privacy_masks ?? []
  const stats = status?.stats
  const webrtcUrl = status?.mediamtx.webrtc_url ?? null

  const addMask = () => update.mutate({ privacy_masks: [...masks, maskDraft] })
  const removeMask = (index: number) =>
    update.mutate({ privacy_masks: masks.filter((_, i) => i !== index) })

  return (
    <div className="flex flex-col overflow-hidden rounded-xl border border-slate-800 bg-[#1b1b1b]">
      {/* Live stream */}
      <div className="relative aspect-video bg-black">
        {camera.running ? (
          playing === 'webrtc' && webrtcUrl ? (
            <WhepPlayer url={webrtcUrl} />
          ) : (
            <LiveMjpeg cameraId={camera.id} name={camera.name} />
          )
        ) : (
          <div className="flex h-full items-center justify-center text-xs text-slate-600">
            camera stopped
          </div>
        )}
        <div className="absolute left-2 top-2 flex flex-wrap items-center gap-1.5">
          <span
            className={`rounded px-2 py-0.5 text-[10px] font-bold tracking-widest ${
              STATUS_STYLES[camera.status] ?? STATUS_STYLES.stopped
            }`}
          >
            {camera.status.toUpperCase()}
          </span>
          <span className="rounded bg-black/60 px-2 py-0.5 text-[10px] uppercase tracking-wider text-slate-300">
            {camera.camera_type}
          </span>
          {stats && (
            <span className="rounded bg-black/60 px-2 py-0.5 text-[10px] text-slate-300">
              {stats.measured_fps} fps · {stats.width}x{stats.height}
            </span>
          )}
          {stats?.obstruction && (
            <span className="rounded bg-amber-500/20 px-2 py-0.5 text-[10px] font-bold text-amber-300">
              OBSTRUCTED ({String(stats.obstruction)})
            </span>
          )}
          {masks.length > 0 && (
            <span className="rounded bg-black/60 px-2 py-0.5 text-[10px] text-amber-300">
              {masks.length} mask{masks.length > 1 ? 's' : ''}
            </span>
          )}
        </div>
        {playing === 'webrtc' && webrtcUrl && (
          <button
            onClick={() => setPlaying('mjpeg')}
            className="absolute right-2 top-2 rounded bg-black/70 px-2 py-0.5 text-[10px] text-sky-300"
          >
            switch to MJPEG
          </button>
        )}
      </div>

      {/* Info + controls */}
      <div className="space-y-2 p-3">
        <div className="flex items-center justify-between gap-2">
          <div className="min-w-0">
            <div className="truncate text-sm font-semibold text-slate-200">{camera.name}</div>
            <div className="truncate text-[11px] text-slate-500">
              {camera.location_name || `${camera.camera_type} live stream`}
            </div>
          </div>
          <div className="flex shrink-0 items-center gap-1 text-[11px]">
            {camera.motion_enabled && (
              <span className="rounded bg-sky-500/10 px-1.5 py-0.5 text-sky-300">motion</span>
            )}
            {camera.detect_enabled && (
              <span className="rounded bg-emerald-500/10 px-1.5 py-0.5 text-emerald-300">YOLO</span>
            )}
            {camera.record_enabled && (
              <span className="rounded bg-rose-500/10 px-1.5 py-0.5 text-rose-300">REC</span>
            )}
            {camera.enhance_enabled && (
              <span className="rounded bg-indigo-500/10 px-1.5 py-0.5 text-indigo-300">enh</span>
            )}
          </div>
        </div>

        {camera.last_error && (
          <div className="rounded bg-red-500/5 px-2 py-1 text-[11px] text-red-300">
            {camera.last_error}
          </div>
        )}

        <div className="flex flex-wrap items-center gap-2">
          {camera.enabled ? (
            <button
              onClick={() => stop.mutate()}
              className="rounded-md bg-slate-800 px-3 py-1 text-xs text-slate-300 hover:bg-slate-700"
            >
              Stop
            </button>
          ) : (
            <button
              onClick={() => start.mutate()}
              className="rounded-md bg-emerald-600/80 px-3 py-1 text-xs text-white hover:bg-emerald-600"
            >
              Start
            </button>
          )}
          {camera.running && (
            <button
              onClick={() => recordNow.mutate()}
              disabled={recordNow.isPending}
              className="rounded-md bg-rose-700/70 px-3 py-1 text-xs text-rose-100 hover:bg-rose-700"
            >
              Record now
            </button>
          )}
          <button
            onClick={() => update.mutate({ record_enabled: !camera.record_enabled })}
            className={`rounded-md px-3 py-1 text-xs ${
              camera.record_enabled
                ? 'bg-rose-500/20 text-rose-300'
                : 'bg-slate-800 text-slate-300 hover:bg-slate-700'
            }`}
          >
            REC {camera.record_enabled ? 'on' : 'off'}
          </button>
          <button
            onClick={() => update.mutate({ enhance_enabled: !camera.enhance_enabled })}
            className={`rounded-md px-3 py-1 text-xs ${
              camera.enhance_enabled
                ? 'bg-indigo-500/20 text-indigo-300'
                : 'bg-slate-800 text-slate-300 hover:bg-slate-700'
            }`}
          >
            Enhance {camera.enhance_enabled ? 'on' : 'off'}
          </button>
          {webrtcUrl && (
            <button
              onClick={() => setPlaying(playing === 'webrtc' ? 'mjpeg' : 'webrtc')}
              className={`rounded-md px-3 py-1 text-xs ${
                playing === 'webrtc'
                  ? 'bg-sky-500/20 text-sky-300'
                  : 'bg-slate-800 text-slate-300 hover:bg-slate-700'
              }`}
            >
              WebRTC
            </button>
          )}
          <button
            onClick={() => {
              setShowRecordings((v) => !v)
              setShowMasks(false)
            }}
            className="rounded-md bg-slate-800 px-3 py-1 text-xs text-slate-300 hover:bg-slate-700"
          >
            Recordings
          </button>
          <button
            onClick={() => {
              setShowMasks((v) => !v)
              setShowRecordings(false)
            }}
            className="rounded-md bg-slate-800 px-3 py-1 text-xs text-slate-300 hover:bg-slate-700"
          >
            Masks
          </button>
          <button
            onClick={() => {
              if (confirm(`Delete camera "${camera.name}"?`)) remove.mutate()
            }}
            className="ml-auto rounded-md bg-red-900/40 px-3 py-1 text-xs text-red-300 hover:bg-red-900/70"
          >
            Delete
          </button>
        </div>

        {/* Recordings (#36, #41) */}
        {showRecordings && (
          <div className="space-y-2 rounded-lg border border-slate-800 p-2">
            <div className="text-[10px] uppercase tracking-widest text-slate-500">
              Event-triggered recordings
            </div>
            {recordings && recordings.length === 0 && (
              <div className="text-xs text-slate-600">No clips yet — enable REC to auto-record.</div>
            )}
            {recordings?.slice(0, 5).map((recording) => (
              <div key={recording.id} className="space-y-1 rounded border border-slate-800 p-2">
                <div className="flex items-center justify-between text-xs">
                  <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-300">
                    {recording.trigger}
                  </span>
                  <span className="text-slate-500">
                    {recording.duration_sec.toFixed(1)}s · {(recording.size_bytes / 1024).toFixed(0)} KB
                  </span>
                </div>
                <video
                  controls
                  className="w-full rounded"
                  src={api.recordingUrl(camera.id, recording.id)}
                />
              </div>
            ))}
          </div>
        )}

        {/* Privacy mask editor (feature #40) */}
        {showMasks && (
          <div className="space-y-2 rounded-lg border border-slate-800 p-2">
            <div className="text-[10px] uppercase tracking-widest text-slate-500">
              Masked regions (normalized 0-1)
            </div>
            {masks.map((mask, index) => (
              <div key={index} className="flex items-center justify-between gap-2 text-xs">
                <span className="font-mono text-slate-400">
                  x{mask.x.toFixed(2)} y{mask.y.toFixed(2)} w{mask.w.toFixed(2)} h{mask.h.toFixed(2)}
                </span>
                <button
                  onClick={() => removeMask(index)}
                  className="rounded bg-red-900/40 px-2 py-0.5 text-[10px] text-red-300"
                >
                  remove
                </button>
              </div>
            ))}
            <div className="flex flex-wrap items-center gap-1">
              {(['x', 'y', 'w', 'h'] as const).map((field) => (
                <label key={field} className="flex items-center gap-1 text-[10px] text-slate-500">
                  {field}
                  <input
                    type="number"
                    min={0}
                    max={1}
                    step={0.05}
                    value={maskDraft[field]}
                    onChange={(e) => setMaskDraft({ ...maskDraft, [field]: Number(e.target.value) })}
                    className="w-14 rounded border border-slate-700 bg-slate-900 px-1 py-0.5 text-xs text-slate-300"
                  />
                </label>
              ))}
              <button
                onClick={addMask}
                className="rounded bg-sky-600/80 px-2 py-1 text-[10px] text-white hover:bg-sky-600"
              >
                add
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
