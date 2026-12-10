# ORACULIS

**AI-Powered Visual & Geospatial Intelligence Platform**

A functional, open-source intelligence platform inspired by God's Eye from Fast & Furious — combining computer vision, geospatial intelligence, environmental monitoring, cybersecurity, and local AI into a centralized dashboard.

- **Status:** Phase 1 (Foundation) — in development
- **Docs:** [`docs/architecture.md`](docs/architecture.md) · [`docs/FEATURES.md`](docs/FEATURES.md) · [`docs/roadmap.md`](docs/roadmap.md) · [`docs/adr/`](docs/adr/)

---

## What is this?

ORACULIS aggregates **public and authorized data sources** (earthquakes, weather, flights, and — in later phases — cameras, cyber telemetry, and local AI analysis) into a single real-time dashboard: a live map, a streaming intelligence feed, an alerting rules engine, and an investigation workspace.

Everything runs **locally**: local database (SQLite → PostgreSQL+PostGIS), local AI (Ollama), local video (MediaMTX + FFmpeg). No paid services, no API keys required for the core feeds.

## Current features (Phases 1–3)

| Area | Status |
|---|---|
| FastAPI backend with event-driven core (asyncio pub/sub bus) | ✅ |
| SQLite database (WAL, FTS5 full-text search) | ✅ |
| Real-time **SSE intelligence stream** (`/api/v1/events/stream`) | ✅ |
| Feed: **USGS earthquakes** (60s poll) | ✅ |
| Feed: **Open-Meteo weather** (300s poll, severe-condition alerts) | ✅ |
| Feed: **OpenSky flights** (aggregate airspace activity) | ✅ |
| Alert rules engine + deduplication | ✅ |
| User auth (JWT, register/login) via fastapi-users | ✅ |
| Dashboard: live map (MapLibre), event feed, system stats | ✅ |
| Docker Compose deployment | ✅ |
| **Camera manager**: webcam / RTSP / video-file sources, auto-reconnect, health tracking | ✅ |
| **Live view**: annotated MJPEG streams in a multi-camera grid | ✅ |
| **Motion detection** (MOG2) with debounce + per-camera cooldown | ✅ |
| **YOLO11 object detection** (ONNX Runtime, no PyTorch) + IoU tracking | ✅ |
| **Privacy masking** applied at ingest, before AI/storage see pixels | ✅ |
| Camera offline/online alerts, event snapshots | ✅ |
| **Local LLM** (Ollama): chat, intent parsing, summaries, reports — fallback-first (works without Ollama) | ✅ |
| **Natural-language search**: LLM intent + regex + FTS5 + **semantic search** (sqlite-vec) | ✅ |
| **Anomaly detection** (z-score baselines) + **cross-source correlation** (geo+time) | ✅ |
| **Source reliability scoring** + event confidence + analyst feedback | ✅ |
| **World Cams globe** (Windy Webcams API): ~67k public cams as cluster bubbles on a 3D globe, click-to-preview, **Track this** -> YOLO pipeline | ✅ |

Upcoming: MediaMTX restream + WebRTC low-latency view, segmentation/OCR, image understanding (multimodal), GEOINT + simulation, cyber intelligence, investigation workspace. See [`docs/roadmap.md`](docs/roadmap.md).

### World Cams globe (Windy)

Set `ORACULIS_WINDY_API_KEY` (free key from [api.windy.com](https://api.windy.com/), enable the
**Webcams API**) in `backend/.env`, then open **World Cams** in the sidebar:

- a budgeted background sweep pulls the catalog (~66k webcams) into `worldcam_catalog` — the API
  caps paging (~1000 rows/query) and radius (250 km), so coverage converges across cycles via a
  lat/lon cell tree, refreshed daily;
- the globe renders cams as **clustered bubbles** (zoom to split, click to expand); clicking a cam
  opens a preview panel with the live thumbnail and **Track this**, which registers it as a `world`
  camera — the vision pipeline polls the cam's still image and runs YOLO detection, publishing
  events to the same intelligence feed.

## Tech stack

| Layer | Technology |
|---|---|
| Backend | Python 3.12+ · FastAPI · SQLAlchemy 2 · Alembic · APScheduler |
| Database | SQLite (WAL + FTS5) — Postgres+PostGIS deferred |
| Real-time | SSE (event feed) + WebSocket (interactive, later phases) |
| Frontend | React 18 · TypeScript · Vite · Tailwind CSS 4 · Zustand · TanStack Query · MapLibre GL JS |
| Auth | fastapi-users (JWT) |
| Deployment | Docker Compose |

Full stack rationale: [`docs/architecture.md`](docs/architecture.md) and ADRs in [`docs/adr/`](docs/adr/).

## Quickstart (local dev)

### Prerequisites
- Python 3.12+ ([uv](https://docs.astral.sh/uv/) recommended)
- Node 20+

### Backend

```powershell
cd backend
Copy-Item .env.example .env        # adjust as needed
uv venv
uv pip install -e ".[dev]"
uv run alembic upgrade head        # or skip: tables auto-create in dev
uv run uvicorn app.main:app --reload
```

Backend runs at http://localhost:8000 — API docs at http://localhost:8000/docs

First superuser (see `backend/.env.example`): `admin@oraculis.app` / `oraculis-admin`

### Vision engine (Phase 2)

Download the YOLO11n ONNX model once (detection degrades gracefully without it — motion detection always works):

```powershell
cd backend
uv run python scripts/download_model.py     # ~10 MB into backend/models/
```

Hardware-free test bench (synthetic video camera):

```powershell
uv run python scripts/make_test_video.py    # writes data/test-video.mp4
# then add a camera in the UI: type "file", source "data/test-video.mp4"
```

Add your webcam (device index `0`), an authorized RTSP URL, or a video file on the **Cameras** page. Per camera: motion detection toggle, YOLO toggle + event classes, motion cooldown, target FPS, and privacy-mask rectangles (normalized 0–1, blacked out before any processing/storage).

### AI engine (Phase 3)

The platform upgrades itself when [Ollama](https://ollama.com) is running locally (port 11434). Recommended models:

```powershell
ollama pull llama3.2:1b      # chat / intent parsing / summaries / reports (~1.3 GB)
ollama pull nomic-embed-text # semantic search embeddings (~274 MB)
```

Without Ollama, everything still works via deterministic fallbacks (regex NL parsing, template summaries/reports, stats-based chat) — see [ADR-008](docs/adr/ADR-008-fallback-first-ai.md). Configure via `ORACULIS_OLLAMA_*` settings in `backend/.env.example`.

AI page: **Assistant** (context-grounded chat) · **Search** (NL → filters + full-text + semantic) · **Reports** (generate, view, export .md).

### Frontend

```powershell
cd frontend
npm install
npm run dev
```

Dashboard at http://localhost:5173 (Vite proxies `/api` and `/auth` to the backend).

### Quick smoke test

Force an immediate feed run instead of waiting for the scheduler:

```powershell
curl -X POST http://localhost:8000/api/v1/sources/usgs/run
curl http://localhost:8000/api/v1/events?limit=5
```

Live camera stream: `GET /api/v1/cameras/{id}/stream.mjpg` (annotated MJPEG, opens in a browser).

## Quickstart (Docker)

```powershell
docker compose up --build
```

- Dashboard: http://localhost:5173
- API: http://localhost:8000/docs

Optional profiles: `docker compose --profile ai up` (adds Ollama), `--profile postgres` (adds PostGIS).

## Project structure

```
ORACULIS/
├── backend/            FastAPI app (core, api, modules, workers, db, auth)
├── frontend/           React + Vite dashboard
├── docs/               architecture, feature tracker, roadmap, ADRs
├── infra/              MediaMTX + service configs (Phase 2+)
└── docker-compose.yml
```

Module layout mirrors the 12-module feature set — see [`docs/FEATURES.md`](docs/FEATURES.md).

## Adding a new public data feed

1. Create `backend/app/modules/feeds/<name>.py` — subclass `FeedCollector` (see `earthquakes.py`).
2. Register it in `backend/app/workers/scheduler.py`.
3. Add its source key to `backend/app/db/bootstrap.py`.

The bus → SSE → map/feed/alerts pipeline picks it up automatically.

## Security note (Phase 1)

Auth is wired (JWT login/register, superuser bootstrap), but most data endpoints are **open by default** during development. Endpoint protection and full RBAC hardening land in Phase 6 (Data Management & Security). Do not expose the dev server to the internet.

## License

MIT — see [LICENSE](LICENSE).
