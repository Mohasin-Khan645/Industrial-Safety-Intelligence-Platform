import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import jwt
from fastapi import HTTPException

from app.core.config import Settings


def unauthorized() -> HTTPException:
    return HTTPException(401, headers={"WWW-Authenticate": "Bearer"})


def refresh_digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


class Tokens:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.key = (
            settings.jwt_signing_key.get_secret_value()
            if settings.jwt_signing_key
            else secrets.token_urlsafe(48)
        )

    def issue(self, user_id: UUID, family: UUID) -> str:
        now = datetime.now(UTC)
        return jwt.encode(
            {
                "sub": str(user_id),
                "sid": str(family),
                "iat": now,
                "exp": now + timedelta(minutes=self.settings.access_minutes),
                "iss": self.settings.token_issuer,
                "aud": self.settings.token_audience,
                "jti": str(uuid4()),
                "type": "access",
            },
            self.key,
            algorithm=self.settings.jwt_algorithm,
        )

    def read(self, raw: str) -> tuple[UUID, UUID]:
        try:
            claims = jwt.decode(
                raw,
                self.key,
                algorithms=[self.settings.jwt_algorithm],
                issuer=self.settings.token_issuer,
                audience=self.settings.token_audience,
                options={
                    "require": ["sub", "sid", "iat", "exp", "iss", "aud", "jti", "type"],
                    "strict_aud": True,
                },
            )
            if claims["type"] != "access":
                raise unauthorized()
            return UUID(claims["sub"]), UUID(claims["sid"])
        except (jwt.InvalidTokenError, ValueError, TypeError, AttributeError):
            raise unauthorized() from None
