"""Validate settings once per application, independently of the working directory."""

import base64
import binascii
import re
from pathlib import Path
from typing import Literal, Self

from pydantic import (
    AliasChoices,
    AnyHttpUrl,
    Field,
    IPvAnyAddress,
    SecretStr,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError

from app import __version__


def database_variable(name: str) -> AliasChoices:
    """Prefer project-prefixed variables while accepting conventional deployment names."""
    return AliasChoices(f"ORAF_{name}", name)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ORAF_",
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        extra="forbid",
        str_strip_whitespace=True,
        hide_input_in_errors=True,
        validate_by_name=True,
    )

    app_name: str = Field(default="ORAF-YOLO", min_length=1, max_length=100)
    app_version: str = Field(default=__version__, min_length=1, max_length=64)
    environment: Literal["development", "testing", "production"] = "development"
    debug: bool = False
    api_prefix: str = Field(default="/api", pattern=r"^(/[a-zA-Z0-9_-]+)+$")
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    host: IPvAnyAddress | Literal["localhost"] = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)

    database_url: SecretStr | None = Field(
        default=None, validation_alias=database_variable("DATABASE_URL"), repr=False, exclude=True
    )
    db_pool_size: int = Field(default=5, ge=1, validation_alias=database_variable("DB_POOL_SIZE"))
    db_max_overflow: int = Field(
        default=10, ge=0, validation_alias=database_variable("DB_MAX_OVERFLOW")
    )
    db_pool_timeout: float = Field(
        default=10, gt=0, allow_inf_nan=False, validation_alias=database_variable("DB_POOL_TIMEOUT")
    )
    db_pool_recycle: int = Field(
        default=1800, ge=1, validation_alias=database_variable("DB_POOL_RECYCLE")
    )
    db_echo: bool = Field(default=False, validation_alias=database_variable("DB_ECHO"))
    db_check_timeout: float = Field(
        default=3, gt=0, allow_inf_nan=False, validation_alias=database_variable("DB_CHECK_TIMEOUT")
    )

    jwt_signing_key: SecretStr | None = Field(default=None, repr=False, exclude=True)
    camera_encryption_key: SecretStr | None = Field(default=None, repr=False, exclude=True)
    evidence_storage_provider: Literal["disabled", "s3"] = "disabled"
    evidence_s3_bucket: str | None = Field(default=None, min_length=3, max_length=63)
    evidence_s3_region: str = Field(default="us-east-1", min_length=1, max_length=64)
    evidence_s3_endpoint_url: AnyHttpUrl | None = None
    evidence_s3_access_key_id: SecretStr | None = Field(default=None, repr=False, exclude=True)
    evidence_s3_secret_access_key: SecretStr | None = Field(default=None, repr=False, exclude=True)
    evidence_upload_url_expiration: int = Field(default=600, ge=60, le=3600)
    evidence_download_url_expiration: int = Field(default=300, ge=60, le=3600)
    evidence_max_upload_size_bytes: int = Field(default=104857600, ge=1, le=1073741824)
    jwt_algorithm: Literal["HS256"] = "HS256"
    token_issuer: str = Field(default="oraf-api", min_length=1)
    token_audience: str = Field(default="oraf-workspace", min_length=1)
    access_minutes: int = Field(default=10, ge=1, le=30)
    refresh_days: int = Field(default=7, ge=1, le=30)
    argon_memory_kib: int = Field(default=65536, ge=19456, le=262144)
    argon_iterations: int = Field(default=3, ge=2, le=10)
    argon_parallelism: int = Field(default=1, ge=1, le=4)
    login_failure_limit: int = Field(default=5, ge=2, le=20)
    lockout_minutes: int = Field(default=15, ge=1, le=1440)

    @field_validator("jwt_signing_key")
    @classmethod
    def validate_signing_key(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None:
            key = value.get_secret_value()
            if len(key.encode()) < 32 or len(set(key)) < 10:
                raise ValueError("Use a randomly generated JWT signing key of at least 32 bytes")
        return value

    @field_validator("camera_encryption_key")
    @classmethod
    def validate_camera_encryption_key(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and not value.get_secret_value():
            return None
        if value is not None:
            try:
                raw = value.get_secret_value()
                decoded = base64.urlsafe_b64decode(raw.encode())
            except (ValueError, binascii.Error):
                raise ValueError(
                    "Camera encryption key must be URL-safe base64 for 32 random bytes"
                ) from None
            if len(decoded) != 32 or base64.urlsafe_b64encode(decoded).decode() != raw:
                raise ValueError("Camera encryption key must decode to exactly 32 bytes")
        return value

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        raw = value.get_secret_value()
        try:
            url = make_url(raw)
        except (ArgumentError, ValueError):
            raise ValueError("Invalid PostgreSQL connection URL") from None
        if (
            url.drivername != "postgresql+asyncpg"
            or not url.username
            or not url.host
            or not url.database
            or "/" in url.database
            or (url.port is not None and not 1 <= url.port <= 65535)
            or re.search(r"[\s#]", raw)
            or "@" in url.host
        ):
            raise ValueError("Expected postgresql+asyncpg://user:password@host:port/database")
        if set(url.query) - {"ssl"} or url.query.get("ssl", "prefer") not in (
            "disable",
            "allow",
            "prefer",
            "require",
            "verify-ca",
            "verify-full",
        ):
            raise ValueError("Only a single PostgreSQL ssl mode is supported in the URL")
        return value

    def require_database_url(self) -> URL:
        if self.database_url is None:
            raise ValueError("Set ORAF_DATABASE_URL to use PostgreSQL")
        return make_url(self.database_url.get_secret_value())

    @field_validator("cors_origins")
    @classmethod
    def validate_origins(cls, origins: list[str]) -> list[str]:
        validated: list[str] = []
        for value in origins:
            # Reject paths and credentials before URL normalization can discard them.
            if not re.fullmatch(r"https?://[^/?#@\\\s*%]+/?", value):
                raise ValueError("Expected a concrete HTTP(S) origin without credentials or path")
            validated.append(str(AnyHttpUrl(value)).removesuffix("/"))
        return validated

    @model_validator(mode="after")
    def validate_production(self) -> Self:
        if self.db_echo and self.environment != "development":
            raise ValueError("SQL echo is restricted to development")
        if self.environment == "production":
            if any(not origin.startswith("https://") for origin in self.cors_origins):
                raise ValueError("Use HTTPS browser origins in production")
            if self.jwt_signing_key is None:
                raise ValueError("Set ORAF_JWT_SIGNING_KEY for production")
            if self.debug:
                raise ValueError("Debug mode is unavailable in production")
            if "cors_origins" not in self.model_fields_set:
                raise ValueError(
                    "Set ORAF_CORS_ORIGINS explicitly in production (use [] to deny all)"
                )
        return self

    @model_validator(mode="after")
    def validate_evidence_storage(self) -> Self:
        if self.evidence_storage_provider == "disabled":
            return self
        if not self.evidence_s3_bucket:
            raise ValueError("Set ORAF_EVIDENCE_S3_BUCKET when S3 evidence storage is enabled")
        if (self.evidence_s3_access_key_id is None) != (self.evidence_s3_secret_access_key is None):
            raise ValueError("Configure both S3 access credentials or use the instance role")
        if (
            self.environment == "production"
            and self.evidence_s3_endpoint_url is not None
            and self.evidence_s3_endpoint_url.scheme != "https"
        ):
            raise ValueError("Use HTTPS for production S3-compatible storage endpoints")
        return self
