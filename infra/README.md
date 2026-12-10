# infra/

Service configurations for ORACULIS components that run as sidecars.

- `mediamtx.yml` — MediaMTX streaming server config (Phase 2: Camera Management).
  MediaMTX provides RTSP ingest, WebRTC/HLS restreaming, and recording for
  authorized cameras. ORACULIS's backend will generate per-camera paths and
  enforce authorization via MediaMTX's HTTP auth hook.

Nothing in this directory is required for Phase 1.
