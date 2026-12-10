"""In-process asyncio pub/sub event bus.

Every producer (feed collectors now; cameras, cyber, simulation later) publishes
normalized event payloads here. Subscribers receive payloads via asyncio.Queue:

- the SSE endpoint fans events out to browsers,
- future modules (AI engine, GEOINT correlator) subscribe the same way.

Delivery is best-effort: a slow consumer's queue is dropped rather than blocking
publishers. The durable record is the `events` table; clients catch up via the
SSE snapshot + REST queries (see ADR-003).
"""

from __future__ import annotations

import asyncio
import logging

logger = logging.getLogger(__name__)

_MAX_QUEUE_SIZE = 100


class EventBus:
    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue] = set()

    def subscribe(self) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=_MAX_QUEUE_SIZE)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        self._subscribers.discard(queue)

    @property
    def subscriber_count(self) -> int:
        return len(self._subscribers)

    async def publish(self, payload: dict) -> None:
        """Publish a JSON-serializable payload to all subscribers."""
        for queue in list(self._subscribers):
            try:
                queue.put_nowait(payload)
            except asyncio.QueueFull:
                # Slow consumer: drop it instead of blocking the pipeline.
                self._subscribers.discard(queue)
                logger.warning("event bus: dropped slow subscriber")

    def publish_nowait(self, payload: dict) -> None:
        """Fire-and-forget publish (schedules on the running loop)."""
        asyncio.get_running_loop().create_task(self.publish(payload))


bus = EventBus()
