import hashlib
import secrets
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.orm import configure_mappers

from app.core.config import Settings
from app.models import Evidence
from app.schemas.evidence import EvidenceInitiate
from app.services.evidence_validation import normalized_filename, validate_upload_metadata


def payload(**changes: object) -> dict[str, object]:
    value: dict[str, object] = {
        "factory_id": uuid4(),
        "incident_id": uuid4(),
        "original_filename": "press-photo.jpg",
        "content_type": "image/jpeg",
        "file_size_bytes": 32,
        "sha256_checksum": hashlib.sha256(b"evidence").hexdigest().upper(),
        "category": "incident_photo",
    }
    return {**value, **changes}


def test_evidence_metadata_normalizes_safe_display_fields() -> None:
    item = EvidenceInitiate.model_validate(payload())
    assert item.sha256_checksum == hashlib.sha256(b"evidence").hexdigest()
    assert normalized_filename("safety ＰＨＯＴＯ.jpg") == "safety PHOTO.jpg"
    assert validate_upload_metadata(item.original_filename, item.content_type) == (
        "press-photo.jpg",
        "image/jpeg",
    )


@pytest.mark.parametrize("sources", [{"incident_id": None}, {"detection_id": uuid4()}])
def test_upload_requires_exactly_one_source(sources: dict) -> None:
    with pytest.raises(ValidationError, match="exactly one"):
        EvidenceInitiate.model_validate(payload(**sources))


@pytest.mark.parametrize(
    "filename",
    ["../secret.jpg", "C:\\private.jpg", "folder/photo.jpg", "bad\x00name.jpg", ".."],
)
def test_evidence_rejects_path_traversal_and_control_filenames(filename: str) -> None:
    with pytest.raises(ValidationError):
        EvidenceInitiate.model_validate(payload(original_filename=filename))


@pytest.mark.parametrize(
    ("filename", "content_type"),
    [
        ("malware.exe", "application/octet-stream"),
        ("capture.jpg", "image/png"),
        ("clip.mp4", "video/quicktime"),
        ("camera.webp", "image/webp; charset=binary"),
    ],
)
def test_evidence_rejects_unapproved_or_mismatched_content_metadata(
    filename: str, content_type: str
) -> None:
    with pytest.raises(HTTPException) as failure:
        validate_upload_metadata(filename, content_type)
    assert failure.value.status_code == 422


def test_evidence_schema_rejects_empty_oversized_or_invalid_checksum() -> None:
    valid = payload()
    with pytest.raises(ValidationError):
        EvidenceInitiate.model_validate({**valid, "file_size_bytes": 0})
    with pytest.raises(ValidationError):
        EvidenceInitiate.model_validate({**valid, "file_size_bytes": 1_073_741_825})
    with pytest.raises(ValidationError):
        EvidenceInitiate.model_validate({**valid, "sha256_checksum": "not-a-digest"})


def test_evidence_storage_settings_require_s3_bucket_when_enabled() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, evidence_storage_provider="s3")
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            evidence_storage_provider="s3",
            evidence_s3_bucket="private-evidence",
            evidence_s3_access_key_id="only-half-a-credential",
        )


def test_evidence_storage_settings_hide_provider_credentials() -> None:
    secret = secrets.token_urlsafe(32)
    settings = Settings(
        _env_file=None,
        evidence_storage_provider="s3",
        evidence_s3_bucket="private-evidence",
        evidence_s3_access_key_id="integration-only-access-key",
        evidence_s3_secret_access_key=secret,
    )
    assert secret not in repr(settings)


def test_evidence_model_mappers_configure_and_relationships_exist() -> None:
    configure_mappers()
    assert Evidence.__mapper__.relationships["incident"].back_populates == "evidence"
    assert Evidence.__mapper__.relationships["detection"].back_populates == "evidence"
