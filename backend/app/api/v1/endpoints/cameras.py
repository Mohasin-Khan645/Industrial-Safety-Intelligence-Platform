"""Camera inventory and server-side connection configuration."""

from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import Select, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth.access import CurrentUser, Principal, require_factory, require_permissions
from app.db.session import SessionDep
from app.models import (
    Building,
    Camera,
    CameraConnection,
    DomainAudit,
    FactoryMembership,
    Floor,
    User,
    UserRole,
    Zone,
)
from app.schemas.camera import (
    CameraConnectionOut,
    CameraConnectionWrite,
    CameraCreate,
    CameraEnabled,
    CameraHealthOut,
    CameraOut,
    CameraUpdate,
    CredentialReplace,
    Page,
)
from app.services.camera_secrets import CredentialEncryptionError

router = APIRouter(prefix="/cameras", tags=["cameras"])


def audit(session: AsyncSession, user: User, action: str, camera_id: UUID, **metadata: str) -> None:
    session.add(
        DomainAudit(
            actor_id=user.id,
            action=action,
            resource_type="camera",
            resource_id=str(camera_id),
            metadata_json=metadata,
        )
    )


async def save(session: AsyncSession) -> None:
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(409, "Camera code or connection configuration already exists.") from exc


async def zone_context(session: AsyncSession, zone_id: UUID) -> Zone:
    zone = await session.scalar(
        select(Zone)
        .options(selectinload(Zone.floor).selectinload(Floor.building))
        .where(Zone.id == zone_id)
    )
    if zone is None:
        raise HTTPException(404, "Zone not found.")
    return zone


async def scoped_camera(session: AsyncSession, user: User, camera_id: UUID) -> Camera:
    camera = await session.get(Camera, camera_id)
    if camera is None:
        raise HTTPException(404)
    await require_factory(session, user, camera.factory_id)
    return camera


async def factory_scope(session: AsyncSession, user: User) -> list[UUID] | None:
    is_admin = await session.scalar(
        select(UserRole.user_id).where(
            UserRole.user_id == user.id, UserRole.role_code == "super_admin"
        )
    )
    if is_admin:
        return None
    return list(
        await session.scalars(
            select(FactoryMembership.factory_id).where(
                FactoryMembership.user_id == user.id, FactoryMembership.status == "active"
            )
        )
    )


async def page(session: AsyncSession, stmt: Select, limit: int, offset: int) -> Page:
    total = (
        await session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    )
    cameras = list(await session.scalars(stmt.limit(limit).offset(offset)))
    return Page(
        items=[CameraOut.model_validate(camera).model_dump(mode="json") for camera in cameras],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("", response_model=Page)
async def list_cameras(
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("cameras.read"))],
    q: str = Query("", max_length=120),
    factory_id: UUID | None = None,
    building_id: UUID | None = None,
    floor_id: UUID | None = None,
    zone_id: UUID | None = None,
    camera_type: str | None = Query(None, pattern="^(fixed|dome|bullet|ptz|thermal|other)$"),
    operational_status: str | None = Query(
        None, pattern="^(active|inactive|maintenance|archived)$"
    ),
    connectivity_status: str | None = Query(None, pattern="^(online|offline|unknown)$"),
    enabled: bool | None = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    sort: str = Query("name", pattern="^(name|code|created_at|operational_status)$"),
) -> Page:
    factories = await factory_scope(session, user)
    stmt = select(Camera).join(Zone).join(Floor).join(Building)
    if factories is not None:
        stmt = stmt.where(Camera.factory_id.in_(factories))
    if factory_id:
        await require_factory(session, user, factory_id)
        stmt = stmt.where(Camera.factory_id == factory_id)
    if building_id:
        stmt = stmt.where(Building.id == building_id)
    if floor_id:
        stmt = stmt.where(Floor.id == floor_id)
    if zone_id:
        stmt = stmt.where(Camera.zone_id == zone_id)
    if q:
        stmt = stmt.where(
            or_(
                Camera.code.ilike(f"%{q}%"),
                Camera.name.ilike(f"%{q}%"),
                Camera.serial_number.ilike(f"%{q}%"),
            )
        )
    if camera_type:
        stmt = stmt.where(Camera.camera_type == camera_type)
    if operational_status:
        stmt = stmt.where(Camera.operational_status == operational_status)
    if connectivity_status:
        stmt = stmt.where(Camera.connectivity_status == connectivity_status)
    if enabled is not None:
        stmt = stmt.where(Camera.enabled.is_(enabled))
    return await page(session, stmt.order_by(getattr(Camera, sort), Camera.id), limit, offset)


@router.post("", response_model=CameraOut, status_code=201)
async def create_camera(
    data: CameraCreate,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("cameras.manage"))],
) -> Camera:
    zone = await zone_context(session, data.zone_id)
    await require_factory(session, user, zone.floor.building.factory_id)
    if (
        zone.status != "active"
        or zone.floor.status != "active"
        or zone.floor.building.status != "active"
    ):
        raise HTTPException(409, "Camera must be assigned to an active zone hierarchy.")
    camera = Camera(
        id=uuid4(),
        factory_id=zone.floor.building.factory_id,
        building_id=zone.floor.building.id,
        floor_id=zone.floor.id,
        created_by=user.id,
        updated_by=user.id,
        **data.model_dump(),
    )
    session.add(camera)
    await session.flush()
    audit(session, user, "registered", camera.id, zone_id=str(zone.id))
    await save(session)
    await session.refresh(camera)
    return camera


@router.get("/{camera_id}", response_model=CameraOut)
async def get_camera(
    camera_id: UUID,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("cameras.read"))],
) -> Camera:
    return await scoped_camera(session, user, camera_id)


@router.patch("/{camera_id}", response_model=CameraOut)
async def update_camera(
    camera_id: UUID,
    data: CameraUpdate,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("cameras.manage"))],
) -> Camera:
    camera = await scoped_camera(session, user, camera_id)
    changes = data.model_dump(exclude_unset=True)
    reassigned_zone: UUID | None = None
    if "zone_id" in changes:
        target_zone_id = changes.pop("zone_id")
        if target_zone_id is None:
            raise HTTPException(422, "Camera zone assignment cannot be cleared.")
        zone = await zone_context(session, target_zone_id)
        target_factory = zone.floor.building.factory_id
        await require_factory(session, user, target_factory)
        if target_factory != camera.factory_id:
            raise HTTPException(409, "Camera zone must be in the same factory.")
        if (
            zone.status != "active"
            or zone.floor.status != "active"
            or zone.floor.building.status != "active"
        ):
            raise HTTPException(409, "Camera must be assigned to an active zone hierarchy.")
        camera.zone_id = zone.id
        camera.building_id = zone.floor.building.id
        camera.floor_id = zone.floor.id
        reassigned_zone = zone.id
    for key, value in changes.items():
        setattr(camera, key, value)
    camera.updated_by = user.id
    if reassigned_zone is not None:
        audit(session, user, "zone_reassigned", camera.id, zone_id=str(reassigned_zone))
    else:
        audit(session, user, "updated", camera.id, fields=",".join(changes))
    await save(session)
    await session.refresh(camera)
    return camera


@router.delete("/{camera_id}", status_code=204)
async def archive_camera(
    camera_id: UUID,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("cameras.manage"))],
) -> Response:
    camera = await scoped_camera(session, user, camera_id)
    camera.operational_status = "archived"
    camera.enabled = False
    camera.updated_by = user.id
    audit(session, user, "archived", camera.id)
    await save(session)
    return Response(status_code=204)


@router.patch("/{camera_id}/enabled", response_model=CameraOut)
async def set_camera_enabled(
    camera_id: UUID,
    data: CameraEnabled,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("cameras.manage"))],
) -> Camera:
    camera = await scoped_camera(session, user, camera_id)
    if camera.operational_status == "archived" and data.enabled:
        raise HTTPException(409, "Archived cameras cannot be enabled.")
    camera.enabled = data.enabled
    camera.updated_by = user.id
    audit(session, user, "enabled" if data.enabled else "disabled", camera.id)
    await save(session)
    await session.refresh(camera)
    return camera


@router.patch("/{camera_id}/connection", response_model=CameraConnectionOut)
async def configure_camera_connection(
    camera_id: UUID,
    data: CameraConnectionWrite,
    request: Request,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("cameras.configure"))],
) -> dict:
    camera = await scoped_camera(session, user, camera_id)
    connection = await session.scalar(
        select(CameraConnection).where(CameraConnection.camera_id == camera_id)
    )
    fields = data.model_dump(exclude={"credentials"}, exclude_unset=True)
    if "metadata" in fields:
        fields["metadata_json"] = fields.pop("metadata")
    credential = data.credentials
    if connection is None:
        connection = CameraConnection(camera_id=camera.id, **fields)
        if credential is not None:
            try:
                connection.credential_ciphertext = request.app.state.camera_secrets.encrypt(
                    camera.id, credential
                )
            except CredentialEncryptionError as exc:
                raise HTTPException(503, str(exc)) from None
        session.add(connection)
    else:
        for key, value in fields.items():
            setattr(connection, key, value)
        if credential is not None:
            try:
                connection.credential_ciphertext = request.app.state.camera_secrets.encrypt(
                    camera.id, credential
                )
            except CredentialEncryptionError as exc:
                raise HTTPException(503, str(exc)) from None
    camera.connection_protocol = data.protocol
    camera.updated_by = user.id
    audit(session, user, "connection_configured", camera.id, protocol=data.protocol)
    await save(session)
    await session.refresh(connection)
    return {
        **CameraConnectionOut.model_validate(connection).model_dump(),
        "credential_configured": bool(connection.credential_ciphertext),
    }


@router.get("/{camera_id}/connection", response_model=CameraConnectionOut)
async def get_camera_connection(
    camera_id: UUID,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("cameras.configure"))],
) -> dict:
    await scoped_camera(session, user, camera_id)
    connection = await session.scalar(
        select(CameraConnection).where(CameraConnection.camera_id == camera_id)
    )
    if connection is None:
        raise HTTPException(404, "Connection configuration not found.")
    return {
        **CameraConnectionOut.model_validate(connection).model_dump(),
        "credential_configured": bool(connection.credential_ciphertext),
    }


@router.patch("/{camera_id}/connection/credentials", response_model=CameraConnectionOut)
async def replace_camera_credentials(
    camera_id: UUID,
    data: CredentialReplace,
    request: Request,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("cameras.configure"))],
) -> dict:
    await scoped_camera(session, user, camera_id)
    connection = await session.scalar(
        select(CameraConnection).where(CameraConnection.camera_id == camera_id)
    )
    if connection is None:
        raise HTTPException(404, "Configure the connection before replacing credentials.")
    try:
        connection.credential_ciphertext = request.app.state.camera_secrets.encrypt(
            camera_id, data.credentials
        )
    except CredentialEncryptionError as exc:
        raise HTTPException(503, str(exc)) from None
    audit(session, user, "credentials_replaced", camera_id)
    await save(session)
    await session.refresh(connection)
    return {
        **CameraConnectionOut.model_validate(connection).model_dump(),
        "credential_configured": True,
    }


@router.get("/{camera_id}/health", response_model=CameraHealthOut)
async def get_camera_health(
    camera_id: UUID,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("cameras.read"))],
) -> CameraHealthOut:
    camera = await scoped_camera(session, user, camera_id)
    return CameraHealthOut(
        camera_id=camera.id,
        enabled=camera.enabled,
        operational_status=camera.operational_status,
        connectivity_status=camera.connectivity_status,
        last_connectivity_check_at=camera.last_connectivity_check_at,
    )
