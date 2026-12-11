"""Role-based access control (#136).

Roles: viewer < analyst < admin. Superusers are always admins. Enforcement is
opt-in via ``ORACULIS_RBAC_ENABLED=true`` so a local single-operator install
continues to work without a login, while shared deployments can lock down the
admin surface.
"""

from __future__ import annotations

from fastapi import Depends, HTTPException, status

from app.auth.router import optional_user
from app.core.config import settings
from app.models.user import User

ROLE_RANK = {"viewer": 1, "analyst": 2, "admin": 3}
VALID_ROLES = tuple(ROLE_RANK)


def effective_role(user: User) -> str:
    if user.is_superuser:
        return "admin"
    role = getattr(user, "role", None) or "analyst"
    return role if role in ROLE_RANK else "analyst"


def has_role(user: User | None, minimum: str) -> bool:
    if user is None:
        return False
    return ROLE_RANK.get(effective_role(user), 0) >= ROLE_RANK.get(minimum, 99)


async def require_admin(user: User | None = Depends(optional_user)) -> User | None:
    """Admin gate for sensitive endpoints (enforced only when RBAC is enabled)."""
    if not settings.rbac_enabled:
        return user
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not has_role(user, "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin role required")
    return user
