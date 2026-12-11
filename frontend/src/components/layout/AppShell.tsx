import { NavLink, Outlet } from 'react-router-dom'

import { useEventsStore } from '../../stores/events'

const NAV_ITEMS = [
  { to: '/', label: 'Dashboard', phase: null },
  { to: '/worldcams', label: 'World Cams', phase: null },
  { to: '/cameras', label: 'Cameras', phase: null },
  { to: '/ai', label: 'AI Engine', phase: null },
  { to: '/simulation', label: 'Simulation', phase: null },
  { to: '/cyber', label: 'Cyber', phase: null },
  { to: '/cases', label: 'Cases', phase: null },
  { to: '/admin', label: 'Admin', phase: null },
  { to: '/geoint', label: 'GEOINT', phase: null },
  { to: '/alerts', label: 'Alerts', phase: null },
]

export function AppShell() {
  const connected = useEventsStore((s) => s.connected)

  return (
    <div className="flex h-full">
      {/* Sidebar */}
      <aside className="flex w-56 shrink-0 flex-col border-r border-slate-800 bg-[#1b1b1b]">
        <div className="flex items-center gap-2 border-b border-slate-800 px-4 py-4">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-sky-500/20 text-lg">
            <span className="text-sky-400">&#9678;</span>
          </div>
          <div>
            <div className="text-sm font-bold tracking-[0.2em] text-slate-100">ORACULIS</div>
            <div className="text-[10px] uppercase tracking-widest text-slate-500">
              Intelligence Platform
            </div>
          </div>
        </div>

        <nav className="flex-1 space-y-1 px-2 py-3">
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === '/'}
              className={({ isActive }) =>
                `flex items-center justify-between rounded-md px-3 py-2 text-sm transition-colors ${
                  isActive
                    ? 'bg-sky-500/10 text-sky-300'
                    : 'text-slate-400 hover:bg-slate-800/50 hover:text-slate-200'
                }`
              }
            >
              <span>{item.label}</span>
              {item.phase && (
                <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-500">
                  P{item.phase}
                </span>
              )}
            </NavLink>
          ))}
        </nav>

        <div className="border-t border-slate-800 px-4 py-3">
          <div className="flex items-center gap-2 text-xs">
            <span
              className={`h-2 w-2 rounded-full ${connected ? 'bg-emerald-400' : 'bg-red-500'}`}
            />
            <span className={connected ? 'text-emerald-400' : 'text-red-400'}>
              {connected ? 'LIVE' : 'OFFLINE'}
            </span>
          </div>
          <div className="mt-1 text-[10px] text-slate-600">Phase 1 · Foundation</div>
        </div>
      </aside>

      {/* Main content */}
      <main className="min-w-0 flex-1 overflow-y-auto">
        <Outlet />
      </main>
    </div>
  )
}
