"""ORACULIS — FastAPI application entry point."""

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from app.api.v1.router import api_router
from app.auth.router import build_auth_routers
from app.core.config import settings
from app.core.logging import setup_logging
from app.core.metrics import metrics
from app.db.bootstrap import run_startup_seeds
from app.db.session import engine
from app.modules.vision.manager import camera_manager
from app.workers.scheduler import create_scheduler

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    logger.info(
        "ORACULIS %s starting (environment=%s)", settings.version, settings.environment
    )

    # Dev convenience: create tables + FTS5 triggers. Use Alembic for real migrations.
    if settings.auto_create_tables:
        from app.db.base import Base
        import app.models  # noqa: F401

        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        logger.info("Database tables ensured (auto_create_tables=true)")

    await run_startup_seeds()

    # Phase 7: surface every registered public-cam source in the panel,
    # including keyed ones still waiting for credentials.
    if settings.publiccams_enabled:
        from app.modules.publiccams.base import seed_registry_rows

        try:
            await seed_registry_rows()
        except Exception:  # noqa: BLE001 - panel visibility must not block boot
            logger.exception("publiccam registry seed failed")

    scheduler = None
    if settings.start_scheduler:
        scheduler = create_scheduler()
        scheduler.start()
        logger.info("Scheduler started")
    else:
        logger.info("Scheduler disabled (ORACULIS_START_SCHEDULER=false)")

    # Phase 2: camera capture workers
    await camera_manager.start()

    yield

    await camera_manager.stop()
    if scheduler is not None:
        scheduler.shutdown(wait=False)
    await engine.dispose()
    logger.info("ORACULIS stopped")


app = FastAPI(
    title="ORACULIS API",
    version=settings.version,
    description="AI-Powered Visual & Geospatial Intelligence Platform",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
# Large payloads (the 60k+ cam GeoJSON, exports) compress ~85-90% on the wire.
app.add_middleware(GZipMiddleware, minimum_size=1000)


# API request monitoring (#159): process-local aggregates, no dependencies.
@app.middleware("http")
async def metrics_middleware(request, call_next):
    started = time.perf_counter()
    response = await call_next(request)
    metrics.record(
        request.method,
        request.url.path,
        response.status_code,
        (time.perf_counter() - started) * 1000,
    )
    return response


# Audit logging middleware (#137): records every API request (best-effort).
@app.middleware("http")
async def audit_middleware(request, call_next):
    response = await call_next(request)
    try:
        from app.db.session import SessionLocal
        from app.models.cyber import AuditLog

        path = request.url.path
        if path.startswith(("/api/", "/auth")):
            async with SessionLocal() as session:
                session.add(
                    AuditLog(
                        method=request.method,
                        path=path[:255],
                        status_code=response.status_code,
                        ip=(request.client.host if request.client else None),
                    )
                )
                await session.commit()
    except Exception:  # noqa: BLE001
        pass  # audit must never break the request
    return response

app.include_router(api_router, prefix="/api/v1")

# Auth: POST /auth/jwt/login, POST /auth/register, GET /users/me, ...
for prefix, auth_router in build_auth_routers():
    app.include_router(auth_router, prefix=prefix)


@app.get("/")
async def root() -> dict:
    return {
        "app": settings.app_name,
        "version": settings.version,
        "docs": "/docs",
        "api": "/api/v1",
    }
