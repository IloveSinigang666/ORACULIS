"""Semantic search over events via sqlite-vec + Ollama embeddings (feature #70).

Design:
- `event_vecs` is a vec0 virtual table (event_id TEXT pk, embedding FLOAT[768]).
- A background job backfills embeddings for events that lack one (self-healing
  when Ollama comes online later).
- Search: embed the query -> KNN against event_vecs -> fetch full events.
- Fully optional: if sqlite-vec or Ollama is unavailable, search degrades to
  FTS5/structured queries.
"""

from __future__ import annotations

import logging
import struct
from pathlib import Path

from app.core.config import settings

logger = logging.getLogger(__name__)

_vec_available: bool | None = None  # None = not yet probed


def _try_load_vec() -> bool:
    """Probe sqlite-vec extension availability once."""
    global _vec_available
    if _vec_available is not None:
        return _vec_available
    try:
        import sqlite_vec  # noqa: F401

        _vec_available = True
    except ImportError:
        _vec_available = False
        logger.warning("sqlite-vec not installed — semantic search disabled")
    return _vec_available


def _connect():
    """Open a raw sqlite3 connection with the vec extension loaded."""
    import sqlite3

    url = settings.database_url
    raw = "oraculis.db"
    for prefix in ("sqlite+aiosqlite:///", "sqlite:///"):
        if url.startswith(prefix):
            raw = url[len(prefix) :]
            break
    Path(raw).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(raw)
    if _try_load_vec():
        import sqlite_vec

        conn.enable_load_extension(True)
        sqlite_vec.load(conn)
        conn.enable_load_extension(False)
    return conn


def _ensure_table(conn) -> None:
    conn.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS event_vecs USING vec0("
        "event_id TEXT PRIMARY KEY, embedding FLOAT[768])"
    )
    conn.commit()


def _serialize(vector: list[float]) -> bytes:
    return struct.pack(f"{len(vector)}f", *vector)


def _embedding_dim() -> int:
    return 768  # nomic-embed-text


async def backfill_embeddings(batch_size: int = 40) -> int:
    """Embed events lacking vectors. Returns number embedded (0 on any failure)."""
    from app.modules.ai.ollama_client import ollama

    if not _try_load_vec() or not await ollama.is_available():
        return 0

    missing = await _events_missing_embeddings(limit=batch_size)
    if not missing:
        return 0

    texts = [_event_text(event) for event in missing]
    vectors = await ollama.embed(texts)
    if not vectors or len(vectors) != len(missing):
        return 0

    conn = _connect()
    try:
        _ensure_table(conn)
        existing = {
            row[0]
            for row in conn.execute("SELECT event_id FROM event_vecs").fetchall()
        }
        inserted = 0
        for event, vector in zip(missing, vectors):
            event_id = str(event.id)
            if event_id in existing or len(vector) != _embedding_dim():
                continue
            conn.execute("DELETE FROM event_vecs WHERE event_id = ?", (event_id,))
            conn.execute(
                "INSERT INTO event_vecs(event_id, embedding) VALUES (?, ?)",
                (event_id, _serialize(vector)),
            )
            inserted += 1
        conn.commit()
        if inserted:
            logger.info("semantic: embedded %d events", inserted)
        return inserted
    finally:
        conn.close()


async def _events_missing_embeddings(limit: int):
    from sqlalchemy import select

    from app.db.session import SessionLocal
    from app.models.event import Event

    conn = _connect()
    try:
        _ensure_table(conn)
        have = {row[0] for row in conn.execute("SELECT event_id FROM event_vecs").fetchall()}
    finally:
        conn.close()

    async with SessionLocal() as session:
        rows = (
            await session.execute(select(Event).order_by(Event.occurred_at.desc()).limit(500))
        ).scalars().all()
    missing = [e for e in rows if str(e.id) not in have]
    return missing[:limit]


def _event_text(event) -> str:
    parts = [event.title, event.type, event.severity]
    if event.description:
        parts.append(event.description)
    if event.lat is not None and event.lon is not None:
        parts.append(f"location {event.lat:.2f},{event.lon:.2f}")
    return " | ".join(str(p) for p in parts)


async def semantic_search(query: str, limit: int = 10) -> list[dict] | None:
    """KNN search. Returns [{event_id, distance}] or None when unavailable."""
    from app.modules.ai.ollama_client import ollama

    if not _try_load_vec() or not await ollama.is_available():
        return None

    vectors = await ollama.embed([query])
    if not vectors or len(vectors[0]) != _embedding_dim():
        return None

    conn = _connect()
    try:
        _ensure_table(conn)
        rows = conn.execute(
            "SELECT event_id, distance FROM event_vecs "
            "WHERE embedding MATCH ? ORDER BY distance LIMIT ?",
            (_serialize(vectors[0]), limit),
        ).fetchall()
        return [{"event_id": row[0], "distance": float(row[1])} for row in rows]
    except Exception:  # noqa: BLE001
        logger.exception("semantic search failed")
        return None
    finally:
        conn.close()
