import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'

import { api, type CameraCreatePayload, type CameraInfo, type PrivacyMask } from '../../lib/api'

const STATUS_STYLES: Record<string, string> = {
  online: 'bg-emerald-500/10 text-emerald-400',
  offline: 'bg-orange-500/10 text-orange-400',
  error: 'bg-red-500/10 text-red-400',
  stopped: 'bg-slate-500/10 text-slate-400',
}

interface Props {
  camera: CameraInfo
}

export function CameraCard({ camera }: Props) {
  const queryClient = useQueryClient()
  const [showMasks, setShowMasks] = useState(false)
  const [maskDraft, setMaskDraft] = useState<PrivacyMask>({ x: 0, y: 0, w: 0.25, h: 0.25 })

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ['cameras'] })

  const start = useMutation({ mutationFn: () => api.startCamera(camera.id), onSuccess: invalidate })
  const stop = useMutation({ mutationFn: () => api.stopCamera(camera.id), onSuccess: invalidate })
  const remove = useMutation({ mutationFn: () => api.deleteCamera(camera.id), onSuccess: invalidate })
  const update = useMutation({
    mutationFn: (patch: Partial<CameraCreatePayload>) => api.updateCamera(camera.id, patch),
    onSuccess: invalidate,
  })

  const masks = camera.privacy_masks ?? []

  const addMask = () => {
    update.mutate({ privacy_masks: [...masks, maskDraft] })
  }

  const removeMask = (index: number) => {
    update.mutate({ privacy_masks: masks.filter((_, i) => i !== index) })
  }

  return (
    <div className="flex flex-col overflow-hidden rounded-xl border border-slate-800 bg-[#0a1020]">
      {/* Live stream */}
      <div className="relative aspect-video bg-black">
        {camera.running ? (
          <img
            src={`/api/v1/cameras/${camera.id}/stream.mjpg`}
            alt={camera.name}
            className="h-full w-full object-contain"
          />
        ) : (
          <div className="flex h-full items-center justify-center text-xs text-slate-600">
            camera stopped
          </div>
        )}
        <div className="absolute left-2 top-2 flex items-center gap-2">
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
        </div>
        {masks.length > 0 && (
          <span className="absolute right-2 top-2 rounded bg-black/60 px-2 py-0.5 text-[10px] text-amber-300">
            {masks.length} privacy mask{masks.length > 1 ? 's' : ''}
          </span>
        )}
      </div>

      {/* Info + controls */}
      <div className="space-y-2 p-3">
        <div className="flex items-center justify-between gap-2">
          <div className="min-w-0">
            <div className="truncate text-sm font-semibold text-slate-200">{camera.name}</div>
            <div className="truncate text-[11px] text-slate-500" title={camera.source}>
              {camera.source}
            </div>
          </div>
          <div className="flex shrink-0 items-center gap-1 text-[11px]">
            {camera.motion_enabled && (
              <span className="rounded bg-sky-500/10 px-1.5 py-0.5 text-sky-300">motion</span>
            )}
            {camera.detect_enabled && (
              <span className="rounded bg-emerald-500/10 px-1.5 py-0.5 text-emerald-300">YOLO</span>
            )}
          </div>
        </div>

        {camera.last_error && (
          <div className="rounded bg-red-500/5 px-2 py-1 text-[11px] text-red-300">
            {camera.last_error}
          </div>
        )}

        <div className="flex items-center gap-2">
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
          <button
            onClick={() => setShowMasks((v) => !v)}
            className="rounded-md bg-slate-800 px-3 py-1 text-xs text-slate-300 hover:bg-slate-700"
          >
            Privacy masks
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
                    onChange={(e) =>
                      setMaskDraft({ ...maskDraft, [field]: Number(e.target.value) })
                    }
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
