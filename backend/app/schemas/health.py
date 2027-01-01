"""Public health and service metadata, with no configuration dump."""

from typing import Literal

from pydantic import BaseModel


class ServiceInfo(BaseModel):
    name: str
    version: str


class Liveness(BaseModel):
    status: Literal["alive"] = "alive"


class DependencyStatus(BaseModel):
    postgresql: Literal["not_checked", "not_configured", "healthy", "unavailable"]
    object_storage: Literal["not_checked", "not_configured", "healthy", "unavailable"] = (
        "not_configured"
    )
    yolo: Literal["not_configured"] = "not_configured"


class Readiness(BaseModel):
    status: Literal["ready", "not_ready"]
    application: Literal["ready", "not_ready"]
    dependencies: DependencyStatus
