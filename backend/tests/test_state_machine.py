"""Unit tests for the FindIt Detective case state machine."""

from __future__ import annotations

import pytest

from app.domain.state_machine import (
    TERMINAL_STATES,
    InvalidStateTransitionError,
    assert_transition,
    can_transition,
)
from app.schemas.common import CaseState


def test_happy_path_transitions() -> None:
    assert assert_transition(CaseState.REPORTED, CaseState.POSSIBLE_MATCH) == CaseState.POSSIBLE_MATCH
    assert assert_transition(CaseState.POSSIBLE_MATCH, CaseState.CLAIM_REVIEW) == CaseState.CLAIM_REVIEW
    assert assert_transition(CaseState.CLAIM_REVIEW, CaseState.PICKUP_ARRANGED) == CaseState.PICKUP_ARRANGED
    assert assert_transition(CaseState.PICKUP_ARRANGED, CaseState.RETURNED) == CaseState.RETURNED


def test_cannot_skip_claim_review_to_returned() -> None:
    assert not can_transition(CaseState.REPORTED, CaseState.RETURNED)
    assert not can_transition(CaseState.POSSIBLE_MATCH, CaseState.PICKUP_ARRANGED)
    with pytest.raises(InvalidStateTransitionError):
        assert_transition(CaseState.POSSIBLE_MATCH, CaseState.RETURNED)


def test_terminal_states_disallow_outbound_transitions() -> None:
    for term in TERMINAL_STATES:
        for target in CaseState:
            assert not can_transition(term, target)
            with pytest.raises(InvalidStateTransitionError):
                assert_transition(term, target)


def test_disputed_and_cancelled_branches() -> None:
    assert can_transition(CaseState.CLAIM_REVIEW, CaseState.DISPUTED)
    assert can_transition(CaseState.CLAIM_REVIEW, CaseState.REJECTED)
    assert can_transition(CaseState.DISPUTED, CaseState.PICKUP_ARRANGED)
    assert can_transition(CaseState.PICKUP_ARRANGED, CaseState.CANCELLED)
    assert can_transition(CaseState.PICKUP_ARRANGED, CaseState.EXPIRED)
