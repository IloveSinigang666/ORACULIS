/** Zustand store holding the live intelligence feed state. */

import { create } from 'zustand'

import type { EventItem } from '../lib/api'

const MAX_EVENTS = 300

interface EventsState {
  events: EventItem[]
  connected: boolean
  snapshotLoaded: boolean
  setConnected: (connected: boolean) => void
  applySnapshot: (items: EventItem[]) => void
  upsert: (item: EventItem) => void
  upsertMany: (items: EventItem[]) => void
}

function mergeItems(existing: EventItem[], incoming: EventItem[]): EventItem[] {
  const byId = new Map<string, EventItem>()
  for (const item of existing) byId.set(item.id, item)
  for (const item of incoming) byId.set(item.id, item)
  const merged = [...byId.values()]
  merged.sort((a, b) => (a.occurred_at < b.occurred_at ? 1 : -1))
  return merged.slice(0, MAX_EVENTS)
}

export const useEventsStore = create<EventsState>((set) => ({
  events: [],
  connected: false,
  snapshotLoaded: false,

  setConnected: (connected) => set({ connected }),

  applySnapshot: (items) =>
    set((state) => ({
      events: mergeItems(items, state.events),
      snapshotLoaded: true,
    })),

  upsert: (item) => set((state) => ({ events: mergeItems(state.events, [item]) })),

  upsertMany: (items) => set((state) => ({ events: mergeItems(state.events, items) })),
}))
