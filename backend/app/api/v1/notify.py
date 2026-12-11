"""Notification channel API (#111 ntfy, #112 webhooks)."""

from __future__ import annotations

import re
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api.deps import SessionDep
from app.core.time import iso_utc, utcnow
from app.models.notify import NotificationChannel, NotificationDelivery
from app.modules.notify import dispatch

router = APIRouter(prefix="/notify", tags=["notify"])


class ChannelCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: str = Field(pattern="^(ntfy|webhook)$")
    target: str = Field(min_length=1, max_length=500)
    secret: str | None = None
    min_severity: int = Field(0, ge=0, le=4)
    enabled: bool = True


class ChannelUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    target: str | None = Field(None, min_length=1, max_length=500)
    secret: str | None = None
    min_severity: int | None = Field(None, ge=0, le=4)
    enabled: bool | None = None


def _channel_dict(channel: NotificationChannel) -> dict:
    return {
        "id": str(channel.id),
        "key": channel.key,
        "name": channel.name,
        "kind": channel.kind,
        "target": channel.target,
        "has_secret": bool(channel.secret),
        "min_severity": channel.min_severity,
        "enabled": channel.enabled,
        "delivery_count": channel.delivery_count,
        "failure_count": channel.failure_count,
        "last_success_at": iso_utc(channel.last_success_at) if channel.last_success_at else None,
        "last_error": channel.last_error,
        "created_at": iso_utc(channel.created_at),
    }


@router.get("/channels")
async def list_channels(session: SessionDep) -> list[dict]:
    rows = (
        (await session.execute(select(NotificationChannel).order_by(NotificationChannel.created_at)))
        .scalars()
        .all()
    )
    return [_channel_dict(channel) for channel in rows]


@router.post("/channels", status_code=201)
async def create_channel(payload: ChannelCreate, session: SessionDep) -> dict:
    target = payload.target.strip()
    if payload.kind == "webhook" and not re.match(r"^https?://", target):
        raise HTTPException(status_code=422, detail="Webhook targets must be http(s) URLs")

    key = re.sub(r"[^a-z0-9]+", "-", payload.name.lower()).strip("-")[:48] or "channel"
    existing = (
        await session.execute(select(NotificationChannel).where(NotificationChannel.key == key))
    ).scalar_one_or_none()
    if existing is not None:
        key = f"{key}-{__import__('uuid').uuid4().hex[:6]}"

    channel = NotificationChannel(
        key=key,
        name=payload.name.strip(),
        kind=payload.kind,
        target=target,
        secret=payload.secret or None,
        min_severity=payload.min_severity,
        enabled=payload.enabled,
    )
    session.add(channel)
    await session.commit()
    await session.refresh(channel)
    return _channel_dict(channel)


@router.patch("/channels/{channel_id}")
async def update_channel(channel_id: UUID, payload: ChannelUpdate, session: SessionDep) -> dict:
    channel = await session.get(NotificationChannel, channel_id)
    if channel is None:
        raise HTTPException(status_code=404, detail="Channel not found")
    data = payload.model_dump(exclude_unset=True)
    if "target" in data and channel.kind == "webhook" and not re.match(r"^https?://", data["target"]):
        raise HTTPException(status_code=422, detail="Webhook targets must be http(s) URLs")
    if "secret" in data and data["secret"] == "":
        data["secret"] = None
    for field, value in data.items():
        setattr(channel, field, value)
    await session.commit()
    return _channel_dict(channel)


@router.delete("/channels/{channel_id}")
async def delete_channel(channel_id: UUID, session: SessionDep) -> dict:
    channel = await session.get(NotificationChannel, channel_id)
    if channel is None:
        raise HTTPException(status_code=404, detail="Channel not found")
    await session.delete(channel)
    await session.commit()
    return {"deleted": True, "id": str(channel_id)}


@router.post("/channels/{channel_id}/test")
async def test_channel(channel_id: UUID, session: SessionDep) -> dict:
    channel = await session.get(NotificationChannel, channel_id)
    if channel is None:
        raise HTTPException(status_code=404, detail="Channel not found")
    alert = {
        "severity": "minor",
        "message": "ORACULIS test notification — channel is configured correctly.",
        "created_at": iso_utc(utcnow()),
    }
    ok, detail = await dispatch._deliver(channel, alert)
    session.add(
        NotificationDelivery(
            channel_id=channel.id,
            status="sent" if ok else "failed",
            detail=f"test: {detail}",
        )
    )
    if ok:
        channel.delivery_count = (channel.delivery_count or 0) + 1
        channel.last_success_at = utcnow()
        channel.last_error = None
    else:
        channel.failure_count = (channel.failure_count or 0) + 1
        channel.last_error = detail
    await session.commit()
    return {"delivered": ok, "detail": detail}


@router.get("/deliveries")
async def list_deliveries(session: SessionDep, limit: int = Query(50, ge=1, le=500)) -> list[dict]:
    rows = (
        (
            await session.execute(
                select(NotificationDelivery, NotificationChannel.name)
                .join(NotificationChannel, NotificationDelivery.channel_id == NotificationChannel.id)
                .order_by(NotificationDelivery.created_at.desc())
                .limit(limit)
            )
        )
        .all()
    )
    return [
        {
            "id": str(delivery.id),
            "channel": name,
            "status": delivery.status,
            "attempts": delivery.attempts,
            "detail": delivery.detail,
            "alert_id": str(delivery.alert_id) if delivery.alert_id else None,
            "created_at": iso_utc(delivery.created_at),
        }
        for delivery, name in rows
    ]


@router.get("/stats")
async def notify_stats(session: SessionDep) -> dict:
    channels = (
        await session.execute(select(func.count()).select_from(NotificationChannel))
    ).scalar_one()
    enabled = (
        await session.execute(
            select(func.count())
            .select_from(NotificationChannel)
            .where(NotificationChannel.enabled.is_(True))
        )
    ).scalar_one()
    sent = (
        await session.execute(
            select(func.count())
            .select_from(NotificationDelivery)
            .where(NotificationDelivery.status == "sent")
        )
    ).scalar_one()
    failed = (
        await session.execute(
            select(func.count())
            .select_from(NotificationDelivery)
            .where(NotificationDelivery.status == "failed")
        )
    ).scalar_one()
    return {"channels": channels, "enabled": enabled, "sent": sent, "failed": failed}
