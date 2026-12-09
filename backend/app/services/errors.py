"""Shared domain exception classes for FindIt Detective services."""

from __future__ import annotations


class DomainNotFoundError(LookupError):
    """Raised when a requested resource does not exist."""


class DomainValidationError(ValueError):
    """Raised when business invariants reject a request."""
