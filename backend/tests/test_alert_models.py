from sqlalchemy.orm import configure_mappers

from app.auth.catalog_v1 import ALERT_ACTIONS, ROLE_PERMISSIONS
from app.models import Alert, Notification, UserNotificationPreference


def test_alert_models_have_valid_relationship_mappings() -> None:
    configure_mappers()
    assert {"factory", "zone", "detection", "incident", "notifications"}.issubset(
        Alert.__mapper__.relationships.keys()
    )
    assert {"recipient", "factory", "alert"}.issubset(Notification.__mapper__.relationships.keys())
    assert {"user", "factory"}.issubset(UserNotificationPreference.__mapper__.relationships.keys())


def test_alert_model_declares_source_and_value_constraints() -> None:
    constraints = {
        constraint.name: str(constraint.sqltext)
        for constraint in Alert.__table__.constraints
        if hasattr(constraint, "sqltext")
    }
    assert "ck_alerts_exactly_one_source" in constraints
    assert "detection_id IS NOT NULL" in constraints["ck_alerts_exactly_one_source"]
    assert "incident_id IS NOT NULL" in constraints["ck_alerts_exactly_one_source"]
    assert "ck_alerts_severity" in constraints
    assert "ck_alerts_priority" in constraints
    assert "ck_alerts_status" in constraints
    assert "ck_alerts_resolution_details" in constraints
    assert "ck_alerts_acknowledged_lifecycle_details" in constraints
    assert "ck_alerts_escalated_lifecycle_details" in constraints
    assert constraints["ck_alerts_acknowledged_lifecycle_details"] == (
        "status != 'acknowledged' OR (acknowledged_at IS NOT NULL AND acknowledged_by IS NOT NULL)"
    )
    assert constraints["ck_alerts_escalated_lifecycle_details"] == (
        "status != 'escalated' OR (escalated_at IS NOT NULL AND escalated_by IS NOT NULL)"
    )

    indexes = {index.name: index for index in Alert.__table__.indexes}
    assert indexes["uq_alerts_detection_id"].unique is True
    assert str(indexes["uq_alerts_detection_id"].dialect_options["postgresql"]["where"]) == (
        "detection_id IS NOT NULL"
    )
    assert indexes["uq_alerts_incident_id"].unique is True
    assert str(indexes["uq_alerts_incident_id"].dialect_options["postgresql"]["where"]) == (
        "incident_id IS NOT NULL"
    )


def test_notifications_enforce_recipient_event_and_alert_factory_scope() -> None:
    constraints = Notification.__table__.constraints
    assert any(
        constraint.name == "uq_notifications_recipient_event"
        and {column.name for column in constraint.columns} == {"recipient_user_id", "event_id"}
        for constraint in constraints
    )
    composite_alert_factory_fk = next(
        constraint
        for constraint in constraints
        if constraint.name == "fk_notifications_alert_factory_alerts"
    )
    assert [element.parent.name for element in composite_alert_factory_fk.elements] == [
        "alert_id",
        "factory_id",
    ]


def test_preferences_enforce_unique_user_factory_and_severity_threshold() -> None:
    constraints = UserNotificationPreference.__table__.constraints
    assert any(
        constraint.name == "uq_user_notification_preferences_user_factory"
        for constraint in constraints
    )
    assert any(
        constraint.name == "ck_user_notification_preferences_minimum_severity"
        for constraint in constraints
    )
    assert UserNotificationPreference.__table__.c.in_app_enabled.default.arg is True


def test_alert_permissions_match_the_approved_role_matrix() -> None:
    assert ALERT_ACTIONS == {
        "alerts.acknowledge",
        "alerts.escalate",
        "alerts.assign",
        "alerts.resolve",
        "alerts.close",
    }
    assert "alerts.read" in ROLE_PERMISSIONS["super_admin"]
    legacy_manage_roles = {
        role for role, grants in ROLE_PERMISSIONS.items() if "alerts.manage" in grants
    }
    assert legacy_manage_roles == {
        "super_admin",
        "factory_admin",
        "safety_manager",
        "safety_officer",
    }

    expected = {
        "super_admin": ALERT_ACTIONS,
        "factory_admin": ALERT_ACTIONS,
        "safety_manager": ALERT_ACTIONS,
        "safety_officer": {"alerts.acknowledge", "alerts.escalate", "alerts.resolve"},
        "operator": {"alerts.acknowledge"},
        "viewer": set(),
    }
    for role, granted in expected.items():
        assert ROLE_PERMISSIONS[role] & ALERT_ACTIONS == granted
        assert "alerts.read" in ROLE_PERMISSIONS[role]
