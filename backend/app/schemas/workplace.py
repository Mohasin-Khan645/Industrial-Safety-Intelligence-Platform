from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

Severity = Literal["low", "medium", "high", "critical"]
Priority = Literal["low", "normal", "high", "urgent"]
IncidentStatus = Literal["open", "triaged", "investigating", "resolved", "closed"]
ReviewStatus = Literal["pending", "verified", "dismissed"]
Category = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]


class Write(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BoundingBox(Write):
    x1: Decimal = Field(ge=0, le=1)
    y1: Decimal = Field(ge=0, le=1)
    x2: Decimal = Field(ge=0, le=1)
    y2: Decimal = Field(ge=0, le=1)

    @model_validator(mode="after")
    def valid_corners(self):
        if self.x1 >= self.x2 or self.y1 >= self.y2:
            raise ValueError("Bounding box corners must form a positive-area box")
        return self


class DetectionCreate(Write):
    camera_id: UUID
    category: Category
    detected_class: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
    ]
    confidence: Decimal = Field(ge=0, le=1, max_digits=5, decimal_places=4)
    severity: Severity
    observed_at: datetime
    provenance: Literal["manual", "test", "external"]
    bounding_box: BoundingBox | None = None
    tracking_identifier: str | None = Field(default=None, max_length=120)

    @field_validator("observed_at")
    @classmethod
    def utc_observation_time(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("Observation timestamp must include a timezone")
        return value.astimezone(UTC)


class DetectionReview(Write):
    review_status: ReviewStatus


class DetectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    camera_id: UUID
    factory_id: UUID
    zone_id: UUID
    category: str
    detected_class: str
    confidence: Decimal
    severity: str
    observed_at: datetime
    provenance: str
    review_status: str
    bounding_box: BoundingBox | None
    tracking_identifier: str | None
    model_name: str | None
    model_version: str | None
    created_by: UUID
    created_at: datetime
    updated_at: datetime


class IncidentCreate(Write):
    title: Title
    description: str | None = Field(default=None, max_length=10000)
    category: Category
    severity: Severity
    priority: Priority = "normal"
    zone_id: UUID
    camera_id: UUID | None = None
    occurred_at: datetime
    assigned_user_id: UUID | None = None

    @field_validator("occurred_at")
    @classmethod
    def utc_occurrence_time(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("Occurrence timestamp must include a timezone")
        return value.astimezone(UTC)


class IncidentUpdate(Write):
    title: Title | None = None
    description: str | None = Field(default=None, max_length=10000)
    category: Category | None = None
    severity: Severity | None = None
    priority: Priority | None = None
    occurred_at: datetime | None = None

    @field_validator("occurred_at")
    @classmethod
    def utc_occurrence_time(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("Occurrence timestamp must include a timezone")
        return value.astimezone(UTC) if value is not None else None


class IncidentStatusChange(Write):
    status: IncidentStatus
    resolution_description: str | None = Field(default=None, max_length=10000)


class IncidentAssignment(Write):
    assigned_user_id: UUID | None


class IncidentNoteCreate(Write):
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class DetectionLink(Write):
    detection_id: UUID


class IncidentDetectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    incident_id: UUID
    detection_id: UUID
    linked_by: UUID
    linked_at: datetime


class IncidentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    incident_number: str
    factory_id: UUID
    zone_id: UUID
    camera_id: UUID | None
    title: str
    description: str | None
    category: str
    severity: str
    priority: str
    status: str
    occurred_at: datetime
    reporter_id: UUID
    assigned_user_id: UUID | None
    resolution_description: str | None
    resolved_at: datetime | None
    closed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class IncidentNoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    incident_id: UUID
    author_id: UUID
    content: str
    created_at: datetime


class TimelineItem(BaseModel):
    id: str
    kind: Literal["event", "note"]
    action: str
    actor_id: UUID | None
    created_at: datetime
    metadata: dict = Field(default_factory=dict)


class Page(BaseModel):
    items: list[dict]
    total: int
    limit: int
    offset: int
