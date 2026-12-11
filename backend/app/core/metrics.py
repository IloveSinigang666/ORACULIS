"""In-process API request metrics (#159).

Deliberately dependency-free: a process-local aggregate is enough for the
single-node deployment ORACULIS targets (Prometheus/Grafana remain optional,
see the roadmap's deferred upgrades).
"""

from __future__ import annotations

import re
import time
from collections import defaultdict
from threading import Lock

_UUID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_DIGITS_RE = re.compile(r"/\d+(?=/|$)")


def normalise_path(path: str) -> str:
    """Collapse ids so per-entity endpoints aggregate together."""
    path = _UUID_RE.sub(":id", path)
    path = _DIGITS_RE.sub("/:n", path)
    return path


class RequestMetrics:
    def __init__(self) -> None:
        self.started_at = time.time()
        self._lock = Lock()
        self.total = 0
        self.by_status: dict[str, int] = defaultdict(int)
        self.by_method: dict[str, int] = defaultdict(int)
        self.by_path: dict[str, dict] = {}
        self.last_request_at: float | None = None

    def record(self, method: str, path: str, status: int, duration_ms: float) -> None:
        key = normalise_path(path)
        with self._lock:
            self.total += 1
            self.by_status[str(status)] += 1
            self.by_method[method] += 1
            entry = self.by_path.setdefault(key, {"count": 0, "errors": 0, "total_ms": 0.0, "max_ms": 0.0})
            entry["count"] += 1
            if status >= 400:
                entry["errors"] += 1
            entry["total_ms"] += duration_ms
            entry["max_ms"] = max(entry["max_ms"], duration_ms)
            self.last_request_at = time.time()

    def snapshot(self, top: int = 20) -> dict:
        with self._lock:
            paths = sorted(
                (
                    {
                        "path": path,
                        "count": value["count"],
                        "errors": value["errors"],
                        "avg_ms": round(value["total_ms"] / value["count"], 1) if value["count"] else 0,
                        "max_ms": round(value["max_ms"], 1),
                    }
                    for path, value in self.by_path.items()
                ),
                key=lambda item: item["count"],
                reverse=True,
            )[:top]
            return {
                "uptime_seconds": round(time.time() - self.started_at),
                "total": self.total,
                "by_status": dict(self.by_status),
                "by_method": dict(self.by_method),
                "top_paths": paths,
                "last_request_at": self.last_request_at,
            }


metrics = RequestMetrics()
