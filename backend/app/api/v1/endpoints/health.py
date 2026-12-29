from fastapi import APIRouter, Request, Response, status

from app.db.engine import Database
from app.schemas.health import DependencyStatus, Liveness, Readiness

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
    if not started:
        dependencies = DependencyStatus(postgresql="not_checked")
    elif database is None:
        dependencies = DependencyStatus(postgresql="not_configured")
    elif await database.is_healthy():
        dependencies = DependencyStatus(postgresql="healthy")
    else:
        dependencies = DependencyStatus(postgresql="unavailable")

    healthy = dependencies.postgresql == "healthy"
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return Readiness(
        status="ready" if healthy else "not_ready",
        application="ready" if started else "not_ready",
        dependencies=dependencies,
    )
