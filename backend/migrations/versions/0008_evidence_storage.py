"""Add verified, factory-scoped evidence metadata.

Revision ID: 0008
Revises: 0007
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_unique_constraint("uq_detections_id_factory_id", "detections", ["id", "factory_id"])
    op.create_unique_constraint("uq_incidents_id_factory_id", "incidents", ["id", "factory_id"])

    op.create_table(
        "evidence",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("factory_id", sa.Uuid(), nullable=False),
        sa.Column("incident_id", sa.Uuid(), nullable=True),
        sa.Column("detection_id", sa.Uuid(), nullable=True),
        sa.Column("uploaded_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("display_filename", sa.String(length=255), nullable=False),
        sa.Column("object_key", sa.String(length=160), nullable=False),
        sa.Column("storage_provider", sa.String(length=16), nullable=False),
        sa.Column("file_extension", sa.String(length=8), nullable=False),
        sa.Column("verified_mime_type", sa.String(length=64), nullable=False),
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256_checksum", sa.String(length=64), nullable=False),
        sa.Column("category", sa.String(length=24), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("upload_status", sa.String(length=16), nullable=False),
        sa.Column("verification_status", sa.String(length=16), nullable=False),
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
        sa.Column("upload_completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("upload_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "upload_status IN ('pending', 'available', 'failed', 'archived')",
            name=op.f("ck_evidence_upload_status"),
        ),
        sa.CheckConstraint(
            "verification_status IN ('pending', 'verified', 'failed')",
            name=op.f("ck_evidence_verification_status"),
        ),
        sa.CheckConstraint(
            "category IN ('incident_photo', 'cctv_snapshot', 'video_clip', 'document', 'other')",
            name=op.f("ck_evidence_category"),
        ),
        sa.CheckConstraint(
            "file_extension IN ('.jpg', '.jpeg', '.png', '.webp', '.mp4', '.pdf')",
            name=op.f("ck_evidence_file_extension"),
        ),
        sa.CheckConstraint(
            "verified_mime_type IN "
            "('image/jpeg', 'image/png', 'image/webp', 'video/mp4', 'application/pdf')",
            name=op.f("ck_evidence_verified_mime_type"),
        ),
        sa.CheckConstraint(
            "storage_provider = 's3'",
            name=op.f("ck_evidence_storage_provider"),
        ),
        sa.CheckConstraint("file_size_bytes > 0", name="ck_evidence_file_size_positive"),
        sa.CheckConstraint(
            "sha256_checksum ~ '^[0-9a-f]{64}$'",
            name="ck_evidence_sha256_checksum_format",
        ),
        sa.CheckConstraint(
            "(upload_status = 'pending' AND verification_status = 'pending' "
            "AND upload_completed_at IS NULL AND archived_at IS NULL) OR "
            "(upload_status = 'available' AND verification_status = 'verified' "
            "AND upload_completed_at IS NOT NULL AND archived_at IS NULL) OR "
            "(upload_status = 'failed' AND verification_status = 'failed' "
            "AND archived_at IS NULL) OR "
            "(upload_status = 'archived' AND verification_status = 'verified' "
            "AND upload_completed_at IS NOT NULL AND archived_at IS NOT NULL)",
            name="ck_evidence_lifecycle_consistency",
        ),
        sa.ForeignKeyConstraint(
            ["factory_id"],
            ["factories.id"],
            name="fk_evidence_factory_id_factories",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["uploaded_by_user_id"],
            ["users.id"],
            name="fk_evidence_uploaded_by_user_id_users",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["incident_id", "factory_id"],
            ["incidents.id", "incidents.factory_id"],
            name="fk_evidence_incident_factory_incidents",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["detection_id", "factory_id"],
            ["detections.id", "detections.factory_id"],
            name="fk_evidence_detection_factory_detections",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evidence")),
        sa.UniqueConstraint("object_key", name="uq_evidence_object_key"),
    )
    op.create_index("ix_evidence_factory_created", "evidence", ["factory_id", "created_at", "id"])
    op.create_index(
        "ix_evidence_factory_status_created",
        "evidence",
        ["factory_id", "upload_status", "created_at"],
    )
    op.create_index("ix_evidence_incident_created", "evidence", ["incident_id", "created_at"])
    op.create_index("ix_evidence_detection_created", "evidence", ["detection_id", "created_at"])
    op.create_index(
        "ix_evidence_uploaded_by_created", "evidence", ["uploaded_by_user_id", "created_at"]
    )


def downgrade() -> None:
    op.drop_table("evidence")
    op.drop_constraint("uq_incidents_id_factory_id", "incidents", type_="unique")
    op.drop_constraint("uq_detections_id_factory_id", "detections", type_="unique")
