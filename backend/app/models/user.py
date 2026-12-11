"""User model for fastapi-users (JWT auth).

Phase 6 adds roles (admin/analyst/viewer), audit logging, and encryption.
"""

import uuid

from fastapi_users.db import SQLAlchemyBaseUserTableUUID
from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class User(SQLAlchemyBaseUserTableUUID, Base):
    __tablename__ = "user"

    # `email`, `hashed_password`, `is_active`, `is_superuser`, `is_verified`, `id`
    # come from SQLAlchemyBaseUserTableUUID.

    display_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # viewer | analyst | admin (superusers are always admin)
    role: Mapped[str] = mapped_column(String(16), default="analyst")
