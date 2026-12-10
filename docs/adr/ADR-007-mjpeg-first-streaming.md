# ADR-007 — MJPEG-first live view (WebRTC/MediaMTX as additive layer)

Date: 2026-12-10 · Status: Accepted

## Context

The Camera Management module needs live browser viewing of camera feeds with detection overlays. The original Phase 2 exit criteria mentioned WebRTC (sub-second latency) via MediaMTX.

## Decision

- **Phase 2 core ships MJPEG streaming** (`GET /api/v1/cameras/{id}/stream.mjpg`): the capture worker encodes annotated frames (YOLO boxes, privacy masks applied) and the endpoint streams them as `multipart/x-mixed-replace` — rendered by a plain `<img>` tag with zero client-side dependencies.
- **MediaMTX + WebRTC remains planned** as an additive layer for restreaming, sub-second viewing, and recording (#35, #36); the vision pipeline already runs independently of the stream server (OpenCV reads the camera; MediaMTX would serve parallel consumers).
- Detection overlays are drawn server-side in the worker, so any transport (MJPEG now, WebRTC/HLS later) shows identical intelligence.

## Consequences

- (+) Live view works day 1 with no extra services, no browser plugins, no signaling server.
- (+) Simplest possible path from capture → annotation → browser; identical frames power snapshots and events.
- (−) MJPEG latency (~0.1–0.5 s) and bandwidth are fine for monitoring grids but not broadcast-grade — acceptable for the platform's purpose.
- (−) One JPEG per client per frame at high camera counts; MediaMTX/WebRTC adoption (single encoded stream, many viewers) resolves scale when needed.
