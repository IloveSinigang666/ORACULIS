"""Investigation workspace API (Module 9 — Phase 6).

Cases (#116), attached events (#117), notes (#118), evidence with SHA-256
integrity (#117, #126), timeline reconstruction (#120), relationship graphs
(#114), incident report generation (#113), and JSON/CSV/MD/PDF exports
(#125, #134).
"""

import csv
import hashlib
import io
import json
import re
import uuid as uuid_module
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, File, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import SessionDep
from app.core.crypto import decrypt_bytes, encrypt_bytes, encryption_enabled
from app.core.pdf import text_pdf
from app.core.time import iso_utc, utcnow
from app.models.cyber import Case, CaseEvent, CaseNote
from app.models.event import Event
from app.models.report import Report
from app.models.workspace import Evidence

EVIDENCE_DIR = Path("data") / "evidence"
MAX_EVIDENCE_BYTES = 25 * 1024 * 1024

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


# ----------------------------------------------------------- workspace core


async def _case_bundle(session, case_id: UUID) -> dict:
    case = await session.get(Case, case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="Case not found")
    links = (
        await session.execute(select(CaseEvent).where(CaseEvent.case_id == case_id))
    ).scalars().all()
    notes = (
        await session.execute(
            select(CaseNote).where(CaseNote.case_id == case_id).order_by(CaseNote.created_at)
        )
    ).scalars().all()
    evidence = (
        await session.execute(
            select(Evidence).where(Evidence.case_id == case_id).order_by(Evidence.created_at)
        )
    ).scalars().all()

    events: list[dict] = []
    for link in links:
        event = await session.get(Event, link.event_id)
        if event is None:
            continue
        events.append(
            {
                "id": str(event.id),
                "title": event.title,
                "type": event.type,
                "severity": event.severity,
                "source_key": event.source_key,
                "lat": event.lat,
                "lon": event.lon,
                "occurred_at": iso_utc(event.occurred_at),
                "note": link.note,
            }
        )
    events.sort(key=lambda item: item["occurred_at"])
    return {
        "case": case,
        "events": events,
        "notes": notes,
        "evidence": evidence,
    }


def _timeline(bundle: dict) -> list[dict]:
    case = bundle["case"]
    entries: list[tuple[str, dict]] = []
    entries.append(
        (
            iso_utc(case.created_at),
            {"kind": "case", "at": iso_utc(case.created_at), "title": f"Case opened: {case.title}", "detail": case.description or ""},
        )
    )
    for event in bundle["events"]:
        snippets = [f"[{event['severity']}] {event['title']}", event.get("note") or ""]
        entries.append(
            (
                event["occurred_at"],
                {
                    "kind": "event",
                    "at": event["occurred_at"],
                    "title": event["title"],
                    "detail": " · ".join(part for part in snippets if part),
                    "id": event["id"],
                    "severity": event["severity"],
                },
            )
        )
    for note in bundle["notes"]:
        entries.append(
            (
                iso_utc(note.created_at),
                {
                    "kind": "note",
                    "at": iso_utc(note.created_at),
                    "title": f"Note — {note.author or 'analyst'}",
                    "detail": note.content,
                },
            )
        )
    for item in bundle["evidence"]:
        entries.append(
            (
                iso_utc(item.created_at),
                {
                    "kind": "evidence",
                    "at": iso_utc(item.created_at),
                    "title": f"Evidence: {item.filename}",
                    "detail": f"sha256 {item.sha256[:16]}… · {item.size_bytes} bytes",
                    "id": str(item.id),
                },
            )
        )
    entries.sort(key=lambda pair: pair[0])
    return [entry for _, entry in entries]


def _case_markdown(bundle: dict) -> str:
    case = bundle["case"]
    lines = [
        f"# Case {case.key}: {case.title}",
        "",
        f"- **Status:** {case.status}",
        f"- **Severity:** {case.severity}",
        f"- **Created:** {iso_utc(case.created_at)}",
        f"- **Events:** {len(bundle['events'])} · **Notes:** {len(bundle['notes'])} · "
        f"**Evidence:** {len(bundle['evidence'])}",
        "",
    ]
    if case.description:
        lines.extend(["## Summary", "", case.description, ""])
    lines.extend(["## Timeline", ""])
    for entry in _timeline(bundle):
        lines.append(f"- `{entry['at']}` **{entry['title']}** — {entry['detail']}")
    if bundle["evidence"]:
        lines.extend(["", "## Evidence", ""])
        for item in bundle["evidence"]:
            encrypted = " · encrypted at rest" if item.encrypted else ""
            lines.append(
                f"- `{item.filename}` · {item.size_bytes} bytes · sha256 `{item.sha256}`{encrypted}"
            )
    lines.extend(["", "---", "Generated by ORACULIS."])
    return "\n".join(lines)


def _case_json(bundle: dict) -> dict:
    case = bundle["case"]
    return {
        "case": {
            "id": str(case.id),
            "key": case.key,
            "title": case.title,
            "description": case.description,
            "status": case.status,
            "severity": case.severity,
            "created_at": iso_utc(case.created_at),
        },
        "events": bundle["events"],
        "notes": [
            {"author": note.author, "content": note.content, "created_at": iso_utc(note.created_at)}
            for note in bundle["notes"]
        ],
        "evidence": [
            {
                "id": str(item.id),
                "filename": item.filename,
                "content_type": item.content_type,
                "size_bytes": item.size_bytes,
                "sha256": item.sha256,
                "encrypted": item.encrypted,
                "created_at": iso_utc(item.created_at),
            }
            for item in bundle["evidence"]
        ],
        "timeline": _timeline(bundle),
        "exported_at": iso_utc(utcnow()),
    }


# ------------------------------------------------------------------ evidence


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", Path(name).name).strip(".-")
    return (cleaned or "evidence.bin")[:120]


@router.get("/{case_id}/evidence")
async def list_evidence(case_id: UUID, session: SessionDep) -> list[dict]:
    bundle = await _case_bundle(session, case_id)
    return [
        {
            "id": str(item.id),
            "filename": item.filename,
            "content_type": item.content_type,
            "size_bytes": item.size_bytes,
            "sha256": item.sha256,
            "encrypted": item.encrypted,
            "created_at": iso_utc(item.created_at),
        }
        for item in bundle["evidence"]
    ]


@router.post("/{case_id}/evidence", status_code=201)
async def upload_evidence(
    case_id: UUID,
    session: SessionDep,
    file: UploadFile = File(...),
    uploaded_by: str | None = None,
) -> dict:
    """Attach a file with SHA-256 integrity hashing (#117, #126)."""
    case = await session.get(Case, case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="Case not found")

    data = await file.read()
    if len(data) > MAX_EVIDENCE_BYTES:
        raise HTTPException(status_code=413, detail="Evidence exceeds 25 MB limit")

    digest = hashlib.sha256(data).hexdigest()
    safe_name = _safe_filename(file.filename or "evidence.bin")
    target_dir = EVIDENCE_DIR / str(case_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    encrypted = encryption_enabled()
    stored_name = f"{uuid_module.uuid4().hex[:12]}_{safe_name}" + (".enc" if encrypted else "")
    stored_path = target_dir / stored_name
    stored_path.write_bytes(encrypt_bytes(data) if encrypted else data)

    item = Evidence(
        case_id=case_id,
        filename=safe_name,
        stored_path=str(stored_path),
        content_type=file.content_type,
        size_bytes=len(data),
        sha256=digest,
        encrypted=encrypted,
        uploaded_by=uploaded_by,
    )
    session.add(item)
    await session.commit()
    await session.refresh(item)
    return {
        "id": str(item.id),
        "filename": item.filename,
        "size_bytes": item.size_bytes,
        "sha256": item.sha256,
        "encrypted": item.encrypted,
    }


def _read_evidence(item: Evidence) -> bytes:
    path = Path(item.stored_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Evidence file missing on disk")
    return decrypt_bytes(path.read_bytes()) if item.encrypted else path.read_bytes()


@router.get("/{case_id}/evidence/{evidence_id}/download")
async def download_evidence(case_id: UUID, evidence_id: UUID, session: SessionDep) -> Response:
    item = await session.get(Evidence, evidence_id)
    if item is None or item.case_id != case_id:
        raise HTTPException(status_code=404, detail="Evidence not found")
    data = _read_evidence(item)
    return Response(
        content=data,
        media_type=item.content_type or "application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{item.filename}"'},
    )


@router.post("/{case_id}/evidence/{evidence_id}/verify")
async def verify_evidence(case_id: UUID, evidence_id: UUID, session: SessionDep) -> dict:
    """Recompute SHA-256 and compare with the stored digest (#126)."""
    item = await session.get(Evidence, evidence_id)
    if item is None or item.case_id != case_id:
        raise HTTPException(status_code=404, detail="Evidence not found")
    actual = hashlib.sha256(_read_evidence(item)).hexdigest()
    return {
        "id": str(item.id),
        "filename": item.filename,
        "ok": actual == item.sha256,
        "expected": item.sha256,
        "actual": actual,
        "encrypted": item.encrypted,
    }


@router.delete("/{case_id}/evidence/{evidence_id}")
async def delete_evidence(case_id: UUID, evidence_id: UUID, session: SessionDep) -> dict:
    item = await session.get(Evidence, evidence_id)
    if item is None or item.case_id != case_id:
        raise HTTPException(status_code=404, detail="Evidence not found")
    try:
        Path(item.stored_path).unlink(missing_ok=True)
    except OSError:
        pass
    await session.delete(item)
    await session.commit()
    return {"deleted": True, "id": str(evidence_id)}


# ------------------------------------------ timeline / graph / report / export


@router.get("/{case_id}/timeline")
async def case_timeline(case_id: UUID, session: SessionDep) -> dict:
    """Reconstructed case timeline (#120)."""
    bundle = await _case_bundle(session, case_id)
    return {"case": bundle["case"].key, "entries": _timeline(bundle)}


@router.get("/{case_id}/graph")
async def case_graph(case_id: UUID, session: SessionDep) -> dict:
    """Relationship graph data for the case (#114, #115)."""
    bundle = await _case_bundle(session, case_id)
    case = bundle["case"]
    case_node = {"id": f"case:{case.id}", "label": case.title, "kind": "case", "severity": case.severity}
    nodes = [case_node]
    edges = []
    for event in bundle["events"]:
        node_id = f"event:{event['id']}"
        nodes.append(
            {
                "id": node_id,
                "label": event["title"],
                "kind": "event",
                "severity": event["severity"],
                "type": event["type"],
            }
        )
        edges.append({"from": case_node["id"], "to": node_id, "kind": "contains"})
    for index, note in enumerate(bundle["notes"]):
        node_id = f"note:{index}"
        nodes.append({"id": node_id, "label": (note.content or "")[:60], "kind": "note", "severity": "info"})
        edges.append({"from": case_node["id"], "to": node_id, "kind": "note"})
    for item in bundle["evidence"]:
        node_id = f"evidence:{item.id}"
        nodes.append({"id": node_id, "label": item.filename, "kind": "evidence", "severity": "info"})
        edges.append({"from": case_node["id"], "to": node_id, "kind": "evidence"})
    return {"nodes": nodes, "edges": edges}


@router.post("/{case_id}/report")
async def generate_case_report(case_id: UUID, session: SessionDep) -> dict:
    """Automated incident report generation from a case (#113)."""
    bundle = await _case_bundle(session, case_id)
    case = bundle["case"]
    content = _case_markdown(bundle)
    report = Report(
        title=f"Case {case.key}: {case.title}",
        engine="template",
        params={"case_id": str(case.id)},
        event_count=len(bundle["events"]),
        content_md=content,
    )
    session.add(report)
    await session.commit()
    await session.refresh(report)
    return {"id": str(report.id), "title": report.title, "content_md": content}


@router.get("/{case_id}/export")
async def export_case(
    case_id: UUID,
    session: SessionDep,
    format: str = Query("json", pattern="^(json|csv|md|pdf)$"),
) -> Response:
    """Case export (#125): JSON, CSV, Markdown or PDF."""
    bundle = await _case_bundle(session, case_id)
    case = bundle["case"]
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", f"case-{case.key}").strip("-")

    if format == "json":
        return Response(
            content=json.dumps(_case_json(bundle), indent=1),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{stem}.json"'},
        )
    if format == "md":
        return Response(
            content=_case_markdown(bundle),
            media_type="text/markdown",
            headers={"Content-Disposition": f'attachment; filename="{stem}.md"'},
        )
    if format == "pdf":
        lines: list[str] = []
        for entry in _timeline(bundle):
            lines.append(f"{entry['at']}  {entry['title']}")
            if entry.get("detail"):
                lines.append(f"    {entry['detail']}")
        if bundle["evidence"]:
            lines.append("")
            lines.append("Evidence")
            for item in bundle["evidence"]:
                lines.append(f"  {item.filename}  sha256={item.sha256}")
        return Response(
            content=text_pdf(f"Case {case.key}: {case.title}", lines),
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{stem}.pdf"'},
        )

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["at", "kind", "title", "detail"])
    for entry in _timeline(bundle):
        writer.writerow([entry["at"], entry["kind"], entry["title"], entry.get("detail", "")])
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{stem}.csv"'},
    )
