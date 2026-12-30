from ipaddress import ip_address
from uuid import UUID

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuthEvent


def record(session: AsyncSession, request: Request, kind: str, user_id: UUID | None) -> None:
    try:
        ip = str(ip_address(request.client.host)) if request.client else None
    except ValueError:
        ip = None
    # Retain only a coarse agent category. Raw user-controlled headers can carry secrets.
    browser = request.headers.get("user-agent", "").startswith("Mozilla/")
    session.add(
        AuthEvent(
            kind=kind,
            user_id=user_id,
            request_id=request.state.request_id,
            peer_ip=ip,
            client_kind="browser" if browser else "other",
        )
    )
