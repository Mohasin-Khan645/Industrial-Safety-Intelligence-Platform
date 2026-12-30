"""Internal worker interface for reporting camera connectivity checks."""

import re
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Camera

Connectivity = Literal["online", "offline", "unknown"]


async def report_connectivity(
    session: AsyncSession,
    camera_id: UUID,
    connectivity: Connectivity,
    checked_at: datetime,
    diagnostic_code: str | None = None,
) -> Camera:
    """Record a worker probe; there is intentionally no public HTTP endpoint for this."""
    now = datetime.now(UTC)
    if checked_at.tzinfo is None:
        raise HTTPException(422, "Connectivity timestamps must include a timezone.")
    if checked_at > now + timedelta(seconds=30):
        raise HTTPException(422, "Connectivity timestamp cannot be in the future.")
    if diagnostic_code and not re.fullmatch(r"[a-z0-9_.-]{1,64}", diagnostic_code):
        raise HTTPException(422, "Diagnostic code must be a safe machine identifier.")
    camera = await session.scalar(select(Camera).where(Camera.id == camera_id).with_for_update())
    if camera is None:
        raise HTTPException(404)
    if camera.operational_status == "archived":
        raise HTTPException(409, "Archived cameras cannot receive connectivity updates.")
    previous = camera.last_connectivity_check_at
    if previous is not None and checked_at <= previous:
        raise HTTPException(409, "Connectivity updates must be newer than the last check.")
    camera.connectivity_status = connectivity
    camera.last_connectivity_check_at = checked_at
    camera.connectivity_diagnostic_code = diagnostic_code
    return camera
