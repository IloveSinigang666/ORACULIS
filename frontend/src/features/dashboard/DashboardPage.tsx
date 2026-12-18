import { EventFeed } from './EventFeed'
import { MapPanel } from './MapPanel'
import { StatsBar } from './StatsBar'
import { TimelineBar } from './TimelineBar'
import { NearbyCamsPanel } from '../worldcams/NearbyCamsPanel'

export function DashboardPage() {
  return (
    <div className="flex h-full flex-col">
      <header className="flex items-center justify-between border-b hairline px-6 py-3">
        <div>
          <h1 className="text-lg font-semibold tracking-tight text-slate-100">
            Global Intelligence Dashboard
          </h1>
          <p className="text-xs text-slate-500">
            Public data sources · live stream · severity-ranked events
          </p>
        </div>
      </header>

      <StatsBar />

      <div className="grid min-h-0 flex-1 grid-cols-1 gap-4 p-4 pb-0 xl:grid-cols-3">
        <div className="flex min-h-[380px] flex-col gap-3 xl:col-span-2">
          <div className="min-h-0 flex-1">
            <MapPanel />
          </div>
          <TimelineBar />
        </div>
        <div className="min-h-[380px] pb-4">
          <EventFeed />
        </div>
      </div>

      {/* Event ↔ cam correlation: opened from map popups + feed rows */}
      <NearbyCamsPanel />
    </div>
  )
}
