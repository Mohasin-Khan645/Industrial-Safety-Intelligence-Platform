"""factory-scoped detections and incident investigation workflows

Revision ID: 0005
Revises: 0004
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "detections",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("camera_id", sa.Uuid(), nullable=False),
        sa.Column("factory_id", sa.Uuid(), nullable=False),
        sa.Column("zone_id", sa.Uuid(), nullable=False),
        sa.Column("category", sa.String(80), nullable=False),
        sa.Column("detected_class", sa.String(120), nullable=False),
        sa.Column("confidence", sa.Numeric(5, 4), nullable=False),
        sa.Column("severity", sa.String(12), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("provenance", sa.String(16), nullable=False),
        sa.Column("review_status", sa.String(16), nullable=False),
        sa.Column("bbox_x1", sa.Numeric(7, 6)),
        sa.Column("bbox_y1", sa.Numeric(7, 6)),
        sa.Column("bbox_x2", sa.Numeric(7, 6)),
        sa.Column("bbox_y2", sa.Numeric(7, 6)),
        sa.Column("tracking_identifier", sa.String(120)),
        sa.Column("model_name", sa.String(120)),
        sa.Column("model_version", sa.String(80)),
        sa.Column("created_by", sa.Uuid(), nullable=False),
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
            "confidence >= 0 AND confidence <= 1", name="ck_detections_confidence_range"
        ),
        sa.CheckConstraint(
            "severity IN ('low', 'medium', 'high', 'critical')", name="ck_detections_severity"
        ),
        sa.CheckConstraint(
            "provenance IN ('manual', 'test', 'external', 'model')", name="ck_detections_provenance"
        ),
        sa.CheckConstraint(
            "review_status IN ('pending', 'verified', 'dismissed')",
            name="ck_detections_review_status",
        ),
        sa.CheckConstraint(
            "(bbox_x1 IS NULL AND bbox_y1 IS NULL AND bbox_x2 IS NULL AND bbox_y2 IS NULL) OR "
            "(bbox_x1 IS NOT NULL AND bbox_y1 IS NOT NULL AND bbox_x2 IS NOT NULL AND bbox_y2 IS NOT NULL)",
            name="ck_detections_bbox_complete",
        ),
        sa.CheckConstraint(
            "bbox_x1 IS NULL OR (bbox_x1 >= 0 AND bbox_y1 >= 0 AND bbox_x2 <= 1 AND bbox_y2 <= 1 "
            "AND bbox_x1 < bbox_x2 AND bbox_y1 < bbox_y2)",
            name="ck_detections_bbox_normalized",
        ),
        sa.ForeignKeyConstraint(["camera_id"], ["cameras.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["factory_id"], ["factories.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["zone_id"], ["zones.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_detections_camera_id", "detections", ["camera_id"])
    op.create_index("ix_detections_factory_id", "detections", ["factory_id"])
    op.create_index("ix_detections_zone_id", "detections", ["zone_id"])
    op.create_index("ix_detections_factory_observed", "detections", ["factory_id", "observed_at"])
    op.create_index("ix_detections_factory_review", "detections", ["factory_id", "review_status"])
    op.create_index("ix_detections_camera_observed", "detections", ["camera_id", "observed_at"])

    op.create_table(
        "incidents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("incident_number", sa.String(32), nullable=False),
        sa.Column("factory_id", sa.Uuid(), nullable=False),
        sa.Column("zone_id", sa.Uuid(), nullable=False),
        sa.Column("camera_id", sa.Uuid()),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("category", sa.String(80), nullable=False),
        sa.Column("severity", sa.String(12), nullable=False),
        sa.Column("priority", sa.String(12), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reporter_id", sa.Uuid(), nullable=False),
        sa.Column("assigned_user_id", sa.Uuid()),
        sa.Column("resolution_description", sa.Text()),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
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
            "severity IN ('low', 'medium', 'high', 'critical')", name="ck_incidents_severity"
        ),
        sa.CheckConstraint(
            "priority IN ('low', 'normal', 'high', 'urgent')", name="ck_incidents_priority"
        ),
        sa.CheckConstraint(
            "status IN ('open', 'triaged', 'investigating', 'resolved', 'closed')",
            name="ck_incidents_status",
        ),
        sa.CheckConstraint(
            "status NOT IN ('resolved', 'closed') OR resolved_at IS NOT NULL",
            name="ck_incidents_resolution_timestamp",
        ),
        sa.CheckConstraint(
            "(status = 'closed') = (closed_at IS NOT NULL)", name="ck_incidents_closed_timestamp"
        ),
        sa.CheckConstraint(
            "status NOT IN ('resolved', 'closed') OR COALESCE(length(trim(resolution_description)), 0) > 0",
            name="ck_incidents_resolution_description",
        ),
        sa.ForeignKeyConstraint(["factory_id"], ["factories.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["zone_id"], ["zones.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["camera_id"], ["cameras.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["reporter_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["assigned_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("incident_number"),
    )
    op.create_index("ix_incidents_factory_id", "incidents", ["factory_id"])
    op.create_index("ix_incidents_zone_id", "incidents", ["zone_id"])
    op.create_index("ix_incidents_camera_id", "incidents", ["camera_id"])
    op.create_index(
        "ix_incidents_factory_status_created", "incidents", ["factory_id", "status", "created_at"]
    )
    op.create_index("ix_incidents_factory_occurred", "incidents", ["factory_id", "occurred_at"])

    op.create_table(
        "incident_notes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("incident_id", sa.Uuid(), nullable=False),
        sa.Column("author_id", sa.Uuid(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["incident_id"], ["incidents.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["author_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_incident_notes_incident_created", "incident_notes", ["incident_id", "created_at"]
    )

    op.create_table(
        "incident_detections",
        sa.Column("incident_id", sa.Uuid(), nullable=False),
        sa.Column("detection_id", sa.Uuid(), nullable=False),
        sa.Column("linked_by", sa.Uuid(), nullable=False),
        sa.Column(
            "linked_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(["incident_id"], ["incidents.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["detection_id"], ["detections.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["linked_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("incident_id", "detection_id"),
    )
    op.create_index("ix_incident_detections_detection", "incident_detections", ["detection_id"])

    grants = {
        "super_admin": [
            "detections.manage",
            "detections.review",
            "incidents.assign",
            "incidents.resolve",
            "incidents.close",
        ],
        "factory_admin": [
            "detections.manage",
            "detections.review",
            "incidents.assign",
            "incidents.resolve",
            "incidents.close",
        ],
        "safety_manager": [
            "detections.manage",
            "detections.review",
            "incidents.assign",
            "incidents.resolve",
            "incidents.close",
        ],
        "safety_officer": ["detections.review", "incidents.resolve"],
    }
    for code in sorted(
        {permission for permissions in grants.values() for permission in permissions}
    ):
        op.execute(
            sa.text(
                "INSERT INTO permissions (code) VALUES (:code) ON CONFLICT DO NOTHING"
            ).bindparams(code=code)
        )
    for role, permissions in grants.items():
        for code in permissions:
            op.execute(
                sa.text(
                    "INSERT INTO role_permissions (role_code, permission_code) VALUES (:role, :code) ON CONFLICT DO NOTHING"
                ).bindparams(role=role, code=code)
            )


def downgrade() -> None:
    op.drop_index("ix_incident_detections_detection", table_name="incident_detections")
    op.drop_table("incident_detections")
    op.drop_index("ix_incident_notes_incident_created", table_name="incident_notes")
    op.drop_table("incident_notes")
    op.drop_index("ix_incidents_factory_occurred", table_name="incidents")
    op.drop_index("ix_incidents_factory_status_created", table_name="incidents")
    op.drop_index("ix_incidents_camera_id", table_name="incidents")
    op.drop_index("ix_incidents_zone_id", table_name="incidents")
    op.drop_index("ix_incidents_factory_id", table_name="incidents")
    op.drop_table("incidents")
    op.drop_index("ix_detections_camera_observed", table_name="detections")
    op.drop_index("ix_detections_factory_review", table_name="detections")
    op.drop_index("ix_detections_factory_observed", table_name="detections")
    op.drop_index("ix_detections_zone_id", table_name="detections")
    op.drop_index("ix_detections_factory_id", table_name="detections")
    op.drop_index("ix_detections_camera_id", table_name="detections")
    op.drop_table("detections")
    op.execute(
        sa.text(
            "DELETE FROM role_permissions WHERE permission_code IN ('detections.manage','detections.review','incidents.assign','incidents.resolve','incidents.close')"
        )
    )
    op.execute(
        sa.text(
            "DELETE FROM permissions WHERE code IN ('detections.manage','detections.review','incidents.assign','incidents.resolve','incidents.close')"
        )
    )
