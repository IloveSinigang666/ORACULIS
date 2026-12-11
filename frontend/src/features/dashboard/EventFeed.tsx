import { useMutation } from '@tanstack/react-query'

import { api } from '../../lib/api'
import { eventTypeLabel, severityColor } from '../../lib/constants'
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
  const bookmark = useMutation({
    mutationFn: (eventId: string) => api.bookmarkEvent(eventId),
  })

  return (
    <div className="flex h-full flex-col rounded-xl border border-slate-800 bg-[#1b1b1b]">
      <div className="flex items-center justify-between border-b border-slate-800 px-4 py-2.5">
        <h2 className="text-sm font-semibold text-slate-200">Intelligence Feed</h2>
        {replaying ? (
          <span className="rounded bg-slate-200/10 px-2 py-0.5 text-[10px] font-bold tracking-widest text-slate-200">
            REPLAY
          </span>
        ) : (
          <span
            className={`rounded px-2 py-0.5 text-[10px] font-bold tracking-widest ${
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
            <code className="mt-2 block rounded bg-slate-800/60 p-2 text-[10px] text-slate-400">
              POST /api/v1/sources/usgs/run
            </code>
          </div>
        )}

        <ul className="divide-y divide-slate-800/60">
          {events.map((event) => (
            <li key={event.id} className="flex gap-3 px-4 py-2.5 hover:bg-slate-800/30">
              <span
                className="mt-1.5 h-2 w-2 shrink-0 rounded-full"
                style={{ background: severityColor(event.severity) }}
              />
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2">
                  <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[9px] uppercase tracking-wider text-slate-400">
                    {eventTypeLabel(event.type)}
                  </span>
                  <span className="text-[10px] text-slate-600">{timeAgo(event.occurred_at)}</span>
                  {event.simulated && (
                    <span className="rounded bg-amber-500/10 px-1.5 py-0.5 text-[9px] text-amber-400">
                      SIM
                    </span>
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
              <button
                title="Bookmark this event (#119)"
                onClick={() => bookmark.mutate(event.id)}
                className="self-start rounded px-1 text-sm text-slate-600 hover:text-slate-200"
              >
                {bookmark.isSuccess && bookmark.variables === event.id ? '★' : '☆'}
              </button>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}
