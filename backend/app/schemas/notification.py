from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

Severity = Literal["low", "medium", "high", "critical"]
ReadFilter = Literal["all", "read", "unread"]


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    factory_id: UUID
    alert_id: UUID
    event_id: UUID
    event_type: str
    title: str
    message: str
    metadata_json: dict | None
    created_at: datetime
    read_at: datetime | None


class NotificationPage(BaseModel):
    items: list[NotificationOut]
    total: int
    limit: int
    offset: int


class UnreadCount(BaseModel):
    count: int


class PreferenceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    factory_id: UUID
    in_app_enabled: bool = True
    minimum_severity: Severity = "low"


class PreferenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    factory_id: UUID
    in_app_enabled: bool
    minimum_severity: Severity
    created_at: datetime
    updated_at: datetime


class ReadAllResult(BaseModel):
    updated: Annotated[int, Field(ge=0)]
