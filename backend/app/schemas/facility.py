from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Code = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, to_upper=True, min_length=1, max_length=32, pattern=r"^[A-Z0-9_-]+$"
    ),
]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class Write(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FactoryCreate(Write):
    code: Code
    name: Name
    description: str | None = Field(default=None, max_length=500)
    address: str | None = Field(default=None, max_length=300)
    city: str | None = Field(default=None, max_length=100)
    country: str | None = Field(default=None, max_length=100)
    timezone: str = Field(default="UTC", max_length=64)


class FactoryUpdate(Write):
    name: Name | None = None
    description: str | None = Field(default=None, max_length=500)
    address: str | None = Field(default=None, max_length=300)
    city: str | None = Field(default=None, max_length=100)
    country: str | None = Field(default=None, max_length=100)
    timezone: str | None = Field(default=None, max_length=64)


class ChildCreate(Write):
    code: Code
    name: Name
    description: str | None = Field(default=None, max_length=500)


class ChildUpdate(Write):
    code: Code | None = None
    name: Name | None = None
    description: str | None = Field(default=None, max_length=500)
    status: Literal["active", "inactive"] | None = None


class ZoneCreate(ChildCreate):
    zone_type: Literal[
        "production",
        "assembly",
        "warehouse",
        "packaging",
        "maintenance",
        "loading",
        "restricted",
        "other",
    ] = "other"
    risk: Literal["low", "medium", "high", "critical"] | None = None


class ZoneUpdate(Write):
    code: Code | None = None
    name: Name | None = None
    description: str | None = Field(default=None, max_length=500)
    zone_type: (
        Literal[
            "production",
            "assembly",
            "warehouse",
            "packaging",
            "maintenance",
            "loading",
            "restricted",
            "other",
        ]
        | None
    ) = None
    risk: Literal["low", "medium", "high", "critical"] | None = None
    status: Literal["active", "inactive"] | None = None


class MemberCreate(Write):
    user_id: UUID


class MemberUpdate(Write):
    status: Literal["active", "inactive"]


class Item(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class FactoryOut(Item):
    id: UUID
    code: str
    name: str
    description: str | None
    address: str | None
    city: str | None
    country: str | None
    timezone: str
    status: str
    created_at: datetime
    updated_at: datetime


class BuildingOut(Item):
    id: UUID
    factory_id: UUID
    code: str
    name: str
    description: str | None
    status: str
    created_at: datetime
    updated_at: datetime


class FloorOut(Item):
    id: UUID
    building_id: UUID
    code: str
    name: str
    description: str | None
    status: str
    created_at: datetime
    updated_at: datetime


class ZoneOut(Item):
    id: UUID
    floor_id: UUID
    code: str
    name: str
    description: str | None
    zone_type: str
    risk: str | None
    status: str
    created_at: datetime
    updated_at: datetime


class MemberOut(Item):
    id: UUID
    user_id: UUID
    factory_id: UUID
    status: str
    assigned_by: UUID
    created_at: datetime
    updated_at: datetime


class Page(BaseModel):
    items: list[dict]
    total: int
    limit: int
    offset: int
