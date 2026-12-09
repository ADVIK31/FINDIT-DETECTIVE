"""Private media storage adapter (local memory for demo, Google Cloud Storage for production)."""

from __future__ import annotations

import logging
import os
import threading
from datetime import timedelta
from typing import Any, Protocol

from app.config import Settings

logger = logging.getLogger(__name__)


class MediaStorage(Protocol):
    def put_object(self, key: str, data: bytes, content_type: str) -> None: ...
    def get_bytes(self, key: str) -> bytes | None: ...
    def delete_object(self, key: str) -> None: ...
    def get_signed_read_url(self, key: str, ttl_seconds: int) -> str | None: ...
    def get_signed_upload_url(self, key: str, content_type: str, ttl_seconds: int) -> str | None: ...


def clamp_signed_ttl(ttl_seconds: int) -> int:
    """Enforce bounded short-lived signed URL lifetimes (60s to 900s)."""
    return max(60, min(900, int(ttl_seconds)))


class LocalMemoryMediaStorage:
    """In-memory private media store for local demo & automated tests."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._objects: dict[str, tuple[bytes, str]] = {}

    def put_object(self, key: str, data: bytes, content_type: str) -> None:
        with self._lock:
            self._objects[key] = (data, content_type)

    def get_bytes(self, key: str) -> bytes | None:
        with self._lock:
            item = self._objects.get(key)
            return item[0] if item else None

    def get_content_type(self, key: str) -> str | None:
        with self._lock:
            item = self._objects.get(key)
            return item[1] if item else None

    def delete_object(self, key: str) -> None:
        with self._lock:
            self._objects.pop(key, None)

    def get_signed_read_url(self, key: str, ttl_seconds: int) -> str | None:
        _ = key, ttl_seconds
        return None

    def get_signed_upload_url(self, key: str, content_type: str, ttl_seconds: int) -> str | None:
        _ = key, content_type, ttl_seconds
        return None


class GCSMediaStorage:
    """Private Google Cloud Storage adapter generating short-lived V4 signed URLs."""

    def __init__(self, bucket_name: str, project_id: str, client: Any = None) -> None:
        if client is not None:
            self._client = client
        else:
            from google.cloud import storage  # type: ignore[attr-defined]

            emu = os.getenv("STORAGE_EMULATOR_HOST") or os.getenv("FIREBASE_STORAGE_EMULATOR_HOST")
            if emu:
                if not emu.startswith("http"):
                    os.environ["STORAGE_EMULATOR_HOST"] = f"http://{emu}"
                from google.auth.credentials import AnonymousCredentials

                self._client = storage.Client(
                    project=project_id,
                    credentials=AnonymousCredentials(),  # type: ignore[no-untyped-call]
                )
            else:
                self._client = storage.Client(project=project_id)
        self._bucket = self._client.bucket(bucket_name)

    def put_object(self, key: str, data: bytes, content_type: str) -> None:
        blob = self._bucket.blob(key)
        blob.upload_from_string(data, content_type=content_type)

    def get_bytes(self, key: str) -> bytes | None:
        blob = self._bucket.blob(key)
        if not blob.exists():
            return None
        return bytes(blob.download_as_bytes())

    def delete_object(self, key: str) -> None:
        blob = self._bucket.blob(key)
        if blob.exists():
            blob.delete()

    def _signing_kwargs(self) -> dict[str, Any]:
        """Support Cloud Run Workload Identity ADC via IAM Credentials signBlob."""
        creds = getattr(self._client, "_credentials", None)
        sa_email = getattr(creds, "service_account_email", None)
        if creds is not None and sa_email and not hasattr(creds, "sign_bytes"):
            try:
                from google.auth.transport.requests import Request

                creds.refresh(Request())
                return {
                    "service_account_email": sa_email,
                    "access_token": creds.token,
                }
            except Exception as exc:
                logger.warning("Unable to refresh Workload Identity signing token (%s)", type(exc).__name__)
                return {}
        return {}

    def get_signed_read_url(self, key: str, ttl_seconds: int) -> str | None:
        ttl = clamp_signed_ttl(ttl_seconds)
        blob = self._bucket.blob(key)
        return str(
            blob.generate_signed_url(
                version="v4",
                expiration=timedelta(seconds=ttl),
                method="GET",
                **self._signing_kwargs(),
            )
        )

    def get_signed_upload_url(self, key: str, content_type: str, ttl_seconds: int) -> str | None:
        ttl = clamp_signed_ttl(ttl_seconds)
        blob = self._bucket.blob(key)
        return str(
            blob.generate_signed_url(
                version="v4",
                expiration=timedelta(seconds=ttl),
                method="PUT",
                content_type=content_type,
                **self._signing_kwargs(),
            )
        )


def build_media_storage(settings: Settings) -> MediaStorage:
    if settings.app_env == "production":
        if not settings.gcs_bucket_name or not settings.gcp_project_id:
            raise RuntimeError("Production storage requires GCS_BUCKET_NAME and GCP_PROJECT_ID.")
        return GCSMediaStorage(settings.gcs_bucket_name, settings.gcp_project_id)
    return LocalMemoryMediaStorage()
