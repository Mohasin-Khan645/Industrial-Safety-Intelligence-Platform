from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Camera(Base):
    __tablename__ = "cameras"
    __table_args__ = (
        CheckConstraint(
            "camera_type IN ('fixed', 'dome', 'bullet', 'ptz', 'thermal', 'other')",
            name="camera_type",
        ),
        CheckConstraint(
            "connection_protocol IS NULL OR connection_protocol IN ('rtsp', 'onvif', 'http_snapshot', 'custom')",
            name="connection_protocol",
        ),
        CheckConstraint(
            "operational_status IN ('active', 'inactive', 'maintenance', 'archived')",
            name="operational_status",
        ),
        CheckConstraint(
            "connectivity_status IN ('online', 'offline', 'unknown')", name="connectivity_status"
        ),
        Index("ix_cameras_factory_status", "factory_id", "operational_status"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(String(500))
    camera_type: Mapped[str] = mapped_column(String(16), default="fixed")
    manufacturer: Mapped[str | None] = mapped_column(String(120))
    model_name: Mapped[str | None] = mapped_column(String(120))
    serial_number: Mapped[str | None] = mapped_column(String(120))
    factory_id: Mapped[UUID] = mapped_column(
        ForeignKey("factories.id", ondelete="RESTRICT"), index=True
    )
    building_id: Mapped[UUID] = mapped_column(
        ForeignKey("buildings.id", ondelete="RESTRICT"), index=True
    )
    floor_id: Mapped[UUID] = mapped_column(ForeignKey("floors.id", ondelete="RESTRICT"), index=True)
    zone_id: Mapped[UUID] = mapped_column(ForeignKey("zones.id", ondelete="RESTRICT"), index=True)
    connection_protocol: Mapped[str | None] = mapped_column(String(16))
    operational_status: Mapped[str] = mapped_column(String(16), default="active")
    connectivity_status: Mapped[str] = mapped_column(String(16), default="unknown")
    enabled: Mapped[bool] = mapped_column(default=True)
    installed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_connectivity_check_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    connectivity_diagnostic_code: Mapped[str | None] = mapped_column(String(64))
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    updated_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    factory = relationship("Factory")
    building = relationship("Building")
    floor = relationship("Floor")
    zone = relationship("Zone")
    connection: Mapped["CameraConnection | None"] = relationship(
        back_populates="camera", uselist=False
    )


class CameraConnection(Base):
    __tablename__ = "camera_connections"
    __table_args__ = (
        CheckConstraint(
            "protocol IN ('rtsp', 'onvif', 'http_snapshot', 'custom')", name="protocol"
        ),
        CheckConstraint("port IS NULL OR (port >= 1 AND port <= 65535)", name="port_range"),
        CheckConstraint("timeout_seconds BETWEEN 1 AND 60", name="timeout_range"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    camera_id: Mapped[UUID] = mapped_column(
        ForeignKey("cameras.id", ondelete="RESTRICT"), unique=True
    )
    protocol: Mapped[str] = mapped_column(String(16))
    hostname: Mapped[str] = mapped_column(String(253))
    port: Mapped[int | None] = mapped_column(Integer)
    stream_path: Mapped[str | None] = mapped_column(String(500))
    source_ref: Mapped[str | None] = mapped_column(String(200))
    auth_config_ref: Mapped[str | None] = mapped_column(String(200))
    credential_ciphertext: Mapped[str | None] = mapped_column(Text)
    timeout_seconds: Mapped[int] = mapped_column(Integer, default=5)
    metadata_json: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    camera: Mapped[Camera] = relationship(back_populates="connection")

    @property
    def credential_configured(self) -> bool:
        return bool(self.credential_ciphertext)
