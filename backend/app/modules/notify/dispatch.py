"""Alert delivery: ntfy + signed webhooks (#111, #112).

The alerting engine stores alerts; this module fans them out to any enabled
channels. Delivery is best-effort and never blocks the producer: feed/camera
paths schedule a task, and every attempt is logged in `notification_deliveries`.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
from datetime import datetime

import httpx
from sqlalchemy import select

from app.core.constants import SEVERITY_ORDER
from app.core.time import iso_utc, utcnow
from app.db.session import SessionLocal
from app.models.notify import NotificationChannel, NotificationDelivery

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 2
TIMEOUT_SECONDS = 6.0
PRIORITY_BY_SEVERITY = {"info": 2, "minor": 3, "moderate": 3, "severe": 4, "critical": 5}

# Keep strong refs so fire-and-forget tasks are not garbage collected.
_pending: set[asyncio.Task] = set()


def _severity_rank(severity: str) -> int:
    return SEVERITY_ORDER.get(severity, 0)


def sign_payload(secret: str, body: bytes) -> str:
    """HMAC-SHA256 signature for webhook verification."""
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def _normalise_ntfy_target(target: str) -> str:
    target = target.strip()
    if target.startswith("http://") or target.startswith("https://"):
        return target
    return f"https://ntfy.sh/{target.lstrip('/')}"


def _build_request(channel: NotificationChannel, alert: dict) -> tuple[str, bytes, dict]:
    severity = alert.get("severity", "info")
    title = f"ORACULIS alert · {severity}"
    message = alert.get("message", "Alert")
    occurred = alert.get("created_at") or iso_utc(utcnow())

    if channel.kind == "ntfy":
        url = _normalise_ntfy_target(channel.target)
        headers = {
            "Title": title,
            "Priority": str(PRIORITY_BY_SEVERITY.get(severity, 3)),
            "Tags": f"oraculis,{severity}",
        }
        if channel.secret:
            headers["Authorization"] = f"Bearer {channel.secret}"
        body = f"{message}\n\nORACULIS · {occurred}".encode()
        return url, body, headers

    url = channel.target.strip()
    payload = {
        "kind": "oraculis.alert",
        "sent_at": iso_utc(utcnow()),
        "alert": {
            "id": alert.get("id"),
            "severity": severity,
            "message": message,
            "event_id": alert.get("event_id"),
            "created_at": occurred,
        },
    }
    body = json.dumps(payload).encode()
    headers = {"Content-Type": "application/json", "User-Agent": "ORACULIS/0.1"}
    if channel.secret:
        headers["X-Oraculis-Signature"] = sign_payload(channel.secret, body)
    return url, body, headers


async def _deliver(channel: NotificationChannel, alert: dict) -> tuple[bool, str]:
    """Send one alert to one channel. Split out for tests."""
    url, body, headers = _build_request(channel, alert)
    last_detail = ""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, follow_redirects=True) as client:
                response = await client.post(url, content=body, headers=headers)
            if 200 <= response.status_code < 300:
                return True, f"HTTP {response.status_code} (attempt {attempt})"
            last_detail = f"HTTP {response.status_code}: {response.text[:200]}"
        except Exception as exc:  # noqa: BLE001 - delivery never raises upstream
            last_detail = f"{type(exc).__name__}: {exc}"
        if attempt < MAX_ATTEMPTS:
            await asyncio.sleep(0.4 * attempt)
    return False, last_detail[:500]


async def dispatch_alerts(alerts: list[dict]) -> int:
    """Deliver alerts to all matching enabled channels. Returns delivery count."""
    if not alerts:
        return 0

    async with SessionLocal() as session:
        channels = (
            (await session.execute(select(NotificationChannel).where(NotificationChannel.enabled.is_(True))))
            .scalars()
            .all()
        )
        if not channels:
            return 0

        sent = 0
        for channel in channels:
            for alert in alerts:
                if _severity_rank(alert.get("severity", "info")) < (channel.min_severity or 0):
                    continue
                ok, detail = await _deliver(channel, alert)
                session.add(
                    NotificationDelivery(
                        channel_id=channel.id,
                        alert_id=alert.get("id"),
                        status="sent" if ok else "failed",
                        detail=detail,
                    )
                )
                if ok:
                    sent += 1
                    channel.delivery_count = (channel.delivery_count or 0) + 1
                    channel.last_success_at = utcnow()
                    channel.last_error = None
                else:
                    channel.failure_count = (channel.failure_count or 0) + 1
                    channel.last_error = detail
                    logger.warning(
                        "notification %s delivery failed: %s", channel.key, detail
                    )
        await session.commit()
        return sent


def schedule_alert_dispatch(alert_payloads: list[dict]) -> None:
    """Fire-and-forget dispatch from feed/camera paths (never blocks them)."""
    if not alert_payloads:
        return
    try:
        task = asyncio.get_running_loop().create_task(
            dispatch_alerts([dict(payload) for payload in alert_payloads])
        )
    except RuntimeError:
        return

    def _done(t: asyncio.Task) -> None:
        _pending.discard(t)
        try:
            t.result()
        except Exception:  # noqa: BLE001
            logger.exception("notification dispatch task failed")

    _pending.add(task)
    task.add_done_callback(_done)
