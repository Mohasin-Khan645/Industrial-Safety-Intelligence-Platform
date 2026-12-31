"""Authenticated per-user in-app inbox and preference endpoints."""

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.access import CurrentUser, require_factory
from app.db.session import SessionDep
from app.models import FactoryMembership, Notification, User, UserNotificationPreference, UserRole
from app.schemas.notification import (
    NotificationOut,
    NotificationPage,
    PreferenceOut,
    PreferenceUpdate,
    ReadAllResult,
    ReadFilter,
    Severity,
    UnreadCount,
)

router = APIRouter(prefix="/notifications", tags=["notifications"])


async def accessible_factory_ids(session: AsyncSession, user: User) -> list[UUID] | None:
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


async def owned_notification(
    session: AsyncSession, user: User, notification_id: UUID
) -> Notification:
    notification = await session.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.recipient_user_id == user.id,
        )
    )
    if notification is None:
        raise HTTPException(404, "Notification not found.")
    await require_factory(session, user, notification.factory_id)
    return notification


def notification_scope(statement, factory_ids: list[UUID] | None, factory_id: UUID | None):
    if factory_ids is not None:
        statement = statement.where(Notification.factory_id.in_(factory_ids))
    if factory_id is not None:
        statement = statement.where(Notification.factory_id == factory_id)
    return statement


@router.get("", response_model=NotificationPage)
async def list_notifications(
    session: SessionDep,
    user: CurrentUser,
    read: ReadFilter = "all",
    factory_id: UUID | None = None,
    event_type: str | None = Query(None, min_length=1, max_length=40),
    severity: Severity | None = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> NotificationPage:
    if factory_id is not None:
        await require_factory(session, user, factory_id)
    factory_ids = await accessible_factory_ids(session, user)
    statement = select(Notification).where(Notification.recipient_user_id == user.id)
    statement = notification_scope(statement, factory_ids, factory_id)
    if read == "read":
        statement = statement.where(Notification.read_at.is_not(None))
    elif read == "unread":
        statement = statement.where(Notification.read_at.is_(None))
    if event_type:
        statement = statement.where(Notification.event_type == event_type)
    if severity:
        statement = statement.where(Notification.metadata_json["severity"].astext == severity)

    total = await session.scalar(
        select(func.count()).select_from(statement.order_by(None).subquery())
    )
    rows = list(
        await session.scalars(
            statement.order_by(Notification.created_at.desc(), Notification.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    return NotificationPage(
        items=[NotificationOut.model_validate(row) for row in rows],
        total=total or 0,
        limit=limit,
        offset=offset,
    )


@router.get("/unread-count", response_model=UnreadCount)
async def unread_count(
    session: SessionDep,
    user: CurrentUser,
    factory_id: UUID | None = None,
) -> UnreadCount:
    if factory_id is not None:
        await require_factory(session, user, factory_id)
    factory_ids = await accessible_factory_ids(session, user)
    statement = (
        select(func.count())
        .select_from(Notification)
        .where(
            Notification.recipient_user_id == user.id,
            Notification.read_at.is_(None),
        )
    )
    statement = notification_scope(statement, factory_ids, factory_id)
    return UnreadCount(count=await session.scalar(statement) or 0)


@router.patch("/{notification_id}/read", response_model=NotificationOut)
async def mark_read(
    notification_id: UUID,
    session: SessionDep,
    user: CurrentUser,
) -> NotificationOut:
    notification = await owned_notification(session, user, notification_id)
    if notification.read_at is None:
        read_at = datetime.now(UTC)
        await session.execute(
            update(Notification)
            .where(
                Notification.id == notification_id,
                Notification.recipient_user_id == user.id,
                Notification.read_at.is_(None),
            )
            .values(read_at=read_at)
        )
        await session.commit()
        await session.refresh(notification)
    return NotificationOut.model_validate(notification)


@router.post("/read-all", response_model=ReadAllResult)
async def mark_all_read(
    session: SessionDep,
    user: CurrentUser,
    factory_id: UUID | None = None,
) -> ReadAllResult:
    if factory_id is not None:
        await require_factory(session, user, factory_id)
    factory_ids = await accessible_factory_ids(session, user)
    statement = update(Notification).where(
        Notification.recipient_user_id == user.id,
        Notification.read_at.is_(None),
    )
    if factory_ids is not None:
        statement = statement.where(Notification.factory_id.in_(factory_ids))
    if factory_id is not None:
        statement = statement.where(Notification.factory_id == factory_id)
    result = await session.execute(statement.values(read_at=datetime.now(UTC)))
    await session.commit()
    return ReadAllResult(updated=result.rowcount or 0)


@router.get("/preferences", response_model=list[PreferenceOut])
async def list_preferences(
    session: SessionDep,
    user: CurrentUser,
    factory_id: UUID | None = None,
) -> list[PreferenceOut]:
    if factory_id is not None:
        await require_factory(session, user, factory_id)
    factory_ids = await accessible_factory_ids(session, user)
    statement = select(UserNotificationPreference).where(
        UserNotificationPreference.user_id == user.id
    )
    if factory_ids is not None:
        statement = statement.where(UserNotificationPreference.factory_id.in_(factory_ids))
    if factory_id is not None:
        statement = statement.where(UserNotificationPreference.factory_id == factory_id)
    rows = list(await session.scalars(statement.order_by(UserNotificationPreference.factory_id)))
    return [PreferenceOut.model_validate(row) for row in rows]


@router.put("/preferences", response_model=PreferenceOut)
async def update_preference(
    data: PreferenceUpdate,
    session: SessionDep,
    user: CurrentUser,
) -> PreferenceOut:
    await require_factory(session, user, data.factory_id)
    statement = (
        insert(UserNotificationPreference)
        .values(
            user_id=user.id,
            factory_id=data.factory_id,
            in_app_enabled=data.in_app_enabled,
            minimum_severity=data.minimum_severity,
        )
        .on_conflict_do_update(
            constraint="uq_user_notification_preferences_user_factory",
            set_={
                "in_app_enabled": data.in_app_enabled,
                "minimum_severity": data.minimum_severity,
                "updated_at": func.now(),
            },
        )
        .returning(UserNotificationPreference)
    )
    preference = await session.scalar(statement)
    await session.commit()
    if preference is None:
        raise HTTPException(500, "Notification preference could not be saved.")
    await session.refresh(preference)
    return PreferenceOut.model_validate(preference)
