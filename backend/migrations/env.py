"""Async Alembic environment. Application startup never runs this module."""

import asyncio

from alembic import context
from alembic.util import CommandError
from sqlalchemy import Connection, pool
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import Settings
from app.db.base import Base

# Import future mapped modules here so autogenerate sees their tables.
target_metadata = Base.metadata


def run_migrations(connection: Connection | None = None) -> None:
    if connection is None:
        context.configure(
            dialect_name="postgresql", target_metadata=target_metadata, literal_binds=True
        )
    else:
        context.configure(connection=connection, target_metadata=target_metadata)

    with context.begin_transaction():
        context.run_migrations()


async def run_online() -> None:
    settings = context.config.attributes.get("settings") or Settings()
    if settings.database_url is None:
        raise CommandError("Set ORAF_DATABASE_URL before running online migrations")

    engine = create_async_engine(
        settings.require_database_url(), poolclass=pool.NullPool, hide_parameters=True
    )
    try:
        async with engine.connect() as connection:
            await connection.run_sync(run_migrations)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    run_migrations()
else:
    asyncio.run(run_online())
