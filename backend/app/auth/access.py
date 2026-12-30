from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.tokens import unauthorized
from app.db.session import SessionDep
from app.models import FactoryMembership, RefreshSession, RolePermission, User, UserRole
from app.schemas.auth import Profile

bearer = HTTPBearer(auto_error=False)


def active(user: User, now: datetime) -> bool:
    return user.status == "active" and (user.locked_until is None or user.locked_until <= now)


async def profile(session: AsyncSession, user: User) -> Profile:
    roles = list(
        await session.scalars(
            select(UserRole.role_code)
            .where(UserRole.user_id == user.id)
            .order_by(UserRole.role_code)
        )
    )
    permissions = list(
        await session.scalars(
            select(RolePermission.permission_code)
            .where(RolePermission.role_code.in_(roles))
            .distinct()
            .order_by(RolePermission.permission_code)
        )
    )
    return Profile(
        id=user.id,
        full_name=user.full_name,
        email=user.email,
        status=user.status,
        email_verified=user.email_verified,
        roles=roles,
        permissions=permissions,
    )


async def get_current_user(
    request: Request,
    session: SessionDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> User:
    if credentials is None:
        raise unauthorized()
    uid, family = request.app.state.tokens.read(credentials.credentials)
    query = select(User).where(User.id == uid)
    if request.method not in {"GET", "HEAD"}:
        query = query.with_for_update()
    user = await session.scalar(query)
    now = datetime.now(UTC)
    if user is None or not active(user, now):
        raise unauthorized()
    valid = await session.scalar(
        select(RefreshSession.id)
        .where(
            RefreshSession.family_id == family,
            RefreshSession.user_id == uid,
            RefreshSession.rotated_at.is_(None),
            RefreshSession.revoked_at.is_(None),
            RefreshSession.expires_at > now,
        )
        .limit(1)
    )
    if valid is None:
        raise unauthorized()
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


async def current_profile(session: SessionDep, user: CurrentUser) -> Profile:
    return await profile(session, user)


Principal = Annotated[Profile, Depends(current_profile)]


def require_permissions(*codes: str):
    def check(principal: Principal) -> Profile:
        if not set(codes).issubset(principal.permissions):
            raise HTTPException(403)
        return principal

    return check


def require_roles(*codes: str):
    def check(principal: Principal) -> Profile:
        if not set(codes).intersection(principal.roles):
            raise HTTPException(403)
        return principal

    return check


def require_factory_access(principal: Principal, factory_id: UUID) -> None:
    """Only platform administrators have global scope until factory assignments exist."""
    if "super_admin" not in principal.roles:
        raise HTTPException(403)


async def can_access_factory(session: AsyncSession, user: User, factory_id: UUID) -> bool:
    if user.status != "active":
        return False
    if await session.scalar(
        select(UserRole.user_id).where(
            UserRole.user_id == user.id, UserRole.role_code == "super_admin"
        )
    ):
        return True
    return bool(
        await session.scalar(
            select(FactoryMembership.id).where(
                FactoryMembership.user_id == user.id,
                FactoryMembership.factory_id == factory_id,
                FactoryMembership.status == "active",
            )
        )
    )


async def require_factory(session: AsyncSession, user: User, factory_id: UUID) -> None:
    if not await can_access_factory(session, user, factory_id):
        raise HTTPException(404)
