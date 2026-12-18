import { Video } from 'lucide-react'

import { eventTypeLabel, severityColor } from '../../lib/constants'
import { useNearbyCams } from '../../stores/nearbyCams'
import { selectDisplayedEvents, useEventsStore } from '../../stores/events'

function timeAgo(iso: string): string {
  const seconds = Math.floor((Date.now() - new Date(iso).getTime()) / 1000)
  if (seconds < 60) return `${Math.max(seconds, 0)}s ago`
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`
  return `${Math.floor(seconds / 86400)}d ago`
}

export function EventFeed() {
  const events = useEventsStore(selectDisplayedEvents)
  const connected = useEventsStore((s) => s.connected)
  const snapshotLoaded = useEventsStore((s) => s.snapshotLoaded)
  const replaying = useEventsStore((s) => s.timelineWindow !== null)
  const openNearby = useNearbyCams((s) => s.open)

  return (
    <div className="card flex h-full flex-col overflow-hidden">
      <div className="flex items-center justify-between border-b hairline px-4 py-2.5">
        <h2 className="text-sm font-semibold text-slate-200">Intelligence Feed</h2>
        {replaying ? (
          <span className="chip bg-white/10 font-bold tracking-widest text-slate-200">REPLAY</span>
        ) : (
          <span
            className={`chip font-bold tracking-widest ${
              connected ? 'bg-emerald-500/10 text-emerald-400' : 'bg-red-500/10 text-red-400'
            }`}
          >
            {connected ? 'LIVE' : 'OFFLINE'}
          </span>
        )}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {!snapshotLoaded && (
          <div className="px-4 py-8 text-center text-xs text-slate-500">
            Connecting to intelligence stream...
          </div>
        )}

        {snapshotLoaded && events.length === 0 && (
          <div className="px-4 py-8 text-center text-xs text-slate-500">
            No events yet. The scheduler polls feeds on interval — or trigger one:
            <code className="mt-2 block rounded-lg bg-white/[0.05] p-2 font-mono text-[10px] text-slate-400">
              POST /api/v1/sources/usgs/run
            </code>
          </div>
        )}

        <ul className="divide-y divide-white/[0.05]">
          {events.map((event, index) => (
            <li
              key={event.id}
              className="animate-fade-slide-in flex gap-3 px-4 py-2.5 transition-colors hover:bg-white/[0.03]"
              style={{ animationDelay: `${Math.min(index, 12) * 18}ms` }}
            >
              <span
                className="mt-1.5 h-2 w-2 shrink-0 rounded-full"
                style={{
                  background: severityColor(event.severity),
                  boxShadow: `0 0 7px ${severityColor(event.severity)}`,
                }}
              />
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2">
                  <span className="chip bg-white/[0.06] text-slate-400">
                    {eventTypeLabel(event.type)}
                  </span>
                  <span className="text-[10px] text-slate-600">{timeAgo(event.occurred_at)}</span>
                  {event.simulated && (
                    <span className="chip bg-amber-500/10 text-amber-400">SIM</span>
                  )}
                </div>
                <div className="mt-0.5 truncate text-sm text-slate-200" title={event.title}>
                  {event.title}
                </div>
                {event.description && (
                  <div className="truncate text-xs text-slate-500" title={event.description}>
                    {event.description}
                  </div>
                )}
              </div>
              {/* See it live: nearest cams to this event */}
              {event.lat !== null && event.lon !== null && (
                <button
                  onClick={() => openNearby(event.lat!, event.lon!, event.title)}
                  title="Watch live cams near this event"
                  className="btn-accent mt-1 !rounded-lg !px-1.5 !py-1"
                >
                  <Video size={12} />
                </button>
              )}
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}
