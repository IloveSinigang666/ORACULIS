# ORACULIS — Feature Tracker (166 features / 12 modules)

Legend:
- ✅ implemented
- 🚧 scaffolded / partially implemented (see Phase column)
- ⬜ planned — number in Phase column = build phase ([roadmap](roadmap.md))

---

## Module 1 — Global Intelligence Dashboard (12)

| # | Feature | Phase | Status |
|---|---|---|---|
| 1 | Interactive 2D world map | 1 | ✅ MapLibre map with live markers |
| 2 | Interactive 3D globe | 4 | ✅ MapLibre v5 globe projection toggle |
| 3 | Real-time intelligence feed | 1 | ✅ SSE stream (snapshot + live) + feed panel |
| 4 | Geographic event visualization | 1 | ✅ severity-colored markers + popups |
| 5 | Environmental heatmaps | 4 | ✅ built-in MapLibre heatmap layer (severity-weighted) |
| 6 | Active camera locations | 2 | 🚧 tracked world cams on map; full catalog globe at /worldcams |
| 7 | Connected asset visualization | 4 | ⬜ |
| 8 | Geographic clustering | 4 | ✅ cluster bubbles; full 62.9k-cam catalog paginated onto the globe |
| 9 | Historical event timeline | 4 | ✅ histogram + brush scrubber + replay on dashboard |
| 10 | Live system statistics | 1 | ✅ stats API + bar (events 24h, sources, alerts) |
| 11 | Customizable dashboard widgets | 6 | ⬜ |
| 12 | Geographic layer management | 4 | ⬜ |

## Module 2 — Computer Vision Engine (14)

| # | Feature | Phase | Status |
|---|---|---|---|
| 13 | Object detection | 2 | 🚧 YOLO11n ONNX loaded + inference verified (1 Hz per camera) |
| 14 | Object classification | 2 | 🚧 COCO-80 classes with per-camera event class filter |
| 15 | Motion detection | 2 | ✅ MOG2 background subtraction (E2E verified) |
| 16 | Vehicle detection | 2 | 🚧 default event classes: car/truck/bus/motorcycle |
| 17 | Object counting | 2 | 🚧 per-frame class counts in detection events |
| 18 | Crowd density analysis | 2 | ⬜ |
| 19 | Object segmentation | 2 | ⬜ YOLO11-seg / FastSAM |
| 20 | Scene recognition | 2 | ⬜ |
| 21 | Image classification | 2 | ⬜ |
| 22 | OCR | 2 | ⬜ PaddleOCR / RapidOCR |
| 23 | Scene change detection | 2 | ⬜ |
| 24 | Object tracking | 2 | 🚧 IoU tracker with stable IDs (ByteTrack swap later) |
| 25 | Camera obstruction detection | 2 | ✅ dark/bright/flat/frozen checks + events (E2E verified) |
| 26 | Image enhancement | 2 | ✅ per-camera CLAHE toggle pre-pipeline |

## Module 3 — Camera Management (15)

| # | Feature | Phase | Status |
|---|---|---|---|
| 27 | Authorized IP camera integration | 2 | ✅ RTSP via OpenCV/FFmpeg + MediaMTX dynamic path sync (E2E verified) |
| 28 | Local webcam integration | 2 | 🚧 device-index capture (needs hardware visual check) |
| 29 | RTSP stream support | 2 | ✅ FFmpeg-bounded RTSP ingest (dead-source E2E verified) |
| 30 | Uploaded video analysis | 2 | ✅ file cameras with looping (E2E verified) |
| 31 | Multi-camera dashboard | 2 | ✅ MJPEG grid + WebRTC (WHEP) toggle |
| 32 | Camera health monitoring | 2 | ✅ status + source health tracking (E2E verified) |
| 33 | Automatic reconnection | 2 | ✅ retry loop with bounded FFmpeg timeouts (E2E verified) |
| 34 | Camera location mapping | 2 | ✅ lat/lon on cameras + violet map markers |
| 35 | Video playback | 2 | ✅ in-browser clip playback; HLS via MediaMTX when enabled |
| 36 | Event-triggered recording | 2 | ✅ ring-buffer pre/post clips on motion/detection/obstruction (E2E verified) |
| 37 | Snapshot capture | 2 | ✅ on-event snapshots + live snapshot API (E2E verified) |
| 38 | Video quality monitoring | 2 | ✅ resolution + obstruction state in live stats (E2E verified) |
| 39 | Frame rate monitoring | 2 | ✅ measured FPS in live stats (E2E: 9.3 vs target 10) |
| 40 | Automatic privacy masking | 2 | ✅ normalized rects applied at ingest (unit tested) |
| 41 | Local video storage | 2 | ✅ data/recordings/<key>/ + recordings API + download (E2E verified) |

## Module 4 — Geospatial Intelligence / GEOINT (15)

| # | Feature | Phase | Status |
|---|---|---|---|
| 42 | Geographic coordinate visualization | 1 | 🚧 event lat/lon markers |
| 43 | Satellite imagery layers | 4 | ✅ Esri World Imagery basemap toggle (with attribution) |
| 44 | Historical satellite imagery | 4 | ⬜ |
| 45 | Terrain visualization | 4 | ⬜ CesiumJS only if needed (ADR-006) |
| 46 | Street maps | 1 | ✅ CARTO Voyager basemap toggle |
| 47 | Building footprint visualization | 4 | ⬜ |
| 48 | Geographic distance measurement | 4 | ✅ map click-to-measure (haversine km) |
| 49 | Area measurement | 4 | ✅ polygon measure (spherical km²) |
| 50 | Geographic event correlation | 5 | ⬜ |
| 51 | Infrastructure mapping | 4 | ⬜ |
| 52 | Geographic boundary visualization | 4 | ⬜ |
| 53 | Environmental change comparison | 4 | ⬜ |
| 54 | Geographic data import and export | 4 | ✅ GeoJSON import (5k features) + event/camera/layer exports |
| 55 | GeoJSON support | 4 | ✅ validated FeatureCollections stored in geo_layers + MapLibre render |
| 56 | Offline map support | 4 | ✅ backend tile proxy + disk cache + offline basemap |

## Module 5 — Public Data Intelligence (12 sources)

| # | Feature | Phase | Status |
|---|---|---|---|
| 57 | Aviation — public flight activity | 1 | ✅ OpenSky aggregate (airspace activity, verified) |
| 58 | Maritime — public vessel activity | 4 | ⬜ |
| 59 | Weather — environmental conditions | 1 | ✅ Open-Meteo (12 cities, severe conditions + observations) |
| 60 | Earthquakes — seismic activity | 1 | ✅ USGS (all-day feed, 60s poll, verified) |
| 61 | Wildfires — reported fire locations | 4 | ⬜ NASA FIRMS |
| 62 | Natural disasters — disaster events | 4 | ⬜ GDACS / ReliefWeb |
| 63 | Satellites — published orbital information | 4 | ⬜ CelesTrak TLE |
| 64 | Air quality — pollution measurements | 4 | ⬜ Open-Meteo air quality |
| 65 | Traffic — aggregate road congestion | 4 | ⬜ |
| 66 | News — geographic event reports | 4 | ⬜ RSS/GDELT |
| 67 | Internet infrastructure — public network info | 5 | ⬜ |
| 68 | Space weather — solar and geomagnetic activity | 4 | ⬜ NOAA SWPC |

## Module 6 — AI Intelligence Engine (16)

| # | Feature | Phase | Status |
|---|---|---|---|
| 69 | Local large language model integration | 3 | ✅ Ollama client (llama3.2 + nomic-embed-text), fallback-first |
| 70 | Natural language search | 3 | ✅ LLM intent + regex fallback + FTS5 + sqlite-vec KNN (E2E verified) |
| 71 | Automated event summaries | 3 | ✅ LLM + template fallback (E2E verified) |
| 72 | Image understanding | 3 | ⬜ multimodal model (llava) later |
| 73 | Video scene summarization | 3 | ⬜ |
| 74 | Intelligence report generation | 3 | ✅ LLM + template, stored reports + .md export (E2E verified) |
| 75 | Event classification | 3 | ⬜ severity/type scale exists; LLM tagging later |
| 76 | Anomaly detection | 3 | ✅ z-score baselines (7-day, per-type hourly) + scheduled scans |
| 77 | Multimodal analysis | 3 | ⬜ |
| 78 | Cross-source event correlation | 3 | ✅ geo+time union-find grouping (E2E verified, persisted) |
| 79 | Confidence scoring | 3 | ✅ effective = event.confidence x source reliability |
| 80 | False-positive evaluation | 3 | 🚧 event feedback API (#80) — weighting in prompts pending |
| 81 | Context-aware recommendations | 3 | 🚧 context-grounded chat answers (report recommendations section) |
| 82 | Historical pattern recognition | 3 | 🚧 7-day hourly baselines power anomaly detection; DuckDB later |
| 83 | AI-powered dashboard assistant | 3 | ✅ chat UI with live platform context (E2E verified) |
| 84 | Source reliability assessment | 3 | ✅ health-derived scores, scheduled recompute, UI panel (E2E verified) |

## Module 7 — Cyber Intelligence (16)

| # | Feature | Phase | Status |
|---|---|---|---|
| 85 | Authorized network asset discovery | 5 | ⬜ |
| 86 | Network topology visualization | 5 | ⬜ |
| 87 | Network traffic statistics | 5 | ⬜ |
| 88 | Device availability monitoring | 5 | ⬜ |
| 89 | Service health monitoring | 5 | ⬜ |
| 90 | Public threat intelligence feeds | 5 | ⬜ |
| 91 | IP reputation analysis | 5 | ⬜ |
| 92 | Domain reputation analysis | 5 | ⬜ |
| 93 | DNS intelligence | 5 | ⬜ |
| 94 | Certificate monitoring | 5 | ⬜ |
| 95 | CVE intelligence | 5 | ⬜ NVD feed |
| 96 | Security event correlation | 5 | ⬜ |
| 97 | SIEM integration | 6 | ⬜ |
| 98 | EDR and XDR integration | 6 | ⬜ |
| 99 | Security alert visualization | 5 | ⬜ |
| 100 | Historical security event analysis | 5 | ⬜ |

## Module 8 — Event Detection and Alerting (13)

| # | Feature | Phase | Status |
|---|---|---|---|
| 101 | Custom detection rules | 1 | ✅ AlertRule table + rules engine + seed rules |
| 102 | Motion-based alerts | 2 | ✅ motion events + seeded rule (E2E verified) |
| 103 | Environmental hazard alerts | 1 | ✅ severe-weather + quake rules seeded (fired on real M5.1) |
| 104 | Camera offline alerts | 2 | ✅ offline events + seeded rule (E2E verified); obstruction alerts too |
| 105 | Network anomaly alerts | 5 | ⬜ |
| 106 | System health alerts | 6 | ✅ threshold sampler → event → seeded rule → alerts |
| 107 | Event severity classification | 1 | ✅ 5-level severity scale applied by collectors |
| 108 | Alert deduplication | 1 | 🚧 per-rule dedup window (basic path exercised) |
| 109 | Event acknowledgment | 1 | ✅ acknowledge endpoint + alerts inbox UI |
| 110 | Alert history | 1 | ✅ alerts table + inbox API |
| 111 | Desktop notifications | 6 | ✅ ntfy channels + browser Notification API |
| 112 | Webhook notifications | 6 | ✅ HMAC-SHA256 signed webhooks + delivery log |
| 113 | Automated incident report generation | 6 | ✅ template report from case bundle (AI report engine reusable) |

## Module 9 — Intelligence Investigation Workspace (13)

| # | Feature | Phase | Status |
|---|---|---|---|
| 114 | Interactive relationship graphs | 6 | ✅ case relationship API + SVG graph view |
| 115 | Event correlation graphs | 6 | ✅ `/graph/overview` from correlator groups |
| 116 | Investigation case management | 6 | ✅ cases API + workspace UI |
| 117 | Evidence attachment | 6 | ✅ 25 MB uploads per case, stored under data/evidence |
| 118 | Analyst notes | 6 | ✅ case notes API + UI |
| 119 | Event bookmarks | 6 | ✅ bookmark API + star action in the feed |
| 120 | Timeline reconstruction | 6 | ✅ merged case/event/note/evidence timeline |
| 121 | Source attribution | 6 | ✅ source_key on events + per-group sources in graphs |
| 122 | Search and filtering | 3 | ✅ FTS5 + semantic search endpoint |
| 123 | Intelligence confidence levels | 3 | ✅ confidence scores + reliability feedback |
| 124 | Investigation history | 6 | ✅ case timeline + audit trail |
| 125 | Report exporting | 6 | ✅ JSON / CSV / Markdown / PDF |
| 126 | Evidence integrity verification | 6 | ✅ SHA-256 digest + on-demand re-verify |

## Module 10 — Data Management and Security (16)

| # | Feature | Phase | Status |
|---|---|---|---|
| 127 | Local database | 1 | ✅ SQLite (WAL) + SQLAlchemy 2 + Alembic |
| 128 | Full-text search | 1 | ✅ FTS5 index + sync triggers + search API (#70) |
| 129 | Historical event storage | 1 | ✅ events store with universal schema (verified) |
| 130 | Data normalization | 1 | ✅ feed normalizers produce unified Event schema |
| 131 | Duplicate detection | 1 | 🚧 dedup_key unique index + collector-side filtering |
| 132 | Automatic database backups | 6 | ✅ SQLite online snapshots + scheduled job (Litestream optional) |
| 133 | Configurable retention policies | 1 | ✅ retention_days + maintenance job + admin purge API |
| 134 | JSON, CSV and PDF exports | 6 | ✅ cases + reports (dependency-free PDF writer) |
| 135 | User authentication | 1 | ✅ fastapi-users JWT (login verified) |
| 136 | Role-based access control | 6 | ✅ viewer/analyst/admin roles + opt-in enforcement |
| 137 | Audit logging | 6 | ✅ middleware records API requests + admin audit UI |
| 138 | Data encryption | 6 | ✅ optional Fernet encryption for evidence at rest |
| 139 | API authentication | 1 | 🚧 JWT bearer endpoints mounted (endpoints open in dev) |
| 140 | Privacy controls | 2 | ✅ per-camera privacy masks applied at ingest |
| 141 | Data deletion management | 6 | ✅ scoped purge API + retention cutoff |
| 142 | Data source permission management | 1 | 🚧 sources registry with enabled toggle |


## Module 11 — Simulation Engine (10)

| # | Feature | Phase | Status |
|---|---|---|---|
| 143 | Simulated satellite feeds | 4 | ✅ sim_satellite events in Global Crisis scenario (E2E) |
| 144 | Synthetic camera networks | 4 | ✅ sim_camera events (E2E) |
| 145 | Simulated global security incidents | 4 | ✅ sim_incident events, severity escalation (E2E) |
| 146 | Virtual asset movement | 4 | ✅ interpolated trajectory events (ALPHA/BRAVO, E2E) |
| 147 | Geographic event playback | 4 | ✅ timed scenario steps → live SSE/map playback |
| 148 | Simulated emergency scenarios | 4 | ✅ sim_emergency events (E2E) |
| 149 | Artificial intelligence demonstrations | 4 | ✅ AI features operate on simulated events live |
| 150 | Synthetic intelligence generation | 4 | ✅ scenario scripts generate synthetic intel streams |
| 151 | Demonstration mode | 4 | ✅ one-click scenario run; SIM badge + simulated flag |
| 152 | Scenario editor | 4 | ✅ JSON script editor (custom scenarios API + UI) |

## Module 12 — System Administration (14)

| # | Feature | Phase | Status |
|---|---|---|---|
| 153 | CPU utilization monitoring | 6 | ✅ psutil system + process stats (Grafana optional) |
| 154 | GPU utilization monitoring | 6 | ✅ nvidia-smi telemetry when present |
| 155 | RAM monitoring | 6 | ✅ system + process RSS stats |
| 156 | Storage monitoring | 6 | ✅ disk usage + free-space stats |
| 157 | AI inference performance | 3 | ✅ detector count/avg/last inference latency |
| 158 | Data source availability | 1 | ✅ source health tracking + online stats (verified) |
| 159 | API request monitoring | 6 | ✅ dependency-free middleware + top-path metrics |
| 160 | Module management | 6 | ✅ module registry + enablement view |
| 161 | Plugin management | 6 | ✅ AST manifest discovery (no code execution) |
| 162 | Background task management | 6 | ✅ scheduler list + run-now API/UI |
| 163 | System logs | 1 | ✅ structured logging + in-memory ring buffer viewer |
| 164 | Configuration management | 6 | ✅ redacted pydantic-settings view |
| 165 | Model management | 3 | ✅ ONNX registry with SHA-256 + load state |
| 166 | Offline operation | 6 | ✅ connectivity probe + tile cache status |

---

## Count

| Module | Features |
|---|---|
| 1. Global Intelligence Dashboard | 12 |
| 2. Computer Vision Engine | 14 |
| 3. Camera Management | 15 |
| 4. Geospatial Intelligence | 15 |
| 5. Public Data Intelligence | 12 |
| 6. AI Intelligence Engine | 16 |
| 7. Cyber Intelligence | 16 |
| 8. Event Detection and Alerting | 13 |
| 9. Intelligence Investigation Workspace | 13 |
| 10. Data Management and Security | 16 |
| 11. Simulation Engine | 10 |
| 12. System Administration | 14 |
| **Total** | **166** |
