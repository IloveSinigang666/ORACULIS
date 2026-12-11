"""System Administration API (Module 12 — Phase 6).

CPU/RAM/disk/GPU stats (#153–#156), API metrics (#159), scheduler task
management (#162), modules (#160), plugins (#161), logs (#163), configuration
(#164), ONNX model registry (#165), and connectivity/offline status (#166).
"""

from __future__ import annotations

import asyncio
import hashlib
import socket
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import psutil
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select

from app.api.deps import SessionDep
from app.auth.rbac import require_admin
from app.core.config import settings
from app.core.logging import recent_logs
from app.core.metrics import metrics
from app.core.time import iso_utc, utcnow
from app.models.cyber import AuditLog
from app.models.source import Source
from app.modules import backup as backup_module
from app.plugins import discover_plugins
from app.workers.scheduler import get_collectors, get_scheduler

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])

_process = psutil.Process()
_MODEL_DIR = Path(__file__).resolve().parents[3] / "models"


def _gpu_stats() -> dict | None:
    """Optional NVIDIA telemetry via nvidia-smi (#154). Never fails."""
    try:
        result = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        if result.returncode != 0 or not result.stdout.strip():
            return None
        line = result.stdout.strip().splitlines()[0]
        name, util, used, total, temp = [part.strip() for part in line.split(",")]
        return {
            "name": name,
            "utilization_percent": float(util),
            "memory_used_mb": float(used),
            "memory_total_mb": float(total),
            "temperature_c": float(temp),
        }
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


@router.get("/system")
async def system_stats() -> dict:
    """CPU/RAM/disk + process stats (#153, #155, #156), GPU if present (#154)."""
    cpu_percent = psutil.cpu_percent(interval=0.2)
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage(".")
    proc = psutil.Process()
    return {
        "cpu_percent": cpu_percent,
        "cpu_cores": psutil.cpu_count(),
        "memory_percent": mem.percent,
        "memory_used_gb": round(mem.used / 1e9, 2),
        "memory_total_gb": round(mem.total / 1e9, 2),
        "disk_percent": disk.percent,
        "disk_free_gb": round(disk.free / 1e9, 2),
        "process": {
            "cpu_percent": proc.cpu_percent(),
            "rss_mb": round(proc.memory_info().rss / 1e6, 1),
            "threads": proc.num_threads(),
        },
        "gpu": await asyncio.to_thread(_gpu_stats),
        "checked_at": iso_utc(utcnow()),
    }


@router.get("/metrics")
async def request_metrics() -> dict:
    """API request monitoring (#159): totals, status classes, slowest paths."""
    return metrics.snapshot()


@router.get("/ai-perf")
async def ai_perf() -> dict:
    """Detector inference performance (#157)."""
    try:
        from app.modules.vision.detector import YoloDetector

        return YoloDetector.instance().stats()
    except Exception:  # noqa: BLE001
        return {"available": False}


# ------------------------------------------------------------------ audit


@router.get("/audit")
async def audit_log(session: SessionDep, limit: int = 100) -> list[dict]:
    rows = (
        await session.execute(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(min(limit, 500)))
    ).scalars().all()
    return [
        {
            "id": str(r.id),
            "method": r.method,
            "path": r.path,
            "status_code": r.status_code,
            "user_email": r.user_email,
            "ip": r.ip,
            "created_at": iso_utc(r.created_at),
        }
        for r in rows
    ]


@router.get("/audit/count")
async def audit_count(session: SessionDep) -> dict:
    total = (await session.execute(select(func.count()).select_from(AuditLog))).scalar_one()
    return {"total": total}


# ------------------------------------------------------- background tasks


@router.get("/jobs")
async def list_jobs() -> list[dict]:
    """Scheduled background tasks (#162)."""
    scheduler = get_scheduler()
    if scheduler is None:
        return []
    jobs = []
    for job in scheduler.get_jobs():
        next_run = getattr(job, "next_run_time", None)
        jobs.append(
            {
                "id": job.id,
                "name": job.name,
                "trigger": str(job.trigger),
                "next_run_at": iso_utc(next_run) if next_run else None,
                "pending": next_run is None,
            }
        )
    return sorted(jobs, key=lambda item: item["id"])


@router.post("/jobs/{job_id}/run")
async def run_job_now(job_id: str) -> dict:
    scheduler = get_scheduler()
    if scheduler is None:
        raise HTTPException(status_code=409, detail="Scheduler is disabled")
    job = scheduler.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Unknown job '{job_id}'")
    try:
        result = job.func()
        if asyncio.iscoroutine(result):
            asyncio.create_task(result)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"Job trigger failed: {exc}") from exc
    return {"triggered": True, "id": job_id}


# --------------------------------------------------- modules and plugins


@router.get("/modules")
async def list_modules(session: SessionDep) -> list[dict]:
    """Module management view (#160): registry + feed enablement."""
    sources = {
        source.key: source.enabled
        for source in (await session.execute(select(Source))).scalars().all()
    }
    modules = [
        {"key": "feeds", "name": "Public data feeds", "phase": 1, "enabled": any(sources.values()) if sources else True},
        {"key": "cameras", "name": "Cameras & vision", "phase": 2, "enabled": True},
        {"key": "ai", "name": "AI intelligence engine", "phase": 3, "enabled": True},
        {"key": "geoint", "name": "GEOINT / offline maps", "phase": 4, "enabled": True},
        {"key": "simulation", "name": "Simulation engine", "phase": 4, "enabled": True},
        {"key": "cyber", "name": "Cyber intelligence", "phase": 5, "enabled": True},
        {"key": "worldcams", "name": "World camera catalog", "phase": 4, "enabled": bool(settings.windy_api_key)},
        {"key": "notify", "name": "Notifications (ntfy/webhook)", "phase": 6, "enabled": True},
        {"key": "cases", "name": "Investigation workspace", "phase": 6, "enabled": True},
    ]
    for module in modules:
        if module["key"] == "feeds":
            module["sources"] = sources
        if module["key"] == "feeds":
            module["collectors"] = sorted(get_collectors().keys())
    return modules


@router.get("/plugins")
async def list_plugins() -> list[dict]:
    """Discovered plugin manifests (#161) — discovery does not execute code."""
    return discover_plugins()


# ----------------------------------------------------- logs and config


@router.get("/logs")
async def system_logs(limit: int = Query(200, ge=1, le=1000), level: str = Query("INFO")) -> dict:
    """Recent structured log lines (#163)."""
    lines = recent_logs(limit=limit, minimum_level=level)
    return {"level": level.upper(), "count": len(lines), "lines": lines}


_SECRET_HINTS = ("secret", "password", "token", "_key", "apikey")


@router.get("/config")
async def configuration() -> dict:
    """Safe configuration view (#164) — secrets are redacted."""
    values: dict = {}
    for key, value in settings.model_dump().items():
        if any(hint in key.lower() for hint in _SECRET_HINTS):
            values[key] = "***redacted***" if value else ""
        else:
            values[key] = value
    return {
        "environment": settings.environment,
        "version": settings.version,
        "values": values,
        "database": settings.database_url.rsplit("/", 1)[-1],
    }


# ------------------------------------------------------- models/offline


@router.get("/models")
async def model_registry() -> list[dict]:
    """ONNX model registry (#165): files, sizes, hashes, load state."""

    def _scan() -> list[dict]:
        loaded_name = None
        try:
            from app.modules.vision.detector import YoloDetector

            instance = YoloDetector.instance()
            if instance.available:
                loaded_name = instance.model_path.name
        except Exception:  # noqa: BLE001
            pass

        models = []
        if not _MODEL_DIR.exists():
            return models
        for path in sorted(_MODEL_DIR.glob("*.onnx")):
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            models.append(
                {
                    "name": path.name,
                    "size_mb": round(path.stat().st_size / 1e6, 2),
                    "sha256": digest,
                    "loaded": path.name == loaded_name,
                    "modified_at": iso_utc(
                        datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
                    ),
                }
            )
        return models

    return await asyncio.to_thread(_scan)


@router.get("/connectivity")
async def connectivity() -> dict:
    """Offline-operation status (#166): internet reachability + cache state."""

    def _probe() -> bool:
        for host, port in (("1.1.1.1", 53), ("8.8.8.8", 53)):
            try:
                with socket.create_connection((host, port), timeout=1.5):
                    return True
            except OSError:
                continue
        return False

    internet = await asyncio.to_thread(_probe)
    from app.api.v1.geo import _tile_cache_stats

    tiles = await asyncio.to_thread(_tile_cache_stats)
    return {
        "internet": internet,
        "mode": "online" if internet else "offline",
        "tile_cache": tiles,
        "checked_at": iso_utc(utcnow()),
    }


# --------------------------------------------------- backups (#132)


@router.get("/backups")
async def list_backups() -> list[dict]:
    return await asyncio.to_thread(backup_module.list_backups)


@router.post("/backups", status_code=201)
async def create_backup() -> dict:
    try:
        return await asyncio.to_thread(backup_module.create_backup)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/backups/{name}/download")
async def download_backup(name: str) -> Response:
    try:
        path = await asyncio.to_thread(backup_module.resolve_backup, name)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="Backup not found") from exc
    return Response(
        content=await asyncio.to_thread(path.read_bytes),
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{path.name}"'},
    )


@router.delete("/backups/{name}")
async def delete_backup(name: str) -> dict:
    removed = await asyncio.to_thread(backup_module.delete_backup, name)
    if not removed:
        raise HTTPException(status_code=404, detail="Backup not found")
    return {"deleted": True, "name": name}


# ------------------------------------- data deletion / retention (#133, #141)


class PurgeRequest(BaseModel):
    scope: str = Field(pattern="^(events|alerts|audit|cases|all)$")
    older_than_days: int = Field(0, ge=0, le=3650)
    confirm: bool = False


@router.get("/data")
async def data_summary(session: SessionDep) -> dict:
    """Row counts + retention window for the data-management view."""
    from app.models.alert import Alert
    from app.models.cyber import Case
    from app.models.event import Event

    async def count(model) -> int:
        return (await session.execute(select(func.count()).select_from(model))).scalar_one()

    return {
        "retention_days": settings.retention_days,
        "counts": {
            "events": await count(Event),
            "alerts": await count(Alert),
            "audit": await count(AuditLog),
            "cases": await count(Case),
        },
        "backup_dir": settings.backup_dir,
    }


@router.post("/data/purge")
async def purge_data(payload: PurgeRequest, session: SessionDep) -> dict:
    """Delete data by scope, optionally older than a cutoff (#141).

    Requires ``confirm: true`` — this is destructive and irreversible.
    """
    from datetime import timedelta

    from app.models.alert import Alert
    from app.models.cyber import Case
    from app.models.event import Event

    if not payload.confirm:
        raise HTTPException(status_code=422, detail="Set confirm=true to purge data")

    cutoff = utcnow() - timedelta(days=payload.older_than_days) if payload.older_than_days else None
    deleted: dict[str, int] = {}

    async def purge(label: str, model, column) -> None:
        statement = delete(model)
        if cutoff is not None:
            statement = statement.where(column < cutoff)
        result = await session.execute(statement)
        deleted[label] = result.rowcount or 0

    if payload.scope in ("events", "all"):
        await purge("events", Event, Event.occurred_at)
    if payload.scope in ("alerts", "all"):
        await purge("alerts", Alert, Alert.created_at)
    if payload.scope in ("audit", "all"):
        await purge("audit", AuditLog, AuditLog.created_at)
    if payload.scope in ("cases", "all"):
        await purge("cases", Case, Case.created_at)
    await session.commit()
    return {"purged": deleted, "older_than_days": payload.older_than_days, "scope": payload.scope}
