"""Reliability scoring tests (feature #84)."""

from datetime import timedelta

from app.core.time import utcnow
from app.modules.ai.reliability import compute_score
from app.models.source import Source


def _source(**kwargs) -> Source:
    defaults = dict(key="k", name="n", source_type="public", poll_interval=60)
    defaults.update(kwargs)
    return Source(**defaults)


def test_healthy_active_source_scores_high() -> None:
    source = _source(last_success_at=utcnow() - timedelta(seconds=30), consecutive_failures=0)
    assert compute_score(source, events_24h=100) >= 0.85


def test_failing_source_scores_low() -> None:
    source = _source(last_success_at=None, consecutive_failures=5)
    assert compute_score(source, events_24h=0) <= 0.15


def test_score_clamped() -> None:
    source = _source(last_success_at=None, consecutive_failures=50)
    score = compute_score(source, events_24h=0)
    assert 0.05 <= score <= 0.98


def test_stale_success_no_fresh_bonus() -> None:
    source = _source(last_success_at=utcnow() - timedelta(hours=5), consecutive_failures=0)
    fresh = _source(last_success_at=utcnow() - timedelta(seconds=30), consecutive_failures=0)
    assert compute_score(fresh, 0) > compute_score(source, 0)
