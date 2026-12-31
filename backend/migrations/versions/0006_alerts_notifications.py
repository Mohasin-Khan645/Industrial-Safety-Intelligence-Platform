"""alert persistence, notification inbox and permissions

Revision ID: 0006
Revises: 0005
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ALERT_PERMISSIONS = (
    "alerts.acknowledge",
    "alerts.escalate",
    "alerts.assign",
    "alerts.resolve",
    "alerts.close",
)

ROLE_GRANTS = {
    "super_admin": ALERT_PERMISSIONS,
    "factory_admin": ALERT_PERMISSIONS,
    "safety_manager": ALERT_PERMISSIONS,
    "safety_officer": ("alerts.acknowledge", "alerts.escalate", "alerts.resolve"),
    "operator": ("alerts.acknowledge",),
    "viewer": (),
}


def upgrade() -> None:
    op.create_table(
        "alerts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("factory_id", sa.Uuid(), nullable=False),
        sa.Column("zone_id", sa.Uuid(), nullable=True),
        sa.Column("detection_id", sa.Uuid(), nullable=True),
        sa.Column("incident_id", sa.Uuid(), nullable=True),
        sa.Column("category", sa.String(length=80), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("severity", sa.String(length=12), nullable=False),
        sa.Column("priority", sa.String(length=12), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("assigned_user_id", sa.Uuid(), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("acknowledged_by", sa.Uuid(), nullable=True),
        sa.Column("escalated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("escalated_by", sa.Uuid(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_by", sa.Uuid(), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_by", sa.Uuid(), nullable=True),
        sa.Column("resolution_description", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(detection_id IS NOT NULL AND incident_id IS NULL) OR "
            "(detection_id IS NULL AND incident_id IS NOT NULL)",
            name="ck_alerts_exactly_one_source",
        ),
        sa.CheckConstraint(
            "severity IN ('low', 'medium', 'high', 'critical')", name="ck_alerts_severity"
        ),
        sa.CheckConstraint(
            "priority IN ('low', 'normal', 'high', 'urgent')", name="ck_alerts_priority"
        ),
        sa.CheckConstraint(
            "status IN ('open', 'acknowledged', 'escalated', 'resolved', 'closed')",
            name="ck_alerts_status",
        ),
        sa.CheckConstraint(
            "(acknowledged_at IS NULL) = (acknowledged_by IS NULL)",
            name="ck_alerts_acknowledgement_actor_timestamp",
        ),
        sa.CheckConstraint(
            "(escalated_at IS NULL) = (escalated_by IS NULL)",
            name="ck_alerts_escalation_actor_timestamp",
        ),
        sa.CheckConstraint(
            "status != 'acknowledged' OR "
            "(acknowledged_at IS NOT NULL AND acknowledged_by IS NOT NULL)",
            name="ck_alerts_acknowledged_lifecycle_details",
        ),
        sa.CheckConstraint(
            "status != 'escalated' OR (escalated_at IS NOT NULL AND escalated_by IS NOT NULL)",
            name="ck_alerts_escalated_lifecycle_details",
        ),
        sa.CheckConstraint(
            "(resolved_at IS NULL) = (resolved_by IS NULL)",
            name="ck_alerts_resolution_actor_timestamp",
        ),
        sa.CheckConstraint(
            "(closed_at IS NULL) = (closed_by IS NULL)",
            name="ck_alerts_closure_actor_timestamp",
        ),
        sa.CheckConstraint(
            "status NOT IN ('resolved', 'closed') OR "
            "(resolved_at IS NOT NULL AND COALESCE(length(trim(resolution_description)), 0) > 0)",
            name="ck_alerts_resolution_details",
        ),
        sa.CheckConstraint(
            "(status = 'closed') = (closed_at IS NOT NULL)",
            name="ck_alerts_closure_timestamp",
        ),
        sa.ForeignKeyConstraint(["factory_id"], ["factories.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["zone_id"], ["zones.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["detection_id"], ["detections.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["incident_id"], ["incidents.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["assigned_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["acknowledged_by"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["escalated_by"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["resolved_by"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["closed_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("id", "factory_id", name="uq_alerts_id_factory_id"),
    )
    op.create_index(
        "uq_alerts_detection_id",
        "alerts",
        ["detection_id"],
        unique=True,
        postgresql_where=sa.text("detection_id IS NOT NULL"),
    )
    op.create_index(
        "uq_alerts_incident_id",
        "alerts",
        ["incident_id"],
        unique=True,
        postgresql_where=sa.text("incident_id IS NOT NULL"),
    )
    op.create_index(
        "ix_alerts_factory_status_created", "alerts", ["factory_id", "status", "created_at"]
    )
    op.create_index(
        "ix_alerts_factory_severity_created", "alerts", ["factory_id", "severity", "created_at"]
    )
    op.create_index(
        "ix_alerts_factory_priority_created", "alerts", ["factory_id", "priority", "created_at"]
    )
    op.create_index("ix_alerts_zone_id", "alerts", ["zone_id"])
    op.create_index("ix_alerts_assigned_user_id", "alerts", ["assigned_user_id"])

    op.create_table(
        "notifications",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("recipient_user_id", sa.Uuid(), nullable=False),
        sa.Column("factory_id", sa.Uuid(), nullable=False),
        sa.Column("alert_id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.String(length=40), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("message", sa.String(length=500), nullable=False),
        sa.Column("metadata_json", postgresql.JSONB(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["recipient_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["factory_id"], ["factories.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["alert_id", "factory_id"],
            ["alerts.id", "alerts.factory_id"],
            name="fk_notifications_alert_factory_alerts",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "recipient_user_id", "event_id", name="uq_notifications_recipient_event"
        ),
    )
    op.create_index(
        "ix_notifications_recipient_read_created",
        "notifications",
        ["recipient_user_id", "read_at", "created_at"],
    )
    op.create_index("ix_notifications_alert_id", "notifications", ["alert_id"])

    op.create_table(
        "user_notification_preferences",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("factory_id", sa.Uuid(), nullable=False),
        sa.Column("in_app_enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "minimum_severity",
            sa.String(length=12),
            server_default=sa.text("'low'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "minimum_severity IN ('low', 'medium', 'high', 'critical')",
            name="ck_user_notification_preferences_minimum_severity",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["factory_id"], ["factories.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id", "factory_id", name="uq_user_notification_preferences_user_factory"
        ),
    )
    op.create_index(
        "ix_user_notification_preferences_factory_id",
        "user_notification_preferences",
        ["factory_id"],
    )

    for permission in ALERT_PERMISSIONS:
        op.execute(
            sa.text(
                "INSERT INTO permissions (code) VALUES (:code) ON CONFLICT DO NOTHING"
            ).bindparams(code=permission)
        )
    for role, permissions in ROLE_GRANTS.items():
        for permission in permissions:
            op.execute(
                sa.text(
                    "INSERT INTO role_permissions (role_code, permission_code) "
                    "VALUES (:role, :permission) ON CONFLICT DO NOTHING"
                ).bindparams(role=role, permission=permission)
            )


def downgrade() -> None:
    op.execute(
        sa.text(
            "DELETE FROM role_permissions WHERE permission_code IN "
            "('alerts.acknowledge', 'alerts.escalate', 'alerts.assign', 'alerts.resolve', 'alerts.close')"
        )
    )
    op.execute(
        sa.text(
            "DELETE FROM permissions WHERE code IN "
            "('alerts.acknowledge', 'alerts.escalate', 'alerts.assign', 'alerts.resolve', 'alerts.close')"
        )
    )

    op.drop_index(
        "ix_user_notification_preferences_factory_id", table_name="user_notification_preferences"
    )
    op.drop_table("user_notification_preferences")
    op.drop_index("ix_notifications_alert_id", table_name="notifications")
    op.drop_index("ix_notifications_recipient_read_created", table_name="notifications")
    op.drop_table("notifications")
    op.drop_index("ix_alerts_assigned_user_id", table_name="alerts")
    op.drop_index("ix_alerts_zone_id", table_name="alerts")
    op.drop_index("ix_alerts_factory_priority_created", table_name="alerts")
    op.drop_index("ix_alerts_factory_severity_created", table_name="alerts")
    op.drop_index("ix_alerts_factory_status_created", table_name="alerts")
    op.drop_index("uq_alerts_incident_id", table_name="alerts")
    op.drop_index("uq_alerts_detection_id", table_name="alerts")
    op.drop_table("alerts")
