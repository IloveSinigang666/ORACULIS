"""System Administration API (Module 12 — Phase 6): CPU/RAM/disk stats (#153,#155,#156),
audit log (#137)."""

import psutil
from fastapi import APIRouter
from sqlalchemy import func, select

from app.api.deps import SessionDep
from app.core.time import iso_utc
from app.models.cyber import AuditLog

router = APIRouter(prefix="/admin", tags=["admin"])

_process = psutil.Process()


@router.get("/system")
async def system_stats() -> dict:
    """CPU/RAM/disk + process stats (#153, #155, #156). GPU via optional later."""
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
    }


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
