import asyncio
import base64
from dataclasses import dataclass
from typing import Protocol


class EvidenceStorageError(Exception):
    """A storage operation failed without exposing provider details."""


class EvidenceObjectMissing(EvidenceStorageError):
    """The presigned upload has not produced an object."""


@dataclass(frozen=True)
class ObjectMetadata:
    size_bytes: int
    sha256_base64: str
    mime_type: str


class EvidenceStorage(Protocol):
    provider_name: str

    async def upload_url(
        self, object_key: str, mime_type: str, size_bytes: int, sha256_hex: str
    ) -> str: ...

    async def inspect(self, object_key: str) -> ObjectMetadata: ...

    async def download_url(self, object_key: str) -> str: ...

    async def check(self) -> bool: ...


def detect_mime_type(header: bytes) -> str | None:
    if header.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if header.startswith(b"RIFF") and header[8:12] == b"WEBP":
        return "image/webp"
    if header.startswith(b"%PDF-"):
        return "application/pdf"
    if len(header) >= 12 and header[4:8] == b"ftyp":
        return "video/mp4"
    return None


class S3EvidenceStorage:
    provider_name = "s3"

    def __init__(self, settings):
        import boto3
        from botocore.config import Config

        self.bucket = settings.evidence_s3_bucket
        self.upload_expiration = settings.evidence_upload_url_expiration
        self.download_expiration = settings.evidence_download_url_expiration
        self.client = boto3.client(
            "s3",
            region_name=settings.evidence_s3_region,
            endpoint_url=(
                str(settings.evidence_s3_endpoint_url)
                if settings.evidence_s3_endpoint_url
                else None
            ),
            aws_access_key_id=(
                settings.evidence_s3_access_key_id.get_secret_value()
                if settings.evidence_s3_access_key_id
                else None
            ),
            aws_secret_access_key=(
                settings.evidence_s3_secret_access_key.get_secret_value()
                if settings.evidence_s3_secret_access_key
                else None
            ),
            config=Config(
                connect_timeout=3,
                read_timeout=10,
                retries={"max_attempts": 2, "mode": "standard"},
                s3={"addressing_style": "path"} if settings.evidence_s3_endpoint_url else {},
            ),
        )

    async def _run(self, operation, **arguments):
        try:
            return await asyncio.to_thread(operation, **arguments)
        except EvidenceStorageError:
            raise
        except Exception:  # noqa: BLE001 - provider errors can expose secrets and endpoint details
            raise EvidenceStorageError("Private object storage request failed.") from None

    async def upload_url(
        self, object_key: str, mime_type: str, size_bytes: int, sha256_hex: str
    ) -> str:
        checksum = base64.b64encode(bytes.fromhex(sha256_hex)).decode("ascii")

        def create_url():
            return self.client.generate_presigned_url(
                "put_object",
                Params={
                    "Bucket": self.bucket,
                    "Key": object_key,
                    "ContentType": mime_type,
                    "ContentLength": size_bytes,
                    "ChecksumSHA256": checksum,
                },
                ExpiresIn=self.upload_expiration,
                HttpMethod="PUT",
            )

        return await self._run(create_url)

    async def inspect(self, object_key: str) -> ObjectMetadata:
        def inspect_object():
            try:
                head = self.client.head_object(
                    Bucket=self.bucket,
                    Key=object_key,
                    ChecksumMode="ENABLED",
                )
            except Exception as error:
                code = getattr(error, "response", {}).get("Error", {}).get("Code")
                if code in {"404", "NoSuchKey", "NotFound"}:
                    raise EvidenceObjectMissing(
                        "The upload has not reached object storage."
                    ) from None
                raise

            response = self.client.get_object(
                Bucket=self.bucket,
                Key=object_key,
                Range="bytes=0-31",
            )
            body = response["Body"]
            try:
                header = body.read(32)
            finally:
                body.close()
            return ObjectMetadata(
                size_bytes=int(head["ContentLength"]),
                sha256_base64=head.get("ChecksumSHA256", ""),
                mime_type=detect_mime_type(header) or "",
            )

        return await self._run(inspect_object)

    async def download_url(self, object_key: str) -> str:
        return await self._run(
            self.client.generate_presigned_url,
            ClientMethod="get_object",
            Params={"Bucket": self.bucket, "Key": object_key},
            ExpiresIn=self.download_expiration,
            HttpMethod="GET",
        )

    async def check(self) -> bool:
        def check_bucket():
            block = self.client.get_public_access_block(Bucket=self.bucket)
            settings = block["PublicAccessBlockConfiguration"]
            if not all(
                settings.get(name) is True
                for name in (
                    "BlockPublicAcls",
                    "IgnorePublicAcls",
                    "BlockPublicPolicy",
                    "RestrictPublicBuckets",
                )
            ):
                return False
            policy = self.client.get_bucket_policy_status(Bucket=self.bucket)
            return not policy["PolicyStatus"]["IsPublic"]

        return await self._run(check_bucket)
