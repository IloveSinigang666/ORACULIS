"""Fallback NLP for the AI engine (ADR-008).

Pure-Python implementations that keep every AI feature working without Ollama:
- natural-language query parsing -> structured event filters (#70),
- template event summaries (#71),
- template intelligence reports (#74).

When Ollama is available, the LLM is used for intent parsing and prose; these
functions remain the guaranteed floor.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import timedelta
from typing import Any

from app.core.time import utcnow

# Natural-language aliases -> canonical event types
TYPE_ALIASES: dict[str, list[str]] = {
    "earthquake": ["earthquake", "quake", "seismic", "usgs"],
    "weather": ["weather", "storm", "temperature", "wind", "rain", "snow"],
    "airspace_activity": ["flight", "flights", "aircraft", "airspace", "aviation", "plane", "opensky"],
    "motion": ["motion", "movement", "intrusion"],
    "object_detection": ["object", "objects", "detection", "vehicle", "vehicles", "car", "cars", "truck"],
    "camera_offline": ["camera offline", "offline camera", "camera down"],
    "camera_status": ["camera status", "camera online"],
    "correlation": ["correlation", "correlated"],
    "anomaly": ["anomaly", "anomalies", "unusual"],
}

SEVERITY_WORDS: dict[str, int] = {
    "info": 0, "minor": 1, "low": 1, "moderate": 2, "medium": 2,
    "severe": 3, "high": 3, "critical": 4, "criticals": 4,
}


def parse_query(query: str) -> dict[str, Any]:
    """Regex NL query parser -> structured filters.

    Returns {"types", "min_severity", "since_hours", "text", "limit"}.
    """
    q = query.lower()
    filters: dict[str, Any] = {}

    types: list[str] = []
    for canonical, aliases in TYPE_ALIASES.items():
        # plural-friendly: "earthquake" matches "earthquakes"
        if any(re.search(rf"\b{re.escape(a)}s?\b", q) for a in aliases):
            types.append(canonical)
    if types:
        filters["types"] = types

    for word, rank in SEVERITY_WORDS.items():
        if re.search(rf"\b{word}\b", q):
            filters["min_severity"] = rank
            break
    plus = re.search(r"\b(moderate|severe|critical)\s*\+\b", q)
    if plus:
        filters["min_severity"] = SEVERITY_WORDS[plus.group(1)]

    hours: int | None = None
    m = re.search(r"past\s+(\d+)\s*(hour|hours|hr|hrs|minute|minutes|min|day|days|week|weeks)", q)
    if m:
        value, unit = int(m.group(1)), m.group(2)
        if "min" in unit:
            hours = max(1, value // 60)
        elif "hour" in unit or "hr" in unit:
            hours = value
        elif "day" in unit:
            hours = value * 24
        elif "week" in unit:
            hours = value * 168
    elif re.search(r"\bthis\s*week\b|\bpast\s*week\b", q):
        filters["since_hours"] = 168
    elif re.search(r"\bthis\s*month\b|\bpast\s*month\b", q):
        filters["since_hours"] = 720
    elif re.search(r"\btoday\b", q):
        filters["since_local_midnight"] = True
    elif re.search(r"\byesterday\b", q):
        filters["since_hours"] = 48  # approximation without tz math
        filters["until_hours_ago"] = 24
    if hours is not None:
        filters["since_hours"] = hours
    if re.search(r"\blast\s*hour\b|\bpast\s*hour\b", q):
        filters["since_hours"] = 1
    if re.search(r"\bnow\b|\blive\b|\bcurrent\b", q):
        filters["since_hours"] = 1

    # Free-text remainder for FTS: strip known filter words
    text = re.sub(
        r"\b(past|last|the|show|find|search|all|events?|activity|from|in|of|during|"
        r"any|me|list|give|what|which|summar\w*|report|hours?|hrs?|minutes?|min|days?|weeks?|"
        r"\d+)\b",
        " ",
        q,
    )
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) >= 3:
        filters["text"] = text

    filters.setdefault("limit", 100)
    return filters


def filters_to_since(filters: dict[str, Any]) -> tuple[Any, Any]:
    """Convert parsed filters to (since_dt, until_dt) naive-UTC (None = unbounded)."""
    from app.core.time import utcnow as _utcnow

    now = _utcnow()
    since = until = None
    if filters.get("since_local_midnight"):
        since = (now - timedelta(days=now.day - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    if "since_hours" in filters:
        since = now - timedelta(hours=int(filters["since_hours"]))
    if "until_hours_ago" in filters:
        until = now - timedelta(hours=int(filters["until_hours_ago"]))
    return since, until


# --------------------------------------------------------------------- summary


def build_template_summary(events: list, since_hours: int | None) -> str:
    """Rule-based intelligence summary (#71) — the guaranteed floor."""
    if not events:
        return (
            f"No events recorded"
            + (f" in the past {since_hours}h." if since_hours else " in the selected period.")
        )

    by_type = Counter(e.type for e in events)
    by_severity = Counter(e.severity for e in events)
    by_source = Counter(e.source_key for e in events)
    geo = [e for e in events if e.lat is not None and e.lon is not None]

    lines: list[str] = []
    scope = f"past {since_hours}h" if since_hours else "selected period"
    lines.append(f"**{len(events)} events** recorded in the {scope}.")

    lines.append(
        "By type: " + ", ".join(f"{name} ({count})" for name, count in by_type.most_common()) + "."
    )
    lines.append(
        "By severity: "
        + ", ".join(f"{name} ({count})" for name, count in by_severity.most_common())
        + "."
    )
    lines.append(
        "Most active sources: "
        + ", ".join(f"{name} ({count})" for name, count in by_source.most_common(5))
        + "."
    )

    severe = [e for e in events if e.severity in ("severe", "critical")]
    if severe:
        lines.append(
            f"**Notable:** {len(severe)} severe/critical event(s), including "
            + "; ".join(f"{e.title}" for e in severe[:3])
            + "."
        )
    if geo:
        lats = [e.lat for e in geo]
        lons = [e.lon for e in geo]
        lines.append(
            f"Geographic spread: {len(geo)} geo-located events spanning "
            f"lat {min(lats):.1f}..{max(lats):.1f}, lon {min(lons):.1f}..{max(lons):.1f}."
        )
    return "\n\n".join(lines)


SUMMARY_SYSTEM_PROMPT = (
    "You are ORACULIS, an intelligence platform analyst. Summarize the provided events "
    "for an operations dashboard. Be concise and factual: overall activity level, "
    "dominant event types, notable severe/critical items, and anything unusual. "
    "Do not invent events. Use at most 120 words."
)


def build_summary_prompt(events: list, since_hours: int | None) -> str:
    rows = []
    for e in events[:120]:
        geo = f" @ ({e.lat:.2f},{e.lon:.2f})" if e.lat is not None and e.lon is not None else ""
        rows.append(f"- [{e.severity}] {e.type}{geo}: {e.title} ({e.occurred_at})")
    scope = f"past {since_hours} hours" if since_hours else "the selected period"
    return (
        f"Summarize the following {len(events)} intelligence events from the {scope}.\n\n"
        + "\n".join(rows)
    )


# ---------------------------------------------------------------------- report


REPORT_SYSTEM_PROMPT = (
    "You are ORACULIS, an intelligence platform analyst. Write a professional intelligence "
    "report in markdown based on the provided event data and statistics. Structure: "
    "Executive Summary; Activity Analysis; Notable Events; Sources & Reliability; "
    "Recommendations. Be factual — never invent events."
)


def build_template_report(title: str, events: list, stats: dict, since_hours: int | None) -> str:
    """Rule-based markdown intelligence report (#74) — the guaranteed floor."""
    now = utcnow().strftime("%Y-%m-%d %H:%M UTC")
    scope = f"past {since_hours}h" if since_hours else "selected period"
    by_type = Counter(e.type for e in events)
    by_severity = Counter(e.severity for e in events)

    lines = [
        f"# {title}",
        "",
        f"*Generated {now} · period: {scope} · events: {len(events)}*",
        "",
        "## Executive Summary",
        "",
        build_template_summary(events, since_hours),
        "",
        "## Activity Breakdown",
        "",
        "| Type | Count |",
        "|---|---|",
    ]
    for name, count in by_type.most_common():
        lines.append(f"| {name} | {count} |")
    lines += ["", "| Severity | Count |", "|---|---|"]
    for name, count in by_severity.most_common():
        lines.append(f"| {name} | {count} |")

    lines += ["", "## Notable Events", ""]
    notable = sorted(events, key=lambda e: e.occurred_at, reverse=True)[:10]
    if notable:
        for e in notable:
            geo = f" @ ({e.lat:.2f},{e.lon:.2f})" if e.lat is not None else ""
            lines.append(f"- **[{e.severity}]** {e.title}{geo} — {e.occurred_at}")
    else:
        lines.append("_No events in period._")

    lines += [
        "",
        "## Sources & Reliability",
        "",
    ]
    for src, info in (stats.get("reliability") or {}).items():
        lines.append(f"- `{src}`: reliability {info.get('score', 'n/a')}, events {info.get('events_24h', 0)}")
    lines += [
        "",
        "## Recommendations",
        "",
        "- Monitor severe/critical sources for follow-up.",
        "- Review acknowledged vs open alerts in the alert inbox.",
        "- Enable Ollama for analyst-grade narrative summaries.",
    ]
    return "\n".join(lines)
