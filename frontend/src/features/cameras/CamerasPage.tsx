import { useState, type ReactNode } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, type CameraCreatePayload } from '../../lib/api'
import { CameraCard } from './CameraCard'

export function CamerasPage() {
  const queryClient = useQueryClient()
  const [showForm, setShowForm] = useState(false)

  const { data: cameras, isLoading } = useQuery({
    queryKey: ['cameras'],
    queryFn: api.cameras,
    refetchInterval: 5000,
  })

  return (
    <div className="flex h-full flex-col">
      <header className="flex items-center justify-between border-b border-slate-800 px-6 py-3">
        <div>
          <h1 className="text-lg font-semibold text-slate-100">Camera Management</h1>
          <p className="text-xs text-slate-500">
            Authorized sources only · live MJPEG · motion + YOLO11 detection · privacy masking
          </p>
        </div>
        <button
          onClick={() => setShowForm((v) => !v)}
          className="rounded-md bg-sky-600 px-4 py-1.5 text-sm font-medium text-white hover:bg-sky-500"
        >
          {showForm ? 'Close' : '+ Add camera'}
        </button>
      </header>

      {showForm && (
        <div className="border-b border-slate-800 p-4">
          <CameraForm
            onCreated={() => {
              setShowForm(false)
              queryClient.invalidateQueries({ queryKey: ['cameras'] })
            }}
          />
        </div>
      )}

      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        {isLoading && <div className="p-8 text-center text-sm text-slate-500">Loading cameras...</div>}

        {cameras && cameras.length === 0 && (
          <div className="mt-16 text-center">
            <p className="text-sm text-slate-400">No cameras registered yet.</p>
            <p className="mx-auto mt-2 max-w-md text-xs text-slate-600">
              Add your webcam (device index, e.g. <code className="text-slate-500">0</code>), an
              authorized RTSP URL, or a video file. Motion detection, YOLO11 object detection, and
              privacy masking are configured per camera.
            </p>
          </div>
        )}

        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2 2xl:grid-cols-3">
          {cameras?.map((camera) => (
            <CameraCard key={camera.id} camera={camera} />
          ))}
        </div>
      </div>
    </div>
  )
}

function CameraForm({ onCreated }: { onCreated: () => void }) {
  const [form, setForm] = useState<CameraCreatePayload>({
    name: '',
    camera_type: 'webcam',
    source: '0',
    lat: null,
    lon: null,
    motion_enabled: true,
    detect_enabled: true,
    motion_cooldown_sec: 60,
    detection_interval_sec: 15,
    target_fps: 10,
  })
  const [error, setError] = useState<string | null>(null)

  const create = useMutation({
    mutationFn: () => api.createCamera(form),
    onSuccess: onCreated,
    onError: (e) => setError(e.message),
  })

  const set = <K extends keyof CameraCreatePayload>(key: K, value: CameraCreatePayload[K]) =>
    setForm((f) => ({ ...f, [key]: value }))

  return (
    <div className="grid grid-cols-2 gap-3 rounded-xl border border-slate-800 bg-[#0a1020] p-4 md:grid-cols-4">
      <Field label="Name">
        <input
          value={form.name}
          onChange={(e) => set('name', e.target.value)}
          placeholder="Front door"
          className="input"
        />
      </Field>
      <Field label="Type">
        <select
          value={form.camera_type}
          onChange={(e) => set('camera_type', e.target.value)}
          className="input"
        >
          <option value="webcam">webcam</option>
          <option value="rtsp">rtsp</option>
          <option value="file">file</option>
        </select>
      </Field>
      <Field label={form.camera_type === 'webcam' ? 'Device index' : 'Source (URL / path)'}>
        <input
          value={form.source}
          onChange={(e) => set('source', e.target.value)}
          placeholder={form.camera_type === 'webcam' ? '0' : 'rtsp://...'}
          className="input"
        />
      </Field>
      <div className="grid grid-cols-2 gap-2">
        <Field label="Lat">
          <input
            type="number"
            step="any"
            value={form.lat ?? ''}
            onChange={(e) => set('lat', e.target.value === '' ? null : Number(e.target.value))}
            className="input"
          />
        </Field>
        <Field label="Lon">
          <input
            type="number"
            step="any"
            value={form.lon ?? ''}
            onChange={(e) => set('lon', e.target.value === '' ? null : Number(e.target.value))}
            className="input"
          />
        </Field>
      </div>

      <div className="col-span-2 flex items-center gap-4 text-xs text-slate-400 md:col-span-4">
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={form.motion_enabled ?? true}
            onChange={(e) => set('motion_enabled', e.target.checked)}
          />
          Motion detection
        </label>
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={form.detect_enabled ?? true}
            onChange={(e) => set('detect_enabled', e.target.checked)}
          />
          YOLO object detection
        </label>
        <label className="flex items-center gap-1">
          FPS
          <input
            type="number"
            min={1}
            max={30}
            value={form.target_fps ?? 10}
            onChange={(e) => set('target_fps', Number(e.target.value))}
            className="w-14 rounded border border-slate-700 bg-slate-900 px-1 py-0.5"
          />
        </label>
      </div>

      {error && <div className="col-span-2 text-xs text-red-400 md:col-span-4">{error}</div>}

      <div className="col-span-2 md:col-span-4">
        <button
          onClick={() => {
            setError(null)
            if (!form.name.trim()) {
              setError('Name is required')
              return
            }
            create.mutate()
          }}
          disabled={create.isPending}
          className="rounded-md bg-sky-600 px-4 py-1.5 text-sm text-white hover:bg-sky-500 disabled:opacity-50"
        >
          {create.isPending ? 'Creating...' : 'Create camera'}
        </button>
      </div>
    </div>
  )
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block text-[10px] uppercase tracking-widest text-slate-500">{label}</span>
      {children}
    </label>
  )
}
