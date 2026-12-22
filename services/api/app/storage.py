"""S3-compatible object storage for optional screenshot uploads (RustFS locally).

Objects live under `screenshots/` with a bucket lifecycle rule that expires them after
IMAGE_RETENTION_DAYS (7); the daily purge_images job also deletes them explicitly.
"""

from __future__ import annotations

from functools import lru_cache
from typing import TYPE_CHECKING, Any, Protocol

from app.config import Settings, get_settings

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

SCREENSHOT_PREFIX = "screenshots/"
B2B_EXPORT_PREFIX = "b2b-exports/"


class ObjectStore(Protocol):
    def presign_put(self, key: str, content_type: str, expires_in: int) -> str: ...
    def presign_get(self, key: str, expires_in: int) -> str: ...
    def put_bytes(self, key: str, data: bytes, content_type: str) -> None: ...
    def delete(self, key: str) -> None: ...


class S3Store:
    def __init__(self, settings: Settings) -> None:
        import boto3
        from botocore.config import Config

        self.bucket = settings.s3_bucket
        self.retention_days = settings.image_retention_days
        common: dict[str, Any] = {
            "region_name": settings.s3_region,
            "aws_access_key_id": settings.s3_access_key or None,
            "aws_secret_access_key": settings.s3_secret_key or None,
            "config": Config(signature_version="s3v4", s3={"addressing_style": "path"}),
        }
        self.client: S3Client = boto3.client(
            "s3", endpoint_url=settings.s3_endpoint_url or None, **common
        )
        # Presigned URLs must be signed for the host the phone will call.
        self.presign_client: S3Client = boto3.client(
            "s3",
            endpoint_url=settings.s3_public_endpoint_url or settings.s3_endpoint_url or None,
            **common,
        )

    def presign_put(self, key: str, content_type: str, expires_in: int) -> str:
        return self.presign_client.generate_presigned_url(
            "put_object",
            Params={"Bucket": self.bucket, "Key": key, "ContentType": content_type},
            ExpiresIn=expires_in,
        )

    def presign_get(self, key: str, expires_in: int) -> str:
        return self.presign_client.generate_presigned_url(
            "get_object", Params={"Bucket": self.bucket, "Key": key}, ExpiresIn=expires_in
        )

    def put_bytes(self, key: str, data: bytes, content_type: str) -> None:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type)

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def ensure_bucket(self) -> None:
        """Create the bucket with the 7-day lifecycle rule (idempotent). `make storage-init`."""
        existing = {b["Name"] for b in self.client.list_buckets().get("Buckets", [])}
        if self.bucket not in existing:
            self.client.create_bucket(Bucket=self.bucket)
        self.client.put_bucket_lifecycle_configuration(
            Bucket=self.bucket,
            LifecycleConfiguration={
                "Rules": [
                    {
                        "ID": "expire-screenshots",
                        "Filter": {"Prefix": SCREENSHOT_PREFIX},
                        "Status": "Enabled",
                        "Expiration": {"Days": self.retention_days},
                    },
                    {
                        "ID": "expire-b2b-exports",
                        "Filter": {"Prefix": B2B_EXPORT_PREFIX},
                        "Status": "Enabled",
                        "Expiration": {"Days": 7},
                    },
                ]
            },
        )


@lru_cache
def get_store() -> ObjectStore:
    return S3Store(get_settings())


if __name__ == "__main__":
    store = S3Store(get_settings())
    store.ensure_bucket()
    print(f"bucket {store.bucket} ready (expire after {store.retention_days} days)")
