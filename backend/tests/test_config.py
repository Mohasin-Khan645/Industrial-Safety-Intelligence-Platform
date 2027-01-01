import base64
import os
import secrets
from pathlib import Path
from unittest.mock import patch

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.main import main


def test_env_example_matches_development_defaults() -> None:
    example = Path(__file__).resolve().parents[1] / ".env.example"
    assert example.is_file()
    assert Settings(_env_file=example) == Settings(_env_file=None)


def test_local_settings_and_environment_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        'ORAF_APP_NAME=Demo API\nORAF_PORT=8001\nORAF_CORS_ORIGINS=["https://ui.example.org/"]\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("ORAF_PORT", "9000")
    settings = Settings(_env_file=env_file)
    assert settings.app_name == "Demo API"
    assert settings.port == 9000
    assert settings.cors_origins == ["https://ui.example.org"]


@pytest.mark.parametrize(
    "values",
    [
        {"environment": "staging"},
        {"app_name": "  "},
        {"port": 0},
        {"port": 65536},
        {"host": "http://localhost"},
        {"api_prefix": "api"},
        {"api_prefix": "/api/"},
        {"log_level": "VERBOSE"},
        {"environment": "production"},
        {"environment": "production", "cors_origins": [], "debug": True},
    ],
)
def test_invalid_settings_fail_early(values: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **values)


@pytest.mark.parametrize(
    "origin",
    [
        "*",
        "https://*.test",
        "ftp://example.org",
        "https://user:pass@example.org",
        "https://example.org/api",
        "https://example.org?key=value",
        "https://example.org#fragment",
        "https://example.org/../",
        "https://example.org:99999",
    ],
)
def test_cors_requires_concrete_origins(origin: str) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, cors_origins=[origin])


def test_production_denies_cross_origin_access_with_empty_list() -> None:
    with patch.dict(
        os.environ,
        ORAF_ENVIRONMENT="production",
        ORAF_CORS_ORIGINS="[]",
        ORAF_JWT_SIGNING_KEY=secrets.token_urlsafe(48),
    ):
        assert Settings(_env_file=None).cors_origins == []


def test_camera_encryption_key_accepts_only_32_byte_urlsafe_key() -> None:
    key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
    assert Settings(_env_file=None, camera_encryption_key=key).camera_encryption_key is not None
    with pytest.raises(ValidationError):
        Settings(_env_file=None, camera_encryption_key="not-a-real-key")


def test_s3_endpoint_requires_https_in_production() -> None:
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            environment="production",
            cors_origins=[],
            jwt_signing_key=secrets.token_urlsafe(48),
            evidence_storage_provider="s3",
            evidence_s3_bucket="private-evidence",
            evidence_s3_endpoint_url="http://storage.example.test",
        )


def test_server_uses_validated_settings() -> None:
    settings = Settings(_env_file=None, host="0.0.0.0", port=8081, log_level="WARNING")
    with patch("app.main.Settings", return_value=settings), patch("app.main.uvicorn.run") as run:
        main()
    assert run.call_args.kwargs == {
        "host": "0.0.0.0",
        "port": 8081,
        "log_level": "warning",
        "access_log": False,
    }
