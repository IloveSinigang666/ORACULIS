# ORACULIS

**AI-Powered Visual & Geospatial Intelligence Platform**

Open-source intelligence dashboard combining computer vision, geospatial data, environmental feeds, cybersecurity monitoring, and local AI in one live map view.

## Features

- **Live dashboard** — streaming event feed (SSE), MapLibre map, feed health, alerts
- **Public feeds** — earthquakes (USGS), weather (Open-Meteo), flights (OpenSky), CVEs
- **Cameras** — webcam / RTSP / file / public camera sources, MJPEG live view, motion detection, YOLO11 object detection, privacy masking, recording
- **World Cams** — ~67k public webcams on a clustered globe; track any cam into the vision pipeline
- **GEOINT** — GeoJSON import/export, measurements, offline tile cache + offline basemap
- **Cyber intelligence** — authorized-asset monitoring, CVE feed
- **Investigation workspace** — cases, evidence with SHA-256 integrity, notes, timeline, graphs, exports (JSON/CSV/MD/PDF)
- **AI engine** — local LLM via Ollama (optional, works with fallbacks): assistant, natural-language + semantic search, summaries, reports, anomaly/correlation analysis
- **Ops** — alert rules, ntfy/webhook notifications, health checks, RBAC/audit, backups, admin metrics/logs

## Tech stack

| Layer | Tech |
|---|---|
| Backend | Python 3.12+ · FastAPI · SQLAlchemy 2 · APScheduler |
| Database | SQLite (WAL + FTS5 + sqlite-vec) |
| Frontend | React 18 · TypeScript · Vite · Tailwind CSS 4 · MapLibre GL JS · TanStack Query · Zustand |
| Realtime | SSE (event feed) |
| Deployment | Docker Compose · Vercel (frontend) |

Docs: [`docs/architecture.md`](docs/architecture.md) · [`docs/FEATURES.md`](docs/FEATURES.md) · [`docs/roadmap.md`](docs/roadmap.md) · [`docs/adr/`](docs/adr/)

## Quickstart

Prerequisites: Python 3.12+ ([uv](https://docs.astral.sh/uv/) recommended), Node 20+.

### Backend

```powershell
cd backend
Copy-Item .env.example .env
uv venv
uv pip install -e ".[dev]"
uv run uvicorn app.main:app --reload
```

API: http://localhost:8000 — docs: http://localhost:8000/docs
Default superuser (from `backend/.env.example`): `admin@oraculis.app` / `oraculis-admin`

### Frontend

```powershell
cd frontend
npm install
npm run dev
```

Dashboard: http://localhost:5173

### Optional add-ons

- **YOLO object detection** (~10 MB model): `cd backend && uv run python scripts/download_model.py` — without it, motion detection still works
- **Local AI**: run [Ollama](https://ollama.com), then `ollama pull llama3.2:1b` and `ollama pull nomic-embed-text`
- **World Cams catalog**: set `ORACULIS_WINDY_API_KEY` in `backend/.env` (free key from [api.windy.com](https://api.windy.com/))

## Docker

```powershell
docker compose up --build
```

Dashboard: http://localhost:5173 · API: http://localhost:8000/docs
Optional profiles: `--profile ai` (Ollama), `--profile postgres` (PostGIS).

## Deployment

The frontend is a static Vite SPA — deploy it to Vercel. The backend is a long-running stateful service (scheduler, SSE/MJPEG streams, SQLite on disk, vision pipeline) and needs an always-on host such as Railway, Render, or Fly.io.

### Backend host

- Root directory `backend` (uses `backend/Dockerfile`, honors `$PORT`)
- Persistent volume at `/app/data` (DB, backups, evidence, recordings, snapshots, tiles)
- Environment variables:
  - `ORACULIS_SECRET_KEY` — long random string
  - `ORACULIS_ENVIRONMENT=production`
  - `ORACULIS_DATABASE_URL=sqlite+aiosqlite:////app/data/oraculis.db`
  - `ORACULIS_CORS_ORIGINS=["https://<your-app>.vercel.app"]`
  - `ORACULIS_FIRST_SUPERUSER_EMAIL` / `ORACULIS_FIRST_SUPERUSER_PASSWORD`
  - Keep `ORACULIS_RBAC_ENABLED=false` (no login UI yet)
- Health check path: `/api/v1/health` · run a single replica

### Vercel frontend

- Root directory `frontend` (Vite preset, build `npm run build`, output `dist`)
- `VITE_API_BASE_URL=https://<your-backend-domain>` (build-time value — redeploy if changed; empty = same-origin `/api`)
- Add the Vercel origin to the backend's `ORACULIS_CORS_ORIGINS`

## Security

Change the default superuser credentials and `ORACULIS_SECRET_KEY` before exposing anything beyond localhost.

## License

MIT — see [LICENSE](LICENSE).
