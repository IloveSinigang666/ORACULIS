"""Structured logging setup + an in-memory ring buffer for the admin UI (#163)."""

from __future__ import annotations

import logging
import sys
from collections import deque
from threading import Lock

_FORMAT = "%(asctime)s %(levelname)-7s %(name)s :: %(message)s"

_BUFFER: deque[str] = deque(maxlen=1000)
_BUFFER_LOCK = Lock()


class RingBufferHandler(logging.Handler):
    """Keep the most recent formatted records for `GET /admin/logs`."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            line = self.format(record)
        except Exception:  # noqa: BLE001
            return
        with _BUFFER_LOCK:
            _BUFFER.append(line)


def recent_logs(limit: int = 200, minimum_level: str = "INFO") -> list[str]:
    level = getattr(logging, minimum_level.upper(), logging.INFO)
    with _BUFFER_LOCK:
        lines = list(_BUFFER)
    if level <= logging.INFO:
        return lines[-limit:]
    # The buffer stores formatted strings; re-filter by the level token.
    marker = logging.getLevelName(level)
    return [line for line in lines if f" {marker} " in line or line.endswith(marker)][-limit:]


def setup_logging(level: int = logging.INFO) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter(_FORMAT, datefmt="%Y-%m-%d %H:%M:%S"))

    ring = RingBufferHandler()
    ring.setFormatter(logging.Formatter(_FORMAT, datefmt="%Y-%m-%d %H:%M:%S"))

    root = logging.getLogger()
    root.setLevel(level)
    root.handlers = [handler, ring]

    # Quiet down third-party noise
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("apscheduler").setLevel(logging.WARNING)
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
