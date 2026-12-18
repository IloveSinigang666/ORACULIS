/** SSE connector for the live intelligence stream (/api/v1/events/stream). */

import { apiUrl } from './apiUrl'
import type { EventItem } from './api'

export interface StreamMessage {
  kind: 'snapshot' | 'event' | 'alert'
  data: EventItem | EventItem[]
}

export interface StreamHandlers {
  onSnapshot: (items: EventItem[]) => void
  onEvent: (item: EventItem) => void
  onAlert: (item: EventItem) => void
  onStatus: (connected: boolean) => void
}

/**
 * Connect to the intelligence stream. EventSource reconnects automatically;
 * onStatus reflects connection state for the LIVE badge.
 */
export function connectIntelligence(handlers: StreamHandlers): EventSource {
  const source = new EventSource(apiUrl('/api/v1/events/stream'))

  source.addEventListener('snapshot', (e) => {
    const msg = JSON.parse((e as MessageEvent).data) as StreamMessage
    if (Array.isArray(msg.data)) handlers.onSnapshot(msg.data)
  })

  source.addEventListener('intelligence', (e) => {
    const msg = JSON.parse((e as MessageEvent).data) as StreamMessage
    if (msg.kind === 'event' && !Array.isArray(msg.data)) handlers.onEvent(msg.data)
    if (msg.kind === 'alert' && !Array.isArray(msg.data)) handlers.onAlert(msg.data)
  })

  source.onopen = () => handlers.onStatus(true)
  source.onerror = () => handlers.onStatus(false)

  return source
}
