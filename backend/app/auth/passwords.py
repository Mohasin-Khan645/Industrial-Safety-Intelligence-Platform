import secrets

from anyio import CapacityLimiter, to_thread
from argon2 import PasswordHasher, Type
from argon2.exceptions import VerifyMismatchError

from app.core.config import Settings


class Passwords:
    def __init__(self, settings: Settings) -> None:
        self.hasher = PasswordHasher(
            type=Type.ID,
            time_cost=settings.argon_iterations,
            memory_cost=settings.argon_memory_kib,
            parallelism=settings.argon_parallelism,
        )
        self.limiter = CapacityLimiter(4)
        self.dummy = self.hasher.hash(secrets.token_urlsafe(32))

    async def hash(self, password: str) -> str:
        if not 15 <= len(password) <= 128:
            raise ValueError("Use 15 to 128 characters")
        return await to_thread.run_sync(self.hasher.hash, password, limiter=self.limiter)

    async def verify(self, encoded: str, password: str) -> bool:
        if not 1 <= len(password) <= 128:
            return False
        try:
            return await to_thread.run_sync(
                self.hasher.verify, encoded, password, limiter=self.limiter
            )
        except VerifyMismatchError:
            return False
