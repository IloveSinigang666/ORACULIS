import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'

import { api } from '../../lib/api'
import { ChatPanel } from './ChatPanel'
import { ReportsPanel } from './ReportsPanel'
import { SearchPanel } from './SearchPanel'

type Tab = 'assistant' | 'search' | 'reports'

const TABS: { id: Tab; label: string }[] = [
  { id: 'assistant', label: 'Assistant' },
  { id: 'search', label: 'Search' },
  { id: 'reports', label: 'Reports' },
]

export function AIPage() {
  const [tab, setTab] = useState<Tab>('assistant')

  const { data: status } = useQuery({ queryKey: ['ai-status'], queryFn: api.aiStatus })
  const { data: reliability } = useQuery({
    queryKey: ['ai-reliability'],
    queryFn: api.aiReliability,
    refetchInterval: 60_000,
  })

  return (
    <div className="flex h-full flex-col">
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 px-6 py-3">
        <div>
          <h1 className="text-lg font-semibold text-slate-100">AI Intelligence Engine</h1>
          <p className="text-xs text-slate-500">
            Local LLM (Ollama) · natural-language search · summaries · reports
          </p>
        </div>
        <div className="flex items-center gap-2 text-[11px]">
          <span
            className={`rounded px-2 py-1 font-bold tracking-widest ${
              status?.ollama_available
                ? 'bg-emerald-500/10 text-emerald-400'
                : 'bg-orange-500/10 text-orange-400'
            }`}
          >
            {status?.ollama_available ? 'OLLAMA LIVE' : 'FALLBACK MODE'}
          </span>
          {status && (
            <span className="rounded bg-slate-800 px-2 py-1 text-slate-400">{status.chat_model}</span>
          )}
        </div>
      </header>

      <nav className="flex gap-1 border-b border-slate-800 px-6 pt-2">
        {TABS.map((t) => (
          <button
            key={t.id}
            onClick={() => setTab(t.id)}
            className={`rounded-t-md px-4 py-2 text-sm ${
              tab === t.id
                ? 'border-b-2 border-sky-400 text-sky-300'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            {t.label}
          </button>
        ))}
      </nav>

      <div className="min-h-0 flex-1 overflow-hidden p-4">
        {tab === 'assistant' && <ChatPanel engine={status?.engine} />}
        {tab === 'search' && <SearchPanel />}
        {tab === 'reports' && <ReportsPanel />}

        {reliability && (
          <div className="absolute right-6 top-16 hidden w-72 rounded-xl border border-slate-800 bg-[#0a1020] p-3 xl:block">
            <div className="mb-2 text-[10px] uppercase tracking-widest text-slate-500">
              Source reliability (#84)
            </div>
            {Object.entries(reliability.sources).map(([key, info]) => (
              <div key={key} className="mb-1.5">
                <div className="flex justify-between text-xs">
                  <span className="truncate text-slate-300">{key}</span>
                  <span className={info.score >= 0.8 ? 'text-emerald-400' : 'text-slate-400'}>
                    {info.score.toFixed(2)}
                  </span>
                </div>
                <div className="mt-0.5 h-1 rounded bg-slate-800">
                  <div
                    className={`h-1 rounded ${info.score >= 0.8 ? 'bg-emerald-500' : 'bg-slate-500'}`}
                    style={{ width: `${info.score * 100}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
