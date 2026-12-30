"""Central incident status transitions and timestamp invariants."""

from datetime import UTC, datetime

from fastapi import HTTPException

from app.models import Incident

TRANSITIONS: dict[str, set[str]] = {
    "open": {"triaged"},
    "triaged": {"investigating", "resolved"},
    "investigating": {"resolved"},
    "resolved": {"closed", "investigating"},
    "closed": {"investigating"},
}


def transition_incident(
    incident: Incident,
    target: str,
    resolution_description: str | None = None,
    now: datetime | None = None,
) -> str:
    if target not in TRANSITIONS.get(incident.status, set()):
        raise HTTPException(409, f"Incident cannot transition from {incident.status} to {target}.")
    current_time = now or datetime.now(UTC)
    previous = incident.status
    if target == "resolved":
        resolution = (resolution_description or "").strip()
        if not resolution:
            raise HTTPException(422, "Resolution details are required to resolve an incident.")
        incident.resolution_description = resolution
        incident.resolved_at = current_time
        incident.closed_at = None
    elif target == "closed":
        if not incident.resolution_description or incident.resolved_at is None:
            raise HTTPException(409, "An incident must be resolved before it can be closed.")
        incident.closed_at = current_time
    elif target == "investigating" and previous in {"resolved", "closed"}:
        incident.resolution_description = None
        incident.resolved_at = None
        incident.closed_at = None
    incident.status = target
    return previous
