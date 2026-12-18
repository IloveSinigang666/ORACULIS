"""All ORM models — importing this package registers them on Base.metadata."""

from app.models.alert import Alert, AlertRule  # noqa: F401
from app.models.camera import Camera  # noqa: F401
from app.models.event import TRANSIENT_EVENT_TYPES, Event  # noqa: F401
from app.models.notify import NotificationChannel, NotificationDelivery  # noqa: F401
from app.models.public_camera import CameraSource, PublicCamera  # noqa: F401
from app.models.report import EventFeedback, Recording  # noqa: F401
from app.models.source import Source  # noqa: F401
from app.models.user import User  # noqa: F401
