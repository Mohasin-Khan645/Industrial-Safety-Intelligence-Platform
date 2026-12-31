from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (
        CheckConstraint(
            "(detection_id IS NOT NULL AND incident_id IS NULL) OR "
            "(detection_id IS NULL AND incident_id IS NOT NULL)",
            name="exactly_one_source",
        ),
        CheckConstraint("severity IN ('low', 'medium', 'high', 'critical')", name="severity"),
        CheckConstraint("priority IN ('low', 'normal', 'high', 'urgent')", name="priority"),
        CheckConstraint(
            "status IN ('open', 'acknowledged', 'escalated', 'resolved', 'closed')",
            name="status",
        ),
        CheckConstraint(
            "(acknowledged_at IS NULL) = (acknowledged_by IS NULL)",
            name="acknowledgement_actor_timestamp",
        ),
        CheckConstraint(
            "(escalated_at IS NULL) = (escalated_by IS NULL)",
            name="escalation_actor_timestamp",
        ),
        CheckConstraint(
            "status != 'acknowledged' OR "
            "(acknowledged_at IS NOT NULL AND acknowledged_by IS NOT NULL)",
            name="acknowledged_lifecycle_details",
        ),
        CheckConstraint(
            "status != 'escalated' OR (escalated_at IS NOT NULL AND escalated_by IS NOT NULL)",
            name="escalated_lifecycle_details",
        ),
        CheckConstraint(
            "(resolved_at IS NULL) = (resolved_by IS NULL)",
            name="resolution_actor_timestamp",
        ),
        CheckConstraint(
            "(closed_at IS NULL) = (closed_by IS NULL)",
            name="closure_actor_timestamp",
        ),
        CheckConstraint(
            "status NOT IN ('resolved', 'closed') OR "
            "(resolved_at IS NOT NULL AND COALESCE(length(trim(resolution_description)), 0) > 0)",
            name="resolution_details",
        ),
        CheckConstraint("(status = 'closed') = (closed_at IS NOT NULL)", name="closure_timestamp"),
        UniqueConstraint("id", "factory_id", name="uq_alerts_id_factory_id"),
        Index(
            "uq_alerts_detection_id",
            "detection_id",
            unique=True,
            postgresql_where=text("detection_id IS NOT NULL"),
        ),
        Index(
            "uq_alerts_incident_id",
            "incident_id",
            unique=True,
            postgresql_where=text("incident_id IS NOT NULL"),
        ),
        Index("ix_alerts_factory_status_created", "factory_id", "status", "created_at"),
        Index("ix_alerts_factory_severity_created", "factory_id", "severity", "created_at"),
        Index("ix_alerts_factory_priority_created", "factory_id", "priority", "created_at"),
        Index("ix_alerts_zone_id", "zone_id"),
        Index("ix_alerts_assigned_user_id", "assigned_user_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    factory_id: Mapped[UUID] = mapped_column(
        ForeignKey("factories.id", ondelete="RESTRICT"), nullable=False
    )
    zone_id: Mapped[UUID | None] = mapped_column(ForeignKey("zones.id", ondelete="RESTRICT"))
    detection_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("detections.id", ondelete="RESTRICT")
    )
    incident_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("incidents.id", ondelete="RESTRICT")
    )
    category: Mapped[str] = mapped_column(String(80), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(String(12), nullable=False)
    priority: Mapped[str] = mapped_column(String(12), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open")
    assigned_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    acknowledged_by: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )
    escalated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    escalated_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    resolution_description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    factory = relationship("Factory")
    zone = relationship("Zone")
    detection = relationship("Detection")
    incident = relationship("Incident")
    assigned_user = relationship("User", foreign_keys=[assigned_user_id])
    acknowledged_actor = relationship("User", foreign_keys=[acknowledged_by])
    escalated_actor = relationship("User", foreign_keys=[escalated_by])
    resolved_actor = relationship("User", foreign_keys=[resolved_by])
    closed_actor = relationship("User", foreign_keys=[closed_by])
    notifications: Mapped[list["Notification"]] = relationship(back_populates="alert")


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        ForeignKeyConstraint(
            ["alert_id", "factory_id"],
            ["alerts.id", "alerts.factory_id"],
            name="fk_notifications_alert_factory_alerts",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("recipient_user_id", "event_id", name="uq_notifications_recipient_event"),
        Index(
            "ix_notifications_recipient_read_created",
            "recipient_user_id",
            "read_at",
            "created_at",
        ),
        Index("ix_notifications_alert_id", "alert_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    recipient_user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    factory_id: Mapped[UUID] = mapped_column(
        ForeignKey("factories.id", ondelete="RESTRICT"), nullable=False
    )
    alert_id: Mapped[UUID] = mapped_column(nullable=False)
    event_id: Mapped[UUID] = mapped_column(nullable=False)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    message: Mapped[str] = mapped_column(String(500), nullable=False)
    metadata_json: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    recipient = relationship("User", foreign_keys=[recipient_user_id])
    factory = relationship("Factory", overlaps="notifications")
    alert: Mapped[Alert] = relationship(back_populates="notifications", foreign_keys=[alert_id])


class UserNotificationPreference(Base):
    __tablename__ = "user_notification_preferences"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "factory_id", name="uq_user_notification_preferences_user_factory"
        ),
        CheckConstraint(
            "minimum_severity IN ('low', 'medium', 'high', 'critical')",
            name="minimum_severity",
        ),
        Index("ix_user_notification_preferences_factory_id", "factory_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    factory_id: Mapped[UUID] = mapped_column(ForeignKey("factories.id", ondelete="RESTRICT"))
    in_app_enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true"), nullable=False
    )
    minimum_severity: Mapped[str] = mapped_column(
        String(12), default="low", server_default=text("'low'"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    user = relationship("User")
    factory = relationship("Factory")
