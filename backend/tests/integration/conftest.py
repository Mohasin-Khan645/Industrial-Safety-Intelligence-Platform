"""Each integration run owns an ephemeral server, independent of development settings."""

import os
import secrets
import subprocess
import time
from collections.abc import Iterator

import pytest
from pydantic import SecretStr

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
def postgres_settings(postgres_url: SecretStr) -> Settings:
    return Settings(_env_file=None, database_url=postgres_url, environment="testing")
