"""Public camera catalogs: per-source ingest adapters + health probing.

Mirrors the architecture WorldCam uses (per-source adapters over agency feeds,
normalization into one schema, liveness probing) with a local-first twist: no
re-hosting proxy, playback is direct in the browser (feeds are CORS-open) and
tracked snapshot cams join the ORACULIS vision pipeline.
"""

from app.modules.publiccams.base import (  # noqa: F401
    REGISTRY,
    get_source,
    run_probe_cycle,
    run_source_sync,
    sync_all_due,
)
