"""Claim submission and staff review routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_current_user, get_workflow_service, require_staff
from app.domain.state_machine import InvalidStateTransitionError
from app.repositories.base import ClaimLockConflictError
from app.schemas.auth import AuthenticatedUser
from app.schemas.claims import (
    ClaimPublicResponse,
    ClaimSubmitRequest,
    StaffClaimSummary,
    StaffDecisionRequest,
)
from app.schemas.pickups import PickupStatusResponse
from app.security.auth import PermissionDeniedError
from app.security.rate_limit import RateLimitExceededError
from app.services.workflow import DomainNotFoundError, DomainValidationError, WorkflowService

router = APIRouter(prefix="/api/claims", tags=["claims"])


@router.post("", response_model=ClaimPublicResponse, status_code=status.HTTP_201_CREATED)
def submit_claim(
    body: ClaimSubmitRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    workflow: WorkflowService = Depends(get_workflow_service),
) -> ClaimPublicResponse:
    """Verify claimant answers server-side and queue claim for staff review."""
    try:
        return workflow.submit_claim(
            user=user,
            lost_report_id=body.lost_report_id,
            found_report_id=body.found_report_id,
            answers=body.answers,
        )
    except RateLimitExceededError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc
    except DomainNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except (DomainValidationError, InvalidStateTransitionError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/mine", response_model=list[ClaimPublicResponse])
def my_claims(
    user: AuthenticatedUser = Depends(get_current_user),
    workflow: WorkflowService = Depends(get_workflow_service),
) -> list[ClaimPublicResponse]:
    docs = workflow.repo.list_claims_for_user(user.uid)
    return [workflow.to_claim_public(d) for d in docs]


@router.get("/staff", response_model=list[StaffClaimSummary])
def staff_queue(
    staff_user: AuthenticatedUser = Depends(require_staff),
    workflow: WorkflowService = Depends(get_workflow_service),
) -> list[StaffClaimSummary]:
    """List all claims awaiting or completed in staff review."""
    return workflow.list_staff_claims(staff_user=staff_user)


@router.post("/{claim_id}/decision")
def decide_claim(
    claim_id: str,
    body: StaffDecisionRequest,
    staff_user: AuthenticatedUser = Depends(require_staff),
    workflow: WorkflowService = Depends(get_workflow_service),
) -> dict[str, ClaimPublicResponse | PickupStatusResponse | None]:
    """Staff-only decision: approve (issues single-use pickup token), dispute, or reject."""
    try:
        claim_resp, pickup_resp = workflow.decide_claim(
            staff_user=staff_user,
            claim_id=claim_id,
            decision=body.decision,
            note=body.note,
            reveal_exact_location=body.reveal_exact_location,
        )
        return {"claim": claim_resp, "pickup": pickup_resp}
    except DomainNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except (InvalidStateTransitionError, ClaimLockConflictError) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
