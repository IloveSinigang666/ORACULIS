from fastapi import APIRouter

from app.api.v1 import alerts, cameras, dashboard, events, sources, system

api_router = APIRouter()
api_router.include_router(system.router)
api_router.include_router(dashboard.router)
api_router.include_router(events.router)
api_router.include_router(sources.router)
api_router.include_router(alerts.router)
api_router.include_router(cameras.router)
