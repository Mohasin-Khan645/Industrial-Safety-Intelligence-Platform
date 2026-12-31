"""Factory-scoped alert queries, assignment, and lifecycle operations."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.access import (
    CurrentUser,
    Principal,
    require_factory,
    require_permissions,
)
from app.db.session import SessionDep
from app.models import Alert, FactoryMembership, User, UserRole
from app.schemas.alert import AlertAssignment, AlertOut, AlertResolution
from app.schemas.workplace import Page
from app.services.alerts import (
    acknowledge_alert,
    alert_audit,
    close_alert,
    escalate_alert,
    lock_scoped_alert,
    resolve_alert,
)
from app.services.notifications import create_alert_notifications
from app.services.workplace_records import commit_changes, validate_assignee

router = APIRouter(prefix="/alerts", tags=["alerts"])


async def scoped_alert(session: AsyncSession, user: User, alert_id: UUID) -> Alert:
    alert = await session.get(Alert, alert_id)
    if alert is None:
        raise HTTPException(404, "Alert not found.")
    await require_factory(session, user, alert.factory_id)
    return alert


def require_alert_action(principal: Principal, permission: str, legacy: bool = False) -> None:
    if permission in principal.permissions:
        return
    if legacy and "alerts.manage" in principal.permissions:
        return
    raise HTTPException(403)


async def authorized_factory_ids(session: AsyncSession, user: User) -> list[UUID] | None:
    is_super_admin = await session.scalar(
        select(UserRole.user_id).where(
            UserRole.user_id == user.id,
            UserRole.role_code == "super_admin",
        )
    )
    if is_super_admin:
        return None
    return list(
        await session.scalars(
            select(FactoryMembership.factory_id).where(
                FactoryMembership.user_id == user.id,
                FactoryMembership.status == "active",
            )
        )
    )


def validate_date_range(start_at: datetime | None, end_at: datetime | None) -> None:
    if (start_at and start_at.tzinfo is None) or (end_at and end_at.tzinfo is None):
        raise HTTPException(422, "Date filters must include a timezone.")
    if start_at and end_at and start_at > end_at:
        raise HTTPException(422, "Start date must precede end date.")


@router.get("", response_model=Page)
async def list_alerts(
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("alerts.read"))],
    q: str = Query("", max_length=120),
    factory_id: UUID | None = None,
    zone_id: UUID | None = None,
    severity: str | None = Query(None, pattern="^(low|medium|high|critical)$"),
    priority: str | None = Query(None, pattern="^(low|normal|high|urgent)$"),
    status: str | None = Query(None, pattern="^(open|acknowledged|escalated|resolved|closed)$"),
    category: str | None = Query(None, max_length=80),
    assigned_user_id: UUID | None = None,
    source_type: str | None = Query(None, pattern="^(detection|incident)$"),
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    sort: str = Query("created_at", pattern="^(created_at|updated_at|severity|priority|status)$"),
) -> Page:
    validate_date_range(start_at, end_at)
    factory_ids = await authorized_factory_ids(session, user)
    statement = select(Alert)
    if factory_ids is not None:
        statement = statement.where(Alert.factory_id.in_(factory_ids))
    if factory_id:
        await require_factory(session, user, factory_id)
        statement = statement.where(Alert.factory_id == factory_id)
    if zone_id:
        statement = statement.where(Alert.zone_id == zone_id)
    if severity:
        statement = statement.where(Alert.severity == severity)
    if priority:
        statement = statement.where(Alert.priority == priority)
    if status:
        statement = statement.where(Alert.status == status)
    if category:
        statement = statement.where(Alert.category == category)
    if assigned_user_id:
        statement = statement.where(Alert.assigned_user_id == assigned_user_id)
    if source_type == "detection":
        statement = statement.where(Alert.detection_id.is_not(None))
    elif source_type == "incident":
        statement = statement.where(Alert.incident_id.is_not(None))
    if start_at:
        statement = statement.where(Alert.created_at >= start_at)
    if end_at:
        statement = statement.where(Alert.created_at <= end_at)
    if q:
        search = f"%{q}%"
        statement = statement.where(
            or_(
                Alert.title.ilike(search),
                Alert.description.ilike(search),
                Alert.category.ilike(search),
            )
        )

    total = await session.scalar(
        select(func.count()).select_from(statement.order_by(None).subquery())
    )
    records = list(
        await session.scalars(
            statement.order_by(getattr(Alert, sort).desc(), Alert.id).limit(limit).offset(offset)
        )
    )
    return Page(
        items=[AlertOut.model_validate(record).model_dump(mode="json") for record in records],
        total=total or 0,
        limit=limit,
        offset=offset,
    )


@router.get("/{alert_id}", response_model=AlertOut)
async def get_alert(
    alert_id: UUID,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("alerts.read"))],
) -> Alert:
    return await scoped_alert(session, user, alert_id)


@router.patch("/{alert_id}/assignment", response_model=AlertOut)
async def assign_alert(
    alert_id: UUID,
    data: AlertAssignment,
    session: SessionDep,
    user: CurrentUser,
    principal: Principal,
) -> Alert:
    require_alert_action(principal, "alerts.assign")
    alert = await lock_scoped_alert(session, user, alert_id)
    if alert.status == "closed":
        raise HTTPException(409, "Closed alerts cannot be assigned.")
    await validate_assignee(session, data.assigned_user_id, alert.factory_id)
    previous_user_id = alert.assigned_user_id
    if previous_user_id != data.assigned_user_id:
        alert.assigned_user_id = data.assigned_user_id
        event_id = alert_audit(
            session,
            user,
            alert,
            "assignment_changed",
            previous_user_id=str(previous_user_id) if previous_user_id else "",
            assigned_user_id=str(data.assigned_user_id) if data.assigned_user_id else "",
        )
        await create_alert_notifications(session, user, alert, "assignment_changed", event_id)
    await commit_changes(session)
    await session.refresh(alert)
    return alert


@router.post("/{alert_id}/acknowledge", response_model=AlertOut)
async def acknowledge(
    alert_id: UUID,
    session: SessionDep,
    user: CurrentUser,
    principal: Principal,
) -> Alert:
    require_alert_action(principal, "alerts.acknowledge", legacy=True)
    alert = await lock_scoped_alert(session, user, alert_id)
    changed = acknowledge_alert(alert, user)
    if changed:
        event_id = alert_audit(session, user, alert, "acknowledged")
        await create_alert_notifications(session, user, alert, "acknowledged", event_id)
    await commit_changes(session)
    await session.refresh(alert)
    return alert


@router.post("/{alert_id}/escalate", response_model=AlertOut)
async def escalate(
    alert_id: UUID,
    session: SessionDep,
    user: CurrentUser,
    principal: Principal,
) -> Alert:
    require_alert_action(principal, "alerts.escalate", legacy=True)
    alert = await lock_scoped_alert(session, user, alert_id)
    escalate_alert(alert, user)
    event_id = alert_audit(session, user, alert, "escalated")
    await create_alert_notifications(session, user, alert, "escalated", event_id)
    await commit_changes(session)
    await session.refresh(alert)
    return alert


@router.post("/{alert_id}/resolve", response_model=AlertOut)
async def resolve(
    alert_id: UUID,
    data: AlertResolution,
    session: SessionDep,
    user: CurrentUser,
    principal: Principal,
) -> Alert:
    require_alert_action(principal, "alerts.resolve")
    alert = await lock_scoped_alert(session, user, alert_id)
    resolve_alert(alert, user, data.description)
    event_id = alert_audit(session, user, alert, "resolved")
    await create_alert_notifications(session, user, alert, "resolved", event_id)
    await commit_changes(session)
    await session.refresh(alert)
    return alert


@router.post("/{alert_id}/close", response_model=AlertOut)
async def close(
    alert_id: UUID,
    session: SessionDep,
    user: CurrentUser,
    principal: Principal,
) -> Alert:
    require_alert_action(principal, "alerts.close")
    alert = await lock_scoped_alert(session, user, alert_id)
    close_alert(alert, user)
    event_id = alert_audit(session, user, alert, "closed")
    await create_alert_notifications(session, user, alert, "closed", event_id)
    await commit_changes(session)
    await session.refresh(alert)
    return alert
