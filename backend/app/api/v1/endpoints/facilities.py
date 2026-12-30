"""Factory hierarchy and membership APIs with per-resource factory scoping."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import Select, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth.access import CurrentUser, Principal, require_factory, require_permissions
from app.db.session import SessionDep
from app.models import (
    Building,
    DomainAudit,
    Factory,
    FactoryMembership,
    Floor,
    User,
    UserRole,
    Zone,
)
from app.schemas.facility import (
    BuildingOut,
    ChildCreate,
    ChildUpdate,
    FactoryCreate,
    FactoryOut,
    FactoryUpdate,
    FloorOut,
    MemberCreate,
    MemberOut,
    MemberUpdate,
    Page,
    ZoneCreate,
    ZoneOut,
    ZoneUpdate,
)

router = APIRouter(tags=["facilities"])


def audit(
    session: AsyncSession, actor: User, action: str, kind: str, item_id: UUID, **metadata: str
) -> None:
    session.add(
        DomainAudit(
            actor_id=actor.id,
            action=action,
            resource_type=kind,
            resource_id=str(item_id),
            metadata_json=metadata,
        )
    )


async def commit(session: AsyncSession) -> None:
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(409, "A resource with that code already exists in this scope.") from exc


async def scoped_factory(session: AsyncSession, user: User, factory_id: UUID) -> Factory:
    await require_factory(session, user, factory_id)
    factory = await session.get(Factory, factory_id)
    if factory is None:
        raise HTTPException(404)
    return factory


async def scoped_building(session: AsyncSession, user: User, building_id: UUID) -> Building:
    building = await session.scalar(
        select(Building).options(selectinload(Building.factory)).where(Building.id == building_id)
    )
    if building is None:
        raise HTTPException(404)
    await require_factory(session, user, building.factory_id)
    return building


async def scoped_floor(session: AsyncSession, user: User, floor_id: UUID) -> Floor:
    floor = await session.scalar(
        select(Floor)
        .options(selectinload(Floor.building).selectinload(Building.factory))
        .where(Floor.id == floor_id)
    )
    if floor is None:
        raise HTTPException(404)
    await require_factory(session, user, floor.building.factory_id)
    return floor


async def scoped_zone(session: AsyncSession, user: User, zone_id: UUID) -> Zone:
    zone = await session.scalar(
        select(Zone)
        .options(
            selectinload(Zone.floor).selectinload(Floor.building).selectinload(Building.factory)
        )
        .where(Zone.id == zone_id)
    )
    if zone is None:
        raise HTTPException(404)
    await require_factory(session, user, zone.floor.building.factory_id)
    return zone


async def visible_factory_ids(session: AsyncSession, user: User) -> list[UUID]:
    is_admin = await session.scalar(
        select(UserRole.user_id).where(
            UserRole.user_id == user.id, UserRole.role_code == "super_admin"
        )
    )
    if is_admin:
        return list(await session.scalars(select(Factory.id)))
    return list(
        await session.scalars(
            select(FactoryMembership.factory_id)
            .join(Factory)
            .where(
                FactoryMembership.user_id == user.id,
                FactoryMembership.status == "active",
                Factory.status != "archived",
            )
        )
    )


async def page(session: AsyncSession, stmt: Select, model, limit: int, offset: int) -> Page:
    total = (
        await session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0
    )
    items = list(await session.scalars(stmt.limit(limit).offset(offset)))
    return Page(
        items=[model.model_validate(item).model_dump(mode="json") for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/factories", response_model=Page)
async def list_factories(
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("factories.read"))],
    q: str = Query("", max_length=120),
    status_filter: str | None = Query(None, alias="status"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    sort: str = Query("name", pattern="^(name|code|created_at)$"),
) -> Page:
    ids = await visible_factory_ids(session, user)
    stmt = select(Factory).where(Factory.id.in_(ids))
    if q:
        stmt = stmt.where(or_(Factory.name.ilike(f"%{q}%"), Factory.code.ilike(f"%{q}%")))
    if status_filter:
        stmt = stmt.where(Factory.status == status_filter)
    return await page(session, stmt.order_by(getattr(Factory, sort)), FactoryOut, limit, offset)


@router.post("/factories", response_model=FactoryOut, status_code=201)
async def create_factory(
    data: FactoryCreate,
    session: SessionDep,
    user: CurrentUser,
    principal: Annotated[Principal, Depends(require_permissions("factories.manage"))],
) -> Factory:
    if "super_admin" not in principal.roles:
        raise HTTPException(403, "Only a platform administrator can create a factory.")
    factory = Factory(**data.model_dump(), created_by=user.id, updated_by=user.id)
    session.add(factory)
    await session.flush()
    audit(session, user, "created", "factory", factory.id)
    await commit(session)
    await session.refresh(factory)
    return factory


@router.get("/factories/{factory_id}", response_model=FactoryOut)
async def get_factory(
    factory_id: UUID,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("factories.read"))],
) -> Factory:
    return await scoped_factory(session, user, factory_id)


@router.patch("/factories/{factory_id}", response_model=FactoryOut)
async def update_factory(
    factory_id: UUID,
    data: FactoryUpdate,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("factories.manage"))],
) -> Factory:
    factory = await scoped_factory(session, user, factory_id)
    changes = data.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(factory, key, value)
    factory.updated_by = user.id
    audit(session, user, "updated", "factory", factory.id, fields=",".join(changes))
    await commit(session)
    await session.refresh(factory)
    return factory


@router.delete("/factories/{factory_id}", status_code=204)
async def archive_factory(
    factory_id: UUID,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("factories.manage"))],
) -> Response:
    factory = await scoped_factory(session, user, factory_id)
    factory.status = "archived"
    factory.updated_by = user.id
    audit(session, user, "archived", "factory", factory.id)
    await commit(session)
    return Response(status_code=204)


@router.get("/factories/{factory_id}/buildings", response_model=Page)
async def list_buildings(
    factory_id: UUID,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("buildings.read"))],
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    q: str = Query("", max_length=120),
) -> Page:
    await scoped_factory(session, user, factory_id)
    stmt = select(Building).where(Building.factory_id == factory_id)
    if q:
        stmt = stmt.where(or_(Building.name.ilike(f"%{q}%"), Building.code.ilike(f"%{q}%")))
    return await page(session, stmt.order_by(Building.code), BuildingOut, limit, offset)


@router.post("/factories/{factory_id}/buildings", response_model=BuildingOut, status_code=201)
async def create_building(
    factory_id: UUID,
    data: ChildCreate,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("buildings.manage"))],
) -> Building:
    factory = await scoped_factory(session, user, factory_id)
    if factory.status != "active":
        raise HTTPException(409, "Cannot add a building to an inactive factory.")
    building = Building(factory_id=factory_id, **data.model_dump())
    session.add(building)
    await session.flush()
    audit(session, user, "created", "building", building.id)
    await commit(session)
    await session.refresh(building)
    return building


@router.get("/buildings/{building_id}", response_model=BuildingOut)
async def get_building(
    building_id: UUID,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("buildings.read"))],
) -> Building:
    return await scoped_building(session, user, building_id)


@router.patch("/buildings/{building_id}", response_model=BuildingOut)
async def update_building(
    building_id: UUID,
    data: ChildUpdate,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("buildings.manage"))],
) -> Building:
    item = await scoped_building(session, user, building_id)
    changes = data.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(item, key, value)
    audit(session, user, "updated", "building", item.id)
    await commit(session)
    await session.refresh(item)
    return item


@router.delete("/buildings/{building_id}", status_code=204)
async def archive_building(
    building_id: UUID,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("buildings.manage"))],
) -> Response:
    item = await scoped_building(session, user, building_id)
    item.status = "archived"
    audit(session, user, "archived", "building", item.id)
    await commit(session)
    return Response(status_code=204)


@router.get("/buildings/{building_id}/floors", response_model=Page)
async def list_floors(
    building_id: UUID,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("floors.read"))],
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> Page:
    await scoped_building(session, user, building_id)
    return await page(
        session,
        select(Floor).where(Floor.building_id == building_id).order_by(Floor.code),
        FloorOut,
        limit,
        offset,
    )


@router.post("/buildings/{building_id}/floors", response_model=FloorOut, status_code=201)
async def create_floor(
    building_id: UUID,
    data: ChildCreate,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("floors.manage"))],
) -> Floor:
    building = await scoped_building(session, user, building_id)
    if building.status != "active" or building.factory.status != "active":
        raise HTTPException(409, "Cannot add a floor to an inactive building.")
    item = Floor(building_id=building_id, **data.model_dump())
    session.add(item)
    await session.flush()
    audit(session, user, "created", "floor", item.id)
    await commit(session)
    await session.refresh(item)
    return item


@router.get("/floors/{floor_id}", response_model=FloorOut)
async def get_floor(
    floor_id: UUID,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("floors.read"))],
) -> Floor:
    return await scoped_floor(session, user, floor_id)


@router.patch("/floors/{floor_id}", response_model=FloorOut)
async def update_floor(
    floor_id: UUID,
    data: ChildUpdate,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("floors.manage"))],
) -> Floor:
    item = await scoped_floor(session, user, floor_id)
    changes = data.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(item, key, value)
    audit(session, user, "updated", "floor", item.id)
    await commit(session)
    await session.refresh(item)
    return item


@router.delete("/floors/{floor_id}", status_code=204)
async def archive_floor(
    floor_id: UUID,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("floors.manage"))],
) -> Response:
    item = await scoped_floor(session, user, floor_id)
    item.status = "archived"
    audit(session, user, "archived", "floor", item.id)
    await commit(session)
    return Response(status_code=204)


@router.get("/floors/{floor_id}/zones", response_model=Page)
async def list_zones(
    floor_id: UUID,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("zones.read"))],
    zone_type: str | None = None,
    status_filter: str | None = Query(None, alias="status"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> Page:
    await scoped_floor(session, user, floor_id)
    stmt = select(Zone).where(Zone.floor_id == floor_id)
    if zone_type:
        stmt = stmt.where(Zone.zone_type == zone_type)
    if status_filter:
        stmt = stmt.where(Zone.status == status_filter)
    return await page(session, stmt.order_by(Zone.code), ZoneOut, limit, offset)


@router.post("/floors/{floor_id}/zones", response_model=ZoneOut, status_code=201)
async def create_zone(
    floor_id: UUID,
    data: ZoneCreate,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("zones.manage"))],
) -> Zone:
    floor = await scoped_floor(session, user, floor_id)
    if (
        floor.status != "active"
        or floor.building.status != "active"
        or floor.building.factory.status != "active"
    ):
        raise HTTPException(409, "Cannot add a zone to an inactive parent.")
    item = Zone(floor_id=floor_id, **data.model_dump())
    session.add(item)
    await session.flush()
    audit(session, user, "created", "zone", item.id)
    await commit(session)
    await session.refresh(item)
    return item


@router.get("/zones/{zone_id}", response_model=ZoneOut)
async def get_zone(
    zone_id: UUID,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("zones.read"))],
) -> Zone:
    return await scoped_zone(session, user, zone_id)


@router.patch("/zones/{zone_id}", response_model=ZoneOut)
async def update_zone(
    zone_id: UUID,
    data: ZoneUpdate,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("zones.manage"))],
) -> Zone:
    item = await scoped_zone(session, user, zone_id)
    changes = data.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(item, key, value)
    audit(session, user, "updated", "zone", item.id)
    await commit(session)
    await session.refresh(item)
    return item


@router.delete("/zones/{zone_id}", status_code=204)
async def archive_zone(
    zone_id: UUID,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("zones.manage"))],
) -> Response:
    item = await scoped_zone(session, user, zone_id)
    item.status = "archived"
    audit(session, user, "archived", "zone", item.id)
    await commit(session)
    return Response(status_code=204)


@router.get("/factories/{factory_id}/members", response_model=Page)
async def list_members(
    factory_id: UUID,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("factory_memberships.manage"))],
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> Page:
    await scoped_factory(session, user, factory_id)
    stmt = (
        select(FactoryMembership)
        .where(FactoryMembership.factory_id == factory_id)
        .order_by(FactoryMembership.created_at.desc())
    )
    return await page(session, stmt, MemberOut, limit, offset)


@router.post("/factories/{factory_id}/members", response_model=MemberOut, status_code=201)
async def assign_member(
    factory_id: UUID,
    data: MemberCreate,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("factory_memberships.manage"))],
) -> FactoryMembership:
    await scoped_factory(session, user, factory_id)
    target = await session.get(User, data.user_id)
    if target is None or target.status != "active":
        raise HTTPException(404, "Active user not found.")
    item = await session.scalar(
        select(FactoryMembership).where(
            FactoryMembership.factory_id == factory_id, FactoryMembership.user_id == data.user_id
        )
    )
    if item:
        if item.status == "active":
            raise HTTPException(409, "User is already an active member.")
        item.status = "active"
        item.assigned_by = user.id
    else:
        item = FactoryMembership(factory_id=factory_id, user_id=data.user_id, assigned_by=user.id)
        session.add(item)
    await session.flush()
    audit(
        session,
        user,
        "assigned",
        "factory_membership",
        item.id,
        factory_id=str(factory_id),
        user_id=str(data.user_id),
    )
    await commit(session)
    await session.refresh(item)
    return item


@router.patch("/factories/{factory_id}/members/{user_id}", response_model=MemberOut)
async def update_member(
    factory_id: UUID,
    user_id: UUID,
    data: MemberUpdate,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("factory_memberships.manage"))],
) -> FactoryMembership:
    await scoped_factory(session, user, factory_id)
    item = await session.scalar(
        select(FactoryMembership).where(
            FactoryMembership.factory_id == factory_id, FactoryMembership.user_id == user_id
        )
    )
    if item is None:
        raise HTTPException(404)
    if item.user_id == user.id and data.status == "inactive":
        raise HTTPException(409, "You cannot remove your own factory access.")
    item.status = data.status
    audit(session, user, "status_changed", "factory_membership", item.id, status=data.status)
    await commit(session)
    await session.refresh(item)
    return item
