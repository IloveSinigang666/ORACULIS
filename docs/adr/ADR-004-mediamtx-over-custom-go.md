# ADR-004 — MediaMTX instead of a custom Go ingest service

Date: 2026-12-10 · Status: Accepted

## Context

The Camera Management module (Phase 2) needs RTSP ingest from IP cameras, low-latency browser viewing, restreaming to multiple consumers (YOLO pipeline, browser, recorder), and event-triggered recording. The original stack listed Go for "high-performance services."

## Decision

- Use **MediaMTX** — a mature, MIT-licensed, single-binary streaming server written in Go — instead of writing a custom Go service.
- ORACULIS's Python backend configures MediaMTX (YAML + HTTP API) and consumes/restores streams via standard protocols; MediaMTX runs as a sidecar (local binary in dev, container in deployment).
- A custom Go/Rust service remains a deferred option, only for a measured bottleneck MediaMTX cannot cover.

## Rationale

MediaMTX *is* Go code — you get Go's performance without writing Go. It ships RTSP server/client, WebRTC (sub-second browser latency), HLS/LL-HLS, RTMP/SRT, recording, restreaming, and stream authentication out of the box, battle-tested against hundreds of quirky cameras. Reproducing even the WebRTC path alone (ICE, DTLS-SRTP, signaling) is months of work; the camera ecosystem's edge cases then become our bug reports.

## Consequences

- (+) Phase 2 camera infrastructure in days, not months; professional-grade stream handling.
- (+) One stream fetched from the camera serves analysis + viewing + recording simultaneously.
- (+) Language-agnostic sidecar: swappable without touching ORACULIS code.
- (−) One more process/container to run (small, static binary).
- (−) Per-frame analysis stays in the OpenCV/YOLO pipeline (where it belongs), not in the stream server.
