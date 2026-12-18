# ORACULIS — Roadmap

Build order for the full 166-feature platform (see [FEATURES.md](FEATURES.md) for per-feature status).

| Phase | Scope | Features | Exit criteria | Status |
|---|---|---|---|---|
| **1. Foundation** | Repo scaffold (uv + pnpm), core event bus, SQLite + FTS5 schema, fastapi-users auth, dashboard shell (MapLibre + SSE feed), 3 feeds (quakes, weather, flights) on APScheduler, alerts basics | ~25 | Live map with real-time events from 3 public sources, Dockerized | ✅ **Done (backend verified; UI visual check pending)** |
| **2. Cameras & Vision** | MediaMTX + camera manager (webcam, RTSP, files) + Vision engine (YOLO11 detect, classify, motion, counting, tracking, privacy masking #40) | ~29 | Webcam/RTSP feed with live YOLO boxes (WebRTC, sub-second) and motion alerts on map | ✅ **Done** — recording/obstruction/enhancement/MediaMTX verified; webcam visual check pending |
| **3. AI Engine** | Ollama + sqlite-vec RAG, NL search, summaries, report generation, assistant, confidence scoring | ~16 | Ask "show quake activity past 24h" in chat → results + summary | ✅ **Done** — E2E verified with llama3.2:1b; multimodal/video deferred |
| **4. GEOINT + Simulation** | Satellite layers, measurements, GeoJSON, offline maps, MapLibre globe + deck.gl layers, full simulation engine + scenario editor | ~25 | Demo mode: simulated global crisis scenario played back cinematically | ✅ **Done** — Global Crisis + GeoJSON import/export + offline tile cache verified |
| **5. Cyber** | Asset discovery, topology, threat feeds, CVE/DNS/cert intel, correlation | ~16 | Network map of own lab with live health + threat overlays | ✅ **Done** — authorized-asset monitor, CVE feed, dashboard overlay |
| **6. Investigation + Data/Security + Admin** | Cases, graphs (Cytoscape), evidence, RBAC/audit (#136–137), exports, retention, Litestream backups, ntfy notifications, system monitoring (Grafana optional), plugin/module mgmt | ~55 | Full platform per spec, offline-capable, one-command deploy | ✅ **Done** — workspace/notifications/admin/backups/offline status; Litestream + Grafana optional |

## Phase 1 task breakdown

- [x] Monorepo scaffold (backend + frontend + docs + infra)
- [x] Core event bus (asyncio pub/sub)
- [x] SQLite schema: events (+FTS5), sources, alert rules, alerts, users
- [x] Alembic setup + dev auto-create
- [x] fastapi-users auth (JWT) + first-superuser bootstrap
- [x] SSE stream endpoint (snapshot + live)
- [x] Feeds: USGS earthquakes, Open-Meteo weather, OpenSky flights
- [x] Alert rules engine + dedup + alert inbox API
- [x] Dashboard: MapLibre map, live event feed, stats bar
- [x] Docker Compose (backend, frontend, optional ollama/postgres)
- [x] Documentation: README, architecture, feature tracker, roadmap, ADRs
- [x] End-to-end verification on this machine (backend boot, feeds producing events, frontend build)
  - USGS: +215 events with dedup keys · Open-Meteo: +12 city observations · OpenSky: 2,540 aircraft aggregate
  - Rules engine fired on real M5.1 (Tonga) → alert stored + published
  - SSE snapshot + live stream verified · JWT login verified · `npm run build` passes · 3/3 pytest pass

### Phase 2 additions

- [x] Camera model + CRUD API + backing source rows
- [x] Per-camera capture workers (webcam/RTSP/file) with auto-reconnect + bounded FFmpeg timeouts
- [x] Privacy masking at ingest (feature #40) + mask editor UI
- [x] Motion detection (MOG2) with debounce + per-camera cooldown
- [x] YOLO11n ONNX detection (ONNX Runtime, no PyTorch) + IoU tracker + annotated MJPEG stream
- [x] Camera offline/online events + alerts (feature #104)
- [x] Snapshot capture (event snapshots + live API)
- [x] Cameras page (live grid, form, controls) + camera map markers
- [x] 22/22 tests · E2E: synthetic-video motion events, dead-RTSP offline alert, MJPEG streaming
- [ ] Visual check: webcam feed with real YOLO boxes on this machine

### Phase 2 completion

- [x] Event-triggered recording: ring-buffer pre/post clips (#36) + recordings store + browser playback (#41, #35)
- [x] Camera obstruction detection (#25): dark/bright/flat/frozen checks → events + stats badge
- [x] Image enhancement (#26): per-camera CLAHE toggle
- [x] Quality/FPS monitoring (#38, #39): live stats endpoint + UI badges
- [x] MediaMTX integration (ADR-004/007): dynamic path sync via v1 config API (add/edit/delete verified),
      docker-compose `streaming` profile, download script, WebRTC (WHEP) player toggle
- [x] E2E: motion clip 18.8s/937KB recorded + downloaded; dark cam → obstruction event;
      measured_fps 9.3 vs target 10; mediamtx-probe path registered/removed via ORACULIS

### Phase 3 additions

- [x] Ollama client (chat + embeddings) with availability probe and cached state
- [x] NL search: LLM intent parsing → regex fallback → FTS5 → sqlite-vec semantic KNN merge
- [x] Automated summaries (LLM + template fallback)
- [x] Intelligence reports: LLM/template generation, report store, .md export (#134 partial)
- [x] Dashboard assistant: chat with live platform context + fallback stats answer
- [x] Anomaly detection: 7-day per-type hourly z-score baselines, scheduled + on-demand
- [x] Cross-source correlation: geo+time union-find groups, persisted as events
- [x] Source reliability scoring (#84) + event confidence (#79) + feedback API (#80)
- [x] AI page: Assistant / Search / Reports tabs, reliability panel, engine badges
- [x] 45/45 tests · E2E with live Ollama: LLM search intent, summaries, chat, report+export,
      semantic search (embeddings backfilled), correlation group persisted

### Phase 4 deferred items landed

- [x] Historical event timeline (#9): histogram + brush scrubber + replay on
      the dashboard; events API gained a bounded `since`+`until` window
- [x] Distance + area measurement (#48, #49): click-to-measure on the map
      (haversine km, spherical-excess km²)
- [x] Geographic clustering (#8): MapLibre cluster bubbles on the World Cams
      globe (client-side, no deck.gl needed)
- [x] GeoJSON import/export (#54, #55): validated FeatureCollections (5k cap)
      stored in `geo_layers`, rendered as MapLibre fill/line/circle layers,
      exports for events/cameras/layers
- [x] Offline maps (#56): backend raster-tile proxy + disk cache
      (`/api/v1/geo/tiles/...`), `offline` basemap in MapLibre, cache stats

### Phase 6 additions

- [x] Investigation workspace: cases, notes, evidence upload + SHA-256
      verification (#117, #126), optional Fernet encryption at rest (#138)
- [x] Timeline reconstruction (#120), relationship graphs (#114), cross-source
      correlation graph API (#115), bookmarks (#119)
- [x] Case + report exports: JSON / CSV / Markdown / PDF (#125, #134),
      template-generated incident reports (#113)
- [x] Notification channels (#111 ntfy, #112 webhooks): HMAC-signed payloads,
      severity thresholds, delivery log, browser desktop alerts
- [x] System-health alerts (#106) wired into the normal event/alert pipeline
- [x] System administration (#153–#166): CPU/RAM/disk/GPU + process stats,
      AI inference perf, API request metrics, background-job control,
      module/plugin registry, log viewer, redacted config, ONNX model registry,
      offline/connectivity status
- [x] Local SQLite snapshot backups (#132) + configurable retention/purge (#133, #141)
- [x] RBAC roles (#136) with opt-in enforcement + audit trail (#137)
- [x] 71/71 tests · `npm run build` passes

### Windy world-camera globe (post-Phase-4 addition)

- [x] `windy` catalog sync: budgeted quadtree sweep of the Windy Webcams API
      (offset cap ~1000 + 250 km radius cap -> lat/lon cell tree, metro
      round-robin), 66,874 cams converge across cycles into `worldcam_catalog`
- [x] `GET /api/v1/worldcams` — GeoJSON for the clustered globe layer
      (bbox / search / live_only filters), `POST /worldcams/{id}/track`
- [x] Full-catalog sweep completed: 67,764 cams / 62,936 active, 0 pending
      cells (budgeted quadtree cycles, 1,200 requests each)
- [x] Globe loads **every** matching cam in pages of 25k; list payload slimmed
      (thumbnail/player URLs only on the detail endpoint) + GZip middleware:
      25k features = 1.35 MB on the wire (~5.8 MB raw)
- [x] Globe performance: `GET /worldcams/clusters` server-side aggregation
      (~45 px bubbles, singles stay clickable, tracked cams never merged) makes
      the global view **3 KB / ~0.2 s**; column-tuple fetch + orjson cut the
      25k-point page from 2.4 s to 0.85 s; ETag revalidation returns 304 on
      unchanged catalogs
- [x] In-app live viewing: the cam panel embeds the Windy player (iframe) and
      tracked cams can show the ORACULIS vision-pipeline snapshot feed —
      no redirect to windy.com required

### Phase 7 — public agency camera catalogs

- [x] Multi-source ingest pipeline (the worldcam.io model): `camera_sources`
      registry with per-source stats (runs, durations, errors, dupes hidden),
      normalized `public_cameras` table keyed `source:native_id`, and a merged
      `camera_catalog` view the globe reads — Windy ∪ agency cams as one catalog
- [x] **Caltrans CWWP2** adapter (12 district files): 3,448 cams, 2,197 with
      real HLS streams on wzmedia.dot.ca.gov
- [x] **CARS 511** adapter (api-511x-{st}.carsprogram.org map-features,
      CORS-open GeoJSON): 2,532 cams, 2,532 with HLS, per-camera DOT attribution
- [x] 30 m proximity dedupe across sources + windy aliases (98 cross-catalog
      poles collapsed), chunked write transactions + serialized ingest
- [x] Liveness probe job (conditional GET rotation → online/offline/stale +
      stream_ok/last_good_frame_at bookkeeping)
- [x] Theater viewer gained native **HLS playback** (hls.js) with fullscreen —
      genuinely smooth live video from agency streams, in-app
- [x] Public snapshot cams are trackable into the YOLO pipeline (same world-cam
      path); Sources panel shows registry state with manual sync
- [x] Globe total after merge: ~68.9k cams across Windy + agencies

### Phase 7 wave 2 — Europe + keyed agency feeds

- [x] **Fintraffic (Digitraffic) adapter** — Finland weather cams, CC BY 4.0,
      open GeoJSON: 2,269 preset cameras (stills, live-verified 200 image/jpeg)
- [x] Keyed adapters following the Windy pattern (disabled until credentials
      are set, then visible in the Sources panel with a hint):
      **TfL JamCams** (`ORACULIS_TFL_APP_KEY`, anonymous access now 403s),
      **WSDOT highway cams** (`ORACULIS_WSDOT_ACCESS_CODE`),
      **Taiwan MOTC TDX** (`ORACULIS_TDX_CLIENT_ID/SECRET`, OAuth
      client-credentials with dataset-path discovery, ~11k cams expected)
- [x] Registry seeding at boot: every registered source appears in the panel,
      keyed ones marked "waiting for credentials" instead of being invisible
- [x] Probed and ruled out (documented): CARS platform exists only for the
      states we already cover (DNS-level), TxDOT/VA serve SPA shells, Norway/
      Czech endpoints unavailable, TfL anonymous 403 — keyed adapter built
- [x] Merged globe total after wave 2: ~71.2k cams; ingest serialized with
      chunked transactions after a live SQLite lock-starvation bug was caught
- [x] Vision pipeline: HTTP image-poll capture path for world cams (stills
      re-read every `ORACULIS_WORLDCAM_POLL_SECONDS`, detection-only)
- [x] World Cams page: dark globe, cluster bubbles (66k+ cams), search +
      "active only", click-to-preview, **Track this** -> YOLO pipeline
- [x] 10 tests; E2E: catalog >15k cams synced, tracked Windy cam online with
      live snapshot through the real pipeline

### Phase 8 — modern ops-center UI + true low-latency world cams

- [x] Design system: Inter typography, one cyan accent over the greyscale
      surfaces, glass `.card`/`.btn`/`.chip`/`.input` utilities, ambient page
      background, motion keyframes (`prefers-reduced-motion` respected),
      dark-glass MapLibre chrome (popups, controls, attribution)
- [x] Map & globe: shared basemap module (CARTO Dark Matter / Positron /
      desaturated Esri satellite), globe atmosphere via `setSky` (deep-space +
      cyan horizon glow), glow halo markers with zoom interpolation, animated
      pulse rings for critical events, retuned heatmap ramp, glass toolbar +
      severity legend with live counts, scale control
- [x] Low-latency video ladder: MediaMTX on-demand pull paths for public cams
      (`hlss://` sources, `sourceOnDemand`, `wc-*` LRU-bounded), H.264 codec
      guard with TTL cache, `GET /publiccams/{cid}/stream` ladder resolution —
      playback steps WHEP (<1s) → MediaMTX LL-HLS → direct agency HLS → still,
      with measured-latency badge, "jump to live" catch-up, stall watchdogs
- [x] Multi-cam watch wall: glass dock on the World Cams page (1×1 / 2×2 / 3×2
      low-latency tiles, theater expansion, `tracked_only` catalog filter)
- [x] Event ↔ cam correlation: `GET /worldcams/nearest` (bbox pre-filter +
      Python haversine ranking), "See it live" from map popups and feed rows
      → nearest-live-cams panel → low-latency theater
- [x] Shell + pages restyled onto the design system (sidebar nav icons +
      accent pill + breathing live dot, route transitions, glass stat cards,
      gradient timeline histogram, alerts/cameras/sources panels)

## Deferred upgrades (adopt only when needed)

- **Redis / NATS** — when the asyncio event bus outgrows one process
- **PostgreSQL + PostGIS** — when event history reaches millions of geo-queried rows
- **Grafana + Prometheus** — expose `/metrics` for System Administration charts (#153–159)
- **Meilisearch** — if FTS5 needs typo-tolerance and faceting
- **DuckDB** — OLAP analytics for historical pattern recognition (#82)
- **CesiumJS** — only if terrain/3D tiles beyond MapLibre's globe are required
- **Go / Rust service extraction** — only for a measured, specific bottleneck
