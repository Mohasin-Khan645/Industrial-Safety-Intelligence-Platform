import secrets
from datetime import UTC, datetime
from uuid import UUID

from fastapi import Request, Response
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.tokens import refresh_digest
from app.models import RefreshSession, User
from app.schemas.auth import AccessToken


def cookie_name(request: Request) -> str:
    return (
        "__Host-oraf_refresh"
        if request.app.state.config.environment == "production"
        else "oraf_refresh"
    )


def issue_session(
    session: AsyncSession,
    request: Request,
    response: Response,
    user: User,
    family: UUID,
    expires_at: datetime,
) -> AccessToken:
    raw = secrets.token_urlsafe(48)
    session.add(
        RefreshSession(
            user_id=user.id, family_id=family, expires_at=expires_at, digest=refresh_digest(raw)
        )
    )
    config = request.app.state.config
    response.set_cookie(
        cookie_name(request),
        raw,
        max_age=max(0, int((expires_at - datetime.now(UTC)).total_seconds())),
        path="/",
        httponly=True,
        secure=config.environment == "production",
        samesite="strict",
    )
    response.headers["Cache-Control"] = "no-store"
    return AccessToken(
        access_token=request.app.state.tokens.issue(user.id, family),
        expires_in=config.access_minutes * 60,
    )


async def locked_session(
    session: AsyncSession, request: Request
) -> tuple[User, RefreshSession] | None:
    raw = request.cookies.get(cookie_name(request))
    if not raw or len(raw) != 64:
        return None
    digest = refresh_digest(raw)
    owner = await session.scalar(
        select(RefreshSession.user_id).where(RefreshSession.digest == digest)
    )
    if owner is None:
        return None
    # All session writers acquire the owner lock first. Re-read the token after waiting.
    user = await session.scalar(select(User).where(User.id == owner).with_for_update())
    row = await session.scalar(select(RefreshSession).where(RefreshSession.digest == digest))
    if user is None or row is None:
        return None
    return user, row


async def revoke(session: AsyncSession, user_id: UUID, family: UUID | None = None) -> None:
    stmt = update(RefreshSession).where(
        RefreshSession.user_id == user_id, RefreshSession.revoked_at.is_(None)
    )
    if family is not None:
        stmt = stmt.where(RefreshSession.family_id == family)
    await session.execute(stmt.values(revoked_at=datetime.now(UTC)))
