# Architecture Decision Records

Lightweight ADRs: each records the context, decision, and consequences of a significant architectural choice.

| ADR | Title | Status |
|---|---|---|
| [ADR-001](ADR-001-monorepo.md) | Monorepo structure | Accepted |
| [ADR-002](ADR-002-sqlite-first.md) | SQLite-first data layer | Accepted |
| [ADR-003](ADR-003-event-driven-core.md) | Event-driven core with asyncio bus + SSE | Accepted |
| [ADR-004](ADR-004-mediamtx-over-custom-go.md) | MediaMTX instead of a custom Go ingest service | Accepted |
| [ADR-005](ADR-005-onnx-only-inference.md) | ONNX Runtime-only inference (no shipped PyTorch) | Accepted |
| [ADR-006](ADR-006-maplibre-globe-over-cesium.md) | MapLibre GL JS (2D + globe) over CesiumJS | Accepted |
| [ADR-007](ADR-007-mjpeg-first-streaming.md) | MJPEG-first live view (WebRTC/MediaMTX additive later) | Accepted |
| [ADR-008](ADR-008-fallback-first-ai.md) | Fallback-first AI engine (Ollama optional) | Accepted |

## Template

```markdown
# ADR-NNN — Title

Date: YYYY-MM-DD  Status: Accepted | Superseded by ADR-XXX

## Context
(problem, constraints, forces)

## Decision
(what we chose)

## Consequences
(positive, negative, mitigations)
```
