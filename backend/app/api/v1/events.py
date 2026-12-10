"""Event queries + the live SSE intelligence stream (feature #3)."""

import asyncio
import json
import logging

from fastapi import APIRouter, Query, Request
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel
from sqlalchemy import func, select

from app.api.deps import SessionDep
from app.core.constants import SEVERITIES
from app.core.event_bus import bus
from app.core.time import iso_utc, parse_iso, utcnow
from app.models.event import Event
from app.modules.feeds.base import event_payload
from app.schemas.event import EventList, EventOut

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/events", tags=["events"])

STREAM_KEEPALIVE_SECONDS = 15
STREAM_HISTORY = 50


class FeedbackRequest(BaseModel):
    useful: bool
    note: str | None = None


def _apply_filters(
    stmt,
    event_type: str | None,
    severity: str | None,
    since: str | None,
    bbox: str | None,
    until: str | None = None,
):
    if event_type:
        types = [t.strip() for t in event_type.split(",") if t.strip()]
        stmt = stmt.where(Event.type.in_(types))
    if severity:
        sevs = [s.strip() for s in severity.split(",") if s.strip() in SEVERITIES]
        if sevs:
            stmt = stmt.where(Event.severity.in_(sevs))
    if since:
        stmt = stmt.where(Event.occurred_at >= parse_iso(since))
    if until:
        stmt = stmt.where(Event.occurred_at <= parse_iso(until))
    if bbox:
        try:
            lamin, lomin, lamax, lomax = (float(v) for v in bbox.split(","))
        except ValueError as exc:
            from fastapi import HTTPException

            raise HTTPException(status_code=400, detail="bbox must be 'minLat,minLon,maxLat,maxLon'") from exc
        stmt = stmt.where(Event.lat.between(lamin, lamax), Event.lon.between(lomin, lomax))
    return stmt


@router.get("", response_model=EventList)
async def list_events(
    session: SessionDep,
    type: str | None = Query(None, description="Comma-separated event types"),
    severity: str | None = Query(None, description="Comma-separated severities"),
    since: str | None = Query(None, description="ISO-8601 timestamp"),
    until: str | None = Query(None, description="ISO-8601 timestamp (historical time window)"),
    bbox: str | None = Query(None, description="minLat,minLon,maxLat,maxLon"),
    limit: int = Query(200, ge=1, le=1000),
    offset: int = Query(0, ge=0),
) -> EventList:
    base = _apply_filters(select(Event), type, severity, since, bbox, until)

    total = (
        await session.execute(select(func.count()).select_from(base.subquery()))
    ).scalar_one()

    rows = (
        await session.execute(base.order_by(Event.occurred_at.desc()).offset(offset).limit(limit))
    ).scalars().all()

    return EventList(total=total, items=[EventOut.model_validate(e) for e in rows])


@router.get("/stream")
async def stream_events(request: Request, session: SessionDep) -> StreamingResponse:
    """Live intelligence stream.

    Sends an `snapshot` event with recent history, then an `intelligence`
    event per published event/alert. Keepalive comments every 15s.
    """
    queue = bus.subscribe()

    # Snapshot: recent events in chronological order.
    rows = (
        await session.execute(
            select(Event).order_by(Event.occurred_at.desc()).limit(STREAM_HISTORY)
        )
    ).scalars().all()
    snapshot = [event_payload(e) for e in reversed(rows)]

    async def generator():
        try:
            yield f"event: snapshot\ndata: {json.dumps({'kind': 'snapshot', 'data': snapshot}, default=str)}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    payload = await asyncio.wait_for(queue.get(), timeout=STREAM_KEEPALIVE_SECONDS)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                yield f"event: intelligence\ndata: {json.dumps(payload, default=str)}\n\n"
        finally:
            bus.unsubscribe(queue)

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/export")
async def export_events(
    session: SessionDep,
    format: str = Query("json", pattern="^(json|csv)$"),
    type: str | None = Query(None),
    since_hours: int = Query(24, ge=1, le=720),
) -> Response:
    """JSON/CSV export of events (#134 partial). Must stay above /{event_id}."""
    import csv
    import io
    from datetime import timedelta

    since = utcnow() - timedelta(hours=since_hours)
    stmt = select(Event).where(Event.occurred_at >= since)
    if type:
        stmt = stmt.where(Event.type.in_([t.strip() for t in type.split(",")]))
    rows = (
        await session.execute(stmt.order_by(Event.occurred_at.desc()).limit(5000))
    ).scalars().all()

    if format == "csv":
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(["id", "type", "severity", "title", "description", "lat", "lon", "occurred_at", "source_key", "simulated"])
        for e in rows:
            writer.writerow([
                str(e.id), e.type, e.severity, e.title, (e.description or "")[:200],
                e.lat, e.lon, iso_utc(e.occurred_at), e.source_key, e.simulated,
            ])
        return Response(
            content=buffer.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="events-{since_hours}h.csv"'},
        )

    from app.schemas.event import EventOut

    payload = {
        "exported_at": iso_utc(utcnow()),
        "count": len(rows),
        "items": [EventOut.model_validate(e).model_dump(mode="json") for e in rows],
    }
    return Response(
        content=json.dumps(payload, indent=1),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="events-{since_hours}h.json"'},
    )


@router.get("/{event_id}", response_model=EventOut)
async def get_event(event_id: str, session: SessionDep) -> EventOut:
    from uuid import UUID

    from fastapi import HTTPException

    try:
        event_uuid = UUID(event_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid event id") from exc

    event = (
        await session.execute(select(Event).where(Event.id == event_uuid))
    ).scalar_one_or_none()
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")
    return EventOut.model_validate(event)


@router.post("/{event_id}/feedback")
async def event_feedback(event_id: str, payload: FeedbackRequest, session: SessionDep) -> dict:
    """Analyst feedback for false-positive evaluation (feature #80)."""
    import uuid as uuid_module

    from fastapi import HTTPException

    from app.models.report import EventFeedback

    try:
        event_uuid = uuid_module.UUID(event_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid event id") from exc

    event = (
        await session.execute(select(Event).where(Event.id == event_uuid))
    ).scalar_one_or_none()
    if event is None:
        raise HTTPException(status_code=404, detail="Event not found")

    feedback = EventFeedback(event_id=event_uuid, useful=payload.useful, note=payload.note)
    session.add(feedback)
    await session.commit()
    return {"event_id": event_id, "useful": payload.useful}
