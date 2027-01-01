import secrets
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from starlette.types import Message

from app.core.config import Settings
from app.main import create_app

pytestmark = pytest.mark.anyio


async def test_factory_creates_independent_apps(app: FastAPI, settings: Settings) -> None:
    other = create_app(settings)
    assert app is not other
    assert app.title == settings.app_name
    assert app.version == settings.app_version
    assert app.state.ready is False
    async with app.router.lifespan_context(app):
        assert app.state.ready is True
        assert other.state.ready is False
    assert app.state.ready is False


async def test_asgi_lifespan_passes_through_middleware(app: FastAPI) -> None:
    events = iter(["lifespan.startup", "lifespan.shutdown"])
    observed: list[tuple[str, bool]] = []

    async def receive() -> Message:
        return {"type": next(events)}

    async def send(message: Message) -> None:
        observed.append((message["type"], app.state.ready))

    await app({"type": "lifespan", "state": {}}, receive, send)
    assert observed == [
        ("lifespan.startup.complete", True),
        ("lifespan.shutdown.complete", False),
    ]


async def test_live(client: AsyncClient) -> None:
    response = await client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "alive"}


async def test_missing_database(client: AsyncClient) -> None:
    response = await client.get("/health/ready")
    assert response.status_code == 503
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {
        "status": "not_ready",
        "application": "ready",
        "dependencies": {
            "postgresql": "not_configured",
            "object_storage": "not_configured",
            "yolo": "not_configured",
        },
    }


async def test_readiness_recovers_without_restart(app: FastAPI, client: AsyncClient) -> None:
    database = AsyncMock()
    database.is_healthy.side_effect = [False, True]
    app.state.database = database
    assert (await client.get("/health/live")).status_code == 200
    database.is_healthy.assert_not_awaited()
    assert (await client.get("/health/ready")).status_code == 503
    response = await client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "application": "ready",
        "dependencies": {
            "postgresql": "healthy",
            "object_storage": "not_configured",
            "yolo": "not_configured",
        },
    }
    assert database.is_healthy.await_count == 2


async def test_readiness_reports_storage_failure_separately(
    app: FastAPI, client: AsyncClient
) -> None:
    database = AsyncMock()
    database.is_healthy.return_value = True
    storage = AsyncMock()
    storage.check.return_value = False
    app.state.ready = True
    app.state.database = database
    app.state.evidence_storage = storage

    response = await client.get("/health/ready")
    assert response.status_code == 503
    assert response.json()["dependencies"] == {
        "postgresql": "healthy",
        "object_storage": "unavailable",
        "yolo": "not_configured",
    }


async def test_readiness_tracks_lifespan(app: FastAPI) -> None:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get("/health/live")).status_code == 200
        before = await client.get("/health/ready")
        assert before.status_code == 503
        assert before.json() == {
            "status": "not_ready",
            "application": "not_ready",
            "dependencies": {
                "postgresql": "not_checked",
                "object_storage": "not_checked",
                "yolo": "not_configured",
            },
        }
        async with app.router.lifespan_context(app):
            assert (await client.get("/health/ready")).json()["application"] == "ready"
        assert (await client.get("/health/ready")).json() == before.json()


async def test_metadata_and_versioning(client: AsyncClient, settings: Settings) -> None:
    response = await client.get("/api/v1/")
    assert response.status_code == 200
    assert response.json() == {"name": settings.app_name, "version": settings.app_version}
    for path in ["/", "/api/", "/api/v2/", "/api/v1/health/live"]:
        assert (await client.get(path)).status_code == 404


async def test_configured_prefix_preserves_probe_paths() -> None:
    app = create_app(Settings(_env_file=None, api_prefix="/gateway/api", app_name="Test API"))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get("/gateway/api/v1/")).json()["name"] == "Test API"
        assert (await client.get("/api/v1/")).status_code == 404
        assert (await client.get("/health/live")).status_code == 200


@pytest.mark.parametrize("environment", ["development", "testing", "production"])
async def test_documentation_access(environment: str) -> None:
    app = create_app(
        Settings(
            _env_file=None,
            environment=environment,
            cors_origins=[],
            jwt_signing_key=secrets.token_urlsafe(48),
        )
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        expected = 200 if environment == "development" else 404
        assert (await client.get("/docs")).status_code == expected
        assert (await client.get("/redoc")).status_code == 404
        schema = await client.get("/openapi.json")
        assert schema.status_code == expected
        if expected == 200:
            paths = set(schema.json()["paths"])
            assert {
                "/api/v1/",
                "/health/live",
                "/health/ready",
                "/api/v1/auth/login",
                "/api/v1/detections",
                "/api/v1/incidents",
                "/api/v1/evidence",
                "/api/v1/evidence/uploads",
                "/api/v1/incidents/{incident_id}/timeline",
            } <= paths
            assert all(path.startswith(("/api/v1/", "/health/")) for path in paths)
