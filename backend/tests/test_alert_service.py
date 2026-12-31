from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.api.v1.endpoints.alerts import require_alert_action
from app.auth.catalog_v1 import ROLE_PERMISSIONS
from app.models import Alert, User
from app.services import alerts as alert_service
from app.services.alerts import (
    acknowledge_alert,
    alert_priority,
    close_alert,
    escalate_alert,
    lock_scoped_alert,
    resolve_alert,
)


@pytest.mark.parametrize(
    ("severity", "requested", "expected"),
    [
        ("low", "low", "low"),
        ("low", "urgent", "urgent"),
        ("medium", "low", "normal"),
        ("high", "normal", "high"),
        ("critical", "high", "urgent"),
    ],
)
def test_alert_priority_never_falls_below_severity(
    severity: str, requested: str, expected: str
) -> None:
    assert alert_priority(severity, requested) == expected


def test_alert_lifecycle_preserves_history_and_acknowledgement_is_idempotent() -> None:
    actor = User(id=uuid4(), full_name="Operator", email="operator@example.test", password_hash="x")
    alert = Alert(status="open")
    acknowledged_at = datetime(2026, 1, 1, tzinfo=UTC)

    assert acknowledge_alert(alert, actor, acknowledged_at)
    assert not acknowledge_alert(alert, actor, datetime(2026, 1, 2, tzinfo=UTC))
    escalate_alert(alert, actor, datetime(2026, 1, 3, tzinfo=UTC))
    resolve_alert(alert, actor, "Guard restored.", datetime(2026, 1, 4, tzinfo=UTC))
    close_alert(alert, actor, datetime(2026, 1, 5, tzinfo=UTC))

    assert alert.status == "closed"
    assert alert.acknowledged_at == acknowledged_at
    assert alert.escalated_by == actor.id
    assert alert.resolved_by == actor.id
    assert alert.closed_by == actor.id


@pytest.mark.parametrize(
    ("role", "action", "allowed"),
    [
        ("super_admin", "alerts.acknowledge", True),
        ("factory_admin", "alerts.close", True),
        ("safety_manager", "alerts.assign", True),
        ("safety_officer", "alerts.escalate", True),
        ("safety_officer", "alerts.assign", False),
        ("operator", "alerts.acknowledge", True),
        ("operator", "alerts.resolve", False),
        ("viewer", "alerts.read", True),
        ("viewer", "alerts.close", False),
    ],
)
def test_alert_role_permission_matrix(role: str, action: str, allowed: bool) -> None:
    from app.schemas.auth import Profile

    principal = Profile(
        id=uuid4(),
        full_name="Permission Test",
        email="permissions@example.test",
        status="active",
        email_verified=True,
        roles=[role],
        permissions=list(ROLE_PERMISSIONS[role]),
    )

    if allowed:
        require_alert_action(principal, action)
    else:
        with pytest.raises(HTTPException) as error:
            require_alert_action(principal, action)
        assert error.value.status_code == 403


@pytest.mark.anyio
async def test_scoped_alert_lock_rechecks_factory_after_authorization(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    actor = User(id=uuid4(), full_name="Operator", email="operator@example.test", password_hash="x")
    factory_id = uuid4()
    alert_id = uuid4()
    statements = []

    class Session:
        async def scalar(self, statement):
            statements.append(statement)
            if len(statements) == 1:
                return Alert(id=alert_id, factory_id=factory_id)
            return None

    async def allow_factory_access(session, user, checked_factory_id):
        assert checked_factory_id == factory_id

    monkeypatch.setattr(alert_service, "require_factory", allow_factory_access)
    with pytest.raises(HTTPException) as error:
        await lock_scoped_alert(Session(), actor, alert_id)

    assert error.value.status_code == 404
    assert len(statements) == 2
    assert statements[0]._for_update_arg is None
    assert statements[1]._for_update_arg is not None
    assert len(statements[1]._where_criteria) == 2


@pytest.mark.parametrize(
    ("operation", "status", "resolution", "expected_status"),
    [
        ("escalate", "open", None, 409),
        ("resolve", "acknowledged", "Guard restored.", 409),
        ("resolve", "escalated", "   ", 422),
        ("close", "escalated", None, 409),
    ],
)
def test_invalid_alert_lifecycle_transitions_are_rejected(
    operation: str, status: str, resolution: str | None, expected_status: int
) -> None:
    actor = User(id=uuid4(), full_name="Operator", email="operator@example.test", password_hash="x")
    alert = Alert(status=status)

    with pytest.raises(HTTPException) as error:
        if operation == "escalate":
            escalate_alert(alert, actor)
        elif operation == "resolve":
            resolve_alert(alert, actor, resolution or "")
        else:
            close_alert(alert, actor)

    assert error.value.status_code == expected_status
