from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Evidence(Base):
    __tablename__ = "evidence"
    __table_args__ = (
        CheckConstraint(
            "(incident_id IS NOT NULL) <> (detection_id IS NOT NULL)",
            name="exactly_one_source",
        ),
        ForeignKeyConstraint(
            ["incident_id", "factory_id"],
            ["incidents.id", "incidents.factory_id"],
            name="fk_evidence_incident_factory_incidents",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["detection_id", "factory_id"],
            ["detections.id", "detections.factory_id"],
            name="fk_evidence_detection_factory_detections",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "upload_status IN ('pending', 'available', 'failed', 'archived')",
            name="upload_status",
        ),
        CheckConstraint(
            "verification_status IN ('pending', 'verified', 'failed')",
            name="verification_status",
        ),
        CheckConstraint(
            "category IN ('incident_photo', 'cctv_snapshot', 'video_clip', 'document', 'other')",
            name="category",
        ),
        CheckConstraint(
            "file_extension IN ('.jpg', '.jpeg', '.png', '.webp', '.mp4', '.pdf')",
            name="file_extension",
        ),
        CheckConstraint(
            "verified_mime_type IN "
            "('image/jpeg', 'image/png', 'image/webp', 'video/mp4', 'application/pdf')",
            name="verified_mime_type",
        ),
        CheckConstraint("storage_provider = 's3'", name="storage_provider"),
        CheckConstraint("file_size_bytes > 0", name="file_size_positive"),
        CheckConstraint(
            "sha256_checksum ~ '^[0-9a-f]{64}$'",
            name="sha256_checksum_format",
        ),
        CheckConstraint(
            "(upload_status = 'pending' AND verification_status = 'pending' "
            "AND upload_completed_at IS NULL AND archived_at IS NULL) OR "
            "(upload_status = 'available' AND verification_status = 'verified' "
            "AND upload_completed_at IS NOT NULL AND archived_at IS NULL) OR "
            "(upload_status = 'failed' AND verification_status = 'failed' "
            "AND archived_at IS NULL) OR "
            "(upload_status = 'archived' AND verification_status = 'verified' "
            "AND upload_completed_at IS NOT NULL AND archived_at IS NOT NULL)",
            name="lifecycle_consistency",
        ),
        UniqueConstraint("object_key", name="uq_evidence_object_key"),
        Index("ix_evidence_factory_created", "factory_id", "created_at", "id"),
        Index("ix_evidence_factory_status_created", "factory_id", "upload_status", "created_at"),
        Index("ix_evidence_incident_created", "incident_id", "created_at"),
        Index("ix_evidence_detection_created", "detection_id", "created_at"),
        Index("ix_evidence_uploaded_by_created", "uploaded_by_user_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    factory_id: Mapped[UUID] = mapped_column(
        ForeignKey("factories.id", ondelete="RESTRICT"), nullable=False
    )
    incident_id: Mapped[UUID | None] = mapped_column(nullable=True)
    detection_id: Mapped[UUID | None] = mapped_column(nullable=True)
    uploaded_by_user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    display_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    object_key: Mapped[str] = mapped_column(String(160), nullable=False)
    storage_provider: Mapped[str] = mapped_column(String(16), nullable=False)
    file_extension: Mapped[str] = mapped_column(String(8), nullable=False)
    verified_mime_type: Mapped[str] = mapped_column(String(64), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    category: Mapped[str] = mapped_column(String(24), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    upload_status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    verification_status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    upload_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    upload_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    factory = relationship("Factory")
    incident = relationship(
        "Incident",
        back_populates="evidence",
        primaryjoin="and_(Evidence.incident_id == Incident.id, "
        "Evidence.factory_id == Incident.factory_id)",
        foreign_keys="[Evidence.incident_id]",
    )
    detection = relationship(
        "Detection",
        back_populates="evidence",
        primaryjoin="and_(Evidence.detection_id == Detection.id, "
        "Evidence.factory_id == Detection.factory_id)",
        foreign_keys="[Evidence.detection_id]",
    )
    uploaded_by = relationship("User")
