import { useQuery } from '@tanstack/react-query'
import { Activity, BellRing, Clock, RadioTower, Satellite } from 'lucide-react'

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
    { label: 'Events (24h)', value: data?.events_24h ?? '—', accent: 'text-sky-300', Icon: Activity },
    { label: 'Events total', value: data?.events_total ?? '—', accent: 'text-slate-200', Icon: Satellite },
    {
      label: 'Sources online',
      value: data ? `${data.sources_online}/${data.sources_total}` : '—',
      accent: 'text-emerald-400',
      Icon: RadioTower,
    },
    { label: 'Open alerts', value: data?.alerts_open ?? '—', accent: 'text-rose-400', Icon: BellRing },
    { label: 'Last event', value: timeAgo(data?.last_event_at ?? null), accent: 'text-slate-300', Icon: Clock },
  ]

  return (
    <div className="grid grid-cols-2 gap-3 border-b hairline px-6 py-3 md:grid-cols-5">
      {cards.map(({ label, value, accent, Icon }) => (
        <div
          key={label}
          className="card group flex items-center gap-3 px-4 py-2.5 transition-all duration-150 hover:-translate-y-0.5 hover:border-white/[0.14]"
        >
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-white/[0.05] text-slate-500 transition-colors group-hover:text-sky-300">
            <Icon size={14} />
          </div>
          <div className="min-w-0">
            <div className="truncate text-[10px] font-medium uppercase tracking-widest text-slate-500">
              {label}
            </div>
            <div className={`mt-0.5 truncate text-xl font-semibold tabular-nums ${isError ? 'text-slate-600' : accent}`}>
              {value}
            </div>
          </div>
        </div>
      ))}
    </div>
  )
}
