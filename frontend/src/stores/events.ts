/** Zustand store holding the live intelligence feed state. */

import { create } from 'zustand'

import type { EventItem } from '../lib/api'

const MAX_EVENTS = 1000

interface EventsState {
  events: EventItem[]
  connected: boolean
  snapshotLoaded: boolean
  /** When set (timeline scrub/playback), map + feed show this window instead. */
  timelineWindow: EventItem[] | null
  setTimelineWindow: (items: EventItem[] | null) => void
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
  timelineWindow: null,

  setTimelineWindow: (items) => set({ timelineWindow: items }),

  setConnected: (connected) => set({ connected }),

  applySnapshot: (items) =>
    set((state) => ({
      events: mergeItems(items, state.events),
      snapshotLoaded: true,
    })),

  upsert: (item) => set((state) => ({ events: mergeItems(state.events, [item]) })),

  upsertMany: (items) => set((state) => ({ events: mergeItems(state.events, items) })),
}))

/** Events currently displayed: timeline window overrides the live feed. */
export function selectDisplayedEvents(state: {
  events: EventItem[]
  timelineWindow: EventItem[] | null
}): EventItem[] {
  return state.timelineWindow ?? state.events
}
