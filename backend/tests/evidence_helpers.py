import base64
import hashlib
from uuid import UUID

from app.models import (
    Evidence,
)
from app.schemas.evidence import EvidenceInitiate
from tests.workplace_api import API, AlertApi, create_incident


class FakeEvidenceStorage:
    provider_name = "s3"

    def __init__(self) -> None:
        self.objects: dict[str, tuple[int, str, str]] = {}
        self.inspections = 0

    async def upload_url(
        self, object_key: str, mime_type: str, size_bytes: int, sha256_hex: str
    ) -> str:
        return f"https://private.example.test/upload/{object_key}"

    async def inspect(self, object_key: str):
        from app.services.evidence_storage import EvidenceObjectMissing, ObjectMetadata

        self.inspections += 1
        metadata = self.objects.get(object_key)
        if metadata is None:
            raise EvidenceObjectMissing()
        return ObjectMetadata(*metadata)

    async def download_url(self, object_key: str) -> str:
        return f"https://private.example.test/download/{object_key}"

    async def check(self) -> bool:
        return True


async def create_evidence_upload(
    harness: AlertApi,
    storage: FakeEvidenceStorage,
    *,
    incident_id: UUID | None = None,
    detection_id: UUID | None = None,
    filename: str = "incident.jpg",
) -> tuple[dict, bytes]:
    if incident_id is None and detection_id is None:
        incident_id = UUID((await create_incident(harness))["id"])
    content = b"\xff\xd8\xffa valid integration image"
    data = EvidenceInitiate(
        factory_id=harness.factory_id,
        incident_id=incident_id,
        detection_id=detection_id,
        original_filename=filename,
        content_type="image/jpeg",
        file_size_bytes=len(content),
        sha256_checksum=hashlib.sha256(content).hexdigest(),
        category="incident_photo",
        description="Factory investigation image",
    )
    response = await harness.client.post(
        f"{API}/evidence/uploads", json=data.model_dump(mode="json")
    )
    assert response.status_code == 201, response.text
    result = response.json()
    assert "object_key" not in result["evidence"]
    assert result["required_headers"]["Content-Type"] == "image/jpeg"
    async with harness.app.state.database.sessions() as session:
        record = await session.get(Evidence, UUID(result["evidence"]["id"]))
        assert record is not None
        object_key = record.object_key
        assert object_key.startswith(f"{harness.factory_id}/")
        assert filename not in object_key
    storage.objects[object_key] = (
        len(content),
        base64.b64encode(hashlib.sha256(content).digest()).decode("ascii"),
        "image/jpeg",
    )
    return result, content
