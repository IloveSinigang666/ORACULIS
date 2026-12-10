"""Fallback NLP tests: query parsing + template summary/report."""

from datetime import timedelta

from app.core.time import utcnow
from app.modules.ai import nlp


def test_parse_earthquake_24h() -> None:
    filters = nlp.parse_query("Show earthquake activity during the past 24 hours")
    assert filters["types"] == ["earthquake"]
    assert filters["since_hours"] == 24


def test_parse_critical_any_source() -> None:
    filters = nlp.parse_query("list all critical events")
    assert filters["min_severity"] == 4


def test_parse_camera_motion() -> None:
    filters = nlp.parse_query("show motion events from cameras past 2 hours")
    assert "motion" in filters["types"]
    assert filters["since_hours"] == 2


def test_parse_flights() -> None:
    filters = nlp.parse_query("which aircraft activity happened this week?")
    assert "airspace_activity" in filters["types"]
    assert filters["since_hours"] == 168


def test_parse_free_text() -> None:
    filters = nlp.parse_query("find events about Tonga")
    assert filters.get("text") and "tonga" in filters["text"]


def test_parse_empty_is_safe() -> None:
    filters = nlp.parse_query("hello")
    assert "types" not in filters
    assert filters["limit"] == 100


def test_filters_to_since() -> None:
    since, until = nlp.filters_to_since({"since_hours": 6})
    assert until is None
    assert (utcnow() - since) < timedelta(hours=7)


class _FakeEvent:
    def __init__(self, type_: str, severity: str, title: str, lat=None, lon=None):
        self.type = type_
        self.severity = severity
        self.title = title
        self.lat = lat
        self.lon = lon
        self.occurred_at = utcnow()
        self.source_key = "test"


def test_template_summary_counts() -> None:
    events = [
        _FakeEvent("earthquake", "moderate", "Quake A", lat=1.0, lon=2.0),
        _FakeEvent("earthquake", "minor", "Quake B", lat=3.0, lon=4.0),
        _FakeEvent("weather", "info", "Storm C"),
    ]
    summary = nlp.build_template_summary(events, 24)
    assert "3 events" in summary
    assert "earthquake (2)" in summary
    assert "Geographic spread" in summary


def test_template_summary_empty() -> None:
    summary = nlp.build_template_summary([], 24)
    assert "No events" in summary


def test_template_report_structure() -> None:
    events = [_FakeEvent("earthquake", "severe", "Big Quake", lat=1.0, lon=1.0)]
    report = nlp.build_template_report("Test Report", events, {"reliability": {}}, 24)
    assert "# Test Report" in report
    assert "## Executive Summary" in report
    assert "## Activity Breakdown" in report
    assert "## Notable Events" in report
    assert "Big Quake" in report
