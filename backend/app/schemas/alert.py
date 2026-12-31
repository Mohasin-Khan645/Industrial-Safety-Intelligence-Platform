from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints


class AlertAssignment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assigned_user_id: UUID | None


class AlertResolution(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10000)
    ]


class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    factory_id: UUID
    zone_id: UUID | None
    detection_id: UUID | None
    incident_id: UUID | None
    category: str
    title: str
    description: str | None
    severity: str
    priority: str
    status: str
    assigned_user_id: UUID | None
    acknowledged_at: datetime | None
    acknowledged_by: UUID | None
    escalated_at: datetime | None
    escalated_by: UUID | None
    resolved_at: datetime | None
    resolved_by: UUID | None
    closed_at: datetime | None
    closed_by: UUID | None
    resolution_description: str | None
    created_at: datetime
    updated_at: datetime
