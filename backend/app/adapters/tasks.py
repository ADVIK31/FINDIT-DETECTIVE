"""Asynchronous task dispatch (Cloud Tasks in production, idempotent local runner in demo)."""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from collections import deque
from collections.abc import Awaitable, Callable
from typing import Any, Protocol

from app.config import Settings

logger = logging.getLogger(__name__)


class TaskDispatcher(Protocol):
    async def enqueue_match_job(self, *, report_id: str, idempotency_key: str) -> bool: ...


class LocalAsyncTaskDispatcher:
    """Idempotent in-process task runner for local demo and tests."""

    def __init__(self, max_keys: int = 5000) -> None:
        self._lock = threading.Lock()
        self._max_keys = max_keys
        self._key_order: deque[str] = deque()
        self._processed_keys: set[str] = set()
        self._handler: Callable[[str, str], Awaitable[Any]] | None = None

    def register_handler(self, handler: Callable[[str, str], Awaitable[Any]]) -> None:
        self._handler = handler

    def mark_if_new(self, idempotency_key: str) -> bool:
        with self._lock:
            if idempotency_key in self._processed_keys:
                return False
            if len(self._processed_keys) >= self._max_keys and self._key_order:
                oldest = self._key_order.popleft()
                self._processed_keys.discard(oldest)
            self._processed_keys.add(idempotency_key)
            self._key_order.append(idempotency_key)
            return True

    async def enqueue_match_job(self, *, report_id: str, idempotency_key: str) -> bool:
        if not self.mark_if_new(idempotency_key):
            logger.info("Skipping duplicate local task key=%s", idempotency_key)
            return False
        if self._handler is not None:
            await self._handler(report_id, idempotency_key)
        return True


class CloudTasksDispatcher:
    """Google Cloud Tasks HTTP target dispatcher with OIDC token and idempotent task names."""

    def __init__(self, settings: Settings, client: Any = None) -> None:
        self._settings = settings
        self._client = client

    async def enqueue_match_job(self, *, report_id: str, idempotency_key: str) -> bool:
        from google.cloud import tasks_v2

        client = self._client or tasks_v2.CloudTasksClient()
        parent = client.queue_path(
            self._settings.gcp_project_id,
            self._settings.gcp_region,
            self._settings.cloud_tasks_queue,
        )
        safe_id = "".join(c if c.isalnum() or c in "-_" else "-" for c in idempotency_key)[:100]
        task_name = f"{parent}/tasks/{safe_id}"
        payload = json.dumps({"report_id": report_id, "idempotency_key": idempotency_key}).encode()

        http_request: dict[str, Any] = {
            "http_method": tasks_v2.HttpMethod.POST,
            "url": self._settings.cloud_tasks_handler_url,
            "headers": {"Content-Type": "application/json"},
            "body": payload,
        }
        if self._settings.cloud_tasks_invoker_sa:
            http_request["oidc_token"] = {
                "service_account_email": self._settings.cloud_tasks_invoker_sa,
                "audience": self._settings.cloud_tasks_handler_url,
            }

        task: dict[str, Any] = {"name": task_name, "http_request": http_request}
        try:
            await asyncio.to_thread(client.create_task, request={"parent": parent, "task": task})
            return True
        except Exception as exc:
            # AlreadyExists indicates idempotent deduplication by Cloud Tasks
            if "AlreadyExists" in type(exc).__name__ or "409" in str(exc):
                return False
            raise


def build_task_dispatcher(settings: Settings) -> TaskDispatcher:
    if settings.use_cloud_tasks:
        if not (settings.gcp_project_id and settings.cloud_tasks_handler_url):
            raise RuntimeError(
                "USE_CLOUD_TASKS=true requires GCP_PROJECT_ID and CLOUD_TASKS_HANDLER_URL."
            )
        return CloudTasksDispatcher(settings)
    return LocalAsyncTaskDispatcher()
