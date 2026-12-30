"""Initial authorization catalog. Later changes belong in a new data migration."""

VIEW = {"factories.read", "zones.read", "cameras.read", "detections.read"}
VIEW |= {"buildings.read", "floors.read"}
REVIEW = VIEW | {"incidents.read", "alerts.read", "evidence.read", "analytics.read"}
SAFETY = REVIEW | {"incidents.manage", "alerts.manage", "evidence.manage"}
FACTORY_ADMIN = SAFETY | {
    "factories.manage",
    "buildings.manage",
    "floors.manage",
    "zones.manage",
    "factory_memberships.manage",
    "cameras.manage",
}
PERMISSIONS = FACTORY_ADMIN | {
    "users.read",
    "users.create",
    "users.update",
    "users.deactivate",
    "audit.read",
    "settings.manage",
}
PERMISSIONS |= {"factory_memberships.manage"}

ROLE_PERMISSIONS = {
    "super_admin": PERMISSIONS,
    "factory_admin": FACTORY_ADMIN,
    "safety_manager": SAFETY,
    "safety_officer": REVIEW | {"incidents.manage", "alerts.manage"},
    "operator": VIEW | {"alerts.read"},
    "viewer": REVIEW,
}
