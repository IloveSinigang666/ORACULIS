"""Simulation Engine API (Module 11 — features #143-#152)."""

import re

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import SessionDep
from app.core.time import iso_utc
from app.models.simulation import Scenario
from app.modules.simulation import runner
from app.modules.simulation.builtin import BUILTIN_SCENARIOS

router = APIRouter(prefix="/simulation", tags=["simulation"])


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "scenario"


async def seed_builtin_scenarios(session) -> None:
    """Idempotent seed of built-in scenarios."""
    for spec in BUILTIN_SCENARIOS:
        existing = (
            await session.execute(select(Scenario).where(Scenario.key == spec["key"]))
        ).scalar_one_or_none()
        if existing is None:
            session.add(Scenario(builtin=True, **spec))


class ScenarioCreate(BaseModel):
    name: str
    description: str | None = None
    duration_seconds: int = Field(60, ge=1, le=3600)
    steps: list[dict] = Field(..., min_length=1)


@router.get("/scenarios")
async def list_scenarios(session: SessionDep) -> list[dict]:
    rows = (await session.execute(select(Scenario).order_by(Scenario.builtin.desc(), Scenario.key))).scalars().all()
    running = runner.running_scenarios()
    return [
        {
            "id": str(s.id),
            "key": s.key,
            "name": s.name,
            "description": s.description,
            "builtin": s.builtin,
            "duration_seconds": s.duration_seconds(),
            "steps": len(s.steps()),
            "run_count": s.run_count,
            "last_run_at": iso_utc(s.last_run_at) if s.last_run_at else None,
            "running": s.key in running,
        }
        for s in rows
    ]


@router.post("/scenarios")
async def create_scenario(payload: ScenarioCreate, session: SessionDep) -> dict:
    key = _slugify(payload.name)
    existing = (
        await session.execute(select(Scenario).where(Scenario.key == key))
    ).scalar_one_or_none()
    if existing is not None:
        key = f"{key}-{__import__('uuid').uuid4().hex[:6]}"

    scenario = Scenario(
        key=key,
        name=payload.name,
        description=payload.description,
        builtin=False,
        script={"duration_seconds": payload.duration_seconds, "steps": payload.steps},
    )
    session.add(scenario)
    await session.commit()
    await session.refresh(scenario)
    return {"id": str(scenario.id), "key": scenario.key}


@router.delete("/scenarios/{key}")
async def delete_scenario(key: str, session: SessionDep) -> dict:
    scenario = (
        await session.execute(select(Scenario).where(Scenario.key == key))
    ).scalar_one_or_none()
    if scenario is None:
        raise HTTPException(status_code=404, detail="Scenario not found")
    if scenario.builtin:
        raise HTTPException(status_code=400, detail="Built-in scenarios cannot be deleted")
    await runner.stop(key)
    await session.delete(scenario)
    await session.commit()
    return {"deleted": True, "key": key}


@router.get("/scenarios/{key}/script")
async def get_script(key: str, session: SessionDep) -> dict:
    scenario = (
        await session.execute(select(Scenario).where(Scenario.key == key))
    ).scalar_one_or_none()
    if scenario is None:
        raise HTTPException(status_code=404, detail="Scenario not found")
    return {"key": scenario.key, "name": scenario.name, "script": scenario.script}


@router.post("/{key}/start")
async def start_scenario(key: str, session: SessionDep) -> dict:
    scenario = (
        await session.execute(select(Scenario).where(Scenario.key == key))
    ).scalar_one_or_none()
    if scenario is None:
        raise HTTPException(status_code=404, detail="Scenario not found")
    await runner.start(scenario)
    return {"running": True, "key": key, "duration_seconds": scenario.duration_seconds()}


@router.post("/{key}/stop")
async def stop_scenario(key: str) -> dict:
    stopped = await runner.stop(key)
    return {"running": False, "key": key, "was_running": stopped}


@router.get("/status")
async def status() -> dict:
    return {"running": runner.running_scenarios()}
