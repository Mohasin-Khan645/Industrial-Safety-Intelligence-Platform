from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.auth.access import current_profile, get_current_user
from app.core.config import Settings
from app.main import create_app
from app.models import (
    Building,
    Camera,
    Factory,
    FactoryMembership,
    Floor,
    User,
    UserRole,
    Zone,
)
from app.schemas.auth import Profile
from app.schemas.workplace import IncidentCreate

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
    "evidence.read",
    "evidence.manage",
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
