from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.evidence import Evidence


class Detection(Base):
    __tablename__ = "detections"
    __table_args__ = (
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="confidence_range"),
        CheckConstraint("severity IN ('low', 'medium', 'high', 'critical')", name="severity"),
        CheckConstraint("provenance IN ('manual', 'test', 'external', 'model')", name="provenance"),
        CheckConstraint(
            "review_status IN ('pending', 'verified', 'dismissed')", name="review_status"
        ),
        CheckConstraint(
            "(bbox_x1 IS NULL AND bbox_y1 IS NULL AND bbox_x2 IS NULL AND bbox_y2 IS NULL) OR "
            "(bbox_x1 IS NOT NULL AND bbox_y1 IS NOT NULL AND bbox_x2 IS NOT NULL AND bbox_y2 IS NOT NULL)",
            name="bbox_complete",
        ),
        CheckConstraint(
            "bbox_x1 IS NULL OR (bbox_x1 >= 0 AND bbox_y1 >= 0 AND bbox_x2 <= 1 AND bbox_y2 <= 1 "
            "AND bbox_x1 < bbox_x2 AND bbox_y1 < bbox_y2)",
            name="bbox_normalized",
        ),
        Index("ix_detections_factory_observed", "factory_id", "observed_at"),
        Index("ix_detections_factory_review", "factory_id", "review_status"),
        Index("ix_detections_camera_observed", "camera_id", "observed_at"),
        UniqueConstraint("id", "factory_id", name="uq_detections_id_factory_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    camera_id: Mapped[UUID] = mapped_column(
        ForeignKey("cameras.id", ondelete="RESTRICT"), index=True
    )
    factory_id: Mapped[UUID] = mapped_column(
        ForeignKey("factories.id", ondelete="RESTRICT"), index=True
    )
    zone_id: Mapped[UUID] = mapped_column(ForeignKey("zones.id", ondelete="RESTRICT"), index=True)
    category: Mapped[str] = mapped_column(String(80))
    detected_class: Mapped[str] = mapped_column(String(120))
    confidence: Mapped[Decimal] = mapped_column(Numeric(5, 4))
    severity: Mapped[str] = mapped_column(String(12))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    provenance: Mapped[str] = mapped_column(String(16))
    review_status: Mapped[str] = mapped_column(String(16), default="pending")
    bbox_x1: Mapped[Decimal | None] = mapped_column(Numeric(7, 6))
    bbox_y1: Mapped[Decimal | None] = mapped_column(Numeric(7, 6))
    bbox_x2: Mapped[Decimal | None] = mapped_column(Numeric(7, 6))
    bbox_y2: Mapped[Decimal | None] = mapped_column(Numeric(7, 6))
    tracking_identifier: Mapped[str | None] = mapped_column(String(120))
    model_name: Mapped[str | None] = mapped_column(String(120))
    model_version: Mapped[str | None] = mapped_column(String(80))
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    camera = relationship("Camera")
    factory = relationship("Factory")
    zone = relationship("Zone")
    incident_links: Mapped[list["IncidentDetection"]] = relationship(back_populates="detection")
    evidence: Mapped[list["Evidence"]] = relationship(
        back_populates="detection",
        primaryjoin="and_(Detection.id == Evidence.detection_id, "
        "Detection.factory_id == Evidence.factory_id)",
        foreign_keys="[Evidence.detection_id]",
    )


class Incident(Base):
    __tablename__ = "incidents"
    __table_args__ = (
        CheckConstraint("severity IN ('low', 'medium', 'high', 'critical')", name="severity"),
        CheckConstraint("priority IN ('low', 'normal', 'high', 'urgent')", name="priority"),
        CheckConstraint(
            "status IN ('open', 'triaged', 'investigating', 'resolved', 'closed')", name="status"
        ),
        CheckConstraint(
            "(status NOT IN ('resolved', 'closed') OR resolved_at IS NOT NULL)",
            name="resolution_timestamp",
        ),
        CheckConstraint("(status = 'closed') = (closed_at IS NOT NULL)", name="closed_timestamp"),
        CheckConstraint(
            "status NOT IN ('resolved', 'closed') OR COALESCE(length(trim(resolution_description)), 0) > 0",
            name="resolution_description",
        ),
        Index("ix_incidents_factory_status_created", "factory_id", "status", "created_at"),
        Index("ix_incidents_factory_occurred", "factory_id", "occurred_at"),
        UniqueConstraint("id", "factory_id", name="uq_incidents_id_factory_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    incident_number: Mapped[str] = mapped_column(String(32), unique=True)
    factory_id: Mapped[UUID] = mapped_column(
        ForeignKey("factories.id", ondelete="RESTRICT"), index=True
    )
    zone_id: Mapped[UUID] = mapped_column(ForeignKey("zones.id", ondelete="RESTRICT"), index=True)
    camera_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("cameras.id", ondelete="RESTRICT"), index=True
    )
    title: Mapped[str] = mapped_column(String(160))
    description: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(80))
    severity: Mapped[str] = mapped_column(String(12))
    priority: Mapped[str] = mapped_column(String(12), default="normal")
    status: Mapped[str] = mapped_column(String(16), default="open")
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reporter_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    assigned_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )
    resolution_description: Mapped[str | None] = mapped_column(Text)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    factory = relationship("Factory")
    zone = relationship("Zone")
    camera = relationship("Camera")
    detection_links: Mapped[list["IncidentDetection"]] = relationship(back_populates="incident")
    notes: Mapped[list["IncidentNote"]] = relationship(back_populates="incident")
    evidence: Mapped[list["Evidence"]] = relationship(
        back_populates="incident",
        primaryjoin="and_(Incident.id == Evidence.incident_id, "
        "Incident.factory_id == Evidence.factory_id)",
        foreign_keys="[Evidence.incident_id]",
    )


class IncidentDetection(Base):
    __tablename__ = "incident_detections"
    __table_args__ = (Index("ix_incident_detections_detection", "detection_id"),)

    incident_id: Mapped[UUID] = mapped_column(
        ForeignKey("incidents.id", ondelete="RESTRICT"), primary_key=True
    )
    detection_id: Mapped[UUID] = mapped_column(
        ForeignKey("detections.id", ondelete="RESTRICT"), primary_key=True
    )
    linked_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    linked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    incident: Mapped[Incident] = relationship(back_populates="detection_links")
    detection: Mapped[Detection] = relationship(back_populates="incident_links")


class IncidentNote(Base):
    __tablename__ = "incident_notes"
    __table_args__ = (Index("ix_incident_notes_incident_created", "incident_id", "created_at"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    incident_id: Mapped[UUID] = mapped_column(ForeignKey("incidents.id", ondelete="RESTRICT"))
    author_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    content: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    incident: Mapped[Incident] = relationship(back_populates="notes")
