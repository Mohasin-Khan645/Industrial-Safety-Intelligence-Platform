from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select

from app.auth.access import (
    CurrentUser,
    Principal,
    active,
    profile,
    require_permissions,
    require_roles,
)
from app.auth.accounts import check_login, create_account
from app.auth.audit import record
from app.auth.sessions import cookie_name, issue_session, locked_session, revoke
from app.auth.tokens import unauthorized
from app.db.session import SessionDep
from app.models import RolePermission
from app.schemas.auth import AccessToken, ChangePassword, Login, Profile, Register, UpdateProfile


def protect_browser_write(request: Request, response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"
    if request.method in {"GET", "HEAD"}:
        return
    # The custom header forces browser preflight. Reject unlisted Origins on the actual request too.
    origin = request.headers.get("origin")
    if request.headers.get("x-oraf-csrf") != "1" or (
        origin is not None and origin not in request.app.state.config.cors_origins
    ):
        raise HTTPException(403)


router = APIRouter(dependencies=[Depends(protect_browser_write)], tags=["accounts"])


@router.post("/auth/register", status_code=201)
async def register(data: Register, session: SessionDep, request: Request) -> Profile:
    user = await create_account(session, data, request.app.state.passwords, "viewer")
    record(session, request, "registered", user.id)
    result = await profile(session, user)
    await session.commit()
    return result


@router.post("/auth/login")
async def login(
    data: Login, session: SessionDep, request: Request, response: Response
) -> AccessToken:
    user = await check_login(session, request, data)
    expires = datetime.now(UTC) + timedelta(days=request.app.state.config.refresh_days)
    result = issue_session(session, request, response, user, uuid4(), expires)
    await session.commit()
    return result


@router.post("/auth/refresh")
async def refresh(session: SessionDep, request: Request, response: Response) -> AccessToken:
    found = await locked_session(session, request)
    if found is None:
        raise unauthorized()
    user, token = found
    now = datetime.now(UTC)
    if token.rotated_at is not None and token.revoked_at is None:
        await revoke(session, user.id, token.family_id)
        record(session, request, "refresh_reuse", user.id)
        await session.commit()
        raise unauthorized()
    if token.revoked_at or token.expires_at <= now or not active(user, now):
        raise unauthorized()
    token.rotated_at = now
    result = issue_session(session, request, response, user, token.family_id, token.expires_at)
    record(session, request, "refresh_rotated", user.id)
    await session.commit()
    return result


@router.post("/auth/logout", status_code=204)
async def logout(session: SessionDep, request: Request, response: Response) -> None:
    found = await locked_session(session, request)
    if found:
        user, token = found
        if token.revoked_at is None:
            await revoke(session, user.id, token.family_id)
            record(session, request, "logout", user.id)
            await session.commit()
    response.delete_cookie(
        cookie_name(request),
        path="/",
        httponly=True,
        samesite="strict",
        secure=request.app.state.config.environment == "production",
    )


@router.get("/auth/me")
async def me(principal: Principal) -> Profile:
    return principal


@router.patch("/users/me")
async def update_profile(
    data: UpdateProfile, user: CurrentUser, session: SessionDep, request: Request
) -> Profile:
    user.full_name = data.full_name
    record(session, request, "profile_updated", user.id)
    result = await profile(session, user)
    await session.commit()
    return result


@router.post("/auth/change-password", status_code=204)
async def change_password(
    data: ChangePassword,
    user: CurrentUser,
    session: SessionDep,
    request: Request,
    response: Response,
) -> None:
    passwords = request.app.state.passwords
    current = data.current_password.get_secret_value()
    new = data.new_password.get_secret_value()
    if not await passwords.verify(user.password_hash, current):
        raise unauthorized()
    if current == new:
        raise HTTPException(422)
    user.password_hash = await passwords.hash(new)
    await revoke(session, user.id)
    record(session, request, "password_changed", user.id)
    await session.commit()
    response.delete_cookie(
        cookie_name(request),
        path="/",
        httponly=True,
        samesite="strict",
        secure=request.app.state.config.environment == "production",
    )


@router.get(
    "/auth/roles",
    dependencies=[
        Depends(require_permissions("users.read")),
        Depends(require_roles("super_admin")),
    ],
)
async def role_catalog(session: SessionDep) -> dict[str, list[str]]:
    grants: dict[str, list[str]] = {}
    rows = await session.execute(
        select(RolePermission.role_code, RolePermission.permission_code).order_by(
            RolePermission.role_code, RolePermission.permission_code
        )
    )
    for role, permission in rows:
        grants.setdefault(role, []).append(permission)
    return grants
