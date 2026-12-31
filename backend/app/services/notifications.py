"""Transactional in-app notification generation and recipient selection."""

from uuid import UUID

from sqlalchemy import and_, case, exists, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models import (
    Alert,
    FactoryMembership,
    Notification,
    RolePermission,
    User,
    UserNotificationPreference,
    UserRole,
)

SEVERITY_RANK = {"low": 0, "medium": 1, "high": 2, "critical": 3}


async def eligible_recipient_ids(
    session: AsyncSession,
    alert: Alert,
    actor_id: UUID,
) -> list[UUID]:
    membership = exists(
        select(FactoryMembership.id).where(
            FactoryMembership.user_id == UserRole.user_id,
            FactoryMembership.factory_id == alert.factory_id,
            FactoryMembership.status == "active",
        )
    )
    super_admin_role = aliased(UserRole)
    is_super_admin = exists(
        select(super_admin_role.user_id).where(
            super_admin_role.user_id == User.id,
            super_admin_role.role_code == "super_admin",
        )
    )
    severity_values = case(
        (UserNotificationPreference.minimum_severity == "low", 0),
        (UserNotificationPreference.minimum_severity == "medium", 1),
        (UserNotificationPreference.minimum_severity == "high", 2),
        (UserNotificationPreference.minimum_severity == "critical", 3),
        else_=0,
    )
    alert_rank = SEVERITY_RANK[alert.severity]
    statement = (
        select(User.id)
        .join(UserRole, UserRole.user_id == User.id)
        .join(
            RolePermission,
            and_(
                RolePermission.role_code == UserRole.role_code,
                RolePermission.permission_code == "alerts.read",
            ),
        )
        .outerjoin(
            UserNotificationPreference,
            and_(
                UserNotificationPreference.user_id == User.id,
                UserNotificationPreference.factory_id == alert.factory_id,
            ),
        )
        .where(
            User.status == "active",
            User.id != actor_id,
            or_(membership, is_super_admin),
            or_(UserNotificationPreference.id.is_(None), UserNotificationPreference.in_app_enabled),
            severity_values <= alert_rank,
        )
        .distinct()
        .order_by(User.id)
    )
    return list(await session.scalars(statement))


async def create_alert_notifications(
    session: AsyncSession,
    actor: User,
    alert: Alert,
    event_type: str,
    event_id: UUID,
) -> int:
    """Create one in-app inbox row per eligible recipient without committing."""
    recipient_ids = await eligible_recipient_ids(session, alert, actor.id)
    if not recipient_ids:
        return 0

    action_label = event_type.replace("_", " ")
    message = f"{action_label.capitalize()}: {alert.title} ({alert.severity} severity)."
    rows = [
        {
            "recipient_user_id": recipient_id,
            "factory_id": alert.factory_id,
            "alert_id": alert.id,
            "event_id": event_id,
            "event_type": event_type,
            "title": alert.title,
            "message": message[:500],
            "metadata_json": {
                "alert_id": str(alert.id),
                "factory_id": str(alert.factory_id),
                "severity": alert.severity,
                "status": alert.status,
            },
        }
        for recipient_id in recipient_ids
    ]
    statement = (
        insert(Notification)
        .values(rows)
        .on_conflict_do_nothing(
            index_elements=[Notification.recipient_user_id, Notification.event_id]
        )
    )
    result = await session.execute(statement)
    return result.rowcount or 0
