"""Alert generation and state-transition rules."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.access import require_factory
from app.models import Alert, Detection, Incident, User
from app.services.notifications import create_alert_notifications
from app.services.workplace_records import audit_event

SEVERITY_PRIORITY = {
    "low": "low",
    "medium": "normal",
    "high": "high",
    "critical": "urgent",
}
PRIORITY_RANK = {"low": 0, "normal": 1, "high": 2, "urgent": 3}


def alert_priority(severity: str, requested_priority: str) -> str:
    """Return the stronger of the requested and severity-derived priorities."""
    minimum = SEVERITY_PRIORITY[severity]
    if PRIORITY_RANK[requested_priority] >= PRIORITY_RANK[minimum]:
        return requested_priority
    return minimum


async def create_incident_alert(session: AsyncSession, actor: User, incident: Incident) -> Alert:
    description = incident.description or f"Incident {incident.incident_number}: {incident.title}"
    alert = Alert(
        id=uuid4(),
        factory_id=incident.factory_id,
        zone_id=incident.zone_id,
        incident_id=incident.id,
        category=incident.category,
        title=incident.title,
        description=description,
        severity=incident.severity,
        priority=alert_priority(incident.severity, incident.priority),
    )
    session.add(alert)
    event_id = audit_event(
        session,
        actor,
        "alert",
        alert.id,
        "created",
        source_type="incident",
        source_id=str(incident.id),
        severity=alert.severity,
        priority=alert.priority,
    )
    await create_alert_notifications(session, actor, alert, "created", event_id)
    return alert


async def create_detection_alert(
    session: AsyncSession, actor: User, detection: Detection
) -> Alert | None:
    if detection.provenance != "external" or detection.severity not in {"high", "critical"}:
        return None

    alert = Alert(
        id=uuid4(),
        factory_id=detection.factory_id,
        zone_id=detection.zone_id,
        detection_id=detection.id,
        category=detection.category,
        title=f"External detection: {detection.detected_class}",
        description=(
            "Externally supplied detection. This record was not produced by ORAF-YOLO "
            "model inference."
        ),
        severity=detection.severity,
        priority=SEVERITY_PRIORITY[detection.severity],
    )
    session.add(alert)
    event_id = audit_event(
        session,
        actor,
        "alert",
        alert.id,
        "created",
        source_type="detection",
        source_id=str(detection.id),
        provenance=detection.provenance,
        severity=alert.severity,
        priority=alert.priority,
    )
    await create_alert_notifications(session, actor, alert, "created", event_id)
    return alert


async def lock_scoped_alert(session: AsyncSession, user: User, alert_id: UUID) -> Alert:
    visible_alert = await session.scalar(select(Alert).where(Alert.id == alert_id))
    if visible_alert is None:
        raise HTTPException(404, "Alert not found.")

    expected_factory_id = visible_alert.factory_id
    await require_factory(session, user, expected_factory_id)

    alert = await session.scalar(
        select(Alert)
        .where(Alert.id == alert_id, Alert.factory_id == expected_factory_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if alert is None:
        raise HTTPException(404, "Alert not found.")

    return alert


def acknowledge_alert(alert: Alert, actor: User, now: datetime | None = None) -> bool:
    if alert.acknowledged_at is not None:
        return False
    if alert.status != "open":
        raise HTTPException(409, f"Alert cannot be acknowledged from {alert.status}.")

    alert.status = "acknowledged"
    alert.acknowledged_at = now or datetime.now(UTC)
    alert.acknowledged_by = actor.id
    return True


def escalate_alert(alert: Alert, actor: User, now: datetime | None = None) -> None:
    if alert.status != "acknowledged":
        raise HTTPException(409, f"Alert cannot be escalated from {alert.status}.")

    alert.status = "escalated"
    alert.escalated_at = now or datetime.now(UTC)
    alert.escalated_by = actor.id


def resolve_alert(alert: Alert, actor: User, description: str, now: datetime | None = None) -> None:
    resolution = description.strip()
    if not resolution:
        raise HTTPException(422, "Resolution details are required.")
    if alert.status != "escalated":
        raise HTTPException(409, f"Alert cannot be resolved from {alert.status}.")

    alert.status = "resolved"
    alert.resolved_at = now or datetime.now(UTC)
    alert.resolved_by = actor.id
    alert.resolution_description = resolution


def close_alert(alert: Alert, actor: User, now: datetime | None = None) -> None:
    if alert.status != "resolved":
        raise HTTPException(409, "Only resolved alerts can be closed.")

    alert.status = "closed"
    alert.closed_at = now or datetime.now(UTC)
    alert.closed_by = actor.id


def alert_audit(
    session: AsyncSession,
    actor: User,
    alert: Alert,
    action: str,
    **metadata: str,
) -> UUID:
    return audit_event(session, actor, "alert", alert.id, action, **metadata)
