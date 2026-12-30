import asyncio
import base64
import secrets
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import asyncpg
import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import select, update
from sqlalchemy.engine import make_url

from app.auth.bootstrap import bootstrap
from app.auth.tokens import refresh_digest
from app.core.config import Settings
from app.main import create_app
from app.models import AuthEvent, RefreshSession, User, UserRole
from app.schemas.auth import Register

pytestmark = [pytest.mark.integration, pytest.mark.anyio]
API = "/api/v1"
COOKIE = "__Host-oraf_refresh"
ORIGIN = "https://workspace.example.org"


@pytest.fixture(scope="module")
def account_settings(postgres_url: SecretStr) -> Settings:
    url = make_url(postgres_url.get_secret_value())

    async def prepare() -> None:
        conn = await asyncpg.connect(
            host=url.host,
            port=url.port,
            user=url.username,
            password=url.password,
            database=url.database,
        )
        try:
            await conn.execute("CREATE DATABASE oraf_accounts_test")
        finally:
            await conn.close()

    asyncio.run(prepare())
    config = Settings(
        _env_file=None,
        environment="production",
        cors_origins=[ORIGIN],
        database_url=url.set(database="oraf_accounts_test").render_as_string(hide_password=False),
        jwt_signing_key=secrets.token_urlsafe(48),
        camera_encryption_key=base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
        login_failure_limit=2,
    )
    migrations = Config(Path(__file__).resolve().parents[2] / "alembic.ini")
    migrations.attributes["settings"] = config
    command.upgrade(migrations, "head")
    return config


@pytest.fixture
async def account_app(account_settings: Settings) -> AsyncIterator[FastAPI]:
    app = create_app(account_settings)
    async with app.router.lifespan_context(app):
        yield app


@pytest.fixture
async def browser(account_app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(
        transport=ASGITransport(app=account_app),
        base_url="https://api.example.org",
        headers={"Origin": ORIGIN, "X-ORAF-CSRF": "1"},
    ) as client:
        yield client


def identity() -> dict[str, str]:
    return {
        "full_name": "Test Operator",
        "email": f"{uuid4().hex}@example.org",
        "password": secrets.token_urlsafe(24),
    }


async def enter(client: AsyncClient, data: dict[str, str], register: bool = True) -> str:
    if register:
        assert (await client.post(API + "/auth/register", json=data)).status_code == 201
    result = await client.post(
        API + "/auth/login", json={"email": data["email"], "password": data["password"]}
    )
    assert result.status_code == 200
    assert result.headers["cache-control"] == "no-store"
    assert {"httponly", "secure", "samesite=strict"}.issubset(
        {part.strip().lower() for part in result.headers["set-cookie"].split(";")}
    )
    assert set(result.json()) == {"access_token", "expires_in", "token_type"}
    return result.json()["access_token"]


def bearer(raw: str) -> dict[str, str]:
    return {"Authorization": "Bearer " + raw}


async def registered_admin(
    client: AsyncClient, app: FastAPI
) -> tuple[dict[str, str], dict[str, str]]:
    data = identity()
    created = await client.post(API + "/auth/register", json=data)
    assert created.status_code == 201
    token = await enter(client, data, False)
    async with app.state.database.sessions() as session:
        user = await session.scalar(select(User).where(User.email == data["email"]))
        assert user is not None
        session.add(UserRole(user_id=user.id, role_code="super_admin"))
        await session.commit()
    return data, bearer(token)


async def test_registration_and_profile(browser: AsyncClient) -> None:
    data = identity()
    assert (await browser.get(API + "/auth/me")).status_code == 401
    assert (
        await browser.post(API + "/auth/register", json={**data, "role": "super_admin"})
    ).status_code == 422
    assert (
        await browser.post(API + "/auth/register", json={**data, "email": "bad"})
    ).status_code == 422
    result = await browser.post(
        API + "/auth/register", json={**data, "email": data["email"].upper()}
    )
    assert result.status_code == 201
    account = result.json()
    assert account["email"] == data["email"]
    assert account["roles"] == ["viewer"] and account["email_verified"] is False
    assert (await browser.post(API + "/auth/register", json=data)).status_code == 409
    headers = bearer(await enter(browser, data, False))
    assert (await browser.get(API + "/auth/me", headers=headers)).json() == account
    assert (await browser.get(API + "/auth/roles", headers=headers)).status_code == 403
    assert (
        await browser.patch(API + "/users/me", json={"status": "active"}, headers=headers)
    ).status_code == 422
    assert (
        await browser.patch(API + "/users/me", json={"full_name": "Updated Name"}, headers=headers)
    ).json()["full_name"] == "Updated Name"


async def test_cookie_writes_require_csrf(browser: AsyncClient) -> None:
    for path in ["login", "refresh", "logout"]:
        assert (
            await browser.post(API + "/auth/" + path, headers={"X-ORAF-CSRF": ""})
        ).status_code == 403
        assert (
            await browser.post(
                API + "/auth/" + path, headers={"Origin": "https://other.example.org"}
            )
        ).status_code == 403


async def test_lockout_and_disabled_access(browser: AsyncClient, account_app: FastAPI) -> None:
    data = identity()
    token = await enter(browser, data)
    credentials = {"email": data["email"], "password": "incorrect"}
    unknown = await browser.post(
        API + "/auth/login", json={**credentials, "email": "unknown@example.org"}
    )
    failures = await asyncio.gather(
        *(browser.post(API + "/auth/login", json=credentials) for _ in range(2))
    )
    locked = await browser.post(
        API + "/auth/login", json={**credentials, "password": data["password"]}
    )
    for failure in [*failures, locked]:
        assert failure.status_code == unknown.status_code == 401
        assert failure.json()["message"] == unknown.json()["message"]
    assert (await browser.get(API + "/auth/me", headers=bearer(token))).status_code == 401
    async with account_app.state.database.sessions() as session, session.begin():
        user = await session.scalar(select(User).where(User.email == data["email"]))
        assert user.failed_logins == 2 and user.locked_until > datetime.now(UTC)
        events = await session.scalars(select(AuthEvent.kind).where(AuthEvent.user_id == user.id))
        assert list(events).count("account_locked") == 1
        user.locked_until = datetime.now(UTC) - timedelta(seconds=1)
    token = await enter(browser, data, False)
    async with account_app.state.database.sessions() as session, session.begin():
        await session.execute(
            update(User).where(User.email == data["email"]).values(status="disabled")
        )
    disabled = await browser.post(
        API + "/auth/login", json={**credentials, "password": data["password"]}
    )
    assert disabled.status_code == 401 and disabled.json()["message"] == locked.json()["message"]
    assert (await browser.get(API + "/auth/me", headers=bearer(token))).status_code == 401
    assert (await browser.post(API + "/auth/refresh")).status_code == 401


async def test_concurrent_rotation_revokes_only_reused_family(
    browser: AsyncClient, account_app: FastAPI
) -> None:
    data = identity()
    independent = await enter(browser, data)
    first = await enter(browser, data, False)
    raw = browser.cookies.get(COOKIE)
    results = await asyncio.gather(
        *(
            browser.post(API + "/auth/refresh", headers={"Cookie": f"{COOKIE}={raw}"})
            for _ in range(2)
        )
    )
    assert sorted(response.status_code for response in results) == [200, 401]
    rotated = next(response for response in results if response.status_code == 200)
    assert rotated.cookies.get(COOKIE) != raw
    for token in [first, rotated.json()["access_token"]]:
        assert (await browser.get(API + "/auth/me", headers=bearer(token))).status_code == 401
    assert (await browser.get(API + "/auth/me", headers=bearer(independent))).status_code == 200
    assert (await browser.post(API + "/auth/refresh")).status_code == 401
    async with account_app.state.database.sessions() as session:
        events = await session.scalars(
            select(AuthEvent.kind).join(User).where(User.email == data["email"])
        )
        assert list(events).count("refresh_reuse") == 1


async def test_logout_and_password_change(browser: AsyncClient, account_app: FastAPI) -> None:
    data = identity()
    original = await enter(browser, data)
    raw = browser.cookies.get(COOKIE)
    result = await browser.post(API + "/auth/refresh")
    assert result.status_code == 200
    for _ in range(2):
        assert (await browser.post(API + "/auth/logout")).status_code == 204
    assert (await browser.get(API + "/auth/me", headers=bearer(original))).status_code == 401
    other = await enter(browser, data, False)
    current = await enter(browser, data, False)
    new_password = secrets.token_urlsafe(24)
    assert (
        await browser.post(
            API + "/auth/change-password",
            headers=bearer(current),
            json={"current_password": "wrong", "new_password": new_password},
        )
    ).status_code in {401, 403}
    assert (
        await browser.post(
            API + "/auth/change-password",
            headers=bearer(current),
            json={"current_password": data["password"], "new_password": new_password},
        )
    ).status_code == 204
    for token in [current, other]:
        assert (await browser.get(API + "/auth/me", headers=bearer(token))).status_code == 401
    assert (await browser.post(API + "/auth/refresh")).status_code == 401
    assert (
        await browser.post(
            API + "/auth/login", json={"email": data["email"], "password": data["password"]}
        )
    ).status_code == 401
    await enter(browser, {**data, "password": new_password}, False)
    async with account_app.state.database.sessions() as session:
        user = await session.scalar(select(User).where(User.email == data["email"]))
        assert user.password_hash.startswith("$argon2id$")
        rows = list(await session.scalars(select(AuthEvent).where(AuthEvent.user_id == user.id)))
        assert {
            "registered",
            "login_succeeded",
            "login_failed",
            "refresh_rotated",
            "logout",
            "password_changed",
        } <= {row.kind for row in rows}
        assert all(row.request_id for row in rows)
        fields = str([vars(row) for row in rows])
        assert all(
            secret not in fields for secret in [raw, original, new_password, data["password"]]
        )
        digests = list(
            await session.scalars(
                select(RefreshSession.digest).where(RefreshSession.user_id == user.id)
            )
        )
        assert refresh_digest(raw) in digests and raw not in digests


async def test_expired_refresh(browser: AsyncClient, account_app: FastAPI) -> None:
    await enter(browser, identity())
    raw = browser.cookies.get(COOKIE)
    async with account_app.state.database.sessions() as session, session.begin():
        await session.execute(
            update(RefreshSession)
            .where(RefreshSession.digest == refresh_digest(raw))
            .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
    assert (await browser.post(API + "/auth/refresh")).status_code == 401


async def test_admin_bootstrap(browser: AsyncClient, account_settings: Settings) -> None:
    data = identity()
    await bootstrap(account_settings, Register(**data))
    with pytest.raises(ValueError, match="already exists"):
        await bootstrap(account_settings, Register(**identity()))
    token = await enter(browser, data, False)
    result = await browser.get(API + "/auth/roles", headers=bearer(token))
    assert result.status_code == 200
    assert len(result.json()) == 6
    assert "users.read" in result.json()["super_admin"]


async def test_factory_hierarchy_and_membership_scope(
    browser: AsyncClient, account_app: FastAPI
) -> None:
    _, admin = await registered_admin(browser, account_app)
    factory = await browser.post(
        API + "/factories", json={"code": "SITE-A", "name": "Site A"}, headers=admin
    )
    assert factory.status_code == 201
    factory_id = factory.json()["id"]
    building = await browser.post(
        f"{API}/factories/{factory_id}/buildings",
        json={"code": "BLD-1", "name": "Building 1"},
        headers=admin,
    )
    assert building.status_code == 201
    floor = await browser.post(
        f"{API}/buildings/{building.json()['id']}/floors",
        json={"code": "F1", "name": "Floor 1"},
        headers=admin,
    )
    assert floor.status_code == 201
    zone = await browser.post(
        f"{API}/floors/{floor.json()['id']}/zones",
        json={"code": "ZONE-1", "name": "Assembly", "zone_type": "assembly"},
        headers=admin,
    )
    assert zone.status_code == 201

    viewer_data = identity()
    await browser.post(API + "/auth/register", json=viewer_data)
    viewer = bearer(await enter(browser, viewer_data, False))
    assert (await browser.get(API + "/factories", headers=viewer)).json()["total"] == 0
    assert (
        await browser.get(f"{API}/zones/{zone.json()['id']}", headers=viewer)
    ).status_code == 404
    assert (
        await browser.post(
            f"{API}/factories/{factory_id}/members",
            json={"user_id": (await browser.get(API + "/auth/me", headers=viewer)).json()["id"]},
            headers=admin,
        )
    ).status_code == 201
    assert (await browser.get(API + "/factories", headers=viewer)).json()["total"] == 1
    assert (
        await browser.get(f"{API}/zones/{zone.json()['id']}", headers=viewer)
    ).status_code == 200
    assert (
        await browser.patch(
            f"{API}/zones/{zone.json()['id']}", json={"name": "Nope"}, headers=viewer
        )
    ).status_code == 403


async def test_camera_inventory_connection_and_factory_authorization(
    browser: AsyncClient, account_app: FastAPI
) -> None:
    _, admin = await registered_admin(browser, account_app)
    factory = await browser.post(
        API + "/factories", json={"code": "CAM-SITE", "name": "Camera site"}, headers=admin
    )
    building = await browser.post(
        f"{API}/factories/{factory.json()['id']}/buildings",
        json={"code": "BLD-C", "name": "Camera building"},
        headers=admin,
    )
    floor = await browser.post(
        f"{API}/buildings/{building.json()['id']}/floors",
        json={"code": "F-C", "name": "Camera floor"},
        headers=admin,
    )
    zone = await browser.post(
        f"{API}/floors/{floor.json()['id']}/zones",
        json={"code": "Z-C", "name": "Camera zone"},
        headers=admin,
    )
    assert all(response.status_code == 201 for response in (factory, building, floor, zone))
    created = await browser.post(
        API + "/cameras",
        json={"code": "CAM-TEST", "name": "Test camera", "zone_id": zone.json()["id"]},
        headers=admin,
    )
    assert created.status_code == 201
    camera_id = created.json()["id"]
    assert created.json()["building_id"] == building.json()["id"]
    assert created.json()["floor_id"] == floor.json()["id"]
    assert created.json()["connectivity_status"] == "unknown"
    assert created.json()["last_connectivity_check_at"] is None
    listed = await browser.get(API + "/cameras?connectivity_status=unknown", headers=admin)
    assert listed.json()["total"] == 1
    assert (
        await browser.patch(
            f"{API}/cameras/{camera_id}/enabled", json={"enabled": False}, headers=admin
        )
    ).json()["connectivity_status"] == "unknown"
    configured = await browser.patch(
        f"{API}/cameras/{camera_id}/connection",
        json={
            "protocol": "rtsp",
            "hostname": "10.10.0.5",
            "port": 554,
            "stream_path": "live/1",
            "credentials": "operator:private-password",
        },
        headers=admin,
    )
    assert configured.status_code == 200
    assert configured.json()["credential_configured"] is True
    assert "credential_ciphertext" not in configured.json()
    assert "private-password" not in configured.text
    safe_connection = await browser.get(f"{API}/cameras/{camera_id}/connection", headers=admin)
    assert safe_connection.status_code == 200
    assert "private-password" not in safe_connection.text

    viewer_data = identity()
    await browser.post(API + "/auth/register", json=viewer_data)
    viewer = bearer(await enter(browser, viewer_data, False))
    viewer_id = (await browser.get(API + "/auth/me", headers=viewer)).json()["id"]
    await browser.post(
        f"{API}/factories/{factory.json()['id']}/members",
        json={"user_id": viewer_id},
        headers=admin,
    )
    assert (await browser.get(f"{API}/cameras/{camera_id}", headers=viewer)).status_code == 200
    assert (
        await browser.get(f"{API}/cameras/{camera_id}/connection", headers=viewer)
    ).status_code == 403
    assert (
        await browser.post(
            f"{API}/cameras/{camera_id}/health",
            json={"connectivity_status": "online"},
            headers=viewer,
        )
    ).status_code == 405
    assert (
        await browser.patch(f"{API}/cameras/{camera_id}", json={"name": "Blocked"}, headers=viewer)
    ).status_code == 403

    other_factory = await browser.post(
        API + "/factories", json={"code": "CAM-OTHER", "name": "Other camera site"}, headers=admin
    )
    other_building = await browser.post(
        f"{API}/factories/{other_factory.json()['id']}/buildings",
        json={"code": "BLD-O", "name": "Other building"},
        headers=admin,
    )
    other_floor = await browser.post(
        f"{API}/buildings/{other_building.json()['id']}/floors",
        json={"code": "F-O", "name": "Other floor"},
        headers=admin,
    )
    other_zone = await browser.post(
        f"{API}/floors/{other_floor.json()['id']}/zones",
        json={"code": "Z-O", "name": "Other zone"},
        headers=admin,
    )
    assert (
        await browser.patch(
            f"{API}/cameras/{camera_id}",
            json={"zone_id": other_zone.json()["id"]},
            headers=admin,
        )
    ).status_code == 409
