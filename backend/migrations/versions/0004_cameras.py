"""camera inventory and encrypted connection configuration

Revision ID: 0004
Revises: 0003
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "cameras",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(40), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.String(500)),
        sa.Column("camera_type", sa.String(16), nullable=False),
        sa.Column("manufacturer", sa.String(120)),
        sa.Column("model_name", sa.String(120)),
        sa.Column("serial_number", sa.String(120)),
        sa.Column("factory_id", sa.Uuid(), nullable=False),
        sa.Column("building_id", sa.Uuid(), nullable=False),
        sa.Column("floor_id", sa.Uuid(), nullable=False),
        sa.Column("zone_id", sa.Uuid(), nullable=False),
        sa.Column("connection_protocol", sa.String(16)),
        sa.Column("operational_status", sa.String(16), nullable=False),
        sa.Column("connectivity_status", sa.String(16), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("installed_at", sa.DateTime(timezone=True)),
        sa.Column("last_connectivity_check_at", sa.DateTime(timezone=True)),
        sa.Column("connectivity_diagnostic_code", sa.String(64)),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("updated_by", sa.Uuid(), nullable=False),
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
            "camera_type IN ('fixed', 'dome', 'bullet', 'ptz', 'thermal', 'other')",
            name="ck_cameras_camera_type",
        ),
        sa.CheckConstraint(
            "connection_protocol IS NULL OR connection_protocol IN ('rtsp', 'onvif', 'http_snapshot', 'custom')",
            name="ck_cameras_connection_protocol",
        ),
        sa.CheckConstraint(
            "operational_status IN ('active', 'inactive', 'maintenance', 'archived')",
            name="ck_cameras_operational_status",
        ),
        sa.CheckConstraint(
            "connectivity_status IN ('online', 'offline', 'unknown')",
            name="ck_cameras_connectivity_status",
        ),
        sa.ForeignKeyConstraint(["factory_id"], ["factories.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["building_id"], ["buildings.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["floor_id"], ["floors.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["zone_id"], ["zones.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )
    op.create_index("ix_cameras_factory_id", "cameras", ["factory_id"])
    op.create_index("ix_cameras_building_id", "cameras", ["building_id"])
    op.create_index("ix_cameras_floor_id", "cameras", ["floor_id"])
    op.create_index("ix_cameras_zone_id", "cameras", ["zone_id"])
    op.create_index("ix_cameras_factory_status", "cameras", ["factory_id", "operational_status"])
    op.create_table(
        "camera_connections",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("camera_id", sa.Uuid(), nullable=False),
        sa.Column("protocol", sa.String(16), nullable=False),
        sa.Column("hostname", sa.String(253), nullable=False),
        sa.Column("port", sa.Integer()),
        sa.Column("stream_path", sa.String(500)),
        sa.Column("source_ref", sa.String(200)),
        sa.Column("auth_config_ref", sa.String(200)),
        sa.Column("credential_ciphertext", sa.Text()),
        sa.Column("timeout_seconds", sa.Integer(), nullable=False),
        sa.Column("metadata_json", postgresql.JSONB(), nullable=False),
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
            "protocol IN ('rtsp', 'onvif', 'http_snapshot', 'custom')",
            name="ck_camera_connections_protocol",
        ),
        sa.CheckConstraint(
            "port IS NULL OR (port >= 1 AND port <= 65535)", name="ck_camera_connections_port_range"
        ),
        sa.CheckConstraint(
            "timeout_seconds BETWEEN 1 AND 60", name="ck_camera_connections_timeout_range"
        ),
        sa.ForeignKeyConstraint(["camera_id"], ["cameras.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("camera_id"),
    )
    op.execute(
        sa.text(
            "INSERT INTO permissions (code) VALUES ('cameras.configure') ON CONFLICT DO NOTHING"
        )
    )
    for role in ("super_admin", "factory_admin"):
        op.execute(
            sa.text(
                "INSERT INTO role_permissions (role_code, permission_code) VALUES (:role, 'cameras.configure') ON CONFLICT DO NOTHING"
            ).bindparams(role=role)
        )


def downgrade() -> None:
    op.drop_table("camera_connections")
    op.drop_index("ix_cameras_factory_status", table_name="cameras")
    op.drop_index("ix_cameras_zone_id", table_name="cameras")
    op.drop_index("ix_cameras_floor_id", table_name="cameras")
    op.drop_index("ix_cameras_building_id", table_name="cameras")
    op.drop_index("ix_cameras_factory_id", table_name="cameras")
    op.drop_table("cameras")
    op.execute(sa.text("DELETE FROM role_permissions WHERE permission_code = 'cameras.configure'"))
    op.execute(sa.text("DELETE FROM permissions WHERE code = 'cameras.configure'"))
