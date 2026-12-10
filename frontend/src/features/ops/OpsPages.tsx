/** Cyber / Cases / Admin pages (Phases 5-6) — lean ops views over verified APIs. */

import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

// ---------------------------------------------------------------- shared bits

function Panel({ title, children, actions }: { title: string; children: React.ReactNode; actions?: React.ReactNode }) {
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

// ---------------------------------------------------------------------- Cyber

interface Asset {
  id: string
  key: string
  name: string
  host: string
  ports: number[]
  status: string
  latency_ms: number | null
  criticality: string
  last_error: string | null
}

export function CyberPage() {
  const queryClient = useQueryClient()
  const [form, setForm] = useState({ name: '', host: '', ports: '80' })

  const { data: assets, isLoading } = useQuery({
    queryKey: ['cyber-assets'],
    queryFn: async () => (await fetch('/api/v1/cyber/assets')).json() as Promise<Asset[]>,
    refetchInterval: 10_000,
  })

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ['cyber-assets'] })

  const create = useMutation({
    mutationFn: () =>
      fetch('/api/v1/cyber/assets', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: form.name,
          host: form.host,
          ports: form.ports.split(',').map((p) => Number(p.trim())).filter(Boolean),
        }),
      }).then((r) => r.json()),
    onSuccess: () => {
      setForm({ name: '', host: '', ports: '80' })
      invalidate()
    },
  })
  const monitor = useMutation({
    mutationFn: () => fetch('/api/v1/cyber/monitor/run', { method: 'POST' }).then((r) => r.json()),
    onSuccess: invalidate,
  })
  const remove = useMutation({
    mutationFn: (id: string) => fetch(`/api/v1/cyber/assets/${id}`, { method: 'DELETE' }),
    onSuccess: invalidate,
  })

  return (
    <div className="flex h-full flex-col">
      <header className="border-b border-slate-800 px-6 py-3">
        <h1 className="text-lg font-semibold text-slate-100">Cyber Intelligence</h1>
        <p className="text-xs text-slate-500">
          Authorized asset monitoring (#85, #88) · CVE threat feed (#95) · no scanning — you add your own assets
        </p>
      </header>

      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
        <Panel
          title="Add authorized asset"
          actions={
            <button
              onClick={() => monitor.mutate()}
              className="rounded-md bg-sky-600 px-3 py-1 text-xs text-white hover:bg-sky-500"
            >
              {monitor.isPending ? 'Scanning...' : 'Run monitor now'}
            </button>
          }
        >
          <div className="flex flex-wrap items-center gap-2">
            <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Name" className={inputCls} />
            <input value={form.host} onChange={(e) => setForm({ ...form, host: e.target.value })} placeholder="Host / IP" className={inputCls} />
            <input value={form.ports} onChange={(e) => setForm({ ...form, ports: e.target.value })} placeholder="Ports (80,443)" className={inputCls} />
            <button
              onClick={() => create.mutate()}
              disabled={create.isPending || !form.name || !form.host}
              className="rounded-md bg-sky-600 px-3 py-1.5 text-xs text-white hover:bg-sky-500 disabled:opacity-50"
            >
              Add
            </button>
          </div>
        </Panel>

        <Panel title={`Assets (${assets?.length ?? 0})`}>
          {isLoading && <div className="text-xs text-slate-500">Loading...</div>}
          <table className="w-full text-xs">
            <tbody className="divide-y divide-slate-800/60">
              {assets?.map((asset) => (
                <tr key={asset.id}>
                  <td className="py-2 pr-3">
                    <span
                      className={`rounded px-2 py-0.5 text-[10px] font-bold ${
                        asset.status === 'online'
                          ? 'bg-emerald-500/10 text-emerald-400'
                          : 'bg-orange-500/10 text-orange-400'
                      }`}
                    >
                      {asset.status.toUpperCase()}
                    </span>
                  </td>
                  <td className="py-2 pr-3 text-slate-200">{asset.name}</td>
                  <td className="py-2 pr-3 font-mono text-slate-500">{asset.host}:{asset.ports.join('/')}</td>
                  <td className="py-2 pr-3 text-slate-400">
                    {asset.latency_ms != null ? `${asset.latency_ms} ms` : '—'}
                  </td>
                  <td className="py-2 pr-3 text-slate-600">{asset.criticality}</td>
                  <td className="py-2 text-right">
                    <button
                      onClick={() => remove.mutate(asset.id)}
                      className="rounded bg-red-900/40 px-2 py-0.5 text-[10px] text-red-300"
                    >
                      remove
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------- Cases

interface CaseInfo {
  id: string
  key: string
  title: string
  status: string
  severity: string
  created_at: string
}

export function CasesPage() {
  const queryClient = useQueryClient()
  const [title, setTitle] = useState('')
  const [selectedId, setSelectedId] = useState<string | null>(null)

  const { data: cases, isLoading } = useQuery({
    queryKey: ['cases'],
    queryFn: async () => (await fetch('/api/v1/cases')).json() as Promise<CaseInfo[]>,
    refetchInterval: 10_000,
  })

  const { data: detail } = useQuery({
    queryKey: ['case', selectedId],
    queryFn: async () => (await fetch(`/api/v1/cases/${selectedId}`)).json(),
    enabled: selectedId !== null,
  })

  const create = useMutation({
    mutationFn: () =>
      fetch('/api/v1/cases', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title, severity: 'moderate' }),
      }).then((r) => r.json()),
    onSuccess: () => {
      setTitle('')
      queryClient.invalidateQueries({ queryKey: ['cases'] })
    },
  })

  return (
    <div className="flex h-full flex-col">
      <header className="border-b border-slate-800 px-6 py-3">
        <h1 className="text-lg font-semibold text-slate-100">Investigation Workspace</h1>
        <p className="text-xs text-slate-500">Case management (#116) · attach events (#117) · analyst notes (#118)</p>
      </header>

      <div className="grid min-h-0 flex-1 grid-cols-1 gap-4 p-4 xl:grid-cols-3">
        <div className="space-y-3">
          <Panel title="New case">
            <div className="flex gap-2">
              <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Case title" className={inputCls + ' flex-1'} />
              <button
                onClick={() => create.mutate()}
                disabled={create.isPending || !title}
                className="rounded-md bg-sky-600 px-3 py-1 text-xs text-white hover:bg-sky-500 disabled:opacity-50"
              >
                Create
              </button>
            </div>
          </Panel>

          <Panel title={`Open cases (${cases?.filter((c) => c.status === 'open').length ?? 0})`}>
            {isLoading && <div className="text-xs text-slate-500">Loading...</div>}
            <ul className="space-y-1">
              {cases?.map((c) => (
                <li
                  key={c.id}
                  onClick={() => setSelectedId(c.id)}
                  className={`cursor-pointer rounded px-3 py-2 text-xs ${
                    selectedId === c.id ? 'bg-sky-500/10 text-sky-300' : 'text-slate-300 hover:bg-slate-800/40'
                  }`}
                >
                  <div className="flex justify-between">
                    <span className="truncate">{c.title}</span>
                    <span className={c.status === 'open' ? 'text-emerald-400' : 'text-slate-500'}>{c.status}</span>
                  </div>
                </li>
              ))}
            </ul>
          </Panel>
        </div>

        <div className="xl:col-span-2">
          <Panel title={detail?.title ?? 'Case detail'}>
            {!detail && <p className="text-xs text-slate-500">Select a case.</p>}
            {detail && (
              <div className="space-y-3 text-xs">
                <div className="text-slate-400">{detail.description}</div>
                <div>
                  <div className="mb-1 text-[10px] uppercase tracking-widest text-slate-500">Attached events</div>
                  {detail.events?.length === 0 && <div className="text-slate-600">None — attach via POST /api/v1/cases/{detail.id}/events</div>}
                  {detail.events?.map((e: { id: string; title: string; severity: string }) => (
                    <div key={e.id} className="truncate text-slate-300">• [{e.severity}] {e.title}</div>
                  ))}
                </div>
                <div>
                  <div className="mb-1 text-[10px] uppercase tracking-widest text-slate-500">Analyst notes</div>
                  {detail.notes?.length === 0 && <div className="text-slate-600">None — POST /api/v1/cases/{detail.id}/notes</div>}
                  {detail.notes?.map((n: { content: string; author: string | null }, i: number) => (
                    <div key={i} className="text-slate-300">• {n.content} <span className="text-slate-600">— {n.author}</span></div>
                  ))}
                </div>
              </div>
            )}
          </Panel>
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------- Admin

interface SystemStats {
  cpu_percent: number
  cpu_cores: number
  memory_percent: number
  disk_percent: number
  process: { rss_mb: number; threads: number }
}

export function AdminPage() {
  const { data: stats } = useQuery({
    queryKey: ['admin-system'],
    queryFn: async () => (await fetch('/api/v1/admin/system')).json() as Promise<SystemStats>,
    refetchInterval: 5000,
  })

  const { data: audit } = useQuery({
    queryKey: ['admin-audit'],
    queryFn: async () => (await fetch('/api/v1/admin/audit?limit=30')).json() as Promise<{ method: string; path: string; status_code: number; created_at: string }[]>,
    refetchInterval: 10_000,
  })

  const cards = stats
    ? [
        { label: 'CPU', value: `${stats.cpu_percent}%`, sub: `${stats.cpu_cores} cores` },
        { label: 'Memory', value: `${stats.memory_percent}%`, sub: 'system' },
        { label: 'Disk', value: `${stats.disk_percent}%`, sub: 'used' },
        { label: 'Process', value: `${stats.process.rss_mb} MB`, sub: `${stats.process.threads} threads` },
      ]
    : []

  return (
    <div className="flex h-full flex-col">
      <header className="border-b border-slate-800 px-6 py-3">
        <h1 className="text-lg font-semibold text-slate-100">System Administration</h1>
        <p className="text-xs text-slate-500">System monitoring (#153-156) · API audit trail (#137)</p>
      </header>

      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          {cards.map((card) => (
            <div key={card.label} className="rounded-lg border border-slate-800 bg-[#1b1b1b] px-4 py-3">
              <div className="text-[10px] uppercase tracking-widest text-slate-500">{card.label}</div>
              <div className="mt-1 text-2xl font-semibold text-sky-400">{card.value}</div>
              <div className="text-[10px] text-slate-600">{card.sub}</div>
            </div>
          ))}
        </div>

        <Panel title="API audit trail (#137)">
          <table className="w-full text-xs">
            <tbody className="divide-y divide-slate-800/60">
              {audit?.slice(0, 20).map((entry, i) => (
                <tr key={i}>
                  <td className="py-1.5 pr-3 text-slate-500">{entry.created_at.slice(11, 19)}</td>
                  <td className="py-1.5 pr-3 font-mono text-sky-300">{entry.method}</td>
                  <td className="py-1.5 pr-3 font-mono text-slate-400">{entry.path}</td>
                  <td className={`py-1.5 ${entry.status_code < 400 ? 'text-emerald-400' : 'text-red-400'}`}>
                    {entry.status_code}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      </div>
    </div>
  )
}
