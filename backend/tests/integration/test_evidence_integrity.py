import asyncio
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select, text, update
from sqlalchemy.exc import IntegrityError

from app.auth.access import current_profile
from app.auth.catalog_v1 import ROLE_PERMISSIONS
from app.core.config import Settings
from app.models import DomainAudit, Evidence, Role, RolePermission, UserRole
from tests.evidence_helpers import FakeEvidenceStorage, create_evidence_upload
from tests.workplace_api import API, AlertApi

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


async def test_upgrade_preserves_legacy_evidence_until_source_is_reconciled(
    alert_api: AlertApi, postgres_settings: Settings, alembic_ini: Path
) -> None:
    storage = FakeEvidenceStorage()
    alert_api.app.state.evidence_storage = storage
    upload, _ = await create_evidence_upload(alert_api, storage)
    evidence_id = UUID(upload["evidence"]["id"])
    incident_id = UUID(upload["evidence"]["incident_id"])
    config = Config(alembic_ini)
    config.attributes["settings"] = postgres_settings
    await asyncio.to_thread(command.downgrade, config, "0008")
    sessions = alert_api.app.state.database.sessions
    async with sessions() as session:
        row = update(Evidence).where(Evidence.id == evidence_id)
        await session.execute(row.values(incident_id=None))
        await session.commit()
    with pytest.raises(IntegrityError, match="ck_evidence_exactly_one_source"):
        await asyncio.to_thread(command.upgrade, config, "0009")
    async with sessions() as session:
        assert await session.scalar(text("SELECT version_num FROM alembic_version")) == "0008"
        record = await session.get(Evidence, evidence_id)
        assert (record.incident_id, record.detection_id) == (None, None)
        await session.execute(row.values(incident_id=incident_id))
        await session.commit()
    await asyncio.to_thread(command.upgrade, config, "0009")
    async with sessions() as session:
        record = await session.get(Evidence, evidence_id)
        assert (record.incident_id, record.detection_id) == (incident_id, None)


async def test_postgres_enforces_exactly_one_source(alert_api: AlertApi) -> None:
    storage = FakeEvidenceStorage()
    alert_api.app.state.evidence_storage = storage
    upload, _ = await create_evidence_upload(alert_api, storage)
    evidence_id = UUID(upload["evidence"]["id"])
    incident_id = UUID(upload["evidence"]["incident_id"])
    detection = await alert_api.client.post(
        f"{API}/detections",
        json={
            "camera_id": str(alert_api.camera_id),
            "category": "unsafe_behavior",
            "detected_class": "missing_guard",
            "confidence": "0.91",
            "severity": "high",
            "observed_at": datetime.now(UTC).isoformat(),
            "provenance": "test",
        },
    )
    assert detection.status_code == 201
    detection_id = UUID(detection.json()["id"])
    async with alert_api.app.state.database.sessions() as session:
        row = update(Evidence).where(Evidence.id == evidence_id)
        for incident, source in [(None, None), (incident_id, detection_id)]:
            with pytest.raises(IntegrityError, match="ck_evidence_exactly_one_source"):
                await session.execute(row.values(incident_id=incident, detection_id=source))
            await session.rollback()
        record = await session.get(Evidence, evidence_id)
        assert (record.incident_id, record.detection_id) == (incident_id, None)
        await session.execute(row.values(incident_id=None, detection_id=detection_id))
        await session.commit()
        await session.refresh(record)
        assert (record.incident_id, record.detection_id) == (None, detection_id)

    url = f"{API}/evidence/{evidence_id}"
    assert (await alert_api.client.post(f"{url}/complete")).status_code == 200
    assert (await alert_api.client.delete(f"{url}/incident")).status_code == 200
    denied = await alert_api.client.put(f"{url}/incident", json={"incident_id": str(incident_id)})
    assert denied.status_code == 409
    assert (await alert_api.client.get(url)).json()["detection_id"] == str(detection_id)


@pytest.mark.parametrize("mismatch", ["size", "checksum"])
async def test_content_mismatch_permanently_fails_verification(
    alert_api: AlertApi, mismatch: str
) -> None:
    storage = FakeEvidenceStorage()
    alert_api.app.state.evidence_storage = storage
    upload, _ = await create_evidence_upload(alert_api, storage)
    evidence_id = upload["evidence"]["id"]
    url = f"{API}/evidence/{evidence_id}"
    key, stored = next(iter(storage.objects.items()))
    size, checksum, mime = stored
    storage.objects[key] = (
        size + 1 if mismatch == "size" else size,
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=" if mismatch == "checksum" else checksum,
        mime,
    )
    assert (await alert_api.client.post(f"{url}/complete")).status_code == 422
    storage.objects[key] = stored
    assert (await alert_api.client.post(f"{url}/complete")).status_code == 409
    assert (await alert_api.client.post(f"{url}/download-url")).status_code == 409
    async with alert_api.app.state.database.sessions() as session:
        record = await session.get(Evidence, UUID(evidence_id))
        assert (record.upload_status, record.verification_status) == ("failed", "failed")
        assert record.upload_completed_at is None
        actions = list(
            await session.scalars(
                select(DomainAudit.action).where(DomainAudit.resource_id == evidence_id)
            )
        )
        assert sorted(actions) == ["upload_failed", "upload_initiated"]


async def test_storage_inspection_outage_can_be_retried(
    alert_api: AlertApi, monkeypatch: pytest.MonkeyPatch
) -> None:
    storage = FakeEvidenceStorage()
    alert_api.app.state.evidence_storage = storage
    upload, _ = await create_evidence_upload(alert_api, storage)
    url = f"{API}/evidence/{upload['evidence']['id']}"
    with monkeypatch.context() as patch:
        patch.setattr(storage, "inspect", AsyncMock(side_effect=OSError("storage offline")))
        assert (await alert_api.client.post(f"{url}/complete")).status_code == 503
    record = (await alert_api.client.get(url)).json()
    assert (record["upload_status"], record["verification_status"]) == ("pending", "pending")
    assert record["upload_completed_at"] is None
    assert (await alert_api.client.post(f"{url}/download-url")).status_code == 409
    retry = await alert_api.client.post(f"{url}/complete")
    assert retry.status_code == 200
    assert retry.json()["verification_status"] == "verified"


async def test_migrated_permissions_and_viewer_access(alert_api: AlertApi) -> None:
    read = {"evidence.read"}
    manage = read | {"evidence.manage"}
    expected = {
        "super_admin": manage,
        "factory_admin": manage,
        "safety_manager": manage,
        "safety_officer": read,
        "viewer": read,
        "operator": set(),
    }
    assert {role: grants & manage for role, grants in ROLE_PERMISSIONS.items()} == expected
    storage = FakeEvidenceStorage()
    alert_api.app.state.evidence_storage = storage
    upload, _ = await create_evidence_upload(alert_api, storage)
    evidence = upload["evidence"]
    url = f"{API}/evidence/{evidence['id']}"
    assert (await alert_api.client.post(f"{url}/complete")).status_code == 200
    async with alert_api.app.state.database.sessions() as session:
        roles = {role: set() for role in await session.scalars(select(Role.code))}
        for role, permission in await session.execute(
            select(RolePermission.role_code, RolePermission.permission_code).where(
                RolePermission.permission_code.in_(manage)
            )
        ):
            roles[role].add(permission)
        assert roles == expected
        await session.execute(
            update(UserRole)
            .where(UserRole.user_id == alert_api.actor.id)
            .values(role_code="viewer")
        )
        await session.commit()
    del alert_api.app.dependency_overrides[current_profile]
    assert (await alert_api.client.get(url)).status_code == 200
    assert (await alert_api.client.post(f"{API}/evidence/uploads", json={})).status_code == 403
    assert (await alert_api.client.patch(f"{url}/archive")).status_code == 403
    link = await alert_api.client.put(
        f"{url}/incident", json={"incident_id": evidence["incident_id"]}
    )
    assert link.status_code == 403
    assert (await alert_api.client.delete(f"{url}/incident")).status_code == 403
