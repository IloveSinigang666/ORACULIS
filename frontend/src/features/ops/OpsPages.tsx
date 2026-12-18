/** Cyber / Cases / Admin pages (Phases 5-6) — lean ops views over verified APIs. */

import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api } from '../../lib/api'
import { apiUrl } from '../../lib/apiUrl'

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
    queryFn: async () => (await fetch(apiUrl('/api/v1/cyber/assets'))).json() as Promise<Asset[]>,
    refetchInterval: 10_000,
  })

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ['cyber-assets'] })

  const create = useMutation({
    mutationFn: () =>
      fetch(apiUrl('/api/v1/cyber/assets'), {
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
    mutationFn: () => fetch(apiUrl('/api/v1/cyber/monitor/run'), { method: 'POST' }).then((r) => r.json()),
    onSuccess: invalidate,
  })
  const remove = useMutation({
    mutationFn: (id: string) => fetch(apiUrl(`/api/v1/cyber/assets/${id}`), { method: 'DELETE' }),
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

function GraphCanvas({ graph }: { graph: { nodes: { id: string; label: string; kind: string }[]; edges: { from: string; to: string }[] } }) {
  const width = 560
  const height = 320
  const center = { x: width / 2, y: height / 2 }
  const satellites = graph.nodes.filter((node) => node.kind !== 'case')
  const positions = new Map<string, { x: number; y: number }>()
  const caseNode = graph.nodes.find((node) => node.kind === 'case')
  if (caseNode) positions.set(caseNode.id, center)
  satellites.forEach((node, index) => {
    const angle = (index / Math.max(satellites.length, 1)) * Math.PI * 2 - Math.PI / 2
    const radius = satellites.length > 8 ? 128 : 104
    positions.set(node.id, {
      x: center.x + Math.cos(angle) * radius,
      y: center.y + Math.sin(angle) * radius,
    })
  })
  const tint: Record<string, string> = {
    case: '#e2e8f0',
    event: '#94a3b8',
    note: '#64748b',
    evidence: '#a1a1aa',
  }
  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="h-72 w-full rounded-lg border border-slate-800 bg-slate-950/40">
      {graph.edges.map((edge, index) => {
        const from = positions.get(edge.from)
        const to = positions.get(edge.to)
        if (!from || !to) return null
        return <line key={index} x1={from.x} y1={from.y} x2={to.x} y2={to.y} stroke="#3f3f46" strokeWidth={1} />
      })}
      {graph.nodes.map((node) => {
        const point = positions.get(node.id)
        if (!point) return null
        return (
          <g key={node.id}>
            <circle cx={point.x} cy={point.y} r={node.kind === 'case' ? 16 : 8} fill={tint[node.kind] ?? '#94a3b8'} />
            <text
              x={point.x}
              y={point.y + (node.kind === 'case' ? 30 : 20)}
              textAnchor="middle"
              className="fill-slate-400"
              style={{ fontSize: 8 }}
            >
              {node.label.length > 26 ? `${node.label.slice(0, 25)}…` : node.label}
            </text>
          </g>
        )
      })}
    </svg>
  )
}

export function CasesPage() {
  const queryClient = useQueryClient()
  const [title, setTitle] = useState('')
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [note, setNote] = useState('')
  const [verifyMsg, setVerifyMsg] = useState<string | null>(null)

  const { data: cases, isLoading } = useQuery({
    queryKey: ['cases'],
    queryFn: api.cases,
    refetchInterval: 10_000,
  })

  const { data: detail } = useQuery({
    queryKey: ['case', selectedId],
    queryFn: () => api.caseDetail(selectedId as string),
    enabled: selectedId !== null,
  })
  const { data: evidence } = useQuery({
    queryKey: ['case-evidence', selectedId],
    queryFn: () => api.caseEvidence(selectedId as string),
    enabled: selectedId !== null,
  })
  const { data: timeline } = useQuery({
    queryKey: ['case-timeline', selectedId],
    queryFn: () => api.caseTimeline(selectedId as string),
    enabled: selectedId !== null,
  })
  const { data: graph } = useQuery({
    queryKey: ['case-graph', selectedId],
    queryFn: () => api.caseGraph(selectedId as string),
    enabled: selectedId !== null,
  })

  const invalidateCase = () => {
    queryClient.invalidateQueries({ queryKey: ['cases'] })
    queryClient.invalidateQueries({ queryKey: ['case', selectedId] })
    queryClient.invalidateQueries({ queryKey: ['case-evidence', selectedId] })
    queryClient.invalidateQueries({ queryKey: ['case-timeline', selectedId] })
    queryClient.invalidateQueries({ queryKey: ['case-graph', selectedId] })
  }

  const create = useMutation({
    mutationFn: () => api.createCase({ title, severity: 'moderate' }),
    onSuccess: () => {
      setTitle('')
      queryClient.invalidateQueries({ queryKey: ['cases'] })
    },
  })
  const addNote = useMutation({
    mutationFn: () => api.addCaseNote(selectedId as string, note),
    onSuccess: () => {
      setNote('')
      invalidateCase()
    },
  })
  const upload = useMutation({
    mutationFn: (file: File) => api.uploadCaseEvidence(selectedId as string, file),
    onSuccess: invalidateCase,
  })
  const verify = useMutation({
    mutationFn: (evidenceId: string) => api.verifyCaseEvidence(selectedId as string, evidenceId),
    onSuccess: (result) =>
      setVerifyMsg(result.ok ? 'SHA-256 verified — evidence intact.' : 'INTEGRITY FAILURE — digest mismatch!'),
  })
  const removeEvidence = useMutation({
    mutationFn: (evidenceId: string) => api.deleteCaseEvidence(selectedId as string, evidenceId),
    onSuccess: invalidateCase,
  })
  const close = useMutation({
    mutationFn: () => api.closeCase(selectedId as string),
    onSuccess: invalidateCase,
  })

  return (
    <div className="flex h-full flex-col">
      <header className="border-b border-slate-800 px-6 py-3">
        <h1 className="text-lg font-semibold text-slate-100">Investigation Workspace</h1>
        <p className="text-xs text-slate-500">
          Cases (#116) · evidence + SHA-256 integrity (#117, #126) · notes (#118) · timeline (#120) · graphs (#114) ·
          exports (#125)
        </p>
      </header>

      <div className="grid min-h-0 flex-1 grid-cols-1 gap-4 overflow-y-auto p-4 xl:grid-cols-3">
        <div className="space-y-3">
          <Panel title="New case">
            <div className="flex gap-2">
              <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Case title" className={inputCls + ' flex-1'} />
              <button
                onClick={() => create.mutate()}
                disabled={create.isPending || !title}
                className="rounded-md bg-slate-200 px-3 py-1 text-xs font-medium text-slate-900 hover:bg-white disabled:opacity-50"
              >
                Create
              </button>
            </div>
          </Panel>

          <Panel title={`Cases (${cases?.filter((c) => c.status === 'open').length ?? 0} open)`}>
            {isLoading && <div className="text-xs text-slate-500">Loading...</div>}
            <ul className="space-y-1">
              {cases?.map((c) => (
                <li
                  key={c.id}
                  onClick={() => {
                    setSelectedId(c.id)
                    setVerifyMsg(null)
                  }}
                  className={`cursor-pointer rounded px-3 py-2 text-xs ${
                    selectedId === c.id ? 'bg-slate-200/10 text-slate-100' : 'text-slate-300 hover:bg-slate-800/40'
                  }`}
                >
                  <div className="flex justify-between gap-2">
                    <span className="truncate">{c.title}</span>
                    <span className={c.status === 'open' ? 'text-emerald-400' : 'text-slate-500'}>{c.status}</span>
                  </div>
                  <div className="mt-0.5 font-mono text-[10px] text-slate-600">
                    {c.key} · {c.severity}
                  </div>
                </li>
              ))}
            </ul>
          </Panel>
        </div>

        <div className="space-y-3 xl:col-span-2">
          <Panel
            title={detail ? `Case ${detail.key}: ${detail.title}` : 'Case detail'}
            actions={
              detail && (
                <div className="flex gap-1">
                  {(['json', 'csv', 'md', 'pdf'] as const).map((format) => (
                    <a
                      key={format}
                      href={api.caseExportUrl(detail.id, format)}
                      className="rounded border border-slate-700 px-2 py-0.5 text-[10px] text-slate-300 hover:border-slate-500"
                    >
                      {format.toUpperCase()}
                    </a>
                  ))}
                  {detail.status === 'open' && (
                    <button
                      onClick={() => close.mutate()}
                      className="rounded bg-slate-800 px-2 py-0.5 text-[10px] text-slate-300 hover:bg-slate-700"
                    >
                      close case
                    </button>
                  )}
                </div>
              )
            }
          >
            {!detail && <p className="text-xs text-slate-500">Select a case.</p>}
            {detail && (
              <div className="space-y-4 text-xs">
                <div className="text-slate-400">{detail.description || 'No description.'}</div>
                <div>
                  <div className="mb-1 text-[10px] uppercase tracking-widest text-slate-500">Attached events</div>
                  {detail.events?.length === 0 && <div className="text-slate-600">None attached yet.</div>}
                  {detail.events?.map((e) => (
                    <div key={e.id} className="truncate text-slate-300">
                      • [{e.severity}] {e.title} <span className="text-slate-600">{e.occurred_at?.slice(0, 16)}</span>
                    </div>
                  ))}
                </div>
                <div>
                  <div className="mb-1 text-[10px] uppercase tracking-widest text-slate-500">Analyst notes</div>
                  {detail.notes?.length === 0 && <div className="text-slate-600">None yet.</div>}
                  {detail.notes?.map((n, index) => (
                    <div key={index} className="text-slate-300">
                      • {n.content} <span className="text-slate-600">— {n.author ?? 'analyst'}</span>
                    </div>
                  ))}
                  <div className="mt-2 flex gap-2">
                    <input
                      value={note}
                      onChange={(event) => setNote(event.target.value)}
                      placeholder="Add an analyst note"
                      className={inputCls + ' flex-1'}
                    />
                    <button
                      onClick={() => addNote.mutate()}
                      disabled={!note || addNote.isPending}
                      className="rounded bg-slate-800 px-3 py-1 text-[10px] text-slate-300 hover:bg-slate-700 disabled:opacity-40"
                    >
                      add
                    </button>
                  </div>
                </div>
              </div>
            )}
          </Panel>

          {detail && (
            <>
              <Panel
                title={`Evidence (${evidence?.length ?? 0})`}
                actions={
                  <label className="cursor-pointer rounded bg-slate-800 px-2 py-0.5 text-[10px] text-slate-300 hover:bg-slate-700">
                    upload
                    <input
                      type="file"
                      className="hidden"
                      onChange={(event) => {
                        const file = event.target.files?.[0]
                        if (file) upload.mutate(file)
                        event.target.value = ''
                      }}
                    />
                  </label>
                }
              >
                {verifyMsg && (
                  <p className={`mb-2 text-[10px] ${verifyMsg.startsWith('SHA') ? 'text-emerald-400' : 'text-red-400'}`}>
                    {verifyMsg}
                  </p>
                )}
                {!evidence?.length && <p className="text-xs text-slate-600">No evidence attached (25 MB max).</p>}
                <ul className="divide-y divide-slate-800/60">
                  {evidence?.map((item) => (
                    <li key={item.id} className="flex flex-wrap items-center gap-2 py-1.5 text-[11px]">
                      <span className="truncate text-slate-300">{item.filename}</span>
                      <span className="text-slate-600">{(item.size_bytes / 1024).toFixed(0)} KB</span>
                      {item.encrypted && <span className="rounded bg-slate-800 px-1 text-[9px] text-slate-400">encrypted</span>}
                      <span className="truncate font-mono text-[10px] text-slate-600">{item.sha256.slice(0, 20)}…</span>
                      <span className="flex-1" />
                      <button
                        onClick={() => verify.mutate(item.id)}
                        className="rounded bg-slate-800 px-2 py-0.5 text-[10px] text-slate-300 hover:bg-slate-700"
                      >
                        verify
                      </button>
                      <a
                        href={apiUrl(`/api/v1/cases/${detail.id}/evidence/${item.id}/download`)}
                        className="rounded bg-slate-800 px-2 py-0.5 text-[10px] text-slate-300 hover:bg-slate-700"
                      >
                        download
                      </a>
                      <button
                        onClick={() => removeEvidence.mutate(item.id)}
                        className="rounded bg-red-900/40 px-2 py-0.5 text-[10px] text-red-300 hover:bg-red-900/60"
                      >
                        delete
                      </button>
                    </li>
                  ))}
                </ul>
              </Panel>

              <div className="grid gap-3 lg:grid-cols-2">
                <Panel title="Relationship graph (#114)">
                  {graph && <GraphCanvas graph={graph} />}
                </Panel>
                <Panel title={`Timeline (#120) · ${timeline?.entries.length ?? 0}`}>
                  <ol className="max-h-72 space-y-1 overflow-y-auto">
                    {timeline?.entries.map((entry, index) => (
                      <li key={index} className="rounded border border-slate-800/60 px-2 py-1 text-[11px]">
                        <div className="flex items-center gap-2">
                          <span className="rounded bg-slate-800 px-1 text-[9px] uppercase tracking-wide text-slate-400">
                            {entry.kind}
                          </span>
                          <span className="text-slate-600">{entry.at.slice(0, 16).replace('T', ' ')}</span>
                        </div>
                        <div className="truncate text-slate-300">{entry.title}</div>
                      </li>
                    ))}
                  </ol>
                </Panel>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------------- Admin

export function AdminPage() {
  const queryClient = useQueryClient()
  const [logLevel, setLogLevel] = useState('INFO')

  const { data: stats } = useQuery({
    queryKey: ['admin-system'],
    queryFn: api.adminSystem,
    refetchInterval: 5000,
  })
  const { data: metrics } = useQuery({
    queryKey: ['admin-metrics'],
    queryFn: api.adminMetrics,
    refetchInterval: 10_000,
  })
  const { data: jobs } = useQuery({
    queryKey: ['admin-jobs'],
    queryFn: api.adminJobs,
    refetchInterval: 15_000,
  })
  const { data: logs } = useQuery({
    queryKey: ['admin-logs', logLevel],
    queryFn: () => api.adminLogs(120, logLevel),
    refetchInterval: 10_000,
  })
  const { data: config } = useQuery({ queryKey: ['admin-config'], queryFn: api.adminConfig })
  const { data: modules } = useQuery({ queryKey: ['admin-modules'], queryFn: api.adminModules })
  const { data: plugins } = useQuery({ queryKey: ['admin-plugins'], queryFn: api.adminPlugins })
  const { data: models } = useQuery({ queryKey: ['admin-models'], queryFn: api.adminModels })
  const { data: connectivity } = useQuery({
    queryKey: ['admin-connectivity'],
    queryFn: api.adminConnectivity,
    refetchInterval: 20_000,
  })
  const { data: audit } = useQuery({
    queryKey: ['admin-audit'],
    queryFn: async () =>
      (await fetch(apiUrl('/api/v1/admin/audit?limit=30'))).json() as Promise<
        { method: string; path: string; status_code: number; created_at: string }[]
      >,
    refetchInterval: 10_000,
  })
  const { data: backups } = useQuery({ queryKey: ['admin-backups'], queryFn: api.adminBackups })
  const { data: dataSummary } = useQuery({ queryKey: ['admin-data'], queryFn: api.adminData })
  const [purgeScope, setPurgeScope] = useState('events')
  const [purgeDays, setPurgeDays] = useState(30)

  const runJob = useMutation({
    mutationFn: api.runAdminJob,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['admin-jobs'] }),
  })
  const makeBackup = useMutation({
    mutationFn: api.createBackup,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['admin-backups'] }),
  })
  const removeBackup = useMutation({
    mutationFn: api.deleteBackup,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['admin-backups'] }),
  })
  const purge = useMutation({
    mutationFn: () =>
      api.purgeData({ scope: purgeScope, older_than_days: purgeDays, confirm: true }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['admin-data'] }),
  })

  const cards = stats
    ? [
        { label: 'CPU', value: `${stats.cpu_percent}%`, sub: `${stats.cpu_cores} cores` },
        {
          label: 'Memory',
          value: `${stats.memory_percent}%`,
          sub: `${stats.memory_used_gb}/${stats.memory_total_gb} GB`,
        },
        { label: 'Disk', value: `${stats.disk_percent}%`, sub: `${stats.disk_free_gb} GB free` },
        { label: 'Process', value: `${stats.process.rss_mb} MB`, sub: `${stats.process.threads} threads` },
        ...(stats.gpu
          ? [
              {
                label: `GPU · ${stats.gpu.name}`,
                value: `${stats.gpu.utilization_percent}%`,
                sub: `${stats.gpu.memory_used_mb}/${stats.gpu.memory_total_mb} MB · ${stats.gpu.temperature_c}°C`,
              },
            ]
          : []),
      ]
    : []

  return (
    <div className="flex h-full flex-col">
      <header className="border-b border-slate-800 px-6 py-3">
        <h1 className="text-lg font-semibold text-slate-100">System Administration</h1>
        <p className="text-xs text-slate-500">
          Monitoring (#153–159) · tasks (#162) · modules/plugins (#160, #161) · logs/config/models (#163–#165) ·
          offline status (#166)
        </p>
      </header>

      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          {cards.map((card) => (
            <div key={card.label} className="rounded-lg border border-slate-800 bg-[#1b1b1b] px-4 py-3">
              <div className="truncate text-[10px] uppercase tracking-widest text-slate-500">{card.label}</div>
              <div className="mt-1 text-2xl font-semibold text-slate-100">{card.value}</div>
              <div className="text-[10px] text-slate-600">{card.sub}</div>
            </div>
          ))}
        </div>

        <div className="grid gap-4 xl:grid-cols-2">
          <Panel
            title="API request monitoring (#159)"
            actions={
              connectivity && (
                <span className={`rounded px-2 py-0.5 text-[10px] font-bold ${connectivity.internet ? 'bg-emerald-500/10 text-emerald-400' : 'bg-orange-500/10 text-orange-400'}`}>
                  {connectivity.mode.toUpperCase()}
                </span>
              )
            }
          >
            {metrics && (
              <>
                <div className="mb-3 flex gap-6 text-xs text-slate-400">
                  <span>
                    <span className="text-slate-500">Requests</span>{' '}
                    <span className="text-slate-100">{metrics.total}</span>
                  </span>
                  <span>
                    <span className="text-slate-500">Uptime</span>{' '}
                    <span className="text-slate-100">{Math.round(metrics.uptime_seconds / 60)} min</span>
                  </span>
                  <span>
                    <span className="text-slate-500">Errors</span>{' '}
                    <span className="text-slate-100">
                      {Object.entries(metrics.by_status)
                        .filter(([code]) => Number(code) >= 400)
                        .reduce((sum, [, n]) => sum + n, 0)}
                    </span>
                  </span>
                </div>
                <table className="w-full text-[11px]">
                  <tbody className="divide-y divide-slate-800/60">
                    {metrics.top_paths.slice(0, 8).map((path) => (
                      <tr key={path.path}>
                        <td className="truncate py-1 pr-3 font-mono text-slate-400">{path.path}</td>
                        <td className="py-1 pr-3 text-right text-slate-300">{path.count}</td>
                        <td className="py-1 pr-3 text-right text-slate-500">{path.avg_ms} ms</td>
                        <td className={`py-1 text-right ${path.errors ? 'text-red-400' : 'text-slate-600'}`}>
                          {path.errors}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>
            )}
          </Panel>

          <Panel title="Background tasks (#162)">
            {!jobs?.length && (
              <p className="text-xs text-slate-500">
                Scheduler disabled (ORACULIS_START_SCHEDULER=false) or no jobs registered.
              </p>
            )}
            <ul className="divide-y divide-slate-800/60">
              {jobs?.map((job) => (
                <li key={job.id} className="flex items-center gap-2 py-1.5 text-[11px]">
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-slate-300">{job.name}</div>
                    <div className="truncate font-mono text-[10px] text-slate-600">{job.id}</div>
                  </div>
                  <span className="text-[10px] text-slate-500">
                    {job.next_run_at ? new Date(job.next_run_at).toLocaleTimeString() : 'paused'}
                  </span>
                  <button
                    onClick={() => runJob.mutate(job.id)}
                    className="rounded bg-slate-800 px-2 py-0.5 text-[10px] text-slate-300 hover:bg-slate-700"
                  >
                    run
                  </button>
                </li>
              ))}
            </ul>
          </Panel>
        </div>

        <div className="grid gap-4 xl:grid-cols-2">
          <Panel title="Modules (#160)">
            <ul className="grid gap-1 sm:grid-cols-2">
              {modules?.map((module) => (
                <li key={module.key} className="flex items-center gap-2 rounded border border-slate-800/60 px-2 py-1.5 text-[11px]">
                  <span className={`h-1.5 w-1.5 rounded-full ${module.enabled ? 'bg-emerald-400' : 'bg-slate-600'}`} />
                  <span className="flex-1 truncate text-slate-300">{module.name}</span>
                  <span className="text-[10px] text-slate-600">P{module.phase}</span>
                </li>
              ))}
            </ul>
          </Panel>

          <Panel title={`Plugins (#161) · ${plugins?.length ?? 0}`}>
            <ul className="space-y-1 text-[11px]">
              {plugins?.map((plugin) => (
                <li key={plugin.key} className="rounded border border-slate-800/60 px-2 py-1.5">
                  <div className="flex items-center gap-2">
                    <span className="text-slate-300">{plugin.name}</span>
                    <span className="text-[10px] text-slate-600">v{plugin.version}</span>
                    <span className="ml-auto rounded bg-slate-800 px-1.5 text-[10px] text-slate-500">discovered</span>
                  </div>
                  <div className="truncate text-[10px] text-slate-500">{plugin.description}</div>
                </li>
              ))}
            </ul>
            <p className="mt-2 text-[10px] text-slate-600">
              Manifests are parsed from <span className="font-mono">backend/app/plugins/</span> without executing code.
            </p>
          </Panel>
        </div>

        <div className="grid gap-4 xl:grid-cols-2">
          <Panel title="ONNX model registry (#165)">
            {!models?.length && <p className="text-xs text-slate-500">No models found in backend/models.</p>}
            <ul className="divide-y divide-slate-800/60">
              {models?.map((model) => (
                <li key={model.name} className="py-1.5 text-[11px]">
                  <div className="flex items-center gap-2">
                    <span className="text-slate-300">{model.name}</span>
                    {model.loaded && (
                      <span className="rounded bg-emerald-500/10 px-1.5 text-[10px] text-emerald-400">loaded</span>
                    )}
                    <span className="ml-auto text-slate-500">{model.size_mb} MB</span>
                  </div>
                  <div className="truncate font-mono text-[10px] text-slate-600">sha256 {model.sha256.slice(0, 24)}…</div>
                </li>
              ))}
            </ul>
            {connectivity && (
              <p className="mt-2 text-[10px] text-slate-500">
                Offline cache: {connectivity.tile_cache.tiles} tiles · {connectivity.tile_cache.size_mb} MB ·{' '}
                {connectivity.tile_cache.offline_ready ? 'ready' : 'empty'}
              </p>
            )}
          </Panel>

          <Panel
            title="System logs (#163)"
            actions={
              <select value={logLevel} onChange={(e) => setLogLevel(e.target.value)} className={inputCls}>
                {['INFO', 'WARNING', 'ERROR'].map((level) => (
                  <option key={level} value={level}>
                    {level}+
                  </option>
                ))}
              </select>
            }
          >
            <pre className="max-h-64 overflow-auto whitespace-pre-wrap font-mono text-[10px] leading-relaxed text-slate-500">
              {logs?.lines.slice(-80).join('\n') || 'No log lines buffered yet.'}
            </pre>
          </Panel>
        </div>

        <div className="grid gap-4 xl:grid-cols-2">
          <Panel
            title={`Database backups (#132) · ${backups?.length ?? 0}`}
            actions={
              <button
                onClick={() => makeBackup.mutate()}
                disabled={makeBackup.isPending}
                className="rounded bg-slate-200 px-2 py-0.5 text-[10px] font-medium text-slate-900 hover:bg-white disabled:opacity-40"
              >
                snapshot now
              </button>
            }
          >
            <p className="mb-2 text-[10px] text-slate-600">
              SQLite online-backup snapshots under <span className="font-mono">{dataSummary?.backup_dir ?? 'data/backups'}</span>.
            </p>
            <ul className="divide-y divide-slate-800/60 text-[11px]">
              {backups?.map((backup) => (
                <li key={backup.name} className="flex items-center gap-2 py-1.5">
                  <span className="truncate font-mono text-slate-300">{backup.name}</span>
                  <span className="text-slate-600">{(backup.size_bytes / 1024 / 1024).toFixed(2)} MB</span>
                  <span className="flex-1" />
                  <a
                    href={apiUrl(`/api/v1/admin/backups/${encodeURIComponent(backup.name)}/download`)}
                    className="rounded bg-slate-800 px-2 py-0.5 text-[10px] text-slate-300 hover:bg-slate-700"
                  >
                    download
                  </a>
                  <button
                    onClick={() => removeBackup.mutate(backup.name)}
                    className="rounded bg-red-900/40 px-2 py-0.5 text-[10px] text-red-300 hover:bg-red-900/60"
                  >
                    delete
                  </button>
                </li>
              ))}
            </ul>
            {!backups?.length && <p className="text-xs text-slate-600">No snapshots yet.</p>}
          </Panel>

          <Panel title="Data deletion / retention (#133, #141)">
            <div className="mb-3 flex flex-wrap gap-3 text-[11px] text-slate-400">
              {Object.entries(dataSummary?.counts ?? {}).map(([label, value]) => (
                <span key={label}>
                  <span className="text-slate-600">{label}</span> <span className="text-slate-100">{value}</span>
                </span>
              ))}
              <span>
                <span className="text-slate-600">retention</span>{' '}
                <span className="text-slate-100">{dataSummary?.retention_days ?? 0}d</span>
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-2 text-[11px]">
              <select value={purgeScope} onChange={(e) => setPurgeScope(e.target.value)} className={inputCls}>
                {['events', 'alerts', 'audit', 'cases', 'all'].map((scope) => (
                  <option key={scope} value={scope}>
                    {scope}
                  </option>
                ))}
              </select>
              <span className="text-slate-500">older than</span>
              <input
                type="number"
                min={0}
                value={purgeDays}
                onChange={(e) => setPurgeDays(Number(e.target.value))}
                className={inputCls + ' w-20'}
              />
              <span className="text-slate-500">days (0 = all)</span>
              <button
                onClick={() => purge.mutate()}
                disabled={purge.isPending}
                className="rounded bg-red-900/50 px-2 py-1 text-[10px] text-red-200 hover:bg-red-900/70 disabled:opacity-40"
              >
                purge
              </button>
            </div>
            {purge.isSuccess && (
              <p className="mt-2 text-[10px] text-emerald-400">
                Purged: {Object.entries(purge.data.purged).map(([key, value]) => `${key} ${value}`).join(' · ')}
              </p>
            )}
          </Panel>
        </div>

        <Panel title="Configuration (#164)">
          <details>
            <summary className="cursor-pointer text-[11px] text-slate-400">
              {config ? `${config.environment} · v${config.version} · ${config.database} — view safe settings` : 'Loading…'}
            </summary>
            <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap font-mono text-[10px] text-slate-500">
              {config ? JSON.stringify(config.values, null, 2) : ''}
            </pre>
          </details>
        </Panel>

        <Panel title="API audit trail (#137)">
          <table className="w-full text-xs">
            <tbody className="divide-y divide-slate-800/60">
              {audit?.slice(0, 20).map((entry, i) => (
                <tr key={i}>
                  <td className="py-1.5 pr-3 text-slate-500">{entry.created_at.slice(11, 19)}</td>
                  <td className="py-1.5 pr-3 font-mono text-slate-300">{entry.method}</td>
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
