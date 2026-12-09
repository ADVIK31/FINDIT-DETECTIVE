"""Notification delivery adapter (in-app always on; FCM optional and truthfully reported)."""

from __future__ import annotations

import logging
import re
import threading
import warnings
from collections import deque
from datetime import UTC, datetime
from typing import Any

from app.config import Settings
from app.security.sanitize import sanitize_public_description

logger = logging.getLogger(__name__)
_PICKUP_TOKEN_RE = re.compile(r"\bFD-[A-Za-z0-9_-]{8,}\b")


def sanitize_notification_text(raw: str, *, max_len: int) -> str:
    """Scrub PII and pickup tokens before storing or pushing any notification."""
    cleaned, _ = sanitize_public_description(raw)
    scrubbed = _PICKUP_TOKEN_RE.sub("[redacted-token]", cleaned)
    return scrubbed[:max_len]


class NotificationService:
    """Coordinates privacy-safe notifications with bounded idempotent deduplication."""

    def __init__(self, settings: Settings, max_dedupe: int = 5000) -> None:
        self._settings = settings
        self._lock = threading.Lock()
        self._dedupe_order: deque[str] = deque()
        self._dedupe_keys: set[str] = set()
        self._max_dedupe = max_dedupe

    def should_send(self, dedupe_key: str) -> bool:
        with self._lock:
            if dedupe_key in self._dedupe_keys:
                return False
            if len(self._dedupe_keys) >= self._max_dedupe and self._dedupe_order:
                oldest = self._dedupe_order.popleft()
                self._dedupe_keys.discard(oldest)
            self._dedupe_keys.add(dedupe_key)
            self._dedupe_order.append(dedupe_key)
            return True

    def create_notification_payload(
        self,
        *,
        notif_id: str,
        user_id: str,
        title: str,
        body: str,
        case_id: str | None = None,
    ) -> dict[str, Any]:
        # Never disclose exact location, pickup tokens, PII, or private answers in notification bodies.
        return {
            "id": notif_id,
            "user_id": user_id,
            "title": sanitize_notification_text(title, max_len=80),
            "body": sanitize_notification_text(body, max_len=200),
            "case_id": case_id,
            "read": False,
            "created_at": datetime.now(UTC),
        }

    def send_push_if_enabled(self, *, fcm_token: str | None, title: str, body: str) -> bool:
        if not (self._settings.enable_fcm and self._settings.firebase_project_id and fcm_token):
            return False
        try:
            from firebase_admin import messaging

            safe_title = sanitize_notification_text(title, max_len=80)
            safe_body = sanitize_notification_text(body, max_len=200)
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", DeprecationWarning)
                msg = messaging.Message(
                    notification=messaging.Notification(title=safe_title, body=safe_body),
                    token=fcm_token,
                )
            messaging.send(msg)
            return True
        except Exception as exc:
            logger.warning("FCM push failed gracefully: %s", type(exc).__name__)
            return False
