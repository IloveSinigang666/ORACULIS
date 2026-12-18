import { useEffect } from 'react'
import { Route, Routes } from 'react-router-dom'

import { AppShell } from './components/layout/AppShell'
import { AlertsPage } from './features/alerts/AlertsPage'
import { CamerasPage } from './features/cameras/CamerasPage'
import { DashboardPage } from './features/dashboard/DashboardPage'
import { WorldCamsPage } from './features/worldcams/WorldCamsPage'
import { notifyAlert } from './lib/browserNotify'
import { connectIntelligence } from './lib/sse'
import { useEventsStore } from './stores/events'

export default function App() {
  const setConnected = useEventsStore((s) => s.setConnected)
  const applySnapshot = useEventsStore((s) => s.applySnapshot)
  const upsert = useEventsStore((s) => s.upsert)

  useEffect(() => {
    const source = connectIntelligence({
      onSnapshot: applySnapshot,
      onEvent: upsert,
      onAlert: (alert) => {
        upsert(alert)
        notifyAlert(alert as { severity?: string; message?: string })
      },
      onStatus: setConnected,
    })
    return () => source.close()
  }, [applySnapshot, upsert, setConnected])

  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<DashboardPage />} />
        <Route path="/worldcams" element={<WorldCamsPage />} />
        <Route path="/cameras" element={<CamerasPage />} />
        <Route path="/alerts" element={<AlertsPage />} />
      </Route>
    </Routes>
  )
}
