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
    geo,
    notify,
    publiccams,
    simulation,
    workspace,
    sources,
    system,
    worldcams,
)

api_router = APIRouter()
api_router.include_router(system.router)
api_router.include_router(dashboard.router)
api_router.include_router(events.router)
api_router.include_router(geo.router)
api_router.include_router(sources.router)
api_router.include_router(alerts.router)
api_router.include_router(notify.router)
api_router.include_router(cameras.router)
api_router.include_router(ai.router)
api_router.include_router(simulation.router)
api_router.include_router(cyber.router)
api_router.include_router(cases.router)
api_router.include_router(admin.router)
api_router.include_router(worldcams.router)
api_router.include_router(publiccams.router)
api_router.include_router(workspace.router)
