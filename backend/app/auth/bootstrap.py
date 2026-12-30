"""Create the first platform administrator from a trusted terminal."""

import argparse
import asyncio
import getpass

from sqlalchemy import select, text

from app.auth.accounts import create_account
from app.auth.passwords import Passwords
from app.core.config import Settings
from app.db.engine import Database
from app.models import AuthEvent, UserRole
from app.schemas.auth import Register


async def bootstrap(config: Settings, data: Register) -> None:
    database = Database(config)
    try:
        async with database.sessions() as session, session.begin():
            await session.execute(text("LOCK TABLE user_roles IN SHARE ROW EXCLUSIVE MODE"))
            if await session.scalar(
                select(UserRole.user_id).where(UserRole.role_code == "super_admin").limit(1)
            ):
                raise ValueError("An administrator already exists")
            user = await create_account(session, data, Passwords(config), "super_admin")
            session.add(
                AuthEvent(
                    user_id=user.id,
                    kind="admin_bootstrapped",
                    request_id="bootstrap",
                    client_kind="cli",
                )
            )
    finally:
        await database.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", required=True)
    args = parser.parse_args()
    password = getpass.getpass("New administrator password: ")
    if password != getpass.getpass("Confirm password: "):
        raise SystemExit("Passwords do not match")
    data = Register(full_name=args.name, email=args.email, password=password)
    asyncio.run(bootstrap(Settings(), data))


if __name__ == "__main__":
    main()
