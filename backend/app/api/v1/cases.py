"""Investigation workspace API (Module 9 — Phase 6)."""

import re
import uuid as uuid_module
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import SessionDep
from app.core.time import iso_utc
from app.models.cyber import Case, CaseEvent, CaseNote
from app.models.event import Event

router = APIRouter(prefix="/cases", tags=["cases"])


class CaseCreate(BaseModel):
    title: str
    description: str | None = None
    severity: str = "info"


class CaseNoteCreate(BaseModel):
    content: str
    author: str | None = None


class CaseEventCreate(BaseModel):
    event_id: UUID
    note: str | None = None


@router.get("")
async def list_cases(session: SessionDep) -> list[dict]:
    rows = (await session.execute(select(Case).order_by(Case.created_at.desc()))).scalars().all()
    return [
        {
            "id": str(c.id),
            "key": c.key,
            "title": c.title,
            "description": c.description,
            "status": c.status,
            "severity": c.severity,
            "created_by": c.created_by,
            "created_at": iso_utc(c.created_at),
        }
        for c in rows
    ]


@router.post("")
async def create_case(payload: CaseCreate, session: SessionDep) -> dict:
    key = re.sub(r"[^a-z0-9]+", "-", payload.title.lower()).strip("-")[:40] or "case"
    existing = (
        await session.execute(select(Case).where(Case.key == key))
    ).scalar_one_or_none()
    if existing is not None:
        key = f"{key}-{uuid_module.uuid4().hex[:6]}"
    case = Case(
        key=key,
        title=payload.title,
        description=payload.description,
        severity=payload.severity,
    )
    session.add(case)
    await session.commit()
    await session.refresh(case)
    return {"id": str(case.id), "key": case.key}


@router.get("/{case_id}")
async def get_case(case_id: UUID, session: SessionDep) -> dict:
    case = await session.get(Case, case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="Case not found")
    links = (
        await session.execute(select(CaseEvent).where(CaseEvent.case_id == case_id))
    ).scalars().all()
    notes = (
        await session.execute(select(CaseNote).where(CaseNote.case_id == case_id).order_by(CaseNote.created_at))
    ).scalars().all()
    events = []
    for link in links:
        event = await session.get(Event, link.event_id)
        if event is not None:
            events.append(
                {
                    "id": str(event.id),
                    "title": event.title,
                    "type": event.type,
                    "severity": event.severity,
                    "occurred_at": iso_utc(event.occurred_at),
                    "note": link.note,
                }
            )
    return {
        "id": str(case.id),
        "key": case.key,
        "title": case.title,
        "description": case.description,
        "status": case.status,
        "severity": case.severity,
        "created_at": iso_utc(case.created_at),
        "events": events,
        "notes": [
            {"author": n.author, "content": n.content, "created_at": iso_utc(n.created_at)}
            for n in notes
        ],
    }


@router.post("/{case_id}/events")
async def attach_event(case_id: UUID, payload: CaseEventCreate, session: SessionDep) -> dict:
    case = await session.get(Case, case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="Case not found")
    event = await session.get(Event, payload.event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")
    session.add(CaseEvent(case_id=case_id, event_id=payload.event_id, note=payload.note))
    await session.commit()
    return {"attached": True}


@router.post("/{case_id}/notes")
async def add_note(case_id: UUID, payload: CaseNoteCreate, session: SessionDep) -> dict:
    case = await session.get(Case, case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="Case not found")
    session.add(CaseNote(case_id=case_id, author=payload.author, content=payload.content))
    await session.commit()
    return {"added": True}


@router.post("/{case_id}/close")
async def close_case(case_id: UUID, session: SessionDep) -> dict:
    case = await session.get(Case, case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="Case not found")
    case.status = "closed"
    await session.commit()
    return {"status": "closed"}
