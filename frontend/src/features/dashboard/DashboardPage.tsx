import { EventFeed } from './EventFeed'
import { MapPanel } from './MapPanel'
import { StatsBar } from './StatsBar'

export function DashboardPage() {
  return (
    <div className="flex h-full flex-col">
      <header className="flex items-center justify-between border-b border-slate-800 px-6 py-3">
        <div>
          <h1 className="text-lg font-semibold text-slate-100">Global Intelligence Dashboard</h1>
          <p className="text-xs text-slate-500">
            Public data sources · live stream · severity-ranked events
          </p>
        </div>
      </header>

      <StatsBar />

      <div className="grid min-h-0 flex-1 grid-cols-1 gap-4 p-4 xl:grid-cols-3">
        <div className="min-h-[380px] xl:col-span-2">
          <MapPanel />
        </div>
        <div className="min-h-[380px]">
          <EventFeed />
        </div>
      </div>
    </div>
  )
}
