import asyncio
import base64
import hashlib
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select

from app.auth.access import current_profile, get_current_user
from app.models import (
    DomainAudit,
    Evidence,
    Factory,
    Incident,
    User,
    UserRole,
)
from app.schemas.auth import Profile
from app.schemas.evidence import EvidenceInitiate
from tests.evidence_helpers import FakeEvidenceStorage, create_evidence_upload
from tests.workplace_api import API, AlertApi, create_incident

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("file_size_bytes", 999999999),
        ("content_type", "image/png"),
    ],
)
async def test_evidence_initiation_rejects_invalid_upload_metadata(
    alert_api: AlertApi, field: str, value: object
) -> None:
    alert_api.app.state.evidence_storage = FakeEvidenceStorage()
    data = EvidenceInitiate(
        factory_id=alert_api.factory_id,
        incident_id=UUID((await create_incident(alert_api))["id"]),
        original_filename="incident.jpg",
        content_type="image/jpeg",
        file_size_bytes=24,
        sha256_checksum=hashlib.sha256(b"valid").hexdigest(),
    ).model_dump(mode="json")
    data[field] = value
    if field == "content_type":
        response = await alert_api.client.post(f"{API}/evidence/uploads", json=data)
        assert response.status_code == 422
    else:
        settings = alert_api.app.state.config
        settings.evidence_max_upload_size_bytes = 12
        response = await alert_api.client.post(f"{API}/evidence/uploads", json=data)
        settings.evidence_max_upload_size_bytes = 104857600
        assert response.status_code == 413
    assert response.json()["message"]


async def test_evidence_upload_is_verified_idempotent_scoped_and_archived(
    alert_api: AlertApi,
) -> None:
    storage = FakeEvidenceStorage()
    alert_api.app.state.evidence_storage = storage
    incident = await create_incident(alert_api)
    initiated, _ = await create_evidence_upload(
        alert_api, storage, incident_id=UUID(incident["id"])
    )
    evidence_id = initiated["evidence"]["id"]
    assert initiated["evidence"]["upload_status"] == "pending"

    async with alert_api.app.state.database.sessions() as session:
        record = await session.get(Evidence, UUID(evidence_id))
        assert record is not None
        assert record.upload_status == "pending"
        existing_metadata = storage.objects.pop(record.object_key)
        assert existing_metadata[0] == record.file_size_bytes
        object_key = record.object_key
    unavailable = await alert_api.client.post(f"{API}/evidence/{evidence_id}/complete")
    assert unavailable.status_code == 409
    pending = await alert_api.client.get(f"{API}/evidence/{evidence_id}")
    assert pending.json()["upload_status"] == "pending"
    assert pending.json()["upload_completed_at"] is None
    storage.objects[object_key] = existing_metadata
    async with alert_api.app.state.database.sessions() as session:
        record = await session.get(Evidence, UUID(evidence_id))
        assert record is not None
        storage.objects[record.object_key] = (
            len(b"\xff\xd8\xffa valid integration image"),
            base64.b64encode(
                hashlib.sha256(b"\xff\xd8\xffa valid integration image").digest()
            ).decode("ascii"),
            "image/jpeg",
        )

    first, second = await asyncio.gather(
        alert_api.client.post(f"{API}/evidence/{evidence_id}/complete"),
        alert_api.client.post(f"{API}/evidence/{evidence_id}/complete"),
    )
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json()["upload_status"] == "available"

    page = await alert_api.client.get(
        f"{API}/evidence?factory_id={alert_api.factory_id}&incident_id={incident['id']}"
    )
    assert page.status_code == 200
    assert page.json()["total"] == 1
    assert page.json()["items"][0]["id"] == evidence_id
    created_at = page.json()["items"][0]["created_at"]
    filtered = await alert_api.client.get(
        f"{API}/evidence",
        params={
            "factory_id": str(alert_api.factory_id),
            "incident_id": incident["id"],
            "category": "incident_photo",
            "upload_status": "available",
            "uploaded_by_user_id": str(alert_api.actor.id),
            "start_at": created_at,
            "end_at": created_at,
            "limit": 1,
            "offset": 0,
        },
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    metadata = await alert_api.client.get(f"{API}/evidence/{evidence_id}")
    assert metadata.status_code == 200
    assert metadata.json()["sha256_checksum"] == initiated["evidence"]["sha256_checksum"]

    download = await alert_api.client.post(f"{API}/evidence/{evidence_id}/download-url")
    assert download.status_code == 200
    assert "private.example.test/download/" in download.json()["download_url"]
    assert "object_key" not in download.json()

    archived = await alert_api.client.patch(f"{API}/evidence/{evidence_id}/archive")
    assert archived.status_code == 200
    assert archived.json()["upload_status"] == "archived"
    assert archived.json()["archived_at"] is not None
    denied_download = await alert_api.client.post(f"{API}/evidence/{evidence_id}/download-url")
    assert denied_download.status_code == 409
    async with alert_api.app.state.database.sessions() as session:
        audit_count = await session.scalar(
            select(func.count())
            .select_from(DomainAudit)
            .where(
                DomainAudit.resource_type == "evidence",
                DomainAudit.resource_id == evidence_id,
                DomainAudit.action == "upload_completed",
            )
        )
        assert audit_count == 1
        assert await session.get(Evidence, UUID(evidence_id)) is not None
        actions = set(
            await session.scalars(
                select(DomainAudit.action).where(
                    DomainAudit.resource_type == "evidence",
                    DomainAudit.resource_id == evidence_id,
                )
            )
        )
        assert {
            "upload_initiated",
            "upload_completed",
            "download_url_issued",
            "archived",
        } <= actions


async def test_evidence_incident_link_and_unlink_require_factory_scope(
    alert_api: AlertApi,
) -> None:
    storage = FakeEvidenceStorage()
    alert_api.app.state.evidence_storage = storage
    initiated, _ = await create_evidence_upload(alert_api, storage)
    evidence_id = initiated["evidence"]["id"]
    completed = await alert_api.client.post(f"{API}/evidence/{evidence_id}/complete")
    assert completed.status_code == 200
    incident = await create_incident(alert_api)

    linked = await alert_api.client.put(
        f"{API}/evidence/{evidence_id}/incident",
        json={"incident_id": incident["id"]},
    )
    assert linked.status_code == 200
    assert linked.json()["incident_id"] == incident["id"]
    unlinked = await alert_api.client.delete(f"{API}/evidence/{evidence_id}/incident")
    assert unlinked.status_code == 409
    metadata = await alert_api.client.get(f"{API}/evidence/{evidence_id}")
    assert metadata.json()["incident_id"] == incident["id"]
    async with alert_api.app.state.database.sessions() as session:
        actions = set(
            await session.scalars(
                select(DomainAudit.action).where(
                    DomainAudit.resource_type == "evidence",
                    DomainAudit.resource_id == evidence_id,
                )
            )
        )
        assert "linked_to_incident" in actions
        assert "unlinked_from_incident" not in actions


async def test_evidence_can_link_detection_and_rejects_unverified_content(
    alert_api: AlertApi,
) -> None:
    storage = FakeEvidenceStorage()
    alert_api.app.state.evidence_storage = storage
    detection_response = await alert_api.client.post(
        f"{API}/detections",
        json={
            "camera_id": str(alert_api.camera_id),
            "category": "unsafe_behavior",
            "detected_class": "missing_guard",
            "confidence": "0.91",
            "severity": "high",
            "observed_at": datetime.now(UTC).isoformat(),
            "provenance": "external",
        },
    )
    assert detection_response.status_code == 201
    initiated, _ = await create_evidence_upload(
        alert_api, storage, detection_id=UUID(detection_response.json()["id"])
    )
    evidence_id = initiated["evidence"]["id"]
    async with alert_api.app.state.database.sessions() as session:
        record = await session.get(Evidence, UUID(evidence_id))
        assert record is not None
        storage.objects[record.object_key] = (
            record.file_size_bytes,
            base64.b64encode(bytes.fromhex(record.sha256_checksum)).decode("ascii"),
            "application/pdf",
        )
    rejected = await alert_api.client.post(f"{API}/evidence/{evidence_id}/complete")
    assert rejected.status_code == 422
    assert rejected.json()["message"]
    metadata = await alert_api.client.get(f"{API}/evidence/{evidence_id}")
    assert metadata.status_code == 200
    assert metadata.json()["upload_status"] == "failed"
    assert (
        await alert_api.client.post(f"{API}/evidence/{evidence_id}/download-url")
    ).status_code == 409


async def test_pending_upload_expiry_marks_evidence_failed(
    alert_api: AlertApi,
) -> None:
    storage = FakeEvidenceStorage()
    alert_api.app.state.evidence_storage = storage
    initiated, _ = await create_evidence_upload(alert_api, storage)
    evidence_id = initiated["evidence"]["id"]
    async with alert_api.app.state.database.sessions() as session:
        record = await session.get(Evidence, UUID(evidence_id))
        assert record is not None
        record.upload_expires_at = datetime.now(UTC)
        await session.commit()
    expired = await alert_api.client.post(f"{API}/evidence/{evidence_id}/complete")
    assert expired.status_code == 410
    metadata = await alert_api.client.get(f"{API}/evidence/{evidence_id}")
    assert metadata.json()["upload_status"] == "failed"


async def test_evidence_permission_factory_isolation_and_unconfigured_storage(
    alert_api: AlertApi,
) -> None:
    unavailable = await alert_api.client.post(f"{API}/evidence/uploads", json={})
    assert unavailable.status_code == 503
    assert unavailable.json()["message"]

    alert_api.profile.permissions = []
    denied_without_storage = await alert_api.client.post(f"{API}/evidence/uploads", json={})
    assert denied_without_storage.status_code == 403

    alert_api.app.state.evidence_storage = FakeEvidenceStorage()
    alert_api.profile.permissions = ["evidence.read"]
    forbidden = await alert_api.client.post(f"{API}/evidence/uploads", json={})
    assert forbidden.status_code == 403
    assert (await alert_api.client.get(f"{API}/evidence")).status_code == 200

    other_id = uuid4()
    hidden = await alert_api.client.get(f"{API}/evidence?factory_id={other_id}")
    assert hidden.status_code == 404
    assert (await alert_api.client.get(f"{API}/evidence")).json()["total"] == 0


async def test_evidence_ids_do_not_grant_cross_factory_access(alert_api: AlertApi) -> None:
    storage = FakeEvidenceStorage()
    alert_api.app.state.evidence_storage = storage
    initiated, _ = await create_evidence_upload(alert_api, storage)
    evidence_id = initiated["evidence"]["id"]
    outsider = User(
        full_name="Evidence outsider",
        email=f"{uuid4().hex}@example.test",
        password_hash="integration-only-hash",
        status="active",
        email_verified=True,
        failed_logins=0,
    )
    async with alert_api.app.state.database.sessions() as session:
        session.add(outsider)
        await session.flush()
        session.add(UserRole(user_id=outsider.id, role_code="safety_manager"))
        await session.commit()
    outsider_profile = Profile(
        id=outsider.id,
        full_name=outsider.full_name,
        email=outsider.email,
        status=outsider.status,
        email_verified=outsider.email_verified,
        roles=["safety_manager"],
        permissions=["evidence.read", "evidence.manage"],
    )
    alert_api.app.dependency_overrides[get_current_user] = lambda: outsider
    alert_api.app.dependency_overrides[current_profile] = lambda: outsider_profile
    hidden_record = await alert_api.client.get(f"{API}/evidence/{evidence_id}")
    hidden_factory = await alert_api.client.get(f"{API}/evidence?factory_id={alert_api.factory_id}")
    assert hidden_record.status_code == 404
    assert hidden_factory.status_code == 404


async def test_evidence_db_rejects_cross_factory_incident_link_and_rolls_back(
    alert_api: AlertApi,
) -> None:
    from sqlalchemy.exc import IntegrityError

    other_factory_id = uuid4()
    other_incident_id = uuid4()
    async with alert_api.app.state.database.sessions() as session:
        other_factory = Factory(
            id=other_factory_id,
            code=f"X-{uuid4().hex[:12]}",
            name="Unrelated Factory",
            created_by=alert_api.actor.id,
            updated_by=alert_api.actor.id,
        )
        session.add(other_factory)
        await session.flush()
        other_incident = Incident(
            id=other_incident_id,
            incident_number=f"INC-{uuid4().hex[:12]}",
            factory_id=other_factory_id,
            zone_id=alert_api.zone_id,
            title="Other factory incident",
            category="test",
            severity="high",
            priority="normal",
            status="open",
            occurred_at=datetime.now(UTC),
            reporter_id=alert_api.actor.id,
        )
        session.add(other_incident)
        await session.commit()

    async with alert_api.app.state.database.sessions() as session:
        invalid = Evidence(
            id=uuid4(),
            factory_id=alert_api.factory_id,
            incident_id=other_incident_id,
            uploaded_by_user_id=alert_api.actor.id,
            original_filename="bad.jpg",
            display_filename="bad.jpg",
            object_key=f"{alert_api.factory_id}/{uuid4().hex}",
            storage_provider="s3",
            file_extension=".jpg",
            verified_mime_type="image/jpeg",
            file_size_bytes=8,
            sha256_checksum=hashlib.sha256(b"bad image").hexdigest(),
            category="incident_photo",
            upload_status="pending",
            verification_status="pending",
            upload_expires_at=datetime.now(UTC),
        )
        session.add(invalid)
        with pytest.raises(IntegrityError):
            await session.flush()
        await session.rollback()
    async with alert_api.app.state.database.sessions() as session:
        assert await session.get(Evidence, invalid.id) is None
