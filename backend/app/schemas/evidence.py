from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

EvidenceCategory = Literal["incident_photo", "cctv_snapshot", "video_clip", "document", "other"]


class EvidenceInitiate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    factory_id: UUID
    incident_id: UUID | None = None
    detection_id: UUID | None = None
    original_filename: str = Field(min_length=1, max_length=255)
    content_type: str = Field(min_length=1, max_length=64)
    file_size_bytes: int = Field(gt=0, le=1073741824)
    sha256_checksum: str = Field(pattern=r"^[0-9a-fA-F]{64}$")
    category: EvidenceCategory = "other"
    description: str | None = Field(default=None, max_length=5000)

    @model_validator(mode="after")
    def require_one_source(self) -> Self:
        if (self.incident_id is None) == (self.detection_id is None):
            raise ValueError("Provide exactly one incident_id or detection_id.")
        return self

    @field_validator("original_filename")
    @classmethod
    def validate_filename(cls, value: str) -> str:
        if value != value.strip() or value in {".", ".."}:
            raise ValueError("Filename is invalid")
        if any(character in value for character in ("/", "\\", "\x00")):
            raise ValueError("Filename must not contain a path")
        if any(ord(character) < 32 or ord(character) == 127 for character in value):
            raise ValueError("Filename contains control characters")
        return value

    @field_validator("content_type")
    @classmethod
    def normalize_content_type(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator("sha256_checksum")
    @classmethod
    def normalize_checksum(cls, value: str) -> str:
        return value.lower()


class EvidenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    factory_id: UUID
    incident_id: UUID | None
    detection_id: UUID | None
    uploaded_by_user_id: UUID
    original_filename: str
    display_filename: str
    file_extension: str
    verified_mime_type: str
    file_size_bytes: int
    sha256_checksum: str
    category: str
    description: str | None
    upload_status: str
    verification_status: str
    created_at: datetime
    updated_at: datetime
    upload_completed_at: datetime | None
    upload_expires_at: datetime
    archived_at: datetime | None


class EvidencePage(BaseModel):
    items: list[EvidenceOut]
    total: int
    limit: int
    offset: int


class EvidenceUploadInitiated(BaseModel):
    evidence: EvidenceOut
    upload_url: str
    required_headers: dict[str, str]


class EvidenceDownloadUrl(BaseModel):
    download_url: str
    expires_at: datetime


class EvidenceIncidentLink(BaseModel):
    model_config = ConfigDict(extra="forbid")

    incident_id: UUID
