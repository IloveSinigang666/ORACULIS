# ORACULIS

**Live Visual Intelligence Platform**

Open-source intelligence dashboard combining live public camera streams, computer vision, geospatial data, and environmental feeds in one live map view.

## Features

- **Dashboard** — streaming event feed (SSE), MapLibre globe, feed health, alerts
- **Public feeds** — earthquakes (USGS), weather (Open-Meteo), flights (OpenSky), CVEs
- **World Cams** — live public agency HLS streams on a clustered globe; track any live cam into the vision pipeline
- **Cameras** — authorized live HLS/RTSP streams only: continuous MJPEG / WebRTC live view, motion detection, YOLO11 object detection, privacy masking, event recordings
- **Alerts** — alert inbox, ntfy/webhook notification channels, browser notifications, system health checks

## Tech stack

| Layer | Tech |
|---|---|
| Backend | Python 3.12+ · FastAPI · SQLAlchemy 2 · APScheduler |
| Database | SQLite (WAL + FTS5) |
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
- **MediaMTX streaming sidecar** (RTSP restream + WebRTC): `docker compose --profile streaming up`

## Docker

```powershell
docker compose up --build
```

Dashboard: http://localhost:5173 · API: http://localhost:8000/docs
Optional profiles: `--profile streaming` (MediaMTX), `--profile postgres` (PostGIS).

## Deployment

The frontend is a static Vite SPA — deploy it to Vercel. The backend is a long-running stateful service (scheduler, SSE/MJPEG streams, SQLite on disk, vision pipeline) and needs an always-on host such as Railway, Render, or Fly.io.

### Backend host

- Root directory `backend` (uses `backend/Dockerfile`, honors `$PORT`)
- Run a single replica; persistent volume at `/app/data` (SQLite DB, recordings)
- Environment variables:
  - `ORACULIS_SECRET_KEY` — long random string
  - `ORACULIS_ENVIRONMENT=production`
  - `ORACULIS_DATABASE_URL=sqlite+aiosqlite:////app/data/oraculis.db`
  - `ORACULIS_CORS_ORIGINS=["https://<your-app>.vercel.app"]`
  - `ORACULIS_FIRST_SUPERUSER_EMAIL` / `ORACULIS_FIRST_SUPERUSER_PASSWORD`
- Health check path: `/api/v1/health`

### Vercel frontend

- Root directory `frontend` (Vite preset, build `npm run build`, output `dist`)
- `VITE_API_BASE_URL=https://<your-backend-domain>` (build-time value — redeploy if changed; empty = same-origin `/api`)
- Add the Vercel origin to the backend's `ORACULIS_CORS_ORIGINS`

## Security

Change the default superuser credentials and `ORACULIS_SECRET_KEY` before exposing anything beyond localhost. Configured camera sources (RTSP/HLS URLs and credentials) are write-only: they are accepted on create/update but never returned by API read endpoints.

## License

MIT — see [LICENSE](LICENSE).
