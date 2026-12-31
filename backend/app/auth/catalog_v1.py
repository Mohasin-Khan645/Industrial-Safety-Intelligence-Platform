"""Initial authorization catalog. Later changes belong in a new data migration."""

VIEW = {"factories.read", "zones.read", "cameras.read", "detections.read"}
VIEW |= {"buildings.read", "floors.read"}
REVIEW = VIEW | {"incidents.read", "alerts.read", "evidence.read", "analytics.read"}
SAFETY = REVIEW | {"incidents.manage", "alerts.manage", "evidence.manage"}
ALERT_ACTIONS = {
    "alerts.acknowledge",
    "alerts.escalate",
    "alerts.assign",
    "alerts.resolve",
    "alerts.close",
}
ALERT_MANAGER_ACTIONS = ALERT_ACTIONS
ALERT_OFFICER_ACTIONS = {"alerts.acknowledge", "alerts.escalate", "alerts.resolve"}
FACTORY_ADMIN = SAFETY | {
    "factories.manage",
    "buildings.manage",
    "floors.manage",
    "zones.manage",
    "factory_memberships.manage",
    "cameras.manage",
}
PERMISSIONS = (
    FACTORY_ADMIN
    | ALERT_ACTIONS
    | {
        "users.read",
        "users.create",
        "users.update",
        "users.deactivate",
        "audit.read",
        "settings.manage",
    }
)
PERMISSIONS |= {"factory_memberships.manage"}

ROLE_PERMISSIONS = {
    "super_admin": PERMISSIONS,
    "factory_admin": FACTORY_ADMIN | ALERT_MANAGER_ACTIONS,
    "safety_manager": SAFETY | ALERT_MANAGER_ACTIONS,
    "safety_officer": REVIEW | {"incidents.manage", "alerts.manage"} | ALERT_OFFICER_ACTIONS,
    "operator": VIEW | {"alerts.read", "alerts.acknowledge"},
    "viewer": REVIEW,
}
