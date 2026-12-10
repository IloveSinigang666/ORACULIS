from fastapi import APIRouter

from app.api.v1 import (
    admin,
    ai,
    alerts,
    cameras,
    cases,
    cyber,
    dashboard,
    events,
    simulation,
    sources,
    system,
    worldcams,
)

api_router = APIRouter()
api_router.include_router(system.router)
api_router.include_router(dashboard.router)
api_router.include_router(events.router)
api_router.include_router(sources.router)
api_router.include_router(alerts.router)
api_router.include_router(cameras.router)
api_router.include_router(ai.router)
api_router.include_router(simulation.router)
api_router.include_router(cyber.router)
api_router.include_router(cases.router)
api_router.include_router(admin.router)
api_router.include_router(worldcams.router)
