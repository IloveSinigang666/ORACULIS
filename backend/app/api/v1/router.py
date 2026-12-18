from fastapi import APIRouter

from app.api.v1 import (
    alerts,
    cameras,
    dashboard,
    events,
    notify,
    publiccams,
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
api_router.include_router(notify.router)
api_router.include_router(cameras.router)
api_router.include_router(worldcams.router)
api_router.include_router(publiccams.router)
