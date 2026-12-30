import secrets
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.auth.access import require_factory_access, require_permissions, require_roles
from app.auth.passwords import Passwords
from app.auth.tokens import Tokens
from app.core.config import Settings
from app.schemas.auth import Profile, Register


@pytest.mark.anyio
async def test_argon2id_and_input_limits(settings: Settings) -> None:
    passwords = Passwords(settings)
    raw = secrets.token_urlsafe(20)
    encoded = await passwords.hash(raw)
    assert encoded.startswith("$argon2id$") and raw not in encoded
    assert await passwords.verify(encoded, raw)
    assert not await passwords.verify(encoded, raw + "x")
    assert not await passwords.verify(encoded, "")
    with pytest.raises(ValueError):
        await passwords.hash("too short")
    with pytest.raises(ValidationError):
        Register(email="invalid", full_name=" ", password="x" * 129)


@pytest.mark.parametrize(
    "issue", ["valid", "signature", "issuer", "audience", "expiry", "type", "missing", "algorithm"]
)
def test_access_token_contract(settings: Settings, issue: str) -> None:
    tokens = Tokens(settings)
    user_id, family = uuid4(), uuid4()
    raw = tokens.issue(user_id, family)
    claims = jwt.decode(raw, tokens.key, algorithms=["HS256"], audience=settings.token_audience)
    assert claims["jti"] and claims["iat"] < claims["exp"]
    if issue == "valid":
        assert tokens.read(raw) == (user_id, family)
        return
    if issue == "missing":
        del claims["sid"]
    claims.update(
        {
            "issuer": {"iss": "other"},
            "audience": {"aud": "other"},
            "type": {"type": "refresh"},
            "expiry": {"exp": datetime.now(UTC) - timedelta(minutes=1)},
        }.get(issue, {})
    )
    key = secrets.token_urlsafe(64) if issue == "signature" else tokens.key
    wrong = jwt.encode(claims, key, algorithm="HS384" if issue == "algorithm" else "HS256")
    with pytest.raises(HTTPException) as exc:
        tokens.read(wrong)
    assert exc.value.status_code == 401


@pytest.mark.parametrize("key", [None, "short", "x" * 40])
def test_production_requires_signing_configuration(key: str | None) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="production", cors_origins=[], jwt_signing_key=key)


def test_role_permission_and_factory_guards() -> None:
    user = Profile(
        id=uuid4(),
        email="tester@example.org",
        full_name="Tester",
        status="active",
        email_verified=False,
        roles=["factory_admin"],
        permissions=["cameras.read"],
    )
    assert require_permissions("cameras.read")(user) == user
    assert require_roles("factory_admin")(user) == user
    for guard in [require_permissions("users.read"), require_roles("super_admin")]:
        with pytest.raises(HTTPException) as exc:
            guard(user)
        assert exc.value.status_code == 403
    with pytest.raises(HTTPException) as exc:
        require_factory_access(user, uuid4())
    assert exc.value.status_code == 403
    require_factory_access(user.model_copy(update={"roles": ["super_admin"]}), uuid4())
