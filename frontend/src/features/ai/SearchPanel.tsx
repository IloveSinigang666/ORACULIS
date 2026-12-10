import { useState } from 'react'

import { api, type AISearchResponse } from '../../lib/api'
import { eventTypeLabel, severityColor } from '../../lib/constants'

export function SearchPanel() {
  const [query, setQuery] = useState('')
  const [result, setResult] = useState<AISearchResponse | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const run = async () => {
    if (!query.trim()) return
    setBusy(true)
    setError(null)
    try {
      setResult(await api.aiSearch(query, 15))
    } catch (e) {
      setError(String(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex h-full flex-col gap-3">
      <div className="flex gap-2">
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && run()}
          placeholder='e.g. "show earthquake activity past 24 hours" or "critical camera events"'
          className="input"
        />
        <button
          onClick={run}
          disabled={busy}
          className="shrink-0 rounded-md bg-sky-600 px-4 py-1.5 text-sm text-white hover:bg-sky-500 disabled:opacity-50"
        >
          {busy ? 'Searching...' : 'Search'}
        </button>
      </div>

      {error && <div className="rounded bg-red-500/10 px-3 py-2 text-xs text-red-300">{error}</div>}

      {result && (
        <div className="min-h-0 flex-1 overflow-y-auto rounded-xl border border-slate-800 bg-[#1b1b1b]">
          <div className="flex flex-wrap items-center gap-2 border-b border-slate-800 px-4 py-2 text-[11px]">
            <span className="rounded bg-slate-800 px-2 py-0.5 text-slate-300">
              engine: {result.engine}
            </span>
            {result.semantic_used && (
              <span className="rounded bg-violet-500/10 px-2 py-0.5 text-violet-300">
                semantic ✓
              </span>
            )}
            {result.fts_used && (
              <span className="rounded bg-emerald-500/10 px-2 py-0.5 text-emerald-300">
                full-text ✓
              </span>
            )}
            <span className="text-slate-500">{result.total} total matches</span>
            <span className="font-mono text-slate-600">{JSON.stringify(result.filters)}</span>
          </div>

          <ul className="divide-y divide-slate-800/60">
            {[...result.items, ...result.semantic_items].map((event) => (
              <li key={event.id} className="flex gap-3 px-4 py-2">
                <span
                  className="mt-1.5 h-2 w-2 shrink-0 rounded-full"
                  style={{ background: severityColor(event.severity) }}
                />
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[9px] uppercase tracking-wider text-slate-400">
                      {eventTypeLabel(event.type)}
                    </span>
                    <span className="text-[10px] text-slate-600">{event.occurred_at.slice(0, 16).replace('T', ' ')}Z</span>
                  </div>
                  <div className="truncate text-sm text-slate-200">{event.title}</div>
                </div>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}
