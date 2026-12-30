import ipaddress
import re
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints, field_validator

CameraCode = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        to_upper=True,
        min_length=1,
        max_length=40,
        pattern=r"^[A-Za-z0-9_-]+$",
    ),
]
CameraName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Protocol = Literal["rtsp", "onvif", "http_snapshot", "custom"]
CameraType = Literal["fixed", "dome", "bullet", "ptz", "thermal", "other"]
OperationalStatus = Literal["active", "inactive", "maintenance"]
ConnectivityStatus = Literal["online", "offline", "unknown"]


class Write(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CameraCreate(Write):
    code: CameraCode
    name: CameraName
    zone_id: UUID
    description: str | None = Field(default=None, max_length=500)
    camera_type: CameraType = "fixed"
    manufacturer: str | None = Field(default=None, max_length=120)
    model_name: str | None = Field(default=None, max_length=120)
    serial_number: str | None = Field(default=None, max_length=120)
    installed_at: datetime | None = None


class CameraUpdate(Write):
    code: CameraCode | None = None
    name: CameraName | None = None
    zone_id: UUID | None = None
    description: str | None = Field(default=None, max_length=500)
    camera_type: CameraType | None = None
    manufacturer: str | None = Field(default=None, max_length=120)
    model_name: str | None = Field(default=None, max_length=120)
    serial_number: str | None = Field(default=None, max_length=120)
    operational_status: OperationalStatus | None = None
    installed_at: datetime | None = None


class CameraEnabled(Write):
    enabled: bool


class CameraConnectionWrite(Write):
    protocol: Protocol
    hostname: str = Field(min_length=1, max_length=253)
    port: int | None = Field(default=None, ge=1, le=65535)
    stream_path: str | None = Field(default=None, max_length=500)
    source_ref: str | None = Field(default=None, max_length=200)
    auth_config_ref: str | None = Field(default=None, max_length=200)
    credentials: SecretStr | None = None
    timeout_seconds: int = Field(default=5, ge=1, le=60)
    metadata: dict[str, str | int | bool | None] = Field(default_factory=dict)

    @field_validator("hostname")
    @classmethod
    def validate_hostname(cls, value: str) -> str:
        value = value.strip()
        if any(char in value for char in "/@?#") or any(char.isspace() for char in value):
            raise ValueError("Use a hostname or IP address without a URL or credentials")
        try:
            ipaddress.ip_address(value)
        except ValueError:
            if not re.fullmatch(
                r"(?=.{1,253}\.?$)(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)(?:\.(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?))*\.?",
                value,
            ):
                raise ValueError("Use a valid hostname or IP address") from None
        return value

    @field_validator("stream_path", "source_ref")
    @classmethod
    def validate_source_reference(cls, value: str | None) -> str | None:
        if value and (
            "://" in value
            or "@" in value
            or "?" in value
            or "#" in value
            or any(char.isspace() for char in value)
        ):
            raise ValueError("Source fields must not contain URLs or credentials")
        return value

    @field_validator("auth_config_ref")
    @classmethod
    def validate_auth_reference(cls, value: str | None) -> str | None:
        if value is not None and not re.fullmatch(
            r"(?:vault|secret|env):[A-Za-z0-9_./-]{1,190}", value
        ):
            raise ValueError("Credential reference must use vault:, secret:, or env: syntax")
        return value

    @field_validator("metadata")
    @classmethod
    def validate_metadata(cls, value: dict[str, str | int | bool | None]):
        sensitive = ("password", "secret", "token", "credential", "authorization")
        if any(any(marker in key.lower() for marker in sensitive) for key in value):
            raise ValueError("Connection metadata cannot contain credentials or secrets")
        if any(
            isinstance(item, str) and ("://" in item or "@" in item or "?" in item or "#" in item)
            for item in value.values()
        ):
            raise ValueError("Connection metadata cannot contain URLs or credentials")
        return value


class CredentialReplace(Write):
    credentials: SecretStr = Field(min_length=1, max_length=2048)


class CameraOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    name: str
    description: str | None
    camera_type: str
    manufacturer: str | None
    model_name: str | None
    serial_number: str | None
    factory_id: UUID
    building_id: UUID
    floor_id: UUID
    zone_id: UUID
    connection_protocol: str | None
    operational_status: str
    connectivity_status: str
    enabled: bool
    installed_at: datetime | None
    last_connectivity_check_at: datetime | None
    created_at: datetime
    updated_at: datetime


class CameraConnectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    camera_id: UUID
    protocol: str
    hostname: str
    port: int | None
    stream_path: str | None
    source_ref: str | None
    auth_config_ref: str | None
    timeout_seconds: int
    metadata_json: dict
    credential_configured: bool
    updated_at: datetime


class CameraHealthOut(BaseModel):
    camera_id: UUID
    enabled: bool
    operational_status: str
    connectivity_status: str
    last_connectivity_check_at: datetime | None


class Page(BaseModel):
    items: list[dict]
    total: int
    limit: int
    offset: int
