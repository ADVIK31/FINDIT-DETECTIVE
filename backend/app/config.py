"""Application configuration and honest runtime capability checks."""

from __future__ import annotations

import importlib.util
import os
from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def has_google_genai_sdk() -> bool:
    """Return True if the unified Google Gen AI SDK (`google-genai`) is importable."""
    return importlib.util.find_spec("google.genai") is not None


def has_google_adc() -> bool:
    """Return True if Application Default Credentials resolve for Google Cloud."""
    creds_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
    if creds_path and os.path.isfile(creds_path):
        return True
    if os.getenv("K_SERVICE"):
        return True
    appdata = os.getenv("APPDATA", "")
    well_known = [
        os.path.join(appdata, "gcloud", "application_default_credentials.json") if appdata else "",
        os.path.expanduser("~/.config/gcloud/application_default_credentials.json"),
    ]
    if any(p and os.path.isfile(p) for p in well_known):
        return True
    try:
        import google.auth

        creds, _ = google.auth.default()
        return creds is not None
    except Exception:
        return False


def _emulators_active() -> bool:
    return bool(os.getenv("FIRESTORE_EMULATOR_HOST") and os.getenv("FIREBASE_AUTH_EMULATOR_HOST"))


class Settings(BaseSettings):
    """Typed runtime configuration loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: Literal["demo", "production"] = "demo"
    log_level: str = "INFO"
    allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    demo_auth_secret: str = Field(
        default="local-demo-only-signing-key-not-for-production-32b",
        min_length=32,
    )
    pickup_token_hmac_secret: str = Field(
        default="local-demo-only-pickup-hmac-key-not-for-production",
        min_length=32,
    )

    gcp_project_id: str = ""
    gcp_region: str = "us-central1"
    firebase_project_id: str = ""

    gcs_bucket_name: str = ""
    firestore_database: str = "(default)"
    signed_url_ttl_seconds: int = Field(default=300, ge=60, le=900)

    use_vertex_ai: bool = False
    vertex_gemini_model: str = "gemini-2.5-flash"
    vertex_timeout_seconds: float = Field(default=8.0, ge=1.0, le=30.0)

    use_cloud_tasks: bool = False
    cloud_tasks_queue: str = "findit-matching-queue"
    cloud_tasks_handler_url: str = ""
    cloud_tasks_invoker_sa: str = ""

    enable_fcm: bool = False
    retention_days: int = Field(default=90, ge=7, le=365)

    max_upload_bytes: int = 5 * 1024 * 1024
    max_image_dimension: int = 4096
    pickup_ttl_seconds: int = 600
    max_claim_attempts: int = 3

    @field_validator("allowed_origins")
    @classmethod
    def validate_origins(cls, value: str) -> str:
        origins = [o.strip() for o in value.split(",") if o.strip()]
        if not origins:
            raise ValueError("ALLOWED_ORIGINS must contain at least one origin")
        return ",".join(origins)

    @property
    def cors_origins(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    def validate_startup(self, *, require_live_backends: bool = True) -> list[str]:
        """Return startup warnings or raise on invalid production configuration.

        Production mode fails fast instead of silently falling back to demo mode.
        """
        warnings: list[str] = []
        if self.app_env == "production":
            if (
                "local-demo-only" in self.demo_auth_secret
                or "replace-with" in self.demo_auth_secret
            ):
                raise RuntimeError(
                    "Production startup blocked: DEMO_AUTH_SECRET must be overridden"
                )
            if (
                "local-demo-only" in self.pickup_token_hmac_secret
                or "replace-with" in self.pickup_token_hmac_secret
            ):
                raise RuntimeError(
                    "Production startup blocked: PICKUP_TOKEN_HMAC_SECRET must be overridden"
                )
            if not self.firebase_project_id:
                raise RuntimeError("Production startup blocked: FIREBASE_PROJECT_ID is required")
            if not self.gcp_project_id:
                raise RuntimeError("Production startup blocked: GCP_PROJECT_ID is required")
            if not self.gcs_bucket_name:
                raise RuntimeError("Production startup blocked: GCS_BUCKET_NAME is required")
            if require_live_backends and not _emulators_active():
                if not self.use_vertex_ai:
                    raise RuntimeError(
                        "Production startup blocked: USE_VERTEX_AI=true is required "
                        "(deterministic mock extractor is disabled in production)."
                    )
                if not has_google_genai_sdk():
                    raise RuntimeError(
                        "Production startup blocked: google-genai SDK is not installed."
                    )
                if not has_google_adc():
                    raise RuntimeError(
                        "Production startup blocked: Google Application Default Credentials (ADC) "
                        "are missing. Run 'gcloud auth application-default login' locally or attach "
                        "a least-privilege service account on Cloud Run."
                    )
        else:
            if not self.gcp_project_id:
                warnings.append(
                    "Running in demo mode without GCP_PROJECT_ID; using local seeded adapters."
                )
        return warnings

    def service_status(self) -> dict[str, dict[str, str]]:
        """Honest capability status for each Google service (demo vs emulator vs live)."""
        is_prod = self.app_env == "production"
        fs_emu = bool(os.getenv("FIRESTORE_EMULATOR_HOST"))
        auth_emu = bool(os.getenv("FIREBASE_AUTH_EMULATOR_HOST"))
        gcs_emu = bool(os.getenv("STORAGE_EMULATOR_HOST") or os.getenv("FIREBASE_STORAGE_EMULATOR_HOST"))
        vertex_ready = bool(
            self.use_vertex_ai
            and self.gcp_project_id
            and has_google_genai_sdk()
            and has_google_adc()
        )
        tasks_ready = bool(
            self.use_cloud_tasks and self.gcp_project_id and self.cloud_tasks_handler_url
        )

        return {
            "firebase_auth": {
                "label": "Firebase Authentication",
                "mode": (
                    "emulator"
                    if is_prod and auth_emu
                    else ("live" if is_prod and self.firebase_project_id else "demo_adapter")
                ),
                "detail": (
                    f"Firebase Auth Emulator ({os.getenv('FIREBASE_AUTH_EMULATOR_HOST')})"
                    if is_prod and auth_emu
                    else (
                        f"Verifying ID tokens for project {self.firebase_project_id}"
                        if is_prod and self.firebase_project_id
                        else "Demo HMAC session tokens (Firebase Auth not connected)"
                    )
                ),
            },
            "cloud_firestore": {
                "label": "Cloud Firestore",
                "mode": (
                    "emulator"
                    if is_prod and fs_emu
                    else ("live" if is_prod and self.gcp_project_id else "demo_adapter")
                ),
                "detail": (
                    f"Firestore Emulator ({os.getenv('FIRESTORE_EMULATOR_HOST')})"
                    if is_prod and fs_emu
                    else (
                        f"Firestore database {self.firestore_database}"
                        if is_prod and self.gcp_project_id
                        else "In-memory seeded store (Firestore not connected)"
                    )
                ),
            },
            "cloud_storage": {
                "label": "Cloud Storage",
                "mode": (
                    "emulator"
                    if is_prod and gcs_emu
                    else ("live" if is_prod and self.gcs_bucket_name else "demo_adapter")
                ),
                "detail": (
                    f"Storage Emulator ({os.getenv('STORAGE_EMULATOR_HOST') or os.getenv('FIREBASE_STORAGE_EMULATOR_HOST')})"  # noqa: E501
                    if is_prod and gcs_emu
                    else (
                        f"Private bucket {self.gcs_bucket_name} (signed URL TTL {self.signed_url_ttl_seconds}s)"
                        if is_prod and self.gcs_bucket_name
                        else "Local memory media store with EXIF stripping (GCS not connected)"
                    )
                ),
            },
            "vertex_ai_gemini": {
                "label": "Vertex AI Gemini",
                "mode": (
                    "live"
                    if vertex_ready
                    else ("unavailable" if is_prod else "demo_adapter")
                ),
                "detail": (
                    f"Vertex AI {self.vertex_gemini_model} in {self.gcp_region} (project {self.gcp_project_id})"
                    if vertex_ready
                    else (
                        "Vertex AI unavailable (requires USE_VERTEX_AI=true, google-genai SDK, and ADC)"
                        if is_prod
                        else "Deterministic local attribute extractor (Vertex AI not connected)"
                    )
                ),
            },
            "cloud_run": {
                "label": "Cloud Run",
                "mode": "live" if os.getenv("K_SERVICE") else "local_uvicorn",
                "detail": (
                    f"Running on Cloud Run service {os.getenv('K_SERVICE')}"
                    if os.getenv("K_SERVICE")
                    else "Running locally on FastAPI/Uvicorn"
                ),
            },
            "cloud_tasks": {
                "label": "Cloud Tasks",
                "mode": (
                    "live"
                    if tasks_ready
                    else ("unavailable" if is_prod else "demo_adapter")
                ),
                "detail": (
                    f"Queue {self.cloud_tasks_queue}"
                    if tasks_ready
                    else (
                        "Cloud Tasks disabled; using synchronous fallback queue"
                        if is_prod
                        else "Idempotent in-process async task runner (Cloud Tasks not connected)"
                    )
                ),
            },
            "fcm": {
                "label": "Firebase Cloud Messaging",
                "mode": "live" if self.enable_fcm and self.firebase_project_id else "unavailable",
                "detail": (
                    "Push notifications enabled"
                    if self.enable_fcm and self.firebase_project_id
                    else "Push unavailable; in-app notifications active"
                ),
            },
        }


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
