import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { apiUrl } from '../../lib/apiUrl'

interface ScenarioInfo {
  id: string
  key: string
  name: string
  description: string | null
  builtin: boolean
  duration_seconds: number
  steps: number
  run_count: number
  last_run_at: string | null
  running: boolean
}

const SAMPLE_SCENARIO = `{
  "duration_seconds": 30,
  "steps": [
    { "at": 0, "events": [ { "type": "sim_incident", "severity": "moderate",
        "title": "My simulated incident", "lat": 48.1, "lon": 11.5 } ] },
    { "at": 15, "events": [ { "type": "sim_asset", "severity": "info",
        "title": "ASSET-1 moving", "lat": 48.15, "lon": 11.55 } ] }
  ]
}`

export function SimulationPage() {
  const queryClient = useQueryClient()
  const [editorJson, setEditorJson] = useState(SAMPLE_SCENARIO)
  const [editorMsg, setEditorMsg] = useState<string | null>(null)

  const { data: scenarios, isLoading } = useQuery({
    queryKey: ['simulation-scenarios'],
    queryFn: async () => (await fetch(apiUrl('/api/v1/simulation/scenarios'))).json() as Promise<ScenarioInfo[]>,
    refetchInterval: 3000,
  })

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ['simulation-scenarios'] })

  const start = useMutation({
    mutationFn: (key: string) =>
      fetch(apiUrl(`/api/v1/simulation/${key}/start`), { method: 'POST' }).then((r) => r.json()),
    onSuccess: invalidate,
  })
  const stop = useMutation({
    mutationFn: (key: string) =>
      fetch(apiUrl(`/api/v1/simulation/${key}/stop`), { method: 'POST' }).then((r) => r.json()),
    onSuccess: invalidate,
  })
  const create = useMutation({
    mutationFn: () =>
      fetch(apiUrl('/api/v1/simulation/scenarios'), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: editorJson,
      }).then(async (r) => ({ ok: r.ok, body: await r.json() })),
    onSuccess: ({ ok, body }) => {
      if (ok) {
        setEditorMsg(`Created: ${body.key}`)
        invalidate()
      } else {
        setEditorMsg(`Error: ${JSON.stringify(body).slice(0, 200)}`)
      }
    },
  })

  return (
    <div className="flex h-full flex-col">
      <header className="border-b border-slate-800 px-6 py-3">
        <h1 className="text-lg font-semibold text-slate-100">Simulation Engine</h1>
        <p className="text-xs text-slate-500">
          Cinematic demo scenarios — synthetic events stream to the live map (flagged SIM) ·
          features #143–#152
        </p>
      </header>

      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {isLoading && <div className="text-sm text-slate-500">Loading scenarios...</div>}

          {scenarios?.map((scenario) => (
            <div
              key={scenario.id}
              className={`rounded-xl border p-4 ${
                scenario.running ? 'border-sky-500/50 bg-sky-500/5' : 'border-slate-800 bg-[#1b1b1b]'
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="truncate text-sm font-semibold text-slate-100">
                      {scenario.name}
                    </span>
                    {scenario.builtin && (
                      <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[9px] uppercase text-slate-400">
                        builtin
                      </span>
                    )}
                  </div>
                  <p className="mt-1 text-xs text-slate-500">{scenario.description}</p>
                </div>
                {scenario.running ? (
                  <button
                    onClick={() => stop.mutate(scenario.key)}
                    className="shrink-0 rounded-md bg-orange-600/80 px-4 py-1.5 text-xs font-medium text-white hover:bg-orange-600"
                  >
                    Stop
                  </button>
                ) : (
                  <button
                    onClick={() => start.mutate(scenario.key)}
                    className="shrink-0 rounded-md bg-sky-600 px-4 py-1.5 text-xs font-medium text-white hover:bg-sky-500"
                  >
                    Run
                  </button>
                )}
              </div>
              <div className="mt-2 flex flex-wrap gap-2 text-[10px] text-slate-500">
                <span className="rounded bg-slate-800 px-1.5 py-0.5">{scenario.steps} steps</span>
                <span className="rounded bg-slate-800 px-1.5 py-0.5">
                  {scenario.duration_seconds}s
                </span>
                <span className="rounded bg-slate-800 px-1.5 py-0.5">
                  {scenario.run_count} runs
                </span>
                {scenario.running && (
                  <span className="rounded bg-sky-500/20 px-1.5 py-0.5 font-bold text-sky-300">
                    RUNNING — watch the Dashboard map
                  </span>
                )}
              </div>
            </div>
          ))}
        </div>

        {/* Scenario editor (#152) */}
        <div className="mt-6 rounded-xl border border-slate-800 bg-[#1b1b1b] p-4">
          <h2 className="text-sm font-semibold text-slate-200">Scenario editor</h2>
          <p className="mt-1 text-xs text-slate-500">
            JSON script: timed steps, each publishing synthetic events (simulated=true). Step shape:{' '}
            <code className="text-slate-400">{`{"at": seconds, "events": [{type, severity, title, lat, lon}]}`}</code>
          </p>
          <textarea
            value={editorJson}
            onChange={(e) => setEditorJson(e.target.value)}
            spellCheck={false}
            className="mt-2 h-56 w-full rounded-lg border border-slate-700 bg-slate-950 p-3 font-mono text-xs text-slate-300"
          />
          <div className="mt-2 flex items-center gap-3">
            <button
              onClick={() => create.mutate()}
              disabled={create.isPending}
              className="rounded-md bg-sky-600 px-4 py-1.5 text-xs text-white hover:bg-sky-500 disabled:opacity-50"
            >
              {create.isPending ? 'Creating...' : 'Create scenario'}
            </button>
            {editorMsg && <span className="text-xs text-slate-400">{editorMsg}</span>}
          </div>
        </div>
      </div>
    </div>
  )
}
