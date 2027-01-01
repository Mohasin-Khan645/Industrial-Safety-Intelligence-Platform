"""Private, factory-scoped evidence metadata and upload operations."""

import base64
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.access import CurrentUser, Principal, require_factory, require_permissions
from app.db.session import SessionDep
from app.models import Evidence, FactoryMembership, UserRole
from app.schemas.evidence import (
    EvidenceDownloadUrl,
    EvidenceIncidentLink,
    EvidenceInitiate,
    EvidenceOut,
    EvidencePage,
    EvidenceUploadInitiated,
)
from app.services.evidence import (
    archive_evidence,
    complete_upload,
    initiate_upload,
    link_incident,
    scoped_evidence,
    unlink_incident,
)
from app.services.evidence_storage import EvidenceStorage
from app.services.workplace_records import audit_event, commit_changes

router = APIRouter(prefix="/evidence", tags=["evidence"])


def storage_provider(request: Request) -> EvidenceStorage:
    storage = request.app.state.evidence_storage
    if storage is None:
        raise HTTPException(503, "Private evidence storage is not configured.")
    return storage


def reader_storage_provider(
    request: Request,
    _auth: Annotated[Principal, Depends(require_permissions("evidence.read"))],
) -> EvidenceStorage:
    return storage_provider(request)


def manager_storage_provider(
    request: Request,
    _auth: Annotated[Principal, Depends(require_permissions("evidence.manage"))],
) -> EvidenceStorage:
    return storage_provider(request)


ReaderStorageDep = Annotated[EvidenceStorage, Depends(reader_storage_provider)]
ManagerStorageDep = Annotated[EvidenceStorage, Depends(manager_storage_provider)]


async def accessible_factory_ids(session: AsyncSession, user_id: UUID) -> list[UUID] | None:
    is_super_admin = await session.scalar(
        select(UserRole.user_id).where(
            UserRole.user_id == user_id,
            UserRole.role_code == "super_admin",
        )
    )
    if is_super_admin:
        return None
    return list(
        await session.scalars(
            select(FactoryMembership.factory_id).where(
                FactoryMembership.user_id == user_id,
                FactoryMembership.status == "active",
            )
        )
    )


@router.post("/uploads", response_model=EvidenceUploadInitiated, status_code=201)
async def create_upload(
    data: EvidenceInitiate,
    request: Request,
    session: SessionDep,
    user: CurrentUser,
    storage: ManagerStorageDep,
) -> EvidenceUploadInitiated:
    settings = request.app.state.config
    if data.file_size_bytes > settings.evidence_max_upload_size_bytes:
        raise HTTPException(413, "File exceeds the configured evidence upload limit.")
    record, signed_url = await initiate_upload(session, user, data, settings, storage)
    checksum = base64.b64encode(bytes.fromhex(record.sha256_checksum)).decode("ascii")
    return EvidenceUploadInitiated(
        evidence=EvidenceOut.model_validate(record),
        upload_url=signed_url,
        required_headers={
            "Content-Type": record.verified_mime_type,
            "x-amz-checksum-sha256": checksum,
        },
    )


@router.post("/{evidence_id}/complete", response_model=EvidenceOut)
async def finish_upload(
    evidence_id: UUID,
    session: SessionDep,
    user: CurrentUser,
    storage: ManagerStorageDep,
) -> EvidenceOut:
    record = await complete_upload(session, user, evidence_id, storage)
    return EvidenceOut.model_validate(record)


@router.get("", response_model=EvidencePage)
async def list_evidence(
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("evidence.read"))],
    factory_id: UUID | None = None,
    incident_id: UUID | None = None,
    detection_id: UUID | None = None,
    category: str | None = Query(None, min_length=1, max_length=24),
    upload_status: str | None = Query(None, pattern=r"^(pending|available|failed|archived)$"),
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    uploaded_by_user_id: UUID | None = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> EvidencePage:
    if start_at is not None and start_at.tzinfo is None:
        raise HTTPException(422, "Date filters must include a timezone.")
    if end_at is not None and end_at.tzinfo is None:
        raise HTTPException(422, "Date filters must include a timezone.")
    if start_at and end_at and start_at > end_at:
        raise HTTPException(422, "Start time must not be after end time.")
    if factory_id is not None:
        await require_factory(session, user, factory_id)

    factory_ids = await accessible_factory_ids(session, user.id)
    statement = select(Evidence)
    if factory_ids is not None:
        statement = statement.where(Evidence.factory_id.in_(factory_ids))
    if factory_id is not None:
        statement = statement.where(Evidence.factory_id == factory_id)
    filters = (
        (Evidence.incident_id, incident_id),
        (Evidence.detection_id, detection_id),
        (Evidence.category, category),
        (Evidence.upload_status, upload_status),
        (Evidence.uploaded_by_user_id, uploaded_by_user_id),
    )
    for column, value in filters:
        if value is not None:
            statement = statement.where(column == value)
    if start_at is not None:
        statement = statement.where(Evidence.created_at >= start_at.astimezone(UTC))
    if end_at is not None:
        statement = statement.where(Evidence.created_at <= end_at.astimezone(UTC))

    total = await session.scalar(
        select(func.count()).select_from(statement.order_by(None).subquery())
    )
    rows = list(
        await session.scalars(
            statement.order_by(Evidence.created_at.desc(), Evidence.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    return EvidencePage(
        items=[EvidenceOut.model_validate(record) for record in rows],
        total=total or 0,
        limit=limit,
        offset=offset,
    )


@router.get("/{evidence_id}", response_model=EvidenceOut)
async def get_evidence(
    evidence_id: UUID,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("evidence.read"))],
) -> EvidenceOut:
    record = await scoped_evidence(session, user, evidence_id)
    return EvidenceOut.model_validate(record)


@router.post("/{evidence_id}/download-url", response_model=EvidenceDownloadUrl)
async def create_download_url(
    evidence_id: UUID,
    request: Request,
    session: SessionDep,
    user: CurrentUser,
    storage: ReaderStorageDep,
) -> EvidenceDownloadUrl:
    record = await scoped_evidence(session, user, evidence_id)
    if record.upload_status != "available":
        raise HTTPException(409, "Only available evidence can be downloaded.")
    signed_url = await storage.download_url(record.object_key)
    expires_at = datetime.now(UTC) + timedelta(
        seconds=request.app.state.config.evidence_download_url_expiration
    )
    audit_event(
        session,
        user,
        "evidence",
        record.id,
        "download_url_issued",
        factory_id=str(record.factory_id),
    )
    await commit_changes(session)
    return EvidenceDownloadUrl(download_url=signed_url, expires_at=expires_at)


@router.patch("/{evidence_id}/archive", response_model=EvidenceOut)
async def archive(
    evidence_id: UUID,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("evidence.manage"))],
) -> EvidenceOut:
    record = await archive_evidence(session, user, evidence_id)
    return EvidenceOut.model_validate(record)


@router.put("/{evidence_id}/incident", response_model=EvidenceOut)
async def attach_incident(
    evidence_id: UUID,
    data: EvidenceIncidentLink,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("evidence.manage"))],
) -> EvidenceOut:
    record = await link_incident(session, user, evidence_id, data.incident_id)
    return EvidenceOut.model_validate(record)


@router.delete("/{evidence_id}/incident", response_model=EvidenceOut)
async def detach_incident(
    evidence_id: UUID,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("evidence.manage"))],
) -> EvidenceOut:
    record = await unlink_incident(session, user, evidence_id)
    return EvidenceOut.model_validate(record)
