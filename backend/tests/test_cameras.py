import base64
import secrets
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import SecretStr, ValidationError

from app.models import CameraConnection
from app.schemas.camera import (
    CameraConnectionOut,
    CameraConnectionWrite,
    CameraCreate,
    CameraUpdate,
    CredentialReplace,
)
from app.services.camera_health import report_connectivity
from app.services.camera_secrets import CameraSecrets, CredentialEncryptionError


def encryption_key() -> SecretStr:
    return SecretStr(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())


def test_camera_types_and_fields_are_validated() -> None:
    payload = CameraCreate(code="cam-10", name="Line camera", zone_id=uuid4())
    assert payload.code == "CAM-10"
    assert payload.camera_type == "fixed"
    with pytest.raises(ValidationError):
        CameraCreate(code="bad code", name="Invalid", zone_id=uuid4())
    with pytest.raises(ValidationError):
        CameraCreate(code="CAM-11", name="Invalid", zone_id=uuid4(), camera_type="webcam")
    assert CameraUpdate(operational_status="maintenance").operational_status == "maintenance"
    with pytest.raises(ValidationError):
        CameraUpdate(operational_status="online")


def test_connection_schema_rejects_urls_and_secret_metadata() -> None:
    with pytest.raises(ValidationError):
        CameraConnectionWrite(protocol="rtsp", hostname="rtsp://user:pass@camera")
    with pytest.raises(ValidationError):
        CameraConnectionWrite(protocol="custom", hostname="camera", metadata={"password": "x"})
    with pytest.raises(ValidationError):
        CameraConnectionWrite(protocol="rtsp", hostname="camera", port=70000)
    with pytest.raises(ValidationError):
        CameraConnectionWrite(protocol="rtsp", hostname="camera", auth_config_ref="raw-password")
    assert (
        CameraConnectionWrite(
            protocol="rtsp", hostname="camera", auth_config_ref="vault:cameras/site-a"
        ).auth_config_ref
        == "vault:cameras/site-a"
    )


def test_credentials_are_authenticated_and_bound_to_camera_id() -> None:
    cipher = CameraSecrets(encryption_key())
    camera_id = uuid4()
    secret = SecretStr("user:private-password")
    encrypted = cipher.encrypt(camera_id, secret)
    assert secret.get_secret_value() not in encrypted
    assert cipher.decrypt(camera_id, encrypted).get_secret_value() == "user:private-password"
    with pytest.raises(CredentialEncryptionError):
        cipher.decrypt(uuid4(), encrypted)
    with pytest.raises(CredentialEncryptionError):
        cipher.decrypt(camera_id, encrypted[:-3] + "xxx")


def test_credential_encryption_requires_a_configured_key() -> None:
    with pytest.raises(CredentialEncryptionError, match="not configured"):
        CameraSecrets(None).encrypt(uuid4(), SecretStr("secret"))
    assert (
        CredentialReplace(credentials="replacement").credentials.get_secret_value() == "replacement"
    )


def test_connection_response_redacts_ciphertext() -> None:
    connection = CameraConnection(
        id=uuid4(),
        camera_id=uuid4(),
        protocol="rtsp",
        hostname="camera.example.org",
        port=554,
        stream_path="stream/1",
        source_ref=None,
        auth_config_ref=None,
        credential_ciphertext="ciphertext-never-returned",
        timeout_seconds=5,
        metadata_json={},
        updated_at=datetime.now(UTC),
    )
    response = CameraConnectionOut.model_validate(connection).model_dump()
    assert response["credential_configured"] is True
    assert "credential_ciphertext" not in response


@pytest.mark.anyio
async def test_internal_connectivity_report_rejects_future_timestamps_before_db_access() -> None:
    from datetime import timedelta

    from fastapi import HTTPException

    with pytest.raises(HTTPException) as error:
        await report_connectivity(
            None,
            uuid4(),
            "online",
            datetime.now(UTC) + timedelta(minutes=1),
        )
    assert error.value.status_code == 422
