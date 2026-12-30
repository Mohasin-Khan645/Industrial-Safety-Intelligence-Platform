from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.user import User


class Factory(Base):
    __tablename__ = "factories"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'inactive', 'archived')", name="status"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(String(500))
    address: Mapped[str | None] = mapped_column(String(300))
    city: Mapped[str | None] = mapped_column(String(100))
    country: Mapped[str | None] = mapped_column(String(100))
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")
    status: Mapped[str] = mapped_column(String(16), default="active")
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    updated_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    buildings: Mapped[list["Building"]] = relationship(back_populates="factory")
    memberships: Mapped[list["FactoryMembership"]] = relationship(back_populates="factory")


class Building(Base):
    __tablename__ = "buildings"
    __table_args__ = (
        UniqueConstraint("factory_id", "code"),
        CheckConstraint("status IN ('active', 'inactive', 'archived')", name="status"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    factory_id: Mapped[UUID] = mapped_column(
        ForeignKey("factories.id", ondelete="RESTRICT"), index=True
    )
    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(16), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    factory: Mapped[Factory] = relationship(back_populates="buildings")
    floors: Mapped[list["Floor"]] = relationship(back_populates="building")


class Floor(Base):
    __tablename__ = "floors"
    __table_args__ = (
        UniqueConstraint("building_id", "code"),
        CheckConstraint("status IN ('active', 'inactive', 'archived')", name="status"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    building_id: Mapped[UUID] = mapped_column(
        ForeignKey("buildings.id", ondelete="RESTRICT"), index=True
    )
    code: Mapped[str] = mapped_column(String(24))
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(16), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    building: Mapped[Building] = relationship(back_populates="floors")
    zones: Mapped[list["Zone"]] = relationship(back_populates="floor")


class Zone(Base):
    __tablename__ = "zones"
    __table_args__ = (
        UniqueConstraint("floor_id", "code"),
        CheckConstraint("status IN ('active', 'inactive', 'archived')", name="status"),
        CheckConstraint(
            "zone_type IN ('production', 'assembly', 'warehouse', 'packaging', 'maintenance', 'loading', 'restricted', 'other')",
            name="zone_type",
        ),
        CheckConstraint(
            "risk IS NULL OR risk IN ('low', 'medium', 'high', 'critical')", name="risk"
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    floor_id: Mapped[UUID] = mapped_column(ForeignKey("floors.id", ondelete="RESTRICT"), index=True)
    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(String(500))
    zone_type: Mapped[str] = mapped_column(String(20), default="other")
    risk: Mapped[str | None] = mapped_column(String(12))
    status: Mapped[str] = mapped_column(String(16), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    floor: Mapped[Floor] = relationship(back_populates="zones")


class FactoryMembership(Base):
    __tablename__ = "factory_memberships"
    __table_args__ = (
        UniqueConstraint("user_id", "factory_id"),
        CheckConstraint("status IN ('active', 'inactive')", name="status"),
        Index("ix_factory_memberships_factory_status", "factory_id", "status"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    factory_id: Mapped[UUID] = mapped_column(ForeignKey("factories.id", ondelete="RESTRICT"))
    status: Mapped[str] = mapped_column(String(16), default="active")
    assigned_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    factory: Mapped[Factory] = relationship(back_populates="memberships")
    user: Mapped["User"] = relationship(foreign_keys=[user_id])
    assigned_by_user: Mapped["User"] = relationship(foreign_keys=[assigned_by])
