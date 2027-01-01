import asyncio
import subprocess
import sys
from unittest.mock import AsyncMock, patch

import pytest
from asyncpg import InvalidPasswordError
from fastapi import FastAPI, Request
from httpx import ASGITransport, AsyncClient
from sqlalchemy.exc import InvalidRequestError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.db.engine import Database
from app.db.session import SessionDep, get_session
from app.main import create_app


def test_import_does_not_create_an_engine() -> None:
    source = """
from unittest.mock import patch
with patch("sqlalchemy.ext.asyncio.create_async_engine") as create:
    import app.main
    create.assert_not_called()
"""
    subprocess.run([sys.executable, "-c", source], check=True)


@pytest.mark.anyio
async def test_lifespan_owns_lazy_engine_and_factory(db_settings: Settings) -> None:
    app = create_app(db_settings)
    assert app.state.database is None
    with patch("asyncpg.connect") as connect, patch.object(AsyncEngine, "dispose") as dispose:
        async with app.router.lifespan_context(app):
            database = app.state.database
            assert isinstance(database.engine, AsyncEngine)
            assert isinstance(database.sessions, async_sessionmaker)
            assert database.engine.pool.size() == db_settings.db_pool_size
            assert database.engine.sync_engine.hide_parameters
            assert not database.engine.echo
            async with database.sessions() as session:
                assert session.bind is database.engine
            connect.assert_not_called()
            dispose.assert_not_awaited()
        dispose.assert_awaited_once()
    assert app.state.database is None


@pytest.mark.anyio
async def test_session_rolls_back_and_closes_on_failure(db_settings: Settings) -> None:
    app = create_app(db_settings)
    async with app.router.lifespan_context(app):
        dependency = get_session(Request({"type": "http", "app": app}))
        session = await anext(dependency)
        assert isinstance(session, AsyncSession)
        await session.begin()
        with patch.object(session, "rollback", wraps=session.rollback) as rollback:
            with pytest.raises(RuntimeError, match="intentional"):
                await dependency.athrow(RuntimeError("intentional"))
            rollback.assert_awaited_once()
        assert not session.in_transaction()
        with pytest.raises(InvalidRequestError):
            await session.begin()


@pytest.mark.anyio
async def test_session_dependency_refuses_missing_configuration(
    app: FastAPI, client: AsyncClient
) -> None:
    @app.get("/requires-session")
    async def requires_session(session: SessionDep) -> None:
        pytest.fail("The handler must not run without a database")

    response = await client.get("/requires-session")
    assert response.status_code == 503
    assert response.json()["request_id"] == response.headers["x-request-id"]


@pytest.mark.anyio
@pytest.mark.parametrize("failure", [OSError, InvalidPasswordError, SQLAlchemyError])
async def test_readiness_sanitizes_connection_failures(
    db_settings: Settings, failure: type[Exception], capsys: pytest.CaptureFixture[str]
) -> None:
    app = create_app(db_settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        with patch.object(AsyncEngine, "connect", side_effect=failure("private-value")):
            response = await client.get("/health/ready")
            assert (await client.get("/health/live")).status_code == 200
    assert response.status_code == 503
    assert response.json() == {
        "application": "ready",
        "status": "not_ready",
        "dependencies": {
            "postgresql": "unavailable",
            "object_storage": "not_configured",
            "yolo": "not_configured",
        },
    }
    logs = capsys.readouterr().err
    assert response.headers["x-request-id"] in logs
    for sensitive in ["db.invalid", "private-value", "postgresql+asyncpg", "Traceback"]:
        assert sensitive not in response.text + logs


@pytest.mark.anyio
async def test_check_timeout_includes_slow_query(db_settings: Settings) -> None:
    database = Database(db_settings.model_copy(update={"db_check_timeout": 0.02}))
    with patch.object(AsyncEngine, "connect") as connect:
        connection = connect.return_value.__aenter__.return_value

        async def block_query(statement: object) -> None:
            await asyncio.Event().wait()

        connection.scalar = AsyncMock(side_effect=block_query)
        assert await asyncio.wait_for(database.is_healthy(), timeout=1) is False
        connect.return_value.__aexit__.assert_awaited_once()
    await database.dispose()
