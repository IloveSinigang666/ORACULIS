from collections.abc import AsyncGenerator
from pathlib import Path

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings


def _set_sqlite_pragmas(dbapi_connection, _record) -> None:
    """WAL mode + busy timeout: concurrent writers wait instead of failing.

    Required for multi-writer workloads (feeds + cameras + AI jobs writing
    while API requests read). WAL is persistent; the others are per-connection.
    """
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA busy_timeout=30000")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def ensure_sqlite_dir(url: str | None = None) -> None:
    """SQLite needs its parent directory to exist (e.g. ./data/)."""
    url = url or settings.database_url
    for prefix in ("sqlite+aiosqlite:///", "sqlite:///"):
        if url.startswith(prefix):
            raw = url[len(prefix) :]
            if raw and raw != ":memory:":
                Path(raw).parent.mkdir(parents=True, exist_ok=True)
            return


# Ensure the database directory exists before the engine is ever used.
ensure_sqlite_dir()

engine = create_async_engine(settings.database_url, echo=False, future=True)

# Apply pragmas on every new raw connection (sqlite dialect only).
if settings.database_url.startswith("sqlite"):
    event.listen(engine.sync_engine, "connect", _set_sqlite_pragmas)

SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    async with SessionLocal() as session:
        yield session
