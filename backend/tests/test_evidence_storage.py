import base64
import hashlib

import pytest

from app.services.evidence_storage import (
    EvidenceObjectMissing,
    EvidenceStorageError,
    ObjectMetadata,
    S3EvidenceStorage,
    detect_mime_type,
)


class Body:
    def __init__(self, content: bytes) -> None:
        self.content = content
        self.closed = False

    def read(self, size: int) -> bytes:
        return self.content[:size]

    def close(self) -> None:
        self.closed = True


class S3Client:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, object]]] = []
        self.content = b"\xff\xd8\xffcapture"
        self.checksum = base64.b64encode(hashlib.sha256(self.content).digest()).decode("ascii")
        self.public = False

    def generate_presigned_url(self, ClientMethod: str, **arguments: object) -> str:
        self.calls.append((ClientMethod, arguments))
        return "https://private.example/signed-object"

    def head_object(self, **arguments: object) -> dict[str, object]:
        self.calls.append(("head_object", arguments))
        return {"ContentLength": len(self.content), "ChecksumSHA256": self.checksum}

    def get_object(self, **arguments: object) -> dict[str, object]:
        self.calls.append(("get_object", arguments))
        return {"Body": Body(self.content)}

    def get_public_access_block(self, **arguments: object) -> dict[str, object]:
        self.calls.append(("get_public_access_block", arguments))
        allowed = not self.public
        return {
            "PublicAccessBlockConfiguration": {
                "BlockPublicAcls": allowed,
                "IgnorePublicAcls": allowed,
                "BlockPublicPolicy": allowed,
                "RestrictPublicBuckets": allowed,
            }
        }

    def get_bucket_policy_status(self, **arguments: object) -> dict[str, object]:
        self.calls.append(("get_bucket_policy_status", arguments))
        return {"PolicyStatus": {"IsPublic": self.public}}


@pytest.fixture
def storage() -> S3EvidenceStorage:
    instance = S3EvidenceStorage.__new__(S3EvidenceStorage)
    instance.bucket = "private-evidence"
    instance.upload_expiration = 600
    instance.download_expiration = 300
    instance.client = S3Client()
    return instance


def test_detect_mime_type_uses_file_signatures() -> None:
    assert detect_mime_type(b"\xff\xd8\xffcapture") == "image/jpeg"
    assert detect_mime_type(b"\x89PNG\r\n\x1a\nimage") == "image/png"
    assert detect_mime_type(b"RIFFxxxxWEBPimage") == "image/webp"
    assert detect_mime_type(b"%PDF-1.7 document") == "application/pdf"
    assert detect_mime_type(b"0000ftypisom") == "video/mp4"
    assert detect_mime_type(b"not a supported file") is None


@pytest.mark.anyio
async def test_presigned_upload_binds_private_key_size_type_and_checksum(storage) -> None:
    digest = hashlib.sha256(storage.client.content).hexdigest()
    signed_url = await storage.upload_url(
        "factory-id/random-object",
        "image/jpeg",
        len(storage.client.content),
        digest,
    )
    method, arguments = storage.client.calls[-1]
    assert signed_url == "https://private.example/signed-object"
    assert method == "put_object"
    assert arguments["Params"]["Key"] == "factory-id/random-object"
    assert arguments["Params"]["ContentLength"] == len(storage.client.content)
    assert arguments["Params"]["ContentType"] == "image/jpeg"
    assert arguments["Params"]["ChecksumSHA256"] == storage.client.checksum
    assert arguments["ExpiresIn"] == 600


@pytest.mark.anyio
async def test_object_inspection_returns_checksum_size_and_detected_signature(storage) -> None:
    result = await storage.inspect("private-key")
    assert result == ObjectMetadata(
        size_bytes=len(storage.client.content),
        sha256_base64=storage.client.checksum,
        mime_type="image/jpeg",
    )
    assert storage.client.calls[-2][1]["ChecksumMode"] == "ENABLED"
    assert storage.client.calls[-1][1]["Range"] == "bytes=0-31"


@pytest.mark.anyio
async def test_download_urls_are_short_lived_get_requests(storage) -> None:
    result = await storage.download_url("private-key")
    method, arguments = storage.client.calls[-1]
    assert result == "https://private.example/signed-object"
    assert method == "get_object"
    assert arguments["HttpMethod"] == "GET"
    assert arguments["ExpiresIn"] == 300


@pytest.mark.anyio
async def test_storage_health_requires_block_public_access(storage) -> None:
    assert await storage.check() is True
    storage.client.public = True
    assert await storage.check() is False


@pytest.mark.anyio
async def test_storage_errors_are_sanitized(storage) -> None:
    def fail(**arguments: object) -> None:
        raise RuntimeError("s3-private-secret")

    with pytest.raises(EvidenceStorageError) as failure:
        await storage._run(fail, Key="private-key")
    assert "s3-private-secret" not in str(failure.value)


@pytest.mark.anyio
async def test_missing_object_is_reported_separately(storage) -> None:
    def missing_object(**arguments: object) -> None:
        raise EvidenceObjectMissing()

    with pytest.raises(EvidenceObjectMissing):
        await storage._run(missing_object, Key="private-key")
