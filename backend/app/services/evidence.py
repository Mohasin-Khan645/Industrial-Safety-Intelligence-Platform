"""Factory-scoped evidence lifecycle and audit operations."""

import base64
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.access import require_factory
from app.core.config import Settings
from app.models import Detection, Evidence, Factory, Incident, User
from app.schemas.evidence import EvidenceInitiate
from app.services.evidence_storage import EvidenceObjectMissing, EvidenceStorage
from app.services.evidence_validation import validate_upload_metadata
from app.services.workplace_records import audit_event, commit_changes


async def scoped_evidence(
    session: AsyncSession, user: User, evidence_id: UUID, *, lock: bool = False
) -> Evidence:
    visible = await session.scalar(select(Evidence).where(Evidence.id == evidence_id))
    if visible is None:
        raise HTTPException(404, "Evidence not found.")
    await require_factory(session, user, visible.factory_id)
    if not lock:
        return visible

    evidence = await session.scalar(
        select(Evidence)
        .where(
            Evidence.id == evidence_id,
            Evidence.factory_id == visible.factory_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if evidence is None:
        raise HTTPException(404, "Evidence not found.")
    return evidence


async def verify_sources(
    session: AsyncSession,
    user: User,
    factory_id: UUID,
    incident_id: UUID | None,
    detection_id: UUID | None,
) -> None:
    for model, record_id, label in (
        (Incident, incident_id, "Incident"),
        (Detection, detection_id, "Detection"),
    ):
        if record_id is None:
            continue
        record = await session.scalar(select(model).where(model.id == record_id))
        if record is None:
            raise HTTPException(404, f"{label} not found.")
        await require_factory(session, user, record.factory_id)
        if record.factory_id != factory_id:
            raise HTTPException(422, f"{label} must belong to the selected factory.")


async def initiate_upload(
    session: AsyncSession,
    user: User,
    data: EvidenceInitiate,
    settings: Settings,
    storage: EvidenceStorage,
) -> tuple[Evidence, str]:
    factory = await session.scalar(select(Factory).where(Factory.id == data.factory_id))
    if factory is None:
        raise HTTPException(404, "Factory not found.")
    await require_factory(session, user, factory.id)
    await verify_sources(session, user, factory.id, data.incident_id, data.detection_id)
    if data.file_size_bytes > settings.evidence_max_upload_size_bytes:
        raise HTTPException(413, "File exceeds the configured evidence upload limit.")
    display_name, mime_type = validate_upload_metadata(data.original_filename, data.content_type)
    extension = "." + display_name.rsplit(".", 1)[-1].lower()

    now = datetime.now(UTC)
    record = Evidence(
        factory_id=factory.id,
        incident_id=data.incident_id,
        detection_id=data.detection_id,
        uploaded_by_user_id=user.id,
        original_filename=data.original_filename,
        display_filename=display_name,
        object_key=f"{factory.id}/{uuid4().hex}",
        storage_provider=storage.provider_name,
        file_extension=extension,
        verified_mime_type=mime_type,
        file_size_bytes=data.file_size_bytes,
        sha256_checksum=data.sha256_checksum,
        category=data.category,
        description=data.description,
        upload_status="pending",
        verification_status="pending",
        upload_expires_at=now + timedelta(seconds=settings.evidence_upload_url_expiration),
    )
    session.add(record)
    await session.flush()
    audit_event(
        session,
        user,
        "evidence",
        record.id,
        "upload_initiated",
        factory_id=str(factory.id),
        category=record.category,
    )
    try:
        signed_url = await storage.upload_url(
            record.object_key,
            record.verified_mime_type,
            record.file_size_bytes,
            record.sha256_checksum,
        )
    except Exception as error:
        record.upload_status = "failed"
        record.verification_status = "failed"
        audit_event(session, user, "evidence", record.id, "upload_failed", reason="storage")
        await commit_changes(session)
        raise HTTPException(503, "Private evidence storage is unavailable.") from error
    await commit_changes(session)
    await session.refresh(record)
    return record, signed_url


async def complete_upload(
    session: AsyncSession, user: User, evidence_id: UUID, storage: EvidenceStorage
) -> Evidence:
    record = await scoped_evidence(session, user, evidence_id, lock=True)
    if record.upload_status == "available":
        return record
    if record.upload_status != "pending":
        raise HTTPException(409, "Evidence upload cannot be completed in its current state.")

    now = datetime.now(UTC)
    if record.upload_expires_at <= now:
        record.upload_status = "failed"
        record.verification_status = "failed"
        audit_event(session, user, "evidence", record.id, "upload_failed", reason="expired")
        await commit_changes(session)
        raise HTTPException(410, "The evidence upload has expired.")
    try:
        object_metadata = await storage.inspect(record.object_key)
    except EvidenceObjectMissing as error:
        raise HTTPException(409, "The uploaded object is not available yet.") from error
    except Exception as error:
        raise HTTPException(503, "Private evidence storage is unavailable.") from error

    expected_checksum = base64.b64encode(bytes.fromhex(record.sha256_checksum)).decode("ascii")
    if (
        object_metadata.size_bytes != record.file_size_bytes
        or object_metadata.sha256_base64 != expected_checksum
        or object_metadata.mime_type != record.verified_mime_type
    ):
        record.upload_status = "failed"
        record.verification_status = "failed"
        audit_event(session, user, "evidence", record.id, "upload_failed", reason="verification")
        await commit_changes(session)
        raise HTTPException(422, "The stored object failed evidence verification.")

    record.upload_status = "available"
    record.verification_status = "verified"
    record.upload_completed_at = now
    audit_event(
        session,
        user,
        "evidence",
        record.id,
        "upload_completed",
        factory_id=str(record.factory_id),
    )
    await commit_changes(session)
    await session.refresh(record)
    return record


async def archive_evidence(session: AsyncSession, user: User, evidence_id: UUID) -> Evidence:
    record = await scoped_evidence(session, user, evidence_id, lock=True)
    if record.upload_status == "archived":
        return record
    if record.upload_status != "available":
        raise HTTPException(409, "Only available evidence can be archived.")
    record.upload_status = "archived"
    record.archived_at = datetime.now(UTC)
    audit_event(session, user, "evidence", record.id, "archived")
    await commit_changes(session)
    await session.refresh(record)
    return record


async def link_incident(
    session: AsyncSession, user: User, evidence_id: UUID, incident_id: UUID
) -> Evidence:
    record = await scoped_evidence(session, user, evidence_id, lock=True)
    if record.upload_status != "available":
        raise HTTPException(409, "Only available evidence can be linked.")
    incident = await session.scalar(select(Incident).where(Incident.id == incident_id))
    if incident is None:
        raise HTTPException(404, "Incident not found.")
    await require_factory(session, user, incident.factory_id)
    if incident.factory_id != record.factory_id:
        raise HTTPException(422, "Incident must belong to the evidence factory.")
    if record.detection_id is not None:
        raise HTTPException(409, "Evidence with a detection source cannot also link an incident.")
    if record.incident_id == incident.id:
        return record
    record.incident_id = incident.id
    audit_event(
        session,
        user,
        "evidence",
        record.id,
        "linked_to_incident",
        incident_id=str(incident.id),
    )
    await commit_changes(session)
    await session.refresh(record)
    return record


async def unlink_incident(session: AsyncSession, user: User, evidence_id: UUID) -> Evidence:
    record = await scoped_evidence(session, user, evidence_id, lock=True)
    if record.upload_status != "available":
        raise HTTPException(409, "Only available evidence can be unlinked.")
    if record.incident_id is None:
        return record
    raise HTTPException(409, "Cannot remove the only source of this evidence.")
