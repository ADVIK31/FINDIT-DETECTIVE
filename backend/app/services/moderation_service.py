"""Abuse moderation, authorized media access, and retention sweep services."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from app.adapters.storage import MediaStorage
from app.config import Settings
from app.repositories.base import Repository
from app.schemas.auth import AuthenticatedUser
from app.schemas.common import Role
from app.schemas.matches import AbuseReportResponse
from app.security.auth import PermissionDeniedError
from app.security.rate_limit import RateLimiter
from app.services.errors import DomainNotFoundError

logger = logging.getLogger(__name__)


class ModerationWorkflow:
    """Manages abuse reports, authorized photo reads, and retention cleanup."""

    def __init__(
        self,
        *,
        settings: Settings,
        repo: Repository,
        storage: MediaStorage,
        rate_limiter: RateLimiter,
        record_event: Callable[..., Any],
    ) -> None:
        self._settings = settings
        self._repo = repo
        self._storage = storage
        self._rate_limiter = rate_limiter
        self._record_event = record_event

    def file_abuse_report(
        self,
        *,
        user: AuthenticatedUser,
        target_type: str,
        target_id: str,
        reason: str,
    ) -> AbuseReportResponse:
        self._rate_limiter.check_and_record(
            "abuse_report",
            user.uid,
            limit=5,
            window_seconds=600,
        )
        if target_type in {"report", "match"} and self._repo.get_report(target_id) is None:
            raise DomainNotFoundError("Target report does not exist.")
        if target_type == "pickup":
            pickup = self._repo.get_pickup(target_id)
            if pickup is None:
                raise DomainNotFoundError("Target pickup does not exist.")
            if pickup["claimant_uid"] != user.uid and user.role not in {Role.STAFF, Role.ADMIN}:
                raise PermissionDeniedError("Not authorized to flag this pickup.")

        abuse_id = f"AB-{uuid.uuid4().hex[:6].upper()}"
        abuse = {
            "id": abuse_id,
            "target_type": target_type,
            "target_id": target_id,
            "reason": reason.strip(),
            "reporter_uid": user.uid,
            "status": "open",
            "created_at": datetime.now(UTC),
        }
        self._repo.create_abuse_report(abuse)
        self._record_event(
            case_id=abuse_id,
            event_type="abuse_reported",
            message=f"Abuse report {abuse_id} submitted for {target_type} {target_id}.",
            actor_role=user.role,
        )
        return AbuseReportResponse(**abuse)

    def resolve_abuse_report(
        self,
        *,
        staff_user: AuthenticatedUser,
        abuse_id: str,
        status_value: str,
    ) -> AbuseReportResponse:
        if staff_user.role not in {Role.STAFF, Role.ADMIN}:
            raise PermissionDeniedError("Staff or admin role required.")
        updated = self._repo.resolve_abuse_report(abuse_id, status_value, staff_user.uid)
        if updated is None:
            raise DomainNotFoundError("Abuse report not found.")
        self._record_event(
            case_id=abuse_id,
            event_type="abuse_resolved",
            message=f"Staff marked abuse report {abuse_id} as {status_value}.",
            actor_role=staff_user.role,
        )
        return AbuseReportResponse(**updated)

    def _resolve_authorized_photo_key(
        self,
        *,
        user: AuthenticatedUser,
        report_id: str,
        thumbnail: bool,
    ) -> tuple[dict[str, Any], str]:
        rec = self._repo.get_report(report_id)
        if rec is None:
            raise DomainNotFoundError("Report not found.")
        is_staff = user.role in {Role.STAFF, Role.ADMIN}
        is_owner = rec["owner_uid"] == user.uid
        if not (is_staff or is_owner):
            raise PermissionDeniedError("Photos are private before authorized approval.")
        key = rec.get("photo_thumb_key") if thumbnail else rec.get("photo_object_key")
        if not key:
            raise DomainNotFoundError("Photo not found.")
        return rec, str(key)

    def get_authorized_photo_signed_url(
        self,
        *,
        user: AuthenticatedUser,
        report_id: str,
        thumbnail: bool = True,
    ) -> str | None:
        _, key = self._resolve_authorized_photo_key(
            user=user, report_id=report_id, thumbnail=thumbnail
        )
        return self._storage.get_signed_read_url(key, self._settings.signed_url_ttl_seconds)

    def get_authorized_photo_bytes(
        self,
        *,
        user: AuthenticatedUser,
        report_id: str,
        thumbnail: bool = True,
    ) -> tuple[bytes, str]:
        rec, key = self._resolve_authorized_photo_key(
            user=user, report_id=report_id, thumbnail=thumbnail
        )
        data = self._storage.get_bytes(key)
        if data is None:
            raise DomainNotFoundError("Photo bytes unavailable.")
        mime = "image/webp" if thumbnail else str(rec.get("photo_mime_type") or "image/jpeg")
        return data, mime

    def run_retention_sweep(self, *, admin_user: AuthenticatedUser) -> int:
        if admin_user.role != Role.ADMIN:
            raise PermissionDeniedError("Admin role required for retention cleanup.")
        cutoff = datetime.now(UTC) - timedelta(days=self._settings.retention_days)
        purged, media_keys = self._repo.purge_expired_reports(cutoff)
        for key in media_keys:
            try:
                self._storage.delete_object(key)
            except Exception as exc:
                logger.warning("Failed deleting expired media key=%s: %s", key, type(exc).__name__)
        self._record_event(
            case_id="SYSTEM",
            event_type="retention_sweep",
            message=(
                f"Retention sweep purged {purged} closed report(s) and {len(media_keys)} "
                f"media object(s) older than {self._settings.retention_days} days."
            ),
            actor_role=admin_user.role,
        )
        return purged
