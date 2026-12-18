"""Read-only ``camera_catalog`` view: live public HLS cameras in globe shape.

The globe endpoints (list/clusters/etag) query this view. The view itself is
created by `app.db.bootstrap` — this module only provides the SQLAlchemy
mapping (a standalone MetaData entry so `Base.metadata.create_all` never tries
to build it as a table).
"""

from sqlalchemy import Column, DateTime, Float, Integer, MetaData, String, Table
from sqlalchemy.orm import registry

from app.models.public_camera import PublicCamera  # noqa: F401  (ensures mapping import order)

_view_metadata = MetaData()

camera_catalog = Table(
    "camera_catalog",
    _view_metadata,
    # '<source>:<native_id>' e.g. 'caltrans:d7-1069'
    Column("canonical", String(140), primary_key=True),
    Column("src", String(48)),
    Column("num_id", Integer),          # legacy Windy id column (unused; null)
    Column("public_uid", String(36)),   # PublicCamera uid
    Column("title", String(500)),
    Column("place", String(255)),
    # 'active' | 'inactive' — unified liveness wording
    Column("status", String(16)),
    Column("views", Integer),
    Column("tracked", Integer),
    Column("lat", Float),
    Column("lon", Float),
    # hls (live streams only)
    Column("media", String(16)),
    Column("thumb", String(1000)),
    Column("preview", String(1000)),
    Column("player", String(1000)),
    Column("camera_id", String(36)),
    Column("refreshed_at", DateTime),
    Column("attribution", String(255)),
    info={"is_view": True},
)


class CameraCatalogRow:
    """One merged catalog row (read-only)."""


registry().map_imperatively(CameraCatalogRow, camera_catalog)
