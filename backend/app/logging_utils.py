"""Structured JSON logging with request/job correlation and secret redaction."""

from __future__ import annotations

import json
import logging
import re
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")
job_id_var: ContextVar[str] = ContextVar("job_id", default="-")

_REDACT_PATTERNS = [
    re.compile(r"(Bearer\s+)[A-Za-z0-9._-]+", re.IGNORECASE),
    re.compile(r"(FD-[A-Za-z0-9_-]{6,})"),
]


def redact_sensitive(text: str) -> str:
    """Redact bearer tokens and pickup tokens from log strings."""
    out = text
    for pattern in _REDACT_PATTERNS:
        out = pattern.sub(r"\1[REDACTED]" if pattern.groups > 1 else "[REDACTED]", out)
    return out


class JsonFormatter(logging.Formatter):
    """Emit Cloud Logging friendly structured JSON lines."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "severity": record.levelname,
            "logger": record.name,
            "message": redact_sensitive(record.getMessage()),
            "request_id": request_id_var.get(),
            "job_id": job_id_var.get(),
        }
        extra = getattr(record, "extra_fields", None)
        if isinstance(extra, dict):
            for k, v in extra.items():
                if k.lower() in {"token", "secret", "password", "expected_answer", "answer"}:
                    payload[k] = "[REDACTED]"
                else:
                    payload[k] = v
        if record.exc_info:
            payload["exception"] = redact_sensitive(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    """Configure root logger with structured JSON output."""
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root.handlers = [handler]
