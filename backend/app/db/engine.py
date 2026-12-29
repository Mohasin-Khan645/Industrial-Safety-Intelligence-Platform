"""Application-scoped engine and per-request session factory."""

import asyncio

from asyncpg import InterfaceError, PostgresError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import Settings
from app.core.logging import logger


class Database:
    def __init__(self, settings: Settings) -> None:
        self.engine = create_async_engine(
            settings.require_database_url(),
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_timeout=settings.db_pool_timeout,
            pool_recycle=settings.db_pool_recycle,
            pool_pre_ping=True,
            echo=settings.db_echo,
            hide_parameters=True,
        )
        self.sessions = async_sessionmaker(
            self.engine, expire_on_commit=False, close_resets_only=False
        )
        self.check_timeout = settings.db_check_timeout

    async def is_healthy(self) -> bool:
        """Bound the entire probe, including pool checkout and first connect."""
        try:
            async with asyncio.timeout(self.check_timeout):
                async with self.engine.connect() as connection:
                    return await connection.scalar(text("SELECT 1")) == 1
        except (SQLAlchemyError, PostgresError, InterfaceError, OSError) as exc:
            logger.warning("postgresql_probe_failed type=%s", type(exc).__name__)
            return False

    async def dispose(self) -> None:
        await self.engine.dispose()
