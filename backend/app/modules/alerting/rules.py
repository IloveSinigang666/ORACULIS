"""Alerting rules engine (features #101, #107, #108).

Evaluates each new event against enabled AlertRules:
- optional event-type match,
- minimum severity (numeric rank),
- per-rule dedup window to suppress repeat alerts.
"""

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import SEVERITY_ORDER, severity_at_least
from app.core.time import utcnow
from app.models.alert import Alert, AlertRule
from app.models.event import Event

logger = logging.getLogger(__name__)


async def evaluate_event(session: AsyncSession, event: Event) -> list[Alert]:
    """Evaluate one event against all enabled rules. Caller commits."""
    rules = (
        (await session.execute(select(AlertRule).where(AlertRule.enabled.is_(True)))).scalars().all()
    )
    if not rules:
        return []

    now = utcnow()
    triggered: list[Alert] = []
    event_severity = SEVERITY_ORDER.get(event.severity, 0)

    for rule in rules:
        if rule.event_type is not None and rule.event_type != event.type:
            continue
        if not severity_at_least(event.severity, rule.min_severity):
            continue

        # Dedup: skip if this rule already alerted within its window.
        last = (
            await session.execute(
                select(Alert)
                .where(Alert.rule_id == rule.id)
                .order_by(Alert.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if last is not None and (now - last.created_at).total_seconds() < rule.dedup_window_sec:
            continue

        alert = Alert(
            rule_id=rule.id,
            event_id=event.id,
            severity=event.severity,
            message=f"[{rule.name}] {event.type}: {event.title}",
        )
        session.add(alert)
        triggered.append(alert)
        logger.info("ALERT (%s): %s", alert.severity, alert.message)

    if triggered:
        await session.flush()
    return triggered
