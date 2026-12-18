import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, type ReportInfo } from '../../lib/api'
import { apiUrl } from '../../lib/apiUrl'

export function ReportsPanel() {
  const queryClient = useQueryClient()
  const [sinceHours, setSinceHours] = useState(24)
  const [selected, setSelected] = useState<ReportInfo | null>(null)

  const { data: reports, isLoading } = useQuery({
    queryKey: ['ai-reports'],
    queryFn: api.aiReports,
    refetchInterval: 30_000,
  })

  const generate = useMutation({
    mutationFn: () => api.aiGenerateReport(null, sinceHours),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['ai-reports'] }),
  })

  const open = useMutation({
    mutationFn: (id: string) => api.aiReport(id),
    onSuccess: (report) => setSelected(report),
  })

  return (
    <div className="grid h-full grid-cols-1 gap-3 xl:grid-cols-3">
      {/* List + generate */}
      <div className="flex min-h-0 flex-col rounded-xl border border-slate-800 bg-[#1b1b1b]">
        <div className="flex items-center justify-between border-b border-slate-800 px-4 py-2.5">
          <h2 className="text-sm font-semibold text-slate-200">Intelligence Reports</h2>
          <button
            onClick={() => generate.mutate()}
            disabled={generate.isPending}
            className="rounded-md bg-sky-600 px-3 py-1 text-xs text-white hover:bg-sky-500 disabled:opacity-50"
          >
            {generate.isPending ? 'Generating...' : '+ Generate (24h)'}
          </button>
        </div>
        <div className="px-4 py-2">
          <label className="flex items-center gap-2 text-xs text-slate-400">
            Period
            <select
              value={sinceHours}
              onChange={(e) => setSinceHours(Number(e.target.value))}
              className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs"
            >
              <option value={1}>last hour</option>
              <option value={24}>last 24h</option>
              <option value={168}>last week</option>
            </select>
          </label>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto">
          {isLoading && <div className="p-4 text-xs text-slate-500">Loading...</div>}
          <ul className="divide-y divide-slate-800/60">
            {reports?.map((report) => (
              <li
                key={report.id}
                className={`cursor-pointer px-4 py-2.5 hover:bg-slate-800/40 ${
                  selected?.id === report.id ? 'bg-slate-800/60' : ''
                }`}
                onClick={() => open.mutate(report.id)}
              >
                <div className="truncate text-sm text-slate-200">{report.title}</div>
                <div className="mt-0.5 flex gap-2 text-[10px] text-slate-500">
                  <span className="rounded bg-slate-800 px-1.5 py-0.5">{report.engine}</span>
                  <span>{report.event_count} events</span>
                  <span>{report.created_at.slice(0, 16).replace('T', ' ')}Z</span>
                </div>
              </li>
            ))}
          </ul>
        </div>
      </div>

      {/* Viewer */}
      <div className="flex min-h-0 flex-col rounded-xl border border-slate-800 bg-[#1b1b1b] xl:col-span-2">
        <div className="flex items-center justify-between border-b border-slate-800 px-4 py-2.5">
          <h2 className="text-sm font-semibold text-slate-200">
            {selected ? selected.title : 'Report viewer'}
          </h2>
          {selected && (
            <a
              href={apiUrl(`/api/v1/ai/reports/${selected.id}/export.md`)}
              className="rounded-md bg-slate-800 px-3 py-1 text-xs text-slate-300 hover:bg-slate-700"
            >
              Export .md
            </a>
          )}
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto p-4">
          {!selected && (
            <p className="text-xs text-slate-500">
              Select a report to view. Reports are generated from live event data — by the local
              LLM when Ollama is running, or by the template engine otherwise.
            </p>
          )}
          {selected && (
            <pre className="whitespace-pre-wrap font-sans text-sm leading-relaxed text-slate-300">
              {selected.content_md}
            </pre>
          )}
        </div>
      </div>
    </div>
  )
}
