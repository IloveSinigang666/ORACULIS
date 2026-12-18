import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { BellRing, Globe2, LayoutDashboard, Video } from 'lucide-react'

import { useEventsStore } from '../../stores/events'

const NAV_ITEMS = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard },
  { to: '/worldcams', label: 'World Cams', icon: Globe2 },
  { to: '/cameras', label: 'Cameras', icon: Video },
  { to: '/alerts', label: 'Alerts', icon: BellRing },
]

export function AppShell() {
  const connected = useEventsStore((s) => s.connected)
  const location = useLocation()

  return (
    <div className="flex h-full">
      {/* Sidebar */}
      <aside className="flex w-56 shrink-0 flex-col border-r border-white/[0.06] bg-black/30 backdrop-blur-xl">
        <div className="flex items-center gap-2.5 border-b border-white/[0.06] px-4 py-4">
          <div className="relative flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-sky-400/25 to-white/[0.04] ring-1 ring-sky-400/30">
            <span className="text-lg leading-none text-sky-300">&#9678;</span>
          </div>
          <div>
            <div className="text-sm font-bold tracking-[0.22em] text-slate-100">ORACULIS</div>
            <div className="text-[10px] uppercase tracking-[0.18em] text-slate-500">
              Intelligence Platform
            </div>
          </div>
        </div>

        <nav className="flex-1 space-y-1 px-2 py-3">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === '/'}
                className={({ isActive }) =>
                  `group relative flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm transition-all duration-150 ${
                    isActive
                      ? 'bg-sky-400/10 text-sky-300'
                      : 'text-slate-400 hover:translate-x-0.5 hover:bg-white/[0.04] hover:text-slate-200'
                  }`
                }
              >
                {({ isActive }) => (
                  <>
                    {isActive && (
                      <span className="absolute left-0 top-1/2 h-5 w-0.5 -translate-y-1/2 rounded-full bg-sky-400 shadow-[0_0_8px_rgba(34,211,238,0.8)]" />
                    )}
                    <Icon size={15} className={isActive ? 'text-sky-300' : 'text-slate-500 group-hover:text-slate-300'} />
                    <span className="font-medium">{item.label}</span>
                  </>
                )}
              </NavLink>
            )
          })}
        </nav>

        <div className="border-t border-white/[0.06] px-4 py-3">
          <div className="flex items-center gap-2 text-xs">
            <span
              className={`h-2 w-2 rounded-full ${
                connected ? 'animate-breathe bg-emerald-400' : 'bg-red-500'
              }`}
            />
            <span className={connected ? 'font-semibold text-emerald-400' : 'font-semibold text-red-400'}>
              {connected ? 'LIVE' : 'OFFLINE'}
            </span>
          </div>
          <div className="mt-1 text-[10px] text-slate-600">Live vision · public feeds</div>
        </div>
      </aside>

      {/* Main content with a soft route transition */}
      <main key={location.pathname} className="animate-page-in min-w-0 flex-1 overflow-y-auto">
        <Outlet />
      </main>
    </div>
  )
}
