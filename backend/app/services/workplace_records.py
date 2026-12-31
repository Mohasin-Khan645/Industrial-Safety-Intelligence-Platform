"""Shared factory-scoped services for detections and incidents."""

from datetime import UTC, datetime
from typing import TypeVar
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import Select, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth.access import can_access_factory, require_factory
from app.models import (
    Building,
    Camera,
    Detection,
    DomainAudit,
    Factory,
    Floor,
    Incident,
    User,
    UserRole,
    Zone,
)
from app.schemas.workplace import DetectionOut, IncidentOut, Page

Record = TypeVar("Record", Detection, Incident)


def audit_event(
    session: AsyncSession,
    actor: User,
    resource_type: str,
    resource_id: UUID,
    action: str,
    **metadata: str,
) -> UUID:
    event_id = uuid4()
    session.add(
        DomainAudit(
            id=event_id,
            actor_id=actor.id,
            resource_type=resource_type,
            resource_id=str(resource_id),
            action=action,
            metadata_json=metadata,
        )
    )
    return event_id


async def commit_changes(session: AsyncSession) -> None:
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            409, "The record conflicts with an existing identifier or relationship."
        ) from exc


async def camera_in_scope(session: AsyncSession, user: User, camera_id: UUID) -> Camera:
    camera = await session.get(Camera, camera_id)
    if camera is None:
        raise HTTPException(404, "Camera not found.")
    await require_factory(session, user, camera.factory_id)
    return camera


async def resolve_location(
    session: AsyncSession, user: User, zone_id: UUID, camera_id: UUID | None = None
):
    zone = await session.scalar(
        select(Zone)
        .options(
            selectinload(Zone.floor).selectinload(Floor.building).selectinload(Building.factory)
        )
        .where(Zone.id == zone_id)
    )
    if zone is None:
        raise HTTPException(404, "Zone not found.")
    factory = await session.get(Factory, zone.floor.building.factory_id)
    if factory is None:
        raise HTTPException(404, "Factory not found.")
    await require_factory(session, user, factory.id)
    if (
        zone.status != "active"
        or zone.floor.status != "active"
        or zone.floor.building.status != "active"
    ):
        raise HTTPException(409, "Detection or incident location must be active.")
    camera = None
    if camera_id is not None:
        camera = await session.get(Camera, camera_id)
        if camera is None:
            raise HTTPException(404, "Camera not found.")
        if camera.factory_id != factory.id or camera.zone_id != zone.id:
            raise HTTPException(422, "Camera must belong to the selected factory and zone.")
    return factory, zone, camera


async def validate_assignee(
    session: AsyncSession, user_id: UUID | None, factory_id: UUID
) -> User | None:
    if user_id is None:
        return None
    user = await session.get(User, user_id)
    if user is None or user.status != "active":
        raise HTTPException(422, "Assignee must be an active user.")
    roles = set(
        await session.scalars(select(UserRole.role_code).where(UserRole.user_id == user_id))
    )
    if not roles.intersection({"super_admin", "factory_admin", "safety_manager", "safety_officer"}):
        raise HTTPException(422, "Assignee must have an investigation-capable role.")
    if "super_admin" not in roles and not await can_access_factory(session, user, factory_id):
        raise HTTPException(422, "Assignee must have active membership in this factory.")
    return user


async def scoped_detection(session: AsyncSession, user: User, detection_id: UUID) -> Detection:
    detection = await session.get(Detection, detection_id)
    if detection is None:
        raise HTTPException(404)
    await require_factory(session, user, detection.factory_id)
    return detection


async def scoped_incident(session: AsyncSession, user: User, incident_id: UUID) -> Incident:
    incident = await session.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(404)
    await require_factory(session, user, incident.factory_id)
    return incident


async def page_records(
    session: AsyncSession,
    statement: Select,
    schema: type[DetectionOut] | type[IncidentOut],
    limit: int,
    offset: int,
) -> Page:
    total = (
        await session.scalar(select(func.count()).select_from(statement.order_by(None).subquery()))
        or 0
    )
    records = list(await session.scalars(statement.limit(limit).offset(offset)))
    return Page(
        items=[schema.model_validate(record).model_dump(mode="json") for record in records],
        total=total,
        limit=limit,
        offset=offset,
    )


def detection_output(record: Detection) -> dict:
    box = None
    if record.bbox_x1 is not None:
        box = {
            "x1": record.bbox_x1,
            "y1": record.bbox_y1,
            "x2": record.bbox_x2,
            "y2": record.bbox_y2,
        }
    item = {
        field: getattr(record, field)
        for field in (
            "id",
            "camera_id",
            "factory_id",
            "zone_id",
            "category",
            "detected_class",
            "confidence",
            "severity",
            "observed_at",
            "provenance",
            "review_status",
            "tracking_identifier",
            "model_name",
            "model_version",
            "created_by",
            "created_at",
            "updated_at",
        )
    }
    return DetectionOut.model_validate({**item, "bounding_box": box}).model_dump(mode="json")


def incident_number(incident_id: UUID, now: datetime | None = None) -> str:
    timestamp = now or datetime.now(UTC)
    return f"INC-{timestamp.year}-{incident_id.hex[:12].upper()}"
