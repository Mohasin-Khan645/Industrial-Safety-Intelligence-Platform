from fastapi import APIRouter, Request, Response, status

from app.db.engine import Database
from app.schemas.health import DependencyStatus, Liveness, Readiness
from app.services.evidence_storage import EvidenceStorageError

router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live")
async def live() -> Liveness:
    """The HTTP process can respond. No dependency checks are performed."""
    return Liveness()


@router.get("/ready", responses={503: {"model": Readiness}})
async def ready(request: Request, response: Response) -> Readiness:
    """Check PostgreSQL on every request once application startup has completed."""
    response.headers["Cache-Control"] = "no-store"
    started: bool = request.app.state.ready
    database: Database | None = request.app.state.database
    storage = request.app.state.evidence_storage
    if not started:
        postgresql = "not_checked"
    elif database is None:
        postgresql = "not_configured"
    elif await database.is_healthy():
        postgresql = "healthy"
    else:
        postgresql = "unavailable"

    storage_status = "not_checked"
    if started:
        if storage is None:
            storage_status = "not_configured"
        else:
            try:
                storage_status = "healthy" if await storage.check() else "unavailable"
            except EvidenceStorageError:
                storage_status = "unavailable"
    dependencies = DependencyStatus(postgresql=postgresql, object_storage=storage_status)
    healthy = dependencies.postgresql == "healthy" and storage_status in {
        "healthy",
        "not_configured",
    }
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return Readiness(
        status="ready" if healthy else "not_ready",
        application="ready" if started else "not_ready",
        dependencies=dependencies,
    )
