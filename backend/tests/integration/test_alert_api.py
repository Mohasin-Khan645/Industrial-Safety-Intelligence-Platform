import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.access import current_profile, get_current_user
from app.core.config import Settings
from app.main import create_app
from app.models import (
    Alert,
    Building,
    Camera,
    DomainAudit,
    Factory,
    FactoryMembership,
    Floor,
    Incident,
    Notification,
    Role,
    User,
    UserNotificationPreference,
    UserRole,
    Zone,
)
from app.schemas.auth import Profile
from app.schemas.workplace import IncidentCreate
from app.services.notifications import create_alert_notifications

pytestmark = [pytest.mark.integration, pytest.mark.anyio]
API = "/api/v1"
ALL_ALERT_PERMISSIONS = [
    "alerts.read",
    "alerts.acknowledge",
    "alerts.escalate",
    "alerts.assign",
    "alerts.resolve",
    "alerts.close",
    "incidents.manage",
    "incidents.read",
    "detections.manage",
    "detections.read",
]


@dataclass
class AlertApi:
    app: FastAPI
    client: AsyncClient
    actor: User
    profile: Profile
    factory_id: UUID
    zone_id: UUID
    camera_id: UUID


@pytest.fixture
async def alert_api(migrated_postgres_settings: Settings) -> AsyncIterator[AlertApi]:
    app = create_app(migrated_postgres_settings)
    async with app.router.lifespan_context(app):
        async with app.state.database.sessions() as session:
            actor = User(
                full_name="Alert API Actor",
                email=f"{uuid4().hex}@example.test",
                password_hash="integration-only-hash",
                status="active",
                email_verified=True,
                failed_logins=0,
            )
            session.add(actor)
            await session.flush()
            factory = Factory(
                code=f"F-{uuid4().hex[:12]}",
                name="Alert API Factory",
                created_by=actor.id,
                updated_by=actor.id,
            )
            session.add(factory)
            await session.flush()
            building = Building(factory_id=factory.id, code="B1", name="Building One")
            session.add(building)
            await session.flush()
            floor = Floor(building_id=building.id, code="F1", name="Floor One")
            session.add(floor)
            await session.flush()
            zone = Zone(floor_id=floor.id, code="Z1", name="Zone One")
            session.add(zone)
            await session.flush()
            camera = Camera(
                code=f"C-{uuid4().hex[:12]}",
                name="Alert API Camera",
                factory_id=factory.id,
                building_id=building.id,
                floor_id=floor.id,
                zone_id=zone.id,
                created_by=actor.id,
                updated_by=actor.id,
            )
            membership = FactoryMembership(
                user_id=actor.id,
                factory_id=factory.id,
                assigned_by=actor.id,
            )
            session.add_all(
                [camera, membership, UserRole(user_id=actor.id, role_code="safety_manager")]
            )
            await session.commit()
            await session.refresh(actor)
            factory_id = factory.id
            zone_id = zone.id
            camera_id = camera.id

        profile = Profile(
            id=actor.id,
            full_name=actor.full_name,
            email=actor.email,
            status=actor.status,
            email_verified=actor.email_verified,
            roles=["safety_manager"],
            permissions=list(ALL_ALERT_PERMISSIONS),
        )
        app.dependency_overrides[get_current_user] = lambda: actor
        app.dependency_overrides[current_profile] = lambda: profile
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            yield AlertApi(app, client, actor, profile, factory_id, zone_id, camera_id)
        app.dependency_overrides.clear()


async def create_incident(harness: AlertApi, **changes: object) -> dict:
    data = IncidentCreate(
        title="Unsafe work at press",
        description="A guard was temporarily removed.",
        category="unsafe_behavior",
        severity="critical",
        priority="low",
        zone_id=harness.zone_id,
        occurred_at=datetime.now(UTC),
        **changes,
    )
    response = await harness.client.post(f"{API}/incidents", json=data.model_dump(mode="json"))
    assert response.status_code == 201, response.text
    return response.json()


async def get_alerts(harness: AlertApi) -> list[dict]:
    response = await harness.client.get(f"{API}/alerts")
    assert response.status_code == 200, response.text
    return response.json()["items"]


async def create_assignee(
    harness: AlertApi,
    role_code: str = "safety_officer",
    status: str = "active",
    factory_id: UUID | None = None,
) -> User:
    async with harness.app.state.database.sessions() as session:
        assignee = User(
            full_name="Alert Assignee",
            email=f"{uuid4().hex}@example.test",
            password_hash="integration-only-hash",
            status=status,
            email_verified=True,
            failed_logins=0,
        )
        session.add(assignee)
        await session.flush()
        session.add(UserRole(user_id=assignee.id, role_code=role_code))
        if factory_id is not None:
            session.add(
                FactoryMembership(
                    user_id=assignee.id,
                    factory_id=factory_id,
                    assigned_by=harness.actor.id,
                )
            )
        await session.commit()
        await session.refresh(assignee)
        return assignee


async def create_notification_recipient(
    harness: AlertApi,
    role_code: str = "operator",
    factory_id: UUID | None = None,
    status: str = "active",
) -> User:
    async with harness.app.state.database.sessions() as session:
        recipient = User(
            full_name="Inbox Recipient",
            email=f"{uuid4().hex}@example.test",
            password_hash="integration-only-hash",
            status=status,
            email_verified=True,
            failed_logins=0,
        )
        session.add(recipient)
        await session.flush()
        session.add(UserRole(user_id=recipient.id, role_code=role_code))
        if factory_id is not None:
            session.add(
                FactoryMembership(
                    user_id=recipient.id,
                    factory_id=factory_id,
                    assigned_by=harness.actor.id,
                )
            )
        await session.commit()
        await session.refresh(recipient)
        return recipient


async def test_incident_creation_generates_one_alert_and_updates_do_not_duplicate(
    alert_api: AlertApi,
) -> None:
    incident = await create_incident(alert_api)
    alerts = await get_alerts(alert_api)

    assert len(alerts) == 1
    alert = alerts[0]
    assert alert["incident_id"] == incident["id"]
    assert alert["factory_id"] == str(alert_api.factory_id)
    assert alert["zone_id"] == str(alert_api.zone_id)
    assert alert["title"] == "Unsafe work at press"
    assert alert["description"] == "A guard was temporarily removed."
    assert alert["category"] == "unsafe_behavior"
    assert alert["severity"] == "critical"
    assert alert["priority"] == "urgent"

    updated = await alert_api.client.patch(
        f"{API}/incidents/{incident['id']}", json={"title": "Updated incident title"}
    )
    assert updated.status_code == 200, updated.text
    assert len(await get_alerts(alert_api)) == 1


@pytest.mark.parametrize(
    ("provenance", "severity", "generates_alert"),
    [
        ("manual", "critical", False),
        ("test", "high", False),
        ("external", "low", False),
        ("external", "medium", False),
        ("external", "high", True),
        ("external", "critical", True),
    ],
)
async def test_detection_alert_generation_respects_provenance_and_severity(
    alert_api: AlertApi, provenance: str, severity: str, generates_alert: bool
) -> None:
    response = await alert_api.client.post(
        f"{API}/detections",
        json={
            "camera_id": str(alert_api.camera_id),
            "category": "unsafe_behavior",
            "detected_class": "missing_guard",
            "confidence": "0.91",
            "severity": severity,
            "observed_at": datetime.now(UTC).isoformat(),
            "provenance": provenance,
        },
    )
    assert response.status_code == 201, response.text
    alerts = await get_alerts(alert_api)
    assert len(alerts) == int(generates_alert)
    if generates_alert:
        assert alerts[0]["detection_id"] == response.json()["id"]
        assert alerts[0]["title"].startswith("External detection:")
        assert "not produced by ORAF-YOLO model inference" in alerts[0]["description"]


async def test_alert_lifecycle_endpoints_audit_and_preserve_history(alert_api: AlertApi) -> None:
    recipient = await create_notification_recipient(alert_api, factory_id=alert_api.factory_id)
    incident = await create_incident(alert_api)
    alert = (await get_alerts(alert_api))[0]
    alert_id = alert["id"]

    first_ack = await alert_api.client.post(f"{API}/alerts/{alert_id}/acknowledge")
    second_ack = await alert_api.client.post(f"{API}/alerts/{alert_id}/acknowledge")
    assert first_ack.status_code == second_ack.status_code == 200
    assert first_ack.json()["acknowledged_at"] == second_ack.json()["acknowledged_at"]

    escalation = await alert_api.client.post(f"{API}/alerts/{alert_id}/escalate")
    assert escalation.status_code == 200, escalation.text
    invalid_resolution = await alert_api.client.post(
        f"{API}/alerts/{alert_id}/resolve", json={"description": "  "}
    )
    assert invalid_resolution.status_code == 422

    resolution = await alert_api.client.post(
        f"{API}/alerts/{alert_id}/resolve", json={"description": "Guard restored and verified."}
    )
    assert resolution.status_code == 200, resolution.text
    closed = await alert_api.client.post(f"{API}/alerts/{alert_id}/close")
    assert closed.status_code == 200, closed.text
    assert closed.json()["status"] == "closed"
    assert closed.json()["acknowledged_by"] == str(alert_api.actor.id)
    assert closed.json()["escalated_by"] == str(alert_api.actor.id)
    assert closed.json()["resolved_by"] == str(alert_api.actor.id)
    assert closed.json()["resolution_description"] == "Guard restored and verified."
    assert incident["id"] == alert["incident_id"]

    async with alert_api.app.state.database.sessions() as session:
        actions = list(
            await session.scalars(
                select(DomainAudit.action).where(
                    DomainAudit.resource_type == "alert",
                    DomainAudit.resource_id == alert_id,
                )
            )
        )
        notification_events = list(
            await session.scalars(
                select(Notification.event_type)
                .where(
                    Notification.recipient_user_id == recipient.id,
                    Notification.alert_id == UUID(alert_id),
                )
                .order_by(Notification.created_at, Notification.event_type)
            )
        )
    assert actions.count("created") == 1
    assert actions.count("acknowledged") == 1
    assert actions.count("escalated") == 1
    assert actions.count("resolved") == 1
    assert actions.count("closed") == 1
    assert sorted(notification_events) == [
        "acknowledged",
        "closed",
        "created",
        "escalated",
        "resolved",
    ]


async def test_alert_assignment_validates_membership_role_and_active_status(
    alert_api: AlertApi,
) -> None:
    recipient = await create_notification_recipient(alert_api, factory_id=alert_api.factory_id)
    await create_incident(alert_api)
    alert_id = (await get_alerts(alert_api))[0]["id"]
    assignee = await create_assignee(alert_api, factory_id=alert_api.factory_id)

    assigned = await alert_api.client.patch(
        f"{API}/alerts/{alert_id}/assignment",
        json={"assigned_user_id": str(assignee.id)},
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["assigned_user_id"] == str(assignee.id)
    async with alert_api.app.state.database.sessions() as session:
        assignment_events = list(
            await session.scalars(
                select(Notification.event_type).where(
                    Notification.recipient_user_id == recipient.id,
                    Notification.alert_id == UUID(alert_id),
                )
            )
        )
    assert assignment_events.count("assignment_changed") == 1
    unassigned = await alert_api.client.patch(
        f"{API}/alerts/{alert_id}/assignment", json={"assigned_user_id": None}
    )
    assert unassigned.status_code == 200
    assert unassigned.json()["assigned_user_id"] is None

    inactive = await create_assignee(alert_api, status="disabled", factory_id=alert_api.factory_id)
    viewer = await create_assignee(alert_api, role_code="viewer", factory_id=alert_api.factory_id)
    outsider = await create_assignee(alert_api, factory_id=None)
    for candidate in (inactive, viewer, outsider):
        response = await alert_api.client.patch(
            f"{API}/alerts/{alert_id}/assignment",
            json={"assigned_user_id": str(candidate.id)},
        )
        assert response.status_code == 422


async def test_legacy_alerts_manage_only_grants_acknowledgement_and_escalation(
    alert_api: AlertApi,
) -> None:
    await create_incident(alert_api)
    alert_id = (await get_alerts(alert_api))[0]["id"]
    alert_api.profile.permissions = ["alerts.manage"]

    acknowledged = await alert_api.client.post(f"{API}/alerts/{alert_id}/acknowledge")
    assert acknowledged.status_code == 200
    escalated = await alert_api.client.post(f"{API}/alerts/{alert_id}/escalate")
    assert escalated.status_code == 200
    resolution = await alert_api.client.post(
        f"{API}/alerts/{alert_id}/resolve", json={"description": "Done."}
    )
    close = await alert_api.client.post(f"{API}/alerts/{alert_id}/close")
    assignment = await alert_api.client.patch(
        f"{API}/alerts/{alert_id}/assignment", json={"assigned_user_id": None}
    )
    assert [resolution.status_code, close.status_code, assignment.status_code] == [403, 403, 403]


async def test_factory_isolation_hides_alerts_and_limits_lists(alert_api: AlertApi) -> None:
    await create_incident(alert_api)
    async with alert_api.app.state.database.sessions() as session:
        other_factory = Factory(
            code=f"F-{uuid4().hex[:12]}",
            name="Unassigned Factory",
            created_by=alert_api.actor.id,
            updated_by=alert_api.actor.id,
        )
        session.add(other_factory)
        await session.flush()
        other_building = Building(factory_id=other_factory.id, code="B1", name="Other Building")
        session.add(other_building)
        await session.flush()
        other_floor = Floor(building_id=other_building.id, code="F1", name="Other Floor")
        session.add(other_floor)
        await session.flush()
        other_zone = Zone(floor_id=other_floor.id, code="Z1", name="Other Zone")
        session.add(other_zone)
        await session.flush()
        other_incident = Incident(
            incident_number=f"INC-{uuid4().hex[:12]}",
            factory_id=other_factory.id,
            zone_id=other_zone.id,
            title="Private incident",
            category="unsafe_behavior",
            severity="high",
            priority="high",
            status="open",
            occurred_at=datetime.now(UTC),
            reporter_id=alert_api.actor.id,
        )
        session.add(other_incident)
        await session.flush()
        other_alert = Alert(
            factory_id=other_factory.id,
            zone_id=other_zone.id,
            incident_id=other_incident.id,
            category="unsafe_behavior",
            title="Private alert",
            severity="high",
            priority="high",
        )
        session.add(other_alert)
        await session.commit()
        other_alert_id = other_alert.id

    listed = await alert_api.client.get(f"{API}/alerts")
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    hidden = await alert_api.client.get(f"{API}/alerts/{other_alert_id}")
    alert_queries: list[str] = []

    def capture_alert_queries(connection, cursor, statement, parameters, context, executemany):
        if "from alerts" in statement.lower():
            alert_queries.append(statement)

    engine = alert_api.app.state.database.engine.sync_engine
    event.listen(engine, "before_cursor_execute", capture_alert_queries)
    try:
        mutation = await alert_api.client.post(f"{API}/alerts/{other_alert_id}/acknowledge")
    finally:
        event.remove(engine, "before_cursor_execute", capture_alert_queries)

    assert hidden.status_code == mutation.status_code == 404
    assert alert_queries
    assert all("FOR UPDATE" not in statement.upper() for statement in alert_queries)


async def test_concurrent_acknowledgements_are_idempotent_and_audited_once(
    alert_api: AlertApi,
) -> None:
    await create_incident(alert_api)
    alert_id = (await get_alerts(alert_api))[0]["id"]
    results = await asyncio.gather(
        alert_api.client.post(f"{API}/alerts/{alert_id}/acknowledge"),
        alert_api.client.post(f"{API}/alerts/{alert_id}/acknowledge"),
    )
    assert [response.status_code for response in results] == [200, 200]

    async with alert_api.app.state.database.sessions() as session:
        count = await session.scalar(
            select(func.count()).where(
                DomainAudit.resource_type == "alert",
                DomainAudit.resource_id == alert_id,
                DomainAudit.action == "acknowledged",
            )
        )
    assert count == 1


async def test_notification_fanout_inbox_read_state_and_preferences(
    alert_api: AlertApi,
) -> None:
    recipient = await create_notification_recipient(alert_api, factory_id=alert_api.factory_id)
    incident = await create_incident(alert_api)
    alert = (await get_alerts(alert_api))[0]

    actor_inbox = await alert_api.client.get(f"{API}/notifications")
    assert actor_inbox.status_code == 200
    assert actor_inbox.json()["total"] == 0
    recipient_profile = Profile(
        id=recipient.id,
        full_name=recipient.full_name,
        email=recipient.email,
        status=recipient.status,
        email_verified=recipient.email_verified,
        roles=["operator"],
        permissions=["alerts.read"],
    )
    alert_api.app.dependency_overrides[get_current_user] = lambda: recipient
    alert_api.app.dependency_overrides[current_profile] = lambda: recipient_profile
    inbox = await alert_api.client.get(f"{API}/notifications")
    assert inbox.status_code == 200, inbox.text
    assert inbox.json()["total"] == 1
    notification = inbox.json()["items"][0]
    assert notification["alert_id"] == alert["id"]
    assert notification["event_type"] == "created"
    assert notification["metadata_json"]["severity"] == "critical"
    filtered = await alert_api.client.get(
        f"{API}/notifications?severity=critical&event_type=created"
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1

    count = await alert_api.client.get(f"{API}/notifications/unread-count")
    assert count.status_code == 200
    assert count.json()["count"] == 1
    marked = await alert_api.client.patch(f"{API}/notifications/{notification['id']}/read")
    first_read_at = marked.json()["read_at"]
    repeated = await alert_api.client.patch(f"{API}/notifications/{notification['id']}/read")
    assert marked.status_code == repeated.status_code == 200
    assert repeated.json()["read_at"] == first_read_at
    assert (await alert_api.client.get(f"{API}/notifications/unread-count")).json()["count"] == 0

    preferences = await alert_api.client.get(f"{API}/notifications/preferences")
    assert preferences.status_code == 200
    saved = await alert_api.client.put(
        f"{API}/notifications/preferences",
        json={
            "factory_id": str(alert_api.factory_id),
            "in_app_enabled": True,
            "minimum_severity": "critical",
        },
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["minimum_severity"] == "critical"

    async with alert_api.app.state.database.sessions() as session:
        alert_record = await session.get(Alert, UUID(alert["id"]))
        preference = await session.get(
            UserNotificationPreference,
            saved.json()["id"],
        )
        assert alert_record is not None and preference is not None
        event_id = uuid4()
        await create_alert_notifications(
            session, alert_api.actor, alert_record, "escalated", event_id
        )
        await create_alert_notifications(
            session, alert_api.actor, alert_record, "escalated", event_id
        )
        await session.commit()
        rows = list(
            await session.scalars(
                select(Notification).where(
                    Notification.recipient_user_id == recipient.id,
                    Notification.event_id == event_id,
                )
            )
        )
    assert len(rows) == 1

    alert_api.app.dependency_overrides[get_current_user] = lambda: alert_api.actor
    alert_api.app.dependency_overrides[current_profile] = lambda: alert_api.profile
    assignment_alert_id = UUID(alert["id"])
    reassigned = await alert_api.client.post(f"{API}/alerts/{assignment_alert_id}/acknowledge")
    assert reassigned.status_code == 200
    alert_api.app.dependency_overrides[get_current_user] = lambda: recipient
    alert_api.app.dependency_overrides[current_profile] = lambda: recipient_profile
    assert (await alert_api.client.get(f"{API}/notifications?read=unread")).json()["total"] == 2
    read_all = await alert_api.client.post(f"{API}/notifications/read-all")
    assert read_all.status_code == 200
    assert read_all.json()["updated"] == 2
    assert incident["id"] == alert["incident_id"]


async def test_notification_ownership_and_factory_scope_are_enforced(
    alert_api: AlertApi,
) -> None:
    recipient = await create_notification_recipient(alert_api, factory_id=alert_api.factory_id)
    await create_incident(alert_api)
    async with alert_api.app.state.database.sessions() as session:
        notification = await session.scalar(
            select(Notification).where(Notification.recipient_user_id == recipient.id)
        )
        assert notification is not None
        alert_record = await session.scalar(select(Alert).where(Alert.id == notification.alert_id))
        assert alert_record is not None
        actor_notification = Notification(
            recipient_user_id=alert_api.actor.id,
            factory_id=alert_api.factory_id,
            alert_id=alert_record.id,
            event_id=uuid4(),
            event_type="created",
            title="Actor scoped inbox item",
            message="This row belongs to another user.",
        )
        session.add(actor_notification)
        await session.commit()
        actor_notification_id = actor_notification.id
    foreign_read = await alert_api.client.patch(f"{API}/notifications/{notification.id}/read")
    forbidden_preference = await alert_api.client.put(
        f"{API}/notifications/preferences",
        json={"factory_id": str(uuid4()), "minimum_severity": "high"},
    )
    assert foreign_read.status_code == 404
    assert forbidden_preference.status_code == 404

    target_profile = Profile(
        id=recipient.id,
        full_name=recipient.full_name,
        email=recipient.email,
        status=recipient.status,
        email_verified=recipient.email_verified,
        roles=["operator"],
        permissions=["alerts.read"],
    )
    alert_api.app.dependency_overrides[get_current_user] = lambda: recipient
    alert_api.app.dependency_overrides[current_profile] = lambda: target_profile
    own_notification = await alert_api.client.get(f"{API}/notifications")
    assert own_notification.status_code == 200
    assert own_notification.json()["total"] == 1
    read_all = await alert_api.client.post(f"{API}/notifications/read-all")
    assert read_all.status_code == 200
    async with alert_api.app.state.database.sessions() as session:
        actor_notification = await session.get(Notification, actor_notification_id)
        assert actor_notification is not None
        assert actor_notification.read_at is None


async def test_fanout_excludes_inactive_users_memberships_and_disabled_preferences(
    alert_api: AlertApi,
) -> None:
    eligible = await create_notification_recipient(alert_api, factory_id=alert_api.factory_id)
    disabled_account = await create_notification_recipient(
        alert_api, factory_id=alert_api.factory_id, status="disabled"
    )
    inactive_membership = await create_notification_recipient(
        alert_api, factory_id=alert_api.factory_id
    )
    disabled_preference = await create_notification_recipient(
        alert_api, factory_id=alert_api.factory_id
    )
    critical_preference = await create_notification_recipient(
        alert_api, factory_id=alert_api.factory_id
    )
    no_membership = await create_notification_recipient(alert_api)
    global_admin = await create_notification_recipient(alert_api, role_code="super_admin")
    await create_incident(alert_api)
    alert = (await get_alerts(alert_api))[0]

    async with alert_api.app.state.database.sessions() as session:
        membership = await session.scalar(
            select(FactoryMembership).where(
                FactoryMembership.user_id == inactive_membership.id,
                FactoryMembership.factory_id == alert_api.factory_id,
            )
        )
        assert membership is not None
        membership.status = "inactive"
        session.add(
            UserNotificationPreference(
                user_id=disabled_preference.id,
                factory_id=alert_api.factory_id,
                in_app_enabled=False,
            )
        )
        session.add(
            UserNotificationPreference(
                user_id=critical_preference.id,
                factory_id=alert_api.factory_id,
                in_app_enabled=True,
                minimum_severity="critical",
            )
        )
        session.add(Role(code="notification_no_read", name="Notification without read"))
        await session.flush()
        no_read_permission = User(
            full_name="No Alert Read Permission",
            email=f"{uuid4().hex}@example.test",
            password_hash="integration-only-hash",
            status="active",
            email_verified=True,
            failed_logins=0,
        )
        session.add(no_read_permission)
        await session.flush()
        session.add_all(
            [
                UserRole(user_id=no_read_permission.id, role_code="notification_no_read"),
                FactoryMembership(
                    user_id=no_read_permission.id,
                    factory_id=alert_api.factory_id,
                    assigned_by=alert_api.actor.id,
                ),
            ]
        )
        alert_record = await session.get(Alert, UUID(alert["id"]))
        assert alert_record is not None
        alert_record.severity = "high"
        event_id = uuid4()
        await create_alert_notifications(
            session, alert_api.actor, alert_record, "escalated", event_id
        )
        await session.commit()
        recipient_ids = list(
            await session.scalars(
                select(Notification.recipient_user_id).where(
                    Notification.alert_id == UUID(alert["id"]),
                    Notification.event_id == event_id,
                )
            )
        )

    assert recipient_ids == sorted([eligible.id, global_admin.id])
    assert disabled_account.id not in recipient_ids
    assert inactive_membership.id not in recipient_ids
    assert disabled_preference.id not in recipient_ids
    assert critical_preference.id not in recipient_ids
    assert no_membership.id not in recipient_ids
    assert no_read_permission.id not in recipient_ids

    admin_profile = Profile(
        id=global_admin.id,
        full_name=global_admin.full_name,
        email=global_admin.email,
        status=global_admin.status,
        email_verified=global_admin.email_verified,
        roles=["super_admin"],
        permissions=["alerts.read"],
    )
    alert_api.app.dependency_overrides[get_current_user] = lambda: global_admin
    alert_api.app.dependency_overrides[current_profile] = lambda: admin_profile
    global_inbox = await alert_api.client.get(f"{API}/notifications")
    assert global_inbox.status_code == 200
    assert global_inbox.json()["total"] == 2


async def test_concurrent_notification_fanout_deduplicates_recipient_event(
    alert_api: AlertApi,
) -> None:
    recipient = await create_notification_recipient(alert_api, factory_id=alert_api.factory_id)
    await create_incident(alert_api)
    alert_id = UUID((await get_alerts(alert_api))[0]["id"])
    event_id = uuid4()

    async def fan_out_once() -> int:
        async with alert_api.app.state.database.sessions() as session:
            alert = await session.get(Alert, alert_id)
            assert alert is not None
            count = await create_alert_notifications(
                session, alert_api.actor, alert, "escalated", event_id
            )
            await session.commit()
            return count

    await asyncio.gather(fan_out_once(), fan_out_once())
    async with alert_api.app.state.database.sessions() as session:
        rows = list(
            await session.scalars(
                select(Notification).where(
                    Notification.recipient_user_id == recipient.id,
                    Notification.event_id == event_id,
                )
            )
        )
    assert len(rows) == 1


async def test_notification_failure_rolls_back_alert_and_source_transaction(
    alert_api: AlertApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import alerts as alert_service

    async def fail_notification_generation(*args, **kwargs) -> int:
        raise HTTPException(500, "Notification persistence failed.")

    monkeypatch.setattr(
        alert_service,
        "create_alert_notifications",
        fail_notification_generation,
    )
    response = await alert_api.client.post(
        f"{API}/incidents",
        json=IncidentCreate(
            title="Notification rollback test",
            category="unsafe_behavior",
            severity="high",
            zone_id=alert_api.zone_id,
            occurred_at=datetime.now(UTC),
        ).model_dump(mode="json"),
    )
    assert response.status_code == 500

    async with alert_api.app.state.database.sessions() as session:
        incident_count = await session.scalar(select(func.count()).select_from(Incident))
        alert_count = await session.scalar(select(func.count()).select_from(Alert))
        notification_count = await session.scalar(select(func.count()).select_from(Notification))
    assert incident_count == alert_count == notification_count == 0


async def test_failed_alert_generation_rolls_back_incident(
    alert_api: AlertApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.api.v1.endpoints import incidents as incident_endpoint

    async def add_invalid_alert(session: AsyncSession, actor: User, incident: Incident) -> None:
        session.add(
            Alert(
                factory_id=incident.factory_id,
                zone_id=incident.zone_id,
                category=incident.category,
                title=incident.title,
                severity=incident.severity,
                priority=incident.priority,
            )
        )

    monkeypatch.setattr(incident_endpoint, "create_incident_alert", add_invalid_alert)
    response = await alert_api.client.post(
        f"{API}/incidents",
        json=IncidentCreate(
            title="Rollback test",
            category="unsafe_behavior",
            severity="high",
            zone_id=alert_api.zone_id,
            occurred_at=datetime.now(UTC),
        ).model_dump(mode="json"),
    )
    assert response.status_code == 409
    async with alert_api.app.state.database.sessions() as session:
        count = await session.scalar(select(func.count()).select_from(Incident))
    assert count == 0
