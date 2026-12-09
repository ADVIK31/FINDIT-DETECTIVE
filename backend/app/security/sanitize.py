"""Input sanitization, PII redaction, and prompt-injection defense helpers."""

from __future__ import annotations

import re

_LONG_DIGITS = re.compile(r"\b\d{6,}\b")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?:\+?\d[\s.-]?){7,14}\d")
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def sanitize_public_description(raw: str) -> tuple[str, bool]:
    """Strip control characters and redact long numbers, emails, and phone-like strings.

    Returns (sanitized_text, was_redacted).
    """
    cleaned = _CONTROL_CHARS.sub("", raw).strip()
    redacted = _EMAIL_RE.sub("[redacted-email]", cleaned)
    redacted = _LONG_DIGITS.sub("[redacted-number]", redacted)
    redacted = _PHONE_RE.sub("[redacted-contact]", redacted)
    return redacted, redacted != cleaned


def sanitize_for_model_prompt(raw: str, max_len: int = 400) -> str:
    """Prepare untrusted user text for bounded attribute extraction prompts.

    Removes control characters, redacts PII, and truncates length.
    """
    redacted, _ = sanitize_public_description(raw)
    single_line = " ".join(redacted.split())
    return single_line[:max_len]
