import asyncio
from contextlib import asynccontextmanager
from io import StringIO
from pathlib import Path
from shutil import copytree

import pytest
from alembic import command
from alembic.config import Config
from fastapi import Request
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import InvalidRequestError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.engine import Database
from app.db.session import SessionDep, get_session
from app.main import create_app

pytestmark = pytest.mark.integration


def test_migrate_fresh_database(
    postgres_settings: Settings, alembic_ini: Path, tmp_path: Path
) -> None:
    output = StringIO()
    config = Config(alembic_ini, stdout=output)
    config.attributes["settings"] = postgres_settings
    # Exercise the template and autogeneration without writing to the source tree.
    migrations = copytree(alembic_ini.parent / "migrations", tmp_path / "migrations")
    config.set_main_option("script_location", str(migrations))
    command.current(config)
    assert "0001" not in output.getvalue()
    command.upgrade(config, "head")
    command.current(config)
    assert "0009 (head)" in output.getvalue()
    command.downgrade(config, "0001")
    command.upgrade(config, "head")
    command.check(config)
    generated = command.revision(config, message="check template", autogenerate=True)
    assert generated.down_revision == "0009"


@pytest.mark.anyio
async def test_real_database_readiness(postgres_settings: Settings) -> None:
    app = create_app(postgres_settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        response = await client.get("/health/ready")
        assert response.status_code == 200
        assert response.json()["dependencies"]["postgresql"] == "healthy"
        assert response.json()["dependencies"]["object_storage"] == "not_configured"
        assert app.state.database.engine.pool.checkedout() == 0


@pytest.mark.anyio
async def test_development_sql_echo_hides_bound_values(
    postgres_settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    settings = Settings(
        _env_file=None,
        database_url=postgres_settings.database_url,
        environment="development",
        db_echo=True,
    )
    database = Database(settings)
    try:
        async with database.sessions() as session:
            result = await session.scalar(
                text("SELECT CAST(:value AS TEXT)"), {"value": "private-parameter"}
            )
            assert result == "private-parameter"
    finally:
        await database.dispose()
    assert "SELECT CAST" in caplog.text
    assert "private-parameter" not in caplog.text
    assert "postgresql+asyncpg://" not in caplog.text


@pytest.mark.anyio
async def test_concurrent_requests_own_different_sessions(postgres_settings: Settings) -> None:
    app = create_app(postgres_settings)
    sessions: list[AsyncSession] = []
    both_active = asyncio.Barrier(2)

    @app.get("/session")
    async def use_session(session: SessionDep) -> int:
        sessions.append(session)
        pid = await session.scalar(text("SELECT pg_backend_pid()"))
        await asyncio.wait_for(both_active.wait(), timeout=5)
        return pid

    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        first, second = await asyncio.gather(client.get("/session"), client.get("/session"))
        assert first.status_code == second.status_code == 200
        assert first.json() != second.json()
        assert sessions[0] is not sessions[1]
        for session in sessions:
            with pytest.raises(InvalidRequestError):
                await session.begin()
        assert app.state.database.engine.pool.checkedout() == 0


@pytest.mark.anyio
async def test_failed_transaction_releases_single_connection(postgres_settings: Settings) -> None:
    settings = postgres_settings.model_copy(update={"db_pool_size": 1, "db_max_overflow": 0})
    app = create_app(settings)

    @app.get("/divide")
    async def divide(session: SessionDep, divisor: int) -> int:
        return await session.scalar(text("SELECT 12 / :divisor"), {"divisor": divisor})

    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        failed = await client.get("/divide?divisor=0")
        assert failed.status_code == 500
        assert failed.json()["code"] == "internal_error"
        assert "division" not in failed.text
        assert app.state.database.engine.pool.checkedout() == 0
        success = await client.get("/divide?divisor=3")
        assert success.status_code == 200
        assert success.json() == 4


@pytest.mark.anyio
async def test_only_committed_writes_survive_session_exit(postgres_settings: Settings) -> None:
    # PostgreSQL temporary tables belong to a connection. Reuse one for all three sessions.
    settings = postgres_settings.model_copy(update={"db_pool_size": 1, "db_max_overflow": 0})
    app = create_app(settings)
    request = Request({"type": "http", "app": app})
    open_session = asynccontextmanager(get_session)
    async with app.router.lifespan_context(app):
        async with open_session(request) as session, session.begin():
            await session.execute(text("CREATE TEMP TABLE transaction_probe (value INTEGER)"))
            await session.execute(text("INSERT INTO transaction_probe VALUES (1)"))

        async with open_session(request) as session:
            await session.execute(text("INSERT INTO transaction_probe VALUES (2)"))

        async with open_session(request) as session:
            values = await session.scalars(text("SELECT value FROM transaction_probe"))
            assert values.all() == [1]
