import { create } from 'zustand'

/**
 * Event ↔ camera correlation: any surface (map popup, feed row, alert) can
 * ask for "live cams near this event" and the floating panel opens.
 */
interface NearbyTarget {
  lat: number
  lon: number
  label: string
}

interface NearbyState {
  target: NearbyTarget | null
  open: (lat: number, lon: number, label: string) => void
  close: () => void
}

export const useNearbyCams = create<NearbyState>((set) => ({
  target: null,
  open: (lat, lon, label) => set({ target: { lat, lon, label } }),
  close: () => set({ target: null }),
}))
