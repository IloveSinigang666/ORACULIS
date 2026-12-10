"""Cyber Intelligence API (Module 7 — Phase 5)."""

import logging
import re
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import SessionDep
from app.core.time import iso_utc
from app.models.cyber import CyberAsset
from app.modules.cyber import monitor

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/cyber", tags=["cyber"])


class AssetCreate(BaseModel):
    name: str
    host: str
    ports: list[int] = Field(default_factory=lambda: [80])
    criticality: str = "normal"
    enabled: bool = True

    def validated_ports(self) -> list[int]:
        return [int(p) for p in self.ports if 1 <= int(p) <= 65535]


@router.get("/assets")
async def list_assets(session: SessionDep) -> list[dict]:
    rows = (
        await session.execute(select(CyberAsset).order_by(CyberAsset.key))
    ).scalars().all()
    return [
        {
            "id": str(a.id),
            "key": a.key,
            "name": a.name,
            "host": a.host,
            "ports": a.ports,
            "enabled": a.enabled,
            "status": a.status,
            "latency_ms": a.latency_ms,
            "criticality": a.criticality,
            "last_checked_at": iso_utc(a.last_checked_at) if a.last_checked_at else None,
            "last_error": a.last_error,
        }
        for a in rows
    ]


@router.post("/assets")
async def create_asset(payload: AssetCreate, session: SessionDep) -> dict:
    key = re.sub(r"[^a-z0-9]+", "-", payload.name.lower()).strip("-") or "asset"
    existing = (
        await session.execute(select(CyberAsset).where(CyberAsset.key == key))
    ).scalar_one_or_none()
    if existing is not None:
        key = f"{key}-{__import__('uuid').uuid4().hex[:6]}"

    asset = CyberAsset(
        key=key,
        name=payload.name,
        host=payload.host,
        ports=payload.validated_ports(),
        criticality=payload.criticality if payload.criticality in ("normal", "critical") else "normal",
        enabled=payload.enabled,
    )
    session.add(asset)
    await session.commit()
    await session.refresh(asset)
    return {"id": str(asset.id), "key": asset.key}


@router.delete("/assets/{asset_id}")
async def delete_asset(asset_id: UUID, session: SessionDep) -> dict:
    asset = await session.get(CyberAsset, asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="Asset not found")
    await session.delete(asset)
    await session.commit()
    return {"deleted": True}


@router.post("/monitor/run")
async def run_monitor_now() -> dict:
    """Trigger an immediate monitoring pass."""
    transitions = await monitor.run_monitor_cycle()
    return {"transitions": transitions}


@router.get("/topology")
async def topology(session: SessionDep) -> dict:
    """Network topology data (#86): assets + monitored services as a graph."""
    rows = (
        await session.execute(select(CyberAsset).where(CyberAsset.enabled.is_(True)))
    ).scalars().all()
    nodes = [
        {
            "id": f"asset:{a.key}",
            "label": a.name,
            "kind": "asset",
            "status": a.status,
            "criticality": a.criticality,
        }
        for a in rows
    ]
    edges = []
    for a in rows:
        for port in a.ports or []:
            nodes.append(
                {
                    "id": f"service:{a.key}:{port}",
                    "label": f"{a.host}:{port}",
                    "kind": "service",
                    "status": a.status,
                }
            )
            edges.append({"from": f"asset:{a.key}", "to": f"service:{a.key}:{port}"})
    return {"nodes": nodes, "edges": edges}
