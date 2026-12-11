"""AI Intelligence Engine API (Module 6, Phase 3).

Fallback-first (ADR-008): every endpoint works without Ollama via template /
rule engines and reports which engine produced the output.
"""

import json
import logging
from datetime import timedelta

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api.deps import SessionDep
from app.core.config import settings
from app.core.time import iso_utc, parse_iso, utcnow
from app.models import Source
from app.models.event import Event
from app.models.report import Report
from app.modules.ai import nlp, reliability as reliability_mod
from app.modules.ai.ollama_client import ollama
from app.modules.ai import semantic

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/ai", tags=["ai"])


# --------------------------------------------------------------------- status


@router.get("/status")
async def ai_status() -> dict:
    available = await ollama.is_available()
    try:
        from app.modules.vision.detector import YoloDetector

        detector = YoloDetector.instance().stats()
    except Exception:  # noqa: BLE001 - status must never fail
        detector = {"available": False}
    return {
        "ollama_available": available,
        "base_url": settings.ollama_base_url,
        "chat_model": settings.ollama_chat_model,
        "embed_model": settings.ollama_embed_model,
        "semantic_search": available,  # embeddings require Ollama
        "engine": "ollama" if available else "template-fallback",
        "detector": detector,
    }


# ------------------------------------------------------ natural language search


class SearchRequest(BaseModel):
    query: str
    limit: int = Field(20, ge=1, le=100)


def _apply_parsed_filters(stmt, filters: dict):
    from app.core.constants import SEVERITY_ORDER

    if filters.get("types"):
        stmt = stmt.where(Event.type.in_(filters["types"]))
    if "min_severity" in filters:
        names = [name for name, rank in SEVERITY_ORDER.items() if rank >= filters["min_severity"]]
        stmt = stmt.where(Event.severity.in_(names))
    since, until = nlp.filters_to_since(filters)
    if since is not None:
        stmt = stmt.where(Event.occurred_at >= since)
    if until is not None:
        stmt = stmt.where(Event.occurred_at < until)
    return stmt


INTENT_SYSTEM_PROMPT = (
    "Convert the user's natural-language query into JSON filters for an event database. "
    "Respond with ONLY JSON, no prose. Schema: "
    '{"types": ["earthquake"|"weather"|"airspace_activity"|"motion"|"object_detection"|'
    '"camera_offline"|"camera_status"|"anomaly"|"correlation"], '
    '"min_severity": 0-4, "since_hours": number, "text": "free text keywords"}. '
    "Omit unknown fields. Severity: info=0, minor=1, moderate=2, severe=3, critical=4."
)


async def _parse_query_llm(query: str) -> dict | None:
    """LLM intent parsing; returns None on any failure (caller falls back)."""
    if not await ollama.is_available():
        return None
    try:
        raw = await ollama.chat(
            [{"role": "user", "content": query}], system=INTENT_SYSTEM_PROMPT
        )
        # Tolerate fenced JSON.
        raw = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            return None
        return parsed
    except Exception:  # noqa: BLE001
        logger.exception("LLM intent parsing failed; using regex parser")
        return None


@router.post("/search")
async def search(payload: SearchRequest, session: SessionDep) -> dict:
    filters = await _parse_query_llm(payload.query)
    engine = "ollama" if filters is not None else "parser"
    if filters is None:
        filters = nlp.parse_query(payload.query)

    stmt = _apply_parsed_filters(select(Event), filters)

    # FTS5 keyword match on the free-text part of the query (#128 API).
    fts_used = False
    text = (filters.get("text") or "").strip()
    if text:
        import uuid as uuid_module

        from sqlalchemy import text as sa_text

        terms = [
            t
            for t in "".join(c if c.isalnum() or c.isspace() else " " for c in text).split()
        ][:6]
        if terms:
            match_expr = " OR ".join(f'"{t}"*' for t in terms)
            try:
                fts_rows = await session.execute(
                    sa_text(
                        "SELECT e.id FROM events e "
                        "JOIN events_fts f ON e.rowid = f.rowid "
                        "WHERE events_fts MATCH :match "
                        "ORDER BY rank LIMIT :lim"
                    ),
                    {"match": match_expr, "lim": payload.limit},
                )
                fts_ids = [uuid_module.UUID(row[0]) for row in fts_rows.all()]
                if fts_ids:
                    stmt = stmt.where(Event.id.in_(fts_ids))
                    fts_used = True
            except Exception:  # noqa: BLE001
                logger.exception("FTS query failed; continuing without text filter")

    rows = (await session.execute(stmt.order_by(Event.occurred_at.desc()).limit(payload.limit))).scalars().all()
    total = (
        await session.execute(select(func.count()).select_from(stmt.subquery()))
    ).scalar_one()

    # Semantic boost: KNN results merged into the structured result set.
    semantic_hits = await semantic.semantic_search(payload.query, limit=5)
    semantic_added: list = []
    if semantic_hits:
        have = {str(r.id) for r in rows}
        for hit in semantic_hits:
            if hit["event_id"] in have:
                continue
            event = (
                await session.execute(select(Event).where(Event.id == hit["event_id"]))
            ).scalar_one_or_none()
            if event is not None:
                semantic_added.append(event)
                have.add(event.id)

    from app.schemas.event import EventOut

    return {
        "engine": engine,
        "filters": {k: v for k, v in filters.items() if k != "since_local_midnight"},
        "fts_used": fts_used,
        "semantic_used": semantic_hits is not None,
        "total": total + len(semantic_added),
        "items": [EventOut.model_validate(e).model_dump(mode="json") for e in rows],
        "semantic_items": [EventOut.model_validate(e).model_dump(mode="json") for e in semantic_added],
    }


# ------------------------------------------------------------------ summaries


class SummarizeRequest(BaseModel):
    type: str | None = None
    severity: str | None = None
    since_hours: int = Field(24, ge=1, le=720)
    limit: int = Field(150, ge=1, le=400)


@router.post("/summarize")
async def summarize(payload: SummarizeRequest, session: SessionDep) -> dict:
    since = utcnow() - timedelta(hours=payload.since_hours)
    stmt = select(Event).where(Event.occurred_at >= since)
    if payload.type:
        stmt = stmt.where(Event.type == payload.type)
    if payload.severity:
        stmt = stmt.where(Event.severity == payload.severity)
    events = (
        await session.execute(stmt.order_by(Event.occurred_at.desc()).limit(payload.limit))
    ).scalars().all()

    stats = {
        "events": len(events),
        "by_type": dict(_count(events, lambda e: e.type)),
        "by_severity": dict(_count(events, lambda e: e.severity)),
    }

    if await ollama.is_available():
        try:
            summary = await ollama.chat(
                [{"role": "user", "content": nlp.build_summary_prompt(events, payload.since_hours)}],
                system=nlp.SUMMARY_SYSTEM_PROMPT,
            )
            return {"engine": "ollama", "summary": summary, "stats": stats}
        except Exception:  # noqa: BLE001
            logger.exception("LLM summary failed; using template")

    return {
        "engine": "template",
        "summary": nlp.build_template_summary(events, payload.since_hours),
        "stats": stats,
    }


# --------------------------------------------------------------------- report


class ReportRequest(BaseModel):
    title: str | None = None
    type: str | None = None
    severity: str | None = None
    since_hours: int = Field(24, ge=1, le=720)
    limit: int = Field(200, ge=1, le=500)


@router.post("/report")
async def generate_report(payload: ReportRequest, session: SessionDep) -> dict:
    since = utcnow() - timedelta(hours=payload.since_hours)
    stmt = select(Event).where(Event.occurred_at >= since)
    if payload.type:
        stmt = stmt.where(Event.type == payload.type)
    if payload.severity:
        stmt = stmt.where(Event.severity == payload.severity)
    events = (
        await session.execute(stmt.order_by(Event.occurred_at.desc()).limit(payload.limit))
    ).scalars().all()

    rel_summary = await reliability_mod.recompute_reliability()
    stats = {"reliability": rel_summary}

    title = payload.title or f"Intelligence Report — {utcnow().strftime('%Y-%m-%d %H:%M UTC')}"
    engine = "template"
    content = nlp.build_template_report(title, events, stats, payload.since_hours)

    if await ollama.is_available() and events:
        try:
            prompt = (
                nlp.build_summary_prompt(events, payload.since_hours)
                + "\n\nSource reliability data:\n"
                + json.dumps(rel_summary, indent=1)
                + "\n\nStatistics:\n"
                + f"total events: {len(events)}\n"
            )
            content = await ollama.chat([{"role": "user", "content": prompt}], system=nlp.REPORT_SYSTEM_PROMPT)
            engine = "ollama"
        except Exception:  # noqa: BLE001
            logger.exception("LLM report failed; using template")

    report = Report(
        title=title,
        engine=engine,
        params={"type": payload.type, "severity": payload.severity, "since_hours": payload.since_hours},
        event_count=len(events),
        content_md=content,
    )
    session.add(report)
    await session.commit()
    await session.refresh(report)

    return {"id": str(report.id), "title": title, "engine": engine, "event_count": len(events)}


@router.get("/reports")
async def list_reports(session: SessionDep) -> list[dict]:
    rows = (
        await session.execute(select(Report).order_by(Report.created_at.desc()).limit(50))
    ).scalars().all()
    from app.core.time import iso_utc

    return [
        {
            "id": str(r.id),
            "title": r.title,
            "engine": r.engine,
            "event_count": r.event_count,
            "created_at": iso_utc(r.created_at),
        }
        for r in rows
    ]


@router.get("/reports/{report_id}")
async def get_report(report_id: str, session: SessionDep) -> dict:
    from uuid import UUID

    from fastapi import HTTPException as HTTPExceptionAlias

    try:
        report_uuid = UUID(report_id)
    except ValueError as exc:
        raise HTTPExceptionAlias(status_code=400, detail="Invalid report id") from exc

    report = await session.get(Report, report_uuid)
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found")
    from app.core.time import iso_utc

    return {
        "id": str(report.id),
        "title": report.title,
        "engine": report.engine,
        "event_count": report.event_count,
        "created_at": iso_utc(report.created_at),
        "content_md": report.content_md,
    }


@router.get("/reports/{report_id}/export.md")
async def export_report(report_id: str, session: SessionDep) -> Response:
    from uuid import UUID

    try:
        report_uuid = UUID(report_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid report id") from exc

    report = await session.get(Report, report_uuid)
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found")
    safe_title = "".join(c if c.isalnum() or c in " -_" else "_" for c in report.title)[:60]
    return Response(
        content=report.content_md,
        media_type="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="{safe_title}.md"'},
    )


@router.get("/reports/{report_id}/export")
async def export_report_formats(
    report_id: str,
    session: SessionDep,
    format: str = Query("json", pattern="^(json|md|csv|pdf)$"),
) -> Response:
    """JSON/CSV/PDF report exporting (#125, #134)."""
    from uuid import UUID

    from app.core.pdf import text_pdf

    try:
        report_uuid = UUID(report_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid report id") from exc
    report = await session.get(Report, report_uuid)
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found")
    safe_title = "".join(c if c.isalnum() or c in " -_" else "_" for c in report.title)[:60] or "report"

    if format == "md":
        return Response(
            content=report.content_md,
            media_type="text/markdown",
            headers={"Content-Disposition": f'attachment; filename="{safe_title}.md"'},
        )
    if format == "pdf":
        return Response(
            content=text_pdf(report.title, report.content_md.splitlines()),
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{safe_title}.pdf"'},
        )
    if format == "csv":
        import csv
        import io

        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(["section", "line"])
        for line in report.content_md.splitlines():
            writer.writerow(["report", line])
        return Response(
            content=buffer.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{safe_title}.csv"'},
        )

    return Response(
        content=json.dumps(
            {
                "id": str(report.id),
                "title": report.title,
                "engine": report.engine,
                "event_count": report.event_count,
                "created_at": iso_utc(report.created_at),
                "content_md": report.content_md,
            }
        ),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{safe_title}.json"'},
    )


# ----------------------------------------------------------------------- chat


class ChatMessage(BaseModel):
    role: str = "user"
    content: str


class ChatRequest(BaseModel):
    messages: list[ChatMessage]
    include_context: bool = True


CHAT_SYSTEM_PROMPT = (
    "You are ORACULIS, the assistant of a local intelligence platform. You answer questions "
    "about live events (earthquakes, weather, flights, cameras, anomalies) using ONLY the "
    "provided platform context. If the answer is not in the context, say so. Be concise.\n\n"
    "PLATFORM CONTEXT:\n{context}"
)


async def _build_context(session) -> str:
    since = utcnow() - timedelta(hours=24)
    events = (
        await session.execute(
            select(Event).where(Event.occurred_at >= since).order_by(Event.occurred_at.desc()).limit(30)
        )
    ).scalars().all()
    sources = (await session.execute(select(Source))).scalars().all()
    total_24h = (
        await session.execute(
            select(func.count()).select_from(Event).where(Event.occurred_at >= since)
        )
    ).scalar_one()

    lines = [f"Events in the last 24h: {total_24h}. Most recent:"]
    for e in events[:20]:
        geo = f" @ ({e.lat:.2f},{e.lon:.2f})" if e.lat is not None and e.lon is not None else ""
        lines.append(f"- [{e.severity}] {e.type}{geo}: {e.title} ({e.occurred_at})")
    offline = [s for s in sources if s.consecutive_failures]
    lines.append(
        "Sources: "
        + ", ".join(f"{s.key} (failures={s.consecutive_failures}, reliability={s.reliability})" for s in sources)
    )
    if offline:
        lines.append("Sources with failures: " + ", ".join(s.key for s in offline))
    return "\n".join(lines)


@router.post("/chat")
async def chat(payload: ChatRequest, session: SessionDep) -> dict:
    if await ollama.is_available():
        try:
            system = CHAT_SYSTEM_PROMPT
            if payload.include_context:
                system = system.replace("{context}", await _build_context(session))
            else:
                system = system.replace("{context}", "(context disabled)")
            messages = [{"role": m.role, "content": m.content} for m in payload.messages][-10:]
            answer = await ollama.chat(messages, system=system)
            return {"engine": "ollama", "message": answer}
        except Exception:  # noqa: BLE001
            logger.exception("LLM chat failed; using fallback")

    # Fallback: deterministic stats answer.
    stats = await _build_context(session)
    last_user = payload.messages[-1].content if payload.messages else ""
    filters = nlp.parse_query(last_user)
    return {
        "engine": "fallback",
        "message": (
            "Ollama is not reachable, so I can only answer with platform statistics.\n\n"
            + stats
            + f"\n\nParsed filters for your query (regex parser): {json.dumps({k: v for k, v in filters.items() if k != 'since_local_midnight'})}"
        ),
    }


# ------------------------------------------------- reliability & analyses


@router.get("/reliability")
async def get_reliability() -> dict:
    summary = await reliability_mod.recompute_reliability()
    return {"formula": "base 0.7 - 0.12/failure + 0.15 fresh + 0.05 active, clamped [0.05, 0.98]", "sources": summary}


@router.post("/analyze/anomalies")
async def analyze_anomalies() -> dict:
    from app.modules.ai import anomaly as anomaly_mod

    anomalies = await anomaly_mod.detect_anomalies()
    persisted = await anomaly_mod.run_anomaly_scan()
    return {"anomalies": anomalies, "persisted": persisted}


@router.post("/analyze/correlations")
async def analyze_correlations() -> dict:
    from app.modules.ai import correlation as correlation_mod

    groups = await correlation_mod.find_correlations()
    persisted = await correlation_mod.run_correlation_scan()
    return {"groups": groups, "persisted": persisted}


# ------------------------------------------------------------------- helpers


def _count(items, key):
    counter: dict[str, int] = {}
    for item in items:
        k = key(item)
        counter[k] = counter.get(k, 0) + 1
    return counter
