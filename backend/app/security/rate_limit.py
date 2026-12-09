"""Rate limiters: local bounded sliding-window (demo) and shared Firestore (production)."""

from __future__ import annotations

import hashlib
import threading
import time
from collections import defaultdict, deque
from typing import Any, Protocol

from app.config import Settings


class RateLimitExceededError(Exception):
    """Raised when a caller exceeds a configured sliding-window limit."""

    def __init__(self, retry_after_seconds: int) -> None:
        self.retry_after_seconds = max(1, retry_after_seconds)
        super().__init__(f"Rate limit exceeded. Try again in {self.retry_after_seconds}s.")


class RateLimiter(Protocol):
    def check_and_record(
        self, bucket: str, subject: str, *, limit: int, window_seconds: int
    ) -> None: ...


class SlidingWindowRateLimiter:
    """Thread-safe bounded in-memory sliding-window rate limiter for local demo mode."""

    def __init__(self, max_buckets: int = 2000) -> None:
        self._lock = threading.Lock()
        self._max_buckets = max_buckets
        self._events: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    def check_and_record(
        self, bucket: str, subject: str, *, limit: int, window_seconds: int
    ) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        key = (bucket, subject)
        with self._lock:
            if key not in self._events and len(self._events) >= self._max_buckets:
                stale_keys = [
                    k for k, dq in self._events.items() if not dq or dq[-1] <= cutoff
                ]
                for sk in stale_keys:
                    del self._events[sk]
                if len(self._events) >= self._max_buckets:
                    oldest_key = next(iter(self._events))
                    del self._events[oldest_key]

            q = self._events[key]
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= limit:
                retry_after = int(max(1.0, window_seconds - (now - q[0])))
                raise RateLimitExceededError(retry_after)
            q.append(now)

    def reset(self) -> None:
        with self._lock:
            self._events.clear()


class FirestoreRateLimiter:
    """Multi-instance-safe transactional sliding-window rate limiter backed by Cloud Firestore."""

    def __init__(self, project_id: str, database: str = "(default)") -> None:
        from google.cloud import firestore

        self._firestore = firestore
        self._db = firestore.Client(project=project_id, database=database)

    @staticmethod
    def _doc_id(bucket: str, subject: str) -> str:
        digest = hashlib.sha256(f"{bucket}:{subject}".encode()).hexdigest()[:32]
        return f"{bucket}__{digest}"

    def check_and_record(
        self, bucket: str, subject: str, *, limit: int, window_seconds: int
    ) -> None:
        ref = self._db.collection("rate_limits").document(self._doc_id(bucket, subject))
        transaction = self._db.transaction()

        @self._firestore.transactional
        def _txn(tx: Any) -> int | None:
            now = time.time()
            cutoff = now - window_seconds
            snap = ref.get(transaction=tx)
            data = snap.to_dict() if snap.exists else {}
            raw_timestamps = (data or {}).get("timestamps", [])
            recent = sorted(float(t) for t in raw_timestamps if float(t) > cutoff)
            if len(recent) >= limit:
                return int(max(1.0, window_seconds - (now - recent[0])))
            recent.append(now)
            tx.set(ref, {"bucket": bucket, "timestamps": recent, "updated_at": now})
            return None

        retry_after = _txn(transaction)
        if retry_after is not None:
            raise RateLimitExceededError(retry_after)


def build_rate_limiter(settings: Settings) -> RateLimiter:
    """Use shared Firestore rate limiter in production; in-memory only in demo mode."""
    if settings.app_env == "production":
        return FirestoreRateLimiter(
            project_id=settings.gcp_project_id,
            database=settings.firestore_database,
        )
    return SlidingWindowRateLimiter()
