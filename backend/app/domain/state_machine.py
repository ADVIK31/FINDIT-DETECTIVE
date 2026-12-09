"""Explicit case and pickup state machine with server-enforced transitions."""

from __future__ import annotations

from app.schemas.common import CaseState


class InvalidStateTransitionError(ValueError):
    """Raised when an operation attempts an illegal state transition."""

    def __init__(self, current: CaseState, target: CaseState) -> None:
        self.current = current
        self.target = target
        super().__init__(f"Illegal state transition: {current.value} -> {target.value}")


ALLOWED_CASE_TRANSITIONS: dict[CaseState, frozenset[CaseState]] = {
    CaseState.REPORTED: frozenset(
        {
            CaseState.POSSIBLE_MATCH,
            CaseState.CLAIM_REVIEW,
            CaseState.CANCELLED,
            CaseState.EXPIRED,
        }
    ),
    CaseState.POSSIBLE_MATCH: frozenset(
        {
            CaseState.POSSIBLE_MATCH,
            CaseState.CLAIM_REVIEW,
            CaseState.CANCELLED,
            CaseState.EXPIRED,
        }
    ),
    CaseState.CLAIM_REVIEW: frozenset(
        {
            CaseState.PICKUP_ARRANGED,
            CaseState.DISPUTED,
            CaseState.REJECTED,
            CaseState.CANCELLED,
        }
    ),
    CaseState.DISPUTED: frozenset(
        {
            CaseState.CLAIM_REVIEW,
            CaseState.PICKUP_ARRANGED,
            CaseState.REJECTED,
            CaseState.CANCELLED,
        }
    ),
    CaseState.PICKUP_ARRANGED: frozenset(
        {
            CaseState.REPORTED,
            CaseState.RETURNED,
            CaseState.EXPIRED,
            CaseState.CANCELLED,
            CaseState.DISPUTED,
            CaseState.POSSIBLE_MATCH,
        }
    ),
    CaseState.RETURNED: frozenset(),
    CaseState.REJECTED: frozenset(),
    CaseState.EXPIRED: frozenset(),
    CaseState.CANCELLED: frozenset(),
}

TERMINAL_STATES: frozenset[CaseState] = frozenset(
    {
        CaseState.RETURNED,
        CaseState.REJECTED,
        CaseState.EXPIRED,
        CaseState.CANCELLED,
    }
)


def can_transition(current: CaseState, target: CaseState) -> bool:
    """Return True if transitioning from current to target is permitted."""
    return target in ALLOWED_CASE_TRANSITIONS.get(current, frozenset())


def assert_transition(current: CaseState, target: CaseState) -> CaseState:
    """Validate transition and return target state, or raise InvalidStateTransitionError."""
    if not can_transition(current, target):
        raise InvalidStateTransitionError(current, target)
    return target
