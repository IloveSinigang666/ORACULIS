"""Local SQLite snapshot backups (#132).

Uses the SQLite online backup API (safe with WAL + concurrent writers) to write
timestamped `.db` snapshots under `data/backups/`, then prunes to the newest
`ORACULIS_BACKUP_RETENTION` files. Litestream remains an optional deployment
upgrade for continuous replication; these snapshots give a zero-dependency
local restore point.
"""

from __future__ import annotations

import logging
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from app.core.config import settings

logger = logging.getLogger(__name__)

_NAME_RE = re.compile(r"^[A-Za-z0-9._-]+\.db$")


def _db_path() -> Path | None:
    url = settings.database_url
    for prefix in ("sqlite+aiosqlite:///", "sqlite:///"):
        if url.startswith(prefix):
            raw = url[len(prefix) :]
            if not raw or raw == ":memory:":
                return None
            return Path(raw)
    return None


def backup_dir() -> Path:
    return Path(settings.backup_dir)


def create_backup() -> dict:
    source_path = _db_path()
    if source_path is None:
        raise RuntimeError("Backups require a file-backed SQLite database")

    backup_dir().mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target_path = backup_dir() / f"oraculis-{stamp}.db"

    source = sqlite3.connect(str(source_path), timeout=10)
    target = sqlite3.connect(str(target_path), timeout=10)
    try:
        with target:
            source.backup(target)
    finally:
        target.close()
        source.close()

    pruned = prune_backups()
    result = {
        "name": target_path.name,
        "size_bytes": target_path.stat().st_size,
        "created_at": stamp,
        "pruned": pruned,
    }
    logger.info("backup created: %s (%d bytes)", target_path.name, result["size_bytes"])
    return result


def list_backups() -> list[dict]:
    if not backup_dir().exists():
        return []
    items = []
    for path in sorted(backup_dir().glob("oraculis-*.db"), reverse=True):
        stat = path.stat()
        items.append(
            {
                "name": path.name,
                "size_bytes": stat.st_size,
                "modified_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
            }
        )
    return items


def prune_backups() -> int:
    retention = max(1, settings.backup_retention)
    paths = sorted(backup_dir().glob("oraculis-*.db"), reverse=True)
    removed = 0
    for path in paths[retention:]:
        try:
            path.unlink()
            removed += 1
        except OSError:
            logger.warning("could not prune backup %s", path)
    return removed


def resolve_backup(name: str) -> Path:
    if not _NAME_RE.match(name):
        raise ValueError("Invalid backup name")
    path = backup_dir() / name
    if not path.exists() or path.parent.resolve() != backup_dir().resolve():
        raise FileNotFoundError(name)
    return path


def delete_backup(name: str) -> bool:
    try:
        resolve_backup(name).unlink()
        return True
    except (FileNotFoundError, ValueError):
        return False


async def run_backup_job() -> None:
    """Scheduled snapshot job (never crashes the scheduler)."""
    try:
        create_backup()
    except Exception:  # noqa: BLE001
        logger.exception("scheduled backup failed")
