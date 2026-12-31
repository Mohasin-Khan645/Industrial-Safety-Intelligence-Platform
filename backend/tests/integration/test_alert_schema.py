from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.main import create_app
from app.models import (
    Alert,
    Building,
    Camera,
    Detection,
    Factory,
    Floor,
    Incident,
    Notification,
    User,
    UserNotificationPreference,
    Zone,
)

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


@dataclass(frozen=True)
class AlertScenario:
    user_id: UUID
    factory_id: UUID
    detection_id: UUID
    incident_id: UUID
    detection_alert: Alert
    incident_alert: Alert


@pytest.fixture
async def alert_session(
    migrated_postgres_settings: Settings,
) -> AsyncIterator[AsyncSession]:
    app = create_app(migrated_postgres_settings)
    async with app.router.lifespan_context(app), app.state.database.sessions() as session:
        yield session


async def seed_alert_scenario(session: AsyncSession) -> AlertScenario:
    user_id = uuid4()
    factory_id = uuid4()
    building_id = uuid4()
    floor_id = uuid4()
    zone_id = uuid4()
    camera_id = uuid4()
    detection_id = uuid4()
    incident_id = uuid4()
    user = User(
        id=user_id,
        full_name="Alert Constraint Test",
        email=f"{user_id.hex}@example.test",
        password_hash="integration-only-hash",
        status="active",
        email_verified=False,
        failed_logins=0,
    )
    factory = Factory(
        id=factory_id,
        code=f"F-{factory_id.hex[:12]}",
        name="Alert Constraint Factory",
        created_by=user_id,
        updated_by=user_id,
    )
    building = Building(
        id=building_id,
        factory_id=factory_id,
        code="B1",
        name="Building One",
    )
    floor = Floor(id=floor_id, building_id=building_id, code="F1", name="Floor One")
    zone = Zone(id=zone_id, floor_id=floor_id, code="Z1", name="Zone One")
    camera = Camera(
        id=camera_id,
        code=f"C-{camera_id.hex[:12]}",
        name="Test Camera",
        factory_id=factory_id,
        building_id=building_id,
        floor_id=floor_id,
        zone_id=zone_id,
        created_by=user_id,
        updated_by=user_id,
    )
    detection = Detection(
        id=detection_id,
        camera_id=camera_id,
        factory_id=factory_id,
        zone_id=zone_id,
        category="safety",
        detected_class="helmet",
        confidence=Decimal("0.9000"),
        severity="high",
        observed_at=datetime.now(UTC),
        provenance="external",
        review_status="pending",
        created_by=user_id,
    )
    incident = Incident(
        id=incident_id,
        incident_number=f"INC-{incident_id.hex[:12]}",
        factory_id=factory_id,
        zone_id=zone_id,
        title="Test incident",
        category="safety",
        severity="high",
        priority="high",
        status="open",
        occurred_at=datetime.now(UTC),
        reporter_id=user_id,
    )
    session.add(user)
    await session.flush()

    session.add_all([factory, building, floor, zone, camera, detection, incident])
    await session.flush()

    detection_alert = Alert(
        factory_id=factory_id,
        zone_id=zone_id,
        detection_id=detection_id,
        category="detection",
        title="External high severity detection",
        severity="high",
        priority="high",
    )
    incident_alert = Alert(
        factory_id=factory_id,
        zone_id=zone_id,
        incident_id=incident_id,
        category="incident",
        title="Incident created",
        severity="high",
        priority="high",
    )
    session.add_all([detection_alert, incident_alert])
    await session.flush()
    return AlertScenario(
        user_id=user_id,
        factory_id=factory_id,
        detection_id=detection_id,
        incident_id=incident_id,
        detection_alert=detection_alert,
        incident_alert=incident_alert,
    )


async def assert_constraint_rejects(session: AsyncSession, record: object) -> None:
    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            session.add(record)
            await session.flush()


def new_alert(scenario: AlertScenario, title: str, **changes: object) -> Alert:
    values: dict[str, object] = {
        "factory_id": scenario.factory_id,
        "incident_id": scenario.incident_id,
        "category": "incident",
        "title": title,
        "severity": "high",
        "priority": "high",
    }
    values.update(changes)
    return Alert(**values)


async def test_alert_source_value_and_lifecycle_constraints(alert_session: AsyncSession) -> None:
    scenario = await seed_alert_scenario(alert_session)

    await assert_constraint_rejects(
        alert_session,
        new_alert(scenario, "Missing source", incident_id=None),
    )
    await assert_constraint_rejects(
        alert_session,
        new_alert(scenario, "Two sources", detection_id=scenario.detection_id),
    )
    await assert_constraint_rejects(
        alert_session, new_alert(scenario, "Invalid severity", severity="urgent")
    )
    await assert_constraint_rejects(
        alert_session, new_alert(scenario, "Invalid priority", priority="critical")
    )
    await assert_constraint_rejects(
        alert_session, new_alert(scenario, "Invalid status", status="dismissed")
    )
    await assert_constraint_rejects(
        alert_session,
        new_alert(scenario, "Acknowledged without lifecycle details", status="acknowledged"),
    )
    await assert_constraint_rejects(
        alert_session,
        new_alert(
            scenario,
            "Acknowledgement actor is missing",
            status="acknowledged",
            acknowledged_at=datetime.now(UTC),
        ),
    )
    await assert_constraint_rejects(
        alert_session,
        new_alert(scenario, "Escalated without lifecycle details", status="escalated"),
    )
    await assert_constraint_rejects(
        alert_session,
        new_alert(
            scenario,
            "Escalation timestamp is missing",
            status="escalated",
            escalated_by=scenario.user_id,
        ),
    )


async def test_alert_source_indexes_reject_duplicates(alert_session: AsyncSession) -> None:
    scenario = await seed_alert_scenario(alert_session)
    await assert_constraint_rejects(
        alert_session,
        new_alert(scenario, "Duplicate incident source"),
    )
    await assert_constraint_rejects(
        alert_session,
        new_alert(
            scenario,
            "Duplicate detection source",
            incident_id=None,
            detection_id=scenario.detection_id,
        ),
    )


async def test_notification_and_preference_constraints(alert_session: AsyncSession) -> None:
    scenario = await seed_alert_scenario(alert_session)
    event_id = uuid4()
    notification = Notification(
        recipient_user_id=scenario.user_id,
        factory_id=scenario.factory_id,
        alert_id=scenario.incident_alert.id,
        event_id=event_id,
        event_type="created",
        title="Incident created",
        message="A test incident was created.",
    )
    alert_session.add(notification)
    await alert_session.flush()

    await assert_constraint_rejects(
        alert_session,
        Notification(
            recipient_user_id=scenario.user_id,
            factory_id=scenario.factory_id,
            alert_id=scenario.incident_alert.id,
            event_id=event_id,
            event_type="created",
            title="Duplicate event",
            message="The recipient/event pair must be unique.",
        ),
    )
    await assert_constraint_rejects(
        alert_session,
        Notification(
            recipient_user_id=uuid4(),
            factory_id=scenario.factory_id,
            alert_id=scenario.incident_alert.id,
            event_id=uuid4(),
            event_type="created",
            title="Unknown recipient",
            message="The recipient foreign key must be enforced.",
        ),
    )

    other_factory_id = uuid4()
    alert_session.add(
        Factory(
            id=other_factory_id,
            code=f"F-{other_factory_id.hex[:12]}",
            name="Other Factory",
            created_by=scenario.user_id,
            updated_by=scenario.user_id,
        )
    )
    await alert_session.flush()
    await assert_constraint_rejects(
        alert_session,
        Notification(
            recipient_user_id=scenario.user_id,
            factory_id=other_factory_id,
            alert_id=scenario.incident_alert.id,
            event_id=uuid4(),
            event_type="created",
            title="Mismatched factory",
            message="Alert and notification factories must match.",
        ),
    )

    alert_session.add(
        UserNotificationPreference(user_id=scenario.user_id, factory_id=scenario.factory_id)
    )
    await alert_session.flush()
    await assert_constraint_rejects(
        alert_session,
        UserNotificationPreference(user_id=scenario.user_id, factory_id=scenario.factory_id),
    )


async def test_alert_lifecycle_history_survives_resolution_and_closure(
    alert_session: AsyncSession,
) -> None:
    scenario = await seed_alert_scenario(alert_session)
    alert = scenario.incident_alert

    alert.status = "acknowledged"
    alert.acknowledged_at = datetime.now(UTC)
    alert.acknowledged_by = scenario.user_id
    await alert_session.flush()

    alert.status = "escalated"
    alert.escalated_at = datetime.now(UTC)
    alert.escalated_by = scenario.user_id
    await alert_session.flush()
    acknowledged_at = alert.acknowledged_at
    escalated_at = alert.escalated_at

    alert.status = "resolved"
    alert.resolved_at = datetime.now(UTC)
    alert.resolved_by = scenario.user_id
    alert.resolution_description = "Guard replaced and inspected."
    await alert_session.flush()
    assert alert.acknowledged_at == acknowledged_at
    assert alert.escalated_at == escalated_at

    alert.status = "closed"
    alert.closed_at = datetime.now(UTC)
    alert.closed_by = scenario.user_id
    await alert_session.flush()
    assert alert.acknowledged_by == scenario.user_id
    assert alert.escalated_by == scenario.user_id
    assert alert.resolved_by == scenario.user_id
