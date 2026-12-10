# ORACULIS — Architecture

> Status: living document. Updated as phases land.

ORACULIS is an event-driven intelligence platform. Every capability — public data feeds, cameras, cyber telemetry, simulation — is a **source** that publishes normalized **Events** to an internal bus. Everything downstream (map, feed, alerts, AI, cases) consumes events. One loop, reused by all 12 modules.

## 1. System overview

```
┌──────────────────────────── FRONTEND (React + TS + Vite + Tailwind) ───────────────────────────────┐
│  Dashboard │ Map │ Event Feed │ Stats │ (later: Cameras │ AI Chat │ Cases │ Cyber │ Sim │ Admin)   │
└──────────────┬─────────────────────────────────────────────────────────▲──────────────────────────┘
        REST /api/v1/*                                   SSE /api/v1/events/stream + /ws (later)
┌──────────────▼─────────────────────────────────────────────────────────┴──────────────────────────┐
│                                 BACKEND (FastAPI, Python 3.12+)                                    │
│  Dashboard API │ Vision Engine │ Camera Manager │ GEOINT │ Feed Workers │ AI Engine │ Cyber │ Sim  │
│  ───────────────────────── INTERNAL EVENT BUS (asyncio pub/sub; Redis optional later) ─────────── │
│  Alerting Rules Engine │ Storage (SQLite + FTS5 + sqlite-vec → Postgres+PostGIS) │ Auth, RBAC      │
└────────────────────────────────────────────────────────────────────────────────────────────────────┘
     │                    │                      │                     │                 │
 OpenCV+YOLO11       FFmpeg + MediaMTX       Ollama (local)       Public APIs       Docker Compose
   (ONNX)             (RTSP/WebRTC)
```

## 2. The event lifecycle (core loop)

```
Source ──▶ Collector/Ingest ──▶ Normalizer ──▶ Event Bus (asyncio pub/sub)
                                                │
                        ┌───────────────────────┼───────────────────────┐
                        ▼                       ▼                       ▼
                  Event Store             Rules Engine            SSE fan-out
                  (SQLite, FTS5)          (AlertRule match,       (/api/v1/events/stream)
                                          dedup, severity)
                                                │
                                                ▼
                                          Alert store + publish
```

1. A **feed collector** (APScheduler job) polls a public API.
2. Results are **normalized** into `Event` rows (universal schema, see §4).
3. New events are committed, then **published** to the in-process event bus.
4. The bus fans out to every subscriber: SSE clients (browser), and later the AI engine, GEOINT correlator, etc.
5. The **alerting rules engine** evaluates each event against enabled rules (type + severity threshold, dedup window) and creates `Alert` rows.

Adding a new source = writing one collector class. Map, feed, alerts, stats update automatically.

## 3. Backend layout

```
backend/app/
├── main.py            FastAPI entry, lifespan (db init, seeds, scheduler)
├── core/              config, event bus, logging, time, constants
├── api/
│   ├── deps.py        shared dependencies (DB session)
│   └── v1/            routers: events (incl. SSE), dashboard, sources, alerts, system
├── modules/
│   ├── feeds/         one collector per public source (earthquakes, weather, flights)
│   └── alerting/      rules engine
├── models/            SQLAlchemy ORM (events, sources, alert rules, alerts, users)
├── schemas/           Pydantic request/response models
├── workers/           APScheduler registration + maintenance jobs
├── db/                engine/session, base, bootstrap seeds
└── auth/              fastapi-users wiring (JWT, superuser bootstrap)
```

Module packages (`modules/<name>`) own business logic; `api/v1` owns HTTP; `workers` owns scheduling. Boundaries are kept clean so heavy pieces can be extracted to separate services later without rewrites.

## 4. Data model (Phase 1)

| Table | Purpose | Key columns |
|---|---|---|
| `events` | Universal event store — *everything* is an event | `id, source_key, type, severity, title, description, lat, lon, occurred_at, ingested_at, confidence, simulated, dedup_key, raw` |
| `events_fts` | FTS5 full-text index over events (external-content + sync triggers) | `title, description` |
| `sources` | Registered data sources + health | `key, name, source_type, enabled, poll_interval, last_success_at, last_error, consecutive_failures` |
| `alert_rules` | Rule definitions | `name, event_type, min_severity, enabled, dedup_window_sec` |
| `alerts` | Triggered alerts | `rule_id, event_id, severity, message, acknowledged, created_at` |
| `user` | fastapi-users accounts (Phase 6 adds roles/audit) | `email, hashed_password, is_superuser` |

**Severity scale:** `info(0) < minor(1) < moderate(2) < severe(3) < critical(4)`

**Transient events:** airspace activity and weather observations carry a TTL and are garbage-collected by a maintenance job (`workers/maintenance.py`) so the event store stays meaningful.

## 5. Key design decisions

| Decision | Choice | Why |
|---|---|---|
| Language | Python-only day 1 | Solo project; heavy work lives in native libs (ONNX Runtime, OpenCV) and off-the-shelf services (MediaMTX, FFmpeg). See [ADR-004](adr/ADR-004-mediamtx-over-custom-go.md) |
| Event bus | asyncio in-process pub/sub | Zero infra; Redis/NATS later if it outgrows one process |
| Database | SQLite WAL + FTS5 (+ sqlite-vec in Phase 3) | Zero-ops, single file; Alembic migrations keep the Postgres path open |
| Real-time | SSE for one-way feed; WebSocket reserved for interactive | Free auto-reconnect, simpler code |
| Scheduling | APScheduler on asyncio | No broker needed at this scale; ARQ + Redis later |
| Inference | ONNX Runtime only (DirectML/CUDA) | No PyTorch runtime shipped; models exported once |
| Maps | MapLibre GL JS v5 (2D + globe) + deck.gl later | One library, light bundle. See [ADR-006](adr/ADR-006-maplibre-globe-over-cesium.md) |
| Auth | fastapi-users (JWT) | Battle-tested; RBAC hardening in Phase 6 |

Full rationale per decision lives in [`docs/adr/`](adr/).

## 6. API overview (Phase 1)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/health` | Liveness + version |
| GET | `/api/v1/events` | Query events (filters: `type`, `severity`, `since`, `bbox`, `limit`) |
| GET | `/api/v1/events/{id}` | Single event |
| GET | `/api/v1/events/stream` | **SSE** live stream (`snapshot` then `intelligence` events) |
| GET | `/api/v1/dashboard/stats` | Counters for the stats bar |
| GET | `/api/v1/sources` | Feed registry + health |
| POST | `/api/v1/sources/{key}/run` | Trigger an immediate feed run (dev/demo) |
| GET/POST | `/api/v1/alerts` · `/api/v1/alerts/{id}/acknowledge` | Alert inbox |
| POST | `/auth/jwt/login` | JWT login (fastapi-users) |
| POST | `/auth/register` | Register user |
| GET | `/users/me` | Current user |

Interactive docs: http://localhost:8000/docs

## 7. Frontend architecture (Phase 1)

```
frontend/src/
├── lib/         api client (typed fetch), SSE connector, shared constants
├── stores/      Zustand event store (SSE snapshot/live, dedupe by id, cap 200)
├── components/  app shell (sidebar nav, dark ops-center theme)
└── features/
    └── dashboard/   MapPanel (MapLibre GeoJSON markers) · EventFeed (live list) · StatsBar
```

- Map: MapLibre + CARTO dark-matter basemap (free, attribution required); severity-colored circle markers, popups.
- Feed: live list driven by the SSE store; `LIVE` badge reflects connection state.
- Stats: TanStack Query polling `/api/v1/dashboard/stats` every 30s.

`features/<module>/` folders mirror the backend modules — later phases drop into the same shell.

## 8. Extending: add a new feed in 3 steps

1. **Collect** — subclass `FeedCollector` in `backend/app/modules/feeds/`:

```python
class MyFeed(FeedCollector):
    key = "myfeed"
    name = "My Public Source"
    source_type = "public"

    async def collect(self, session):
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.get("https://example.com/feed.json")
            r.raise_for_status()
        return [Event(source_key=self.key, type="mytype", severity="info",
                      title=item["title"], lat=..., lon=...,
                      occurred_at=..., dedup_key=f"myfeed:{item['id']}")
                for item in r.json()["items"]]
```

2. **Schedule** — register it in `workers/scheduler.py`.
3. **Seed** — add the source row in `db/bootstrap.py`.

That's it: dedup, health tracking, SSE, map markers, and alert evaluation are all inherited.
