from fastapi import APIRouter, Request

from app.api.v1.endpoints import (
    alerts,
    auth,
    cameras,
    detections,
    evidence,
    facilities,
    health,
    incidents,
    notifications,
)
from app.schemas.health import ServiceInfo


def api_router(prefix: str) -> APIRouter:
    router = APIRouter()
    # Infrastructure probes have stable paths, independent of the business API.
    router.include_router(health.router)
    router.include_router(v1, prefix=prefix)
    return router


v1 = APIRouter(prefix="/v1")
v1.include_router(auth.router)
v1.include_router(facilities.router)
v1.include_router(cameras.router)
v1.include_router(detections.router)
v1.include_router(incidents.router)
v1.include_router(alerts.router)
v1.include_router(notifications.router)
v1.include_router(evidence.router)


@v1.get("/", tags=["service"])
async def service_info(request: Request) -> ServiceInfo:
    """Identify the running API without exposing private configuration."""
    return ServiceInfo(name=request.app.title, version=request.app.version)
