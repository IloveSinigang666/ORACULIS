import { useQuery } from '@tanstack/react-query'

import { api } from '../../lib/api'

function timeAgo(iso: string | null): string {
  if (!iso) return '—'
  const seconds = Math.floor((Date.now() - new Date(iso).getTime()) / 1000)
  if (seconds < 60) return `${Math.max(seconds, 0)}s ago`
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`
  return `${Math.floor(seconds / 86400)}d ago`
}

export function StatsBar() {
  const { data, isError } = useQuery({
    queryKey: ['stats'],
    queryFn: api.stats,
    refetchInterval: 30_000,
  })

  const cards = [
    { label: 'Events (24h)', value: data?.events_24h ?? '—', accent: 'text-sky-400' },
    { label: 'Events total', value: data?.events_total ?? '—', accent: 'text-slate-200' },
    {
      label: 'Sources online',
      value: data ? `${data.sources_online}/${data.sources_total}` : '—',
      accent: 'text-emerald-400',
    },
    { label: 'Open alerts', value: data?.alerts_open ?? '—', accent: 'text-rose-400' },
    { label: 'Last event', value: timeAgo(data?.last_event_at ?? null), accent: 'text-slate-300' },
  ]

  return (
    <div className="grid grid-cols-2 gap-3 border-b border-slate-800 px-6 py-3 md:grid-cols-5">
      {cards.map((card) => (
        <div key={card.label} className="rounded-lg border border-slate-800 bg-[#1b1b1b] px-4 py-2">
          <div className="text-[10px] uppercase tracking-widest text-slate-500">{card.label}</div>
          <div className={`mt-0.5 text-xl font-semibold ${isError ? 'text-slate-600' : card.accent}`}>
            {card.value}
          </div>
        </div>
      ))}
    </div>
  )
}
