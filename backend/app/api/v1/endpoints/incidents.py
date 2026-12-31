"""Factory-scoped incident lifecycle, investigation notes, and detection links."""

from datetime import datetime
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select

from app.auth.access import CurrentUser, Principal, require_factory, require_permissions
from app.db.session import SessionDep
from app.models import Detection, DomainAudit, Incident, IncidentDetection, IncidentNote
from app.schemas.workplace import (
    DetectionLink,
    DetectionOut,
    IncidentAssignment,
    IncidentCreate,
    IncidentDetectionOut,
    IncidentNoteCreate,
    IncidentNoteOut,
    IncidentOut,
    IncidentStatusChange,
    IncidentUpdate,
    Page,
    TimelineItem,
)
from app.services.alerts import create_incident_alert
from app.services.incident_lifecycle import transition_incident
from app.services.workplace_records import (
    audit_event,
    commit_changes,
    detection_output,
    incident_number,
    page_records,
    resolve_location,
    scoped_detection,
    scoped_incident,
    validate_assignee,
)

router = APIRouter(prefix="/incidents", tags=["incidents"])


@router.post("", response_model=IncidentOut, status_code=201)
async def create_incident(
    data: IncidentCreate,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("incidents.manage"))],
) -> Incident:
    factory, _, camera = await resolve_location(session, user, data.zone_id, data.camera_id)
    await validate_assignee(session, data.assigned_user_id, factory.id)
    incident_id = uuid4()
    incident = Incident(
        id=incident_id,
        incident_number=incident_number(incident_id),
        factory_id=factory.id,
        zone_id=data.zone_id,
        camera_id=camera.id if camera else None,
        title=data.title,
        description=data.description,
        category=data.category,
        severity=data.severity,
        priority=data.priority,
        status="open",
        occurred_at=data.occurred_at,
        reporter_id=user.id,
        assigned_user_id=data.assigned_user_id,
    )
    session.add(incident)
    await session.flush()
    await create_incident_alert(session, user, incident)
    audit_event(session, user, "incident", incident.id, "created", status="open")
    await commit_changes(session)
    await session.refresh(incident)
    return incident


@router.get("", response_model=Page)
async def list_incidents(
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("incidents.read"))],
    q: str = Query("", max_length=120),
    factory_id: UUID | None = None,
    zone_id: UUID | None = None,
    status: str | None = Query(None, pattern="^(open|triaged|investigating|resolved|closed)$"),
    severity: str | None = Query(None, pattern="^(low|medium|high|critical)$"),
    priority: str | None = Query(None, pattern="^(low|normal|high|urgent)$"),
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    sort: str = Query(
        "created_at", pattern="^(created_at|updated_at|occurred_at|severity|priority|status)$"
    ),
) -> Page:
    if (start_at and start_at.tzinfo is None) or (end_at and end_at.tzinfo is None):
        raise HTTPException(422, "Date filters must include a timezone.")
    if start_at and end_at and start_at > end_at:
        raise HTTPException(422, "Start date must precede end date.")
    statement = select(Incident)
    if factory_id:
        await require_factory(session, user, factory_id)
        statement = statement.where(Incident.factory_id == factory_id)
    else:
        from app.models import FactoryMembership, UserRole

        is_admin = await session.scalar(
            select(UserRole.user_id).where(
                UserRole.user_id == user.id, UserRole.role_code == "super_admin"
            )
        )
        if not is_admin:
            factory_ids = select(FactoryMembership.factory_id).where(
                FactoryMembership.user_id == user.id, FactoryMembership.status == "active"
            )
            statement = statement.where(Incident.factory_id.in_(factory_ids))
    if zone_id:
        statement = statement.where(Incident.zone_id == zone_id)
    if status:
        statement = statement.where(Incident.status == status)
    if severity:
        statement = statement.where(Incident.severity == severity)
    if priority:
        statement = statement.where(Incident.priority == priority)
    if start_at:
        statement = statement.where(Incident.occurred_at >= start_at)
    if end_at:
        statement = statement.where(Incident.occurred_at <= end_at)
    if q:
        term = f"%{q}%"
        statement = statement.where(
            or_(
                Incident.incident_number.ilike(term),
                Incident.title.ilike(term),
                Incident.category.ilike(term),
            )
        )
    return await page_records(
        session,
        statement.order_by(getattr(Incident, sort).desc(), Incident.id),
        IncidentOut,
        limit,
        offset,
    )


@router.get("/{incident_id}", response_model=IncidentOut)
async def get_incident(
    incident_id: UUID,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("incidents.read"))],
) -> Incident:
    return await scoped_incident(session, user, incident_id)


@router.patch("/{incident_id}", response_model=IncidentOut)
async def update_incident(
    incident_id: UUID,
    data: IncidentUpdate,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("incidents.manage"))],
) -> Incident:
    incident = await scoped_incident(session, user, incident_id)
    if incident.status in {"resolved", "closed"}:
        raise HTTPException(409, "Reopen the incident before editing it.")
    changes = data.model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(incident, key, value)
    if changes:
        audit_event(
            session, user, "incident", incident.id, "updated", fields=",".join(sorted(changes))
        )
    await commit_changes(session)
    await session.refresh(incident)
    return incident


@router.patch("/{incident_id}/status", response_model=IncidentOut)
async def change_status(
    incident_id: UUID,
    data: IncidentStatusChange,
    session: SessionDep,
    user: CurrentUser,
    principal: Principal,
) -> Incident:
    permission = {"resolved": "incidents.resolve", "closed": "incidents.close"}.get(
        data.status, "incidents.manage"
    )
    if permission not in principal.permissions:
        raise HTTPException(403)
    incident = await scoped_incident(session, user, incident_id)
    previous = transition_incident(incident, data.status, data.resolution_description)
    audit_event(
        session,
        user,
        "incident",
        incident.id,
        "status_changed",
        previous=previous,
        status=data.status,
    )
    await commit_changes(session)
    await session.refresh(incident)
    return incident


@router.patch("/{incident_id}/assignment", response_model=IncidentOut)
async def assign_incident(
    incident_id: UUID,
    data: IncidentAssignment,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("incidents.assign"))],
) -> Incident:
    incident = await scoped_incident(session, user, incident_id)
    await validate_assignee(session, data.assigned_user_id, incident.factory_id)
    previous = incident.assigned_user_id
    incident.assigned_user_id = data.assigned_user_id
    audit_event(
        session,
        user,
        "incident",
        incident.id,
        "assignment_changed",
        previous=str(previous) if previous else "",
        assigned_user_id=str(data.assigned_user_id) if data.assigned_user_id else "",
    )
    await commit_changes(session)
    await session.refresh(incident)
    return incident


@router.get("/{incident_id}/notes", response_model=list[IncidentNoteOut])
async def list_notes(
    incident_id: UUID,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("incidents.read"))],
) -> list[IncidentNote]:
    incident = await scoped_incident(session, user, incident_id)
    return list(
        await session.scalars(
            select(IncidentNote)
            .where(IncidentNote.incident_id == incident.id)
            .order_by(IncidentNote.created_at, IncidentNote.id)
        )
    )


@router.post("/{incident_id}/notes", response_model=IncidentNoteOut, status_code=201)
async def add_note(
    incident_id: UUID,
    data: IncidentNoteCreate,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("incidents.manage"))],
) -> IncidentNote:
    incident = await scoped_incident(session, user, incident_id)
    note = IncidentNote(incident_id=incident.id, author_id=user.id, content=data.content)
    session.add(note)
    await session.flush()
    audit_event(
        session, user, "incident", incident.id, "investigation_note_added", note_id=str(note.id)
    )
    await commit_changes(session)
    await session.refresh(note)
    return note


@router.get("/{incident_id}/timeline", response_model=list[TimelineItem])
async def incident_timeline(
    incident_id: UUID,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("incidents.read"))],
) -> list[TimelineItem]:
    incident = await scoped_incident(session, user, incident_id)
    notes = list(
        await session.scalars(select(IncidentNote).where(IncidentNote.incident_id == incident.id))
    )
    events = list(
        await session.scalars(
            select(DomainAudit).where(
                DomainAudit.resource_type == "incident", DomainAudit.resource_id == str(incident.id)
            )
        )
    )
    items = [
        TimelineItem(
            id=str(row.id),
            kind="note",
            action="investigation_note",
            actor_id=row.author_id,
            created_at=row.created_at,
            metadata={"content": row.content},
        )
        for row in notes
    ]
    items.extend(
        TimelineItem(
            id=str(row.id),
            kind="event",
            action=row.action,
            actor_id=row.actor_id,
            created_at=row.created_at,
            metadata=row.metadata_json or {},
        )
        for row in events
    )
    return sorted(items, key=lambda item: item.created_at)


@router.get("/{incident_id}/detections", response_model=list[DetectionOut])
async def linked_detections(
    incident_id: UUID,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("incidents.read"))],
) -> list[dict]:
    incident = await scoped_incident(session, user, incident_id)
    rows = list(
        await session.scalars(
            select(Detection)
            .join(IncidentDetection)
            .where(IncidentDetection.incident_id == incident.id)
            .order_by(Detection.observed_at.desc())
        )
    )
    return [detection_output(row) for row in rows]


@router.post("/{incident_id}/detections", response_model=IncidentDetectionOut, status_code=201)
async def link_detection(
    incident_id: UUID,
    data: DetectionLink,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("incidents.manage"))],
) -> IncidentDetection:
    incident = await scoped_incident(session, user, incident_id)
    detection = await scoped_detection(session, user, data.detection_id)
    if detection.factory_id != incident.factory_id or detection.zone_id != incident.zone_id:
        raise HTTPException(422, "Detection must belong to the incident factory and zone.")
    if await session.get(IncidentDetection, (incident.id, detection.id)):
        raise HTTPException(409, "Detection is already linked to this incident.")
    link = IncidentDetection(incident_id=incident.id, detection_id=detection.id, linked_by=user.id)
    session.add(link)
    audit_event(
        session, user, "incident", incident.id, "detection_linked", detection_id=str(detection.id)
    )
    await commit_changes(session)
    await session.refresh(link)
    return link


@router.delete("/{incident_id}/detections/{detection_id}", status_code=204)
async def unlink_detection(
    incident_id: UUID,
    detection_id: UUID,
    session: SessionDep,
    user: CurrentUser,
    _auth: Annotated[Principal, Depends(require_permissions("incidents.manage"))],
) -> None:
    incident = await scoped_incident(session, user, incident_id)
    detection = await scoped_detection(session, user, detection_id)
    link = await session.get(IncidentDetection, (incident.id, detection.id))
    if link is None:
        raise HTTPException(404)
    await session.delete(link)
    audit_event(
        session, user, "incident", incident.id, "detection_unlinked", detection_id=str(detection.id)
    )
    await commit_changes(session)
