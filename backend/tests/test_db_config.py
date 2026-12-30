import secrets

import pytest
from pydantic import ValidationError

from app.core.config import Settings

VALID_URL = "postgresql+asyncpg://oraf:p%40ss%25word@localhost:5432/oraf_test?ssl=require"


def test_database_configuration_is_optional_and_secret() -> None:
    unconfigured = Settings(_env_file=None)
    assert unconfigured.database_url is None
    with pytest.raises(ValueError, match="ORAF_DATABASE_URL"):
        unconfigured.require_database_url()

    settings = Settings(_env_file=None, database_url=VALID_URL)
    url = settings.require_database_url()
    assert url.password == "p@ss%word"
    assert url.query["ssl"] == "require"
    assert "p%40ss" not in repr(settings)
    assert "database_url" not in settings.model_dump()


@pytest.mark.parametrize("prefix", ["", "ORAF_"])
def test_database_environment_variables(prefix: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(f"{prefix}DATABASE_URL", VALID_URL)
    monkeypatch.setenv(f"{prefix}DB_POOL_SIZE", "4")
    monkeypatch.setenv(f"{prefix}DB_MAX_OVERFLOW", "0")
    monkeypatch.setenv(f"{prefix}DB_POOL_TIMEOUT", "2.5")
    monkeypatch.setenv(f"{prefix}DB_POOL_RECYCLE", "900")
    monkeypatch.setenv(f"{prefix}DB_CHECK_TIMEOUT", "1")
    monkeypatch.setenv(f"{prefix}DB_ECHO", "true")
    settings = Settings(_env_file=None)
    assert settings.require_database_url().database == "oraf_test"
    assert settings.db_pool_size == 4
    assert settings.db_max_overflow == 0
    assert settings.db_pool_timeout == 2.5
    assert settings.db_pool_recycle == 900
    assert settings.db_check_timeout == 1
    assert settings.db_echo is True


def test_project_variables_have_priority(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "invalid")
    monkeypatch.setenv("ORAF_DATABASE_URL", VALID_URL)
    assert Settings(_env_file=None).require_database_url().host == "localhost"


@pytest.mark.parametrize(
    "url",
    [
        "",
        "not-a-url",
        "sqlite:///db",
        "postgresql://user@host/db",
        "postgresql+asyncpg://user:private-value@host:bad/db",
        "postgresql+asyncpg://user:private-value@host:65536/db",
        "postgresql+asyncpg://user:private-value@/db",
        "postgresql+asyncpg://user:private-value@host/",
        "postgresql+asyncpg://user:private-value@host/db?password=other",
        "postgresql+asyncpg://user:private-value@host/db?ssl=invalid",
    ],
)
def test_invalid_urls_fail_without_disclosing_values(url: str) -> None:
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, database_url=url)
    assert "private-value" not in str(error.value)


@pytest.mark.parametrize(
    "field,value",
    [
        ("db_pool_size", 0),
        ("db_max_overflow", -1),
        ("db_pool_timeout", 0),
        ("db_pool_timeout", float("inf")),
        ("db_pool_recycle", -1),
        ("db_check_timeout", 0),
    ],
)
def test_invalid_pool_settings(field: str, value: float) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **{field: value})


@pytest.mark.parametrize("environment", ["testing", "production"])
def test_echo_restricted_to_development(environment: str) -> None:
    assert not Settings(
        _env_file=None,
        environment=environment,
        cors_origins=[],
        jwt_signing_key=secrets.token_urlsafe(48),
    ).db_echo
    with pytest.raises(ValidationError, match="SQL echo"):
        Settings(_env_file=None, environment=environment, cors_origins=[], db_echo=True)
