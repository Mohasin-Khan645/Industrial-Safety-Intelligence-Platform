"""Factory-scoped observation records; these are not inference results by default."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.access import CurrentUser, Principal, require_factory, require_permissions
from app.db.session import SessionDep
from app.models import Detection, FactoryMembership, Incident, IncidentDetection, User, UserRole
from app.schemas.workplace import (
    DetectionCreate,
    DetectionOut,
    DetectionReview,
    IncidentOut,
    Page,
)
from app.services.alerts import create_detection_alert
from app.services.workplace_records import (
    audit_event,
    camera_in_scope,
    commit_changes,
    detection_output,
    scoped_detection,
)

router = APIRouter(prefix="/detections", tags=["detections"])
REVIEW_TRANSITIONS = {
    "pending": {"verified", "dismissed"},
    "verified": {"pending"},
    "dismissed": {"pending"},
}


async def camera_factory_ids(session: AsyncSession, user: User) -> list[UUID] | None:
    if await session.scalar(
        select(UserRole.user_id).where(
            UserRole.user_id == user.id, UserRole.role_code == "super_admin"
        )
    ):
        return None
    return list(
        await session.scalars(
            select(FactoryMembership.factory_id).where(
                FactoryMembership.user_id == user.id,
                FactoryMembership.status == "active",
            )
        )
    )


async def detection_page(session: AsyncSession, statement: Select, limit: int, offset: int) -> Page:
    total = (
        await session.scalar(select(func.count()).select_from(statement.order_by(None).subquery()))
        or 0
    )
    records = list(await session.scalars(statement.limit(limit).offset(offset)))
    return Page(
        items=[detection_output(record) for record in records],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=DetectionOut, status_code=201)
async def create_detection(
    data: DetectionCreate,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("detections.manage"))],
) -> dict:
    camera = await camera_in_scope(session, user, data.camera_id)
    box = data.bounding_box
    detection = Detection(
        camera_id=camera.id,
        factory_id=camera.factory_id,
        zone_id=camera.zone_id,
        category=data.category,
        detected_class=data.detected_class,
        confidence=data.confidence,
        severity=data.severity,
        observed_at=data.observed_at,
        provenance=data.provenance,
        review_status="pending",
        bbox_x1=box.x1 if box else None,
        bbox_y1=box.y1 if box else None,
        bbox_x2=box.x2 if box else None,
        bbox_y2=box.y2 if box else None,
        tracking_identifier=data.tracking_identifier,
        created_by=user.id,
    )
    session.add(detection)
    await session.flush()
    audit_event(
        session,
        user,
        "detection",
        detection.id,
        "created",
        provenance=detection.provenance,
        camera_id=str(camera.id),
    )
    await create_detection_alert(session, user, detection)
    await commit_changes(session)
    await session.refresh(detection)
    return detection_output(detection)


@router.get("", response_model=Page)
async def list_detections(
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("detections.read"))],
    q: str = Query("", max_length=120),
    factory_id: UUID | None = None,
    zone_id: UUID | None = None,
    camera_id: UUID | None = None,
    category: str | None = Query(None, max_length=80),
    severity: str | None = Query(None, pattern="^(low|medium|high|critical)$"),
    provenance: str | None = Query(None, pattern="^(manual|test|external|model)$"),
    review_status: str | None = Query(None, pattern="^(pending|verified|dismissed)$"),
    min_confidence: Annotated[Decimal | None, Query(ge=0, le=1)] = None,
    max_confidence: Annotated[Decimal | None, Query(ge=0, le=1)] = None,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    sort: str = Query("observed_at", pattern="^(observed_at|confidence|created_at|severity)$"),
) -> Page:
    if start_at and start_at.tzinfo is None or end_at and end_at.tzinfo is None:
        raise HTTPException(422, "Date filters must include a timezone.")
    if start_at and end_at and start_at > end_at:
        raise HTTPException(422, "Start date must precede end date.")
    ids = await camera_factory_ids(session, user)
    statement = select(Detection)
    if ids is not None:
        statement = statement.where(Detection.factory_id.in_(ids))
    if factory_id:
        await require_factory(session, user, factory_id)
        statement = statement.where(Detection.factory_id == factory_id)
    if zone_id:
        statement = statement.where(Detection.zone_id == zone_id)
    if camera_id:
        statement = statement.where(Detection.camera_id == camera_id)
    if category:
        statement = statement.where(Detection.category == category)
    if severity:
        statement = statement.where(Detection.severity == severity)
    if provenance:
        statement = statement.where(Detection.provenance == provenance)
    if review_status:
        statement = statement.where(Detection.review_status == review_status)
    if min_confidence is not None:
        statement = statement.where(Detection.confidence >= min_confidence)
    if max_confidence is not None:
        statement = statement.where(Detection.confidence <= max_confidence)
    if start_at:
        statement = statement.where(Detection.observed_at >= start_at)
    if end_at:
        statement = statement.where(Detection.observed_at <= end_at)
    if q:
        statement = statement.where(
            or_(
                Detection.detected_class.ilike(f"%{q}%"),
                Detection.category.ilike(f"%{q}%"),
                Detection.tracking_identifier.ilike(f"%{q}%"),
            )
        )
    order_column = getattr(Detection, sort)
    return await detection_page(
        session, statement.order_by(order_column.desc(), Detection.id), limit, offset
    )


@router.get("/{detection_id}", response_model=DetectionOut)
async def get_detection(
    detection_id: UUID,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("detections.read"))],
) -> dict:
    return detection_output(await scoped_detection(session, user, detection_id))


@router.patch("/{detection_id}", response_model=DetectionOut)
async def review_detection(
    detection_id: UUID,
    data: DetectionReview,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("detections.review"))],
) -> dict:
    detection = await scoped_detection(session, user, detection_id)
    if data.review_status not in REVIEW_TRANSITIONS.get(detection.review_status, set()):
        raise HTTPException(
            409,
            f"Detection review cannot transition from {detection.review_status} to {data.review_status}.",
        )
    previous = detection.review_status
    detection.review_status = data.review_status
    audit_event(
        session,
        user,
        "detection",
        detection.id,
        "review_status_changed",
        previous=previous,
        status=data.review_status,
    )
    await commit_changes(session)
    await session.refresh(detection)
    return detection_output(detection)


@router.get("/{detection_id}/incident", response_model=list[IncidentOut])
async def detection_incidents(
    detection_id: UUID,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("detections.read"))],
) -> list[Incident]:
    detection = await scoped_detection(session, user, detection_id)
    incidents = list(
        await session.scalars(
            select(Incident)
            .join(IncidentDetection, IncidentDetection.incident_id == Incident.id)
            .where(IncidentDetection.detection_id == detection.id)
            .order_by(Incident.created_at.desc())
        )
    )
    return incidents
