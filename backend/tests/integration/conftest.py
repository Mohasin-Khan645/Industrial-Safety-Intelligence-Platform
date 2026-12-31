"""Each integration run owns an ephemeral server, independent of development settings."""

import asyncio
import os
import secrets
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import asyncpg
import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy.engine import make_url

from app.core.config import Settings


def docker(*arguments: str, **environment: str) -> str:
    result = subprocess.run(
        ["docker", *arguments],
        env={**os.environ, **environment},
        check=True,
        capture_output=True,
        text=True,
        timeout=120,
    )
    return result.stdout.strip()


@pytest.fixture(scope="session")
def postgres_url(pytestconfig: pytest.Config) -> Iterator[SecretStr]:
    if not pytestconfig.getoption("--postgres"):
        pytest.skip("Pass --postgres to start the disposable PostgreSQL integration database")

    password = secrets.token_hex(24)
    container = docker(
        "run",
        "--detach",
        "--rm",
        "--tmpfs",
        "/var/lib/postgresql/data",
        "--publish",
        "127.0.0.1::5432",
        "--env",
        "POSTGRES_PASSWORD",
        "--env",
        "POSTGRES_USER=oraf_test",
        "--env",
        "POSTGRES_DB=oraf_test",
        "postgres:17-bookworm",
        POSTGRES_PASSWORD=password,
    )
    try:
        port = int(docker("port", container, "5432/tcp").rsplit(":", 1)[1])
        deadline = time.monotonic() + 60
        while True:
            try:
                docker("exec", container, "pg_isready", "-h", "127.0.0.1", "-U", "oraf_test")
                break
            except subprocess.CalledProcessError:
                if time.monotonic() >= deadline:
                    pytest.fail("Disposable PostgreSQL server did not become ready")
                time.sleep(0.5)
        yield SecretStr(f"postgresql+asyncpg://oraf_test:{password}@127.0.0.1:{port}/oraf_test")
    finally:
        docker("stop", container)


@pytest.fixture
def postgres_settings(postgres_url: SecretStr) -> Iterator[Settings]:
    root_url = make_url(postgres_url.get_secret_value())
    database_name = f"oraf_test_{uuid4().hex[:16]}"

    async def create_database() -> None:
        connection = await asyncpg.connect(
            host=root_url.host,
            port=root_url.port,
            user=root_url.username,
            password=root_url.password,
            database=root_url.database,
        )
        try:
            await connection.execute(f'CREATE DATABASE "{database_name}"')
        finally:
            await connection.close()

    async def drop_database() -> None:
        connection = await asyncpg.connect(
            host=root_url.host,
            port=root_url.port,
            user=root_url.username,
            password=root_url.password,
            database=root_url.database,
        )
        try:
            await connection.execute(f'DROP DATABASE IF EXISTS "{database_name}"')
        finally:
            await connection.close()

    asyncio.run(create_database())
    database_url = root_url.set(database=database_name).render_as_string(hide_password=False)
    settings = Settings(_env_file=None, database_url=database_url, environment="testing")
    try:
        yield settings
    finally:
        asyncio.run(drop_database())


@pytest.fixture
def migrated_postgres_settings(postgres_settings: Settings, alembic_ini: Path) -> Settings:
    migration_config = Config(alembic_ini)
    migration_config.attributes["settings"] = postgres_settings
    command.upgrade(migration_config, "head")
    return postgres_settings
