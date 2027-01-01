import os
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import create_app

pytest_plugins = ["tests.workplace_api"]


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--postgres", action="store_true", help="Run integration tests in a new Docker container"
    )


@pytest.fixture(autouse=True)
def isolate_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in tuple(os.environ):
        if name.upper().startswith(("ORAF_", "DB_")) or name.upper() == "DATABASE_URL":
            monkeypatch.delenv(name)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def alembic_ini() -> Path:
    return Path(__file__).resolve().parents[1] / "alembic.ini"


@pytest.fixture
def settings() -> Settings:
    return Settings(
        _env_file=None,
        environment="testing",
        cors_origins=["https://ui.example.test"],
        debug=True,
        log_level="DEBUG",
    )


@pytest.fixture
def db_settings() -> Settings:
    return Settings(
        _env_file=None,
        environment="testing",
        database_url="postgresql+asyncpg://user:private-value@db.invalid:5432/test",
    )


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        yield client
