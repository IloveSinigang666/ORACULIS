# ADR-003 — Event-driven core with asyncio bus + SSE

Date: 2026-12-10 · Status: Accepted

## Context

Twelve modules must feel like one platform: feeds, cameras, cyber monitors, and simulation all need to reach the map, the feed, the alerting engine, and (later) the AI engine. A point-to-point integration per pair of modules would not scale in code size or maintainability.

## Decision

- Every source publishes a normalized **Event** (universal schema) to an **in-process asyncio pub/sub bus**.
- Subscribers: SSE fan-out to browsers now; alerting rules engine; later: AI engine, GEOINT correlator, simulation recorder.
- **SSE** (`text/event-stream`) is used for the one-way intelligence feed (free auto-reconnect, simple client); **WebSocket** is reserved for interactive flows (AI chat, camera control) in later phases.
- Redis/NATS remains a drop-in upgrade only if the bus outgrows one process.

## Consequences

- (+) One data loop reused by everything; adding a feed/module requires no wiring changes downstream.
- (+) Minimal infrastructure — no broker, no external message queue on day 1.
- (−) Bus delivery is best-effort (slow SSE consumers are dropped) — acceptable for a UI feed; the durable record is the `events` table, and clients catch up via the snapshot message + REST.
- (−) Single-process scale ceiling — documented trigger for Redis/NATS adoption.
