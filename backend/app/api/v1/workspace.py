"""Investigation helpers: event bookmarks (#119) + correlation graphs (#115)."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import SessionDep
from app.core.time import iso_utc, utcnow
from app.models.event import Event
from app.models.workspace import Bookmark

router = APIRouter(tags=["workspace"])


class BookmarkCreate(BaseModel):
    note: str | None = None


async def _bookmark_dict(session, bookmark: Bookmark) -> dict:
    event = await session.get(Event, bookmark.event_id)
    return {
        "id": str(bookmark.id),
        "event_id": str(bookmark.event_id),
        "note": bookmark.note,
        "created_at": iso_utc(bookmark.created_at),
        "event": {
            "title": event.title if event else "(deleted event)",
            "type": event.type if event else "unknown",
            "severity": event.severity if event else "info",
            "occurred_at": iso_utc(event.occurred_at) if event else None,
            "lat": event.lat if event else None,
            "lon": event.lon if event else None,
        },
    }


@router.get("/bookmarks")
async def list_bookmarks(session: SessionDep) -> list[dict]:
    rows = (
        await session.execute(select(Bookmark).order_by(Bookmark.created_at.desc()))
    ).scalars().all()
    return [await _bookmark_dict(session, bookmark) for bookmark in rows]


@router.post("/bookmarks/{event_id}")
async def bookmark_event(event_id: UUID, payload: BookmarkCreate, session: SessionDep) -> dict:
    event = await session.get(Event, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")
    bookmark = (
        await session.execute(select(Bookmark).where(Bookmark.event_id == event_id))
    ).scalar_one_or_none()
    if bookmark is None:
        bookmark = Bookmark(event_id=event_id, note=payload.note)
        session.add(bookmark)
    else:
        bookmark.note = payload.note
    await session.commit()
    await session.refresh(bookmark)
    return await _bookmark_dict(session, bookmark)


@router.delete("/bookmarks/{event_id}")
async def remove_bookmark(event_id: UUID, session: SessionDep) -> dict:
    bookmark = (
        await session.execute(select(Bookmark).where(Bookmark.event_id == event_id))
    ).scalar_one_or_none()
    if bookmark is None:
        raise HTTPException(status_code=404, detail="Bookmark not found")
    await session.delete(bookmark)
    await session.commit()
    return {"deleted": True, "event_id": str(event_id)}


@router.get("/graph/overview")
async def graph_overview(session: SessionDep) -> dict:
    """Cross-source correlation graph (#115) built from the live correlator."""
    from app.modules.ai.correlation import find_correlations

    groups = await find_correlations()
    all_ids: list[UUID] = []
    for group in groups:
        for event_id in group["event_ids"]:
            try:
                all_ids.append(UUID(event_id))
            except ValueError:
                continue
    events = {}
    if all_ids:
        rows = (
            await session.execute(select(Event).where(Event.id.in_(all_ids)))
        ).scalars().all()
        events = {str(event.id): event for event in rows}

    graph_groups = []
    for index, group in enumerate(groups):
        center = f"group:{index}"
        nodes = [
            {
                "id": center,
                "label": f"{len(group['event_ids'])} correlated events",
                "kind": "group",
                "severity": "moderate",
                "lat": group.get("lat"),
                "lon": group.get("lon"),
            }
        ]
        edges = []
        for event_id in group["event_ids"]:
            event = events.get(event_id)
            if event is None:
                continue
            node_id = f"event:{event_id}"
            nodes.append(
                {
                    "id": node_id,
                    "label": event.title,
                    "kind": "event",
                    "severity": event.severity,
                    "type": event.type,
                    "source_key": event.source_key,
                }
            )
            edges.append({"from": center, "to": node_id, "kind": "correlated"})
        graph_groups.append(
            {
                "id": center,
                "types": group["types"],
                "sources": group["sources"],
                "nodes": nodes,
                "edges": edges,
            }
        )
    return {"groups": graph_groups, "generated_at": iso_utc(utcnow())}
