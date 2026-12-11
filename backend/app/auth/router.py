"""fastapi-users wiring: JWT bearer auth + routers.

Phase 6 replaces open endpoints with RBAC dependencies (admin/analyst/viewer).
"""

import uuid

from fastapi import APIRouter
from fastapi_users import FastAPIUsers
from fastapi_users.authentication import AuthenticationBackend, BearerTransport, JWTStrategy

from app.auth.manager import get_user_manager
from app.auth.schemas import UserCreate, UserRead, UserUpdate
from app.core.config import settings
from app.models.user import User

bearer_transport = BearerTransport(tokenUrl="auth/jwt/login")


def get_jwt_strategy() -> JWTStrategy:
    return JWTStrategy(
        secret=settings.secret_key,
        lifetime_seconds=settings.access_token_lifetime_minutes * 60,
    )


auth_backend = AuthenticationBackend(
    name="jwt",
    transport=bearer_transport,
    get_strategy=get_jwt_strategy,
)

fastapi_users = FastAPIUsers[User, uuid.UUID](get_user_manager, [auth_backend])

current_active_user = fastapi_users.current_user(active=True)
current_superuser = fastapi_users.current_user(active=True, superuser=True)
# Optional variant used by the RBAC dependency (no token = anonymous).
optional_user = fastapi_users.current_user(active=True, optional=True)


def build_auth_routers() -> list[tuple[str, APIRouter]]:
    """Routers with the prefixes they must be mounted under:
    POST /auth/jwt/login · POST /auth/register · GET /users/me"""
    return [
        ("/auth/jwt", fastapi_users.get_auth_router(auth_backend)),
        ("/auth", fastapi_users.get_register_router(UserRead, UserCreate)),
        ("/users", fastapi_users.get_users_router(UserRead, UserUpdate)),
    ]
