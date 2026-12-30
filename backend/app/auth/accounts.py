from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, Request
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.access import active
from app.auth.audit import record
from app.auth.passwords import Passwords
from app.auth.sessions import revoke
from app.auth.tokens import unauthorized
from app.models import User, UserRole
from app.schemas.auth import Login, Register


async def create_account(
    session: AsyncSession, data: Register, passwords: Passwords, role: str
) -> User:
    encoded = await passwords.hash(data.password.get_secret_value())
    stmt = insert(User).values(email=data.email, full_name=data.full_name, password_hash=encoded)
    user = await session.scalar(
        stmt.on_conflict_do_nothing(index_elements=[User.email]).returning(User)
    )
    if user is None:
        raise HTTPException(409)
    session.add(UserRole(user_id=user.id, role_code=role))
    await session.flush()
    return user


async def check_login(session: AsyncSession, request: Request, data: Login) -> User:
    user = await session.scalar(select(User).where(User.email == data.email).with_for_update())
    passwords: Passwords = request.app.state.passwords
    valid = await passwords.verify(
        user.password_hash if user else passwords.dummy, data.password.get_secret_value()
    )
    now = datetime.now(UTC)
    config = request.app.state.config
    if user and user.locked_until and user.locked_until <= now:
        user.locked_until = None
        user.failed_logins = 0
    if user is None or not valid or not active(user, now):
        record(session, request, "login_failed", user.id if user else None)
        if user and active(user, now):
            user.failed_logins += 1
            if user.failed_logins >= config.login_failure_limit:
                user.locked_until = now + timedelta(minutes=config.lockout_minutes)
                await revoke(session, user.id)
                record(session, request, "account_locked", user.id)
        await session.commit()
        raise unauthorized()
    user.last_login_at = now
    user.failed_logins = 0
    record(session, request, "login_succeeded", user.id)
    return user
