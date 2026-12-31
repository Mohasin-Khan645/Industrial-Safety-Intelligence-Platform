from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.models import Incident
from app.schemas.workplace import DetectionCreate
from app.services.incident_lifecycle import transition_incident


def incident(status: str = "open") -> Incident:
    return Incident(
        id=uuid4(),
        incident_number="INC-2026-TEST",
        factory_id=uuid4(),
        zone_id=uuid4(),
        title="Guard inspection required",
        category="machine_safety",
        severity="high",
        priority="normal",
        status=status,
        occurred_at=datetime.now(UTC),
        reporter_id=uuid4(),
    )


def test_incident_lifecycle_records_resolution_and_reopen() -> None:
    record = incident()
    assert transition_incident(record, "triaged") == "open"
    assert transition_incident(record, "investigating") == "triaged"
    assert (
        transition_incident(record, "resolved", "Guard replaced and inspected") == "investigating"
    )
    assert record.resolved_at is not None
    assert transition_incident(record, "closed") == "resolved"
    assert record.closed_at is not None
    assert transition_incident(record, "investigating") == "closed"
    assert record.resolution_description is None
    assert record.resolved_at is None
    assert record.closed_at is None


def test_incident_cannot_resolve_without_resolution_details() -> None:
    record = incident("investigating")
    with pytest.raises(HTTPException) as error:
        transition_incident(record, "resolved", "  ")
    assert error.value.status_code == 422
    assert record.status == "investigating"


def test_incident_rejects_skipped_lifecycle_stage() -> None:
    with pytest.raises(HTTPException) as error:
        transition_incident(incident(), "resolved", "Details")
    assert error.value.status_code == 409


def test_detection_create_requires_explicit_timezone_and_provenance() -> None:
    with pytest.raises(ValueError, match="timezone"):
        DetectionCreate(
            camera_id=uuid4(),
            category="safety",
            detected_class="helmet",
            confidence="0.8",
            severity="medium",
            observed_at="2026-12-30T12:00:00",
            provenance="manual",
        )
    with pytest.raises(ValueError):
        DetectionCreate(
            camera_id=uuid4(),
            category="safety",
            detected_class="helmet",
            confidence="0.8",
            severity="medium",
            observed_at="2026-12-30T12:00:00Z",
            provenance="model",
        )
