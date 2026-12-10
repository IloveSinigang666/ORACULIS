import { useEffect } from 'react'
import { Route, Routes } from 'react-router-dom'

import { AppShell } from './components/layout/AppShell'
import { Placeholder } from './components/Placeholder'
import { AIPage } from './features/ai/AIPage'
import { CamerasPage } from './features/cameras/CamerasPage'
import { DashboardPage } from './features/dashboard/DashboardPage'
import { SimulationPage } from './features/simulation/SimulationPage'
import { WorldCamsPage } from './features/worldcams/WorldCamsPage'
import { AdminPage, CasesPage, CyberPage } from './features/ops/OpsPages'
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
      onAlert: upsert,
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
        <Route path="/ai" element={<AIPage />} />
        <Route path="/geoint" element={<Placeholder title="GEOINT layers" phase="4" />} />
        <Route path="/simulation" element={<SimulationPage />} />
        <Route path="/cyber" element={<CyberPage />} />
        <Route path="/cases" element={<CasesPage />} />
        <Route path="/alerts" element={<Placeholder title="Alerts (full inbox)" phase="6" />} />
        <Route path="/admin" element={<AdminPage />} />
      </Route>
    </Routes>
  )
}
