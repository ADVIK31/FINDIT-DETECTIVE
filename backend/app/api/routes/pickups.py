"""Pickup coordination, dual confirmation, atomic token redemption, and cancellation routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_current_user, get_workflow_service, require_staff
from app.domain.state_machine import InvalidStateTransitionError
from app.repositories.base import PickupRedeemError
from app.schemas.auth import AuthenticatedUser
from app.schemas.common import CaseState
from app.schemas.pickups import (
    PickupConfirmRequest,
    PickupRedeemRequest,
    PickupRedeemResponse,
    PickupStatusResponse,
)
from app.security.auth import PermissionDeniedError
from app.services.workflow import DomainNotFoundError, DomainValidationError, WorkflowService

router = APIRouter(prefix="/api/pickups", tags=["pickups"])


@router.get("", response_model=list[PickupStatusResponse])
def list_pickups(
    user: AuthenticatedUser = Depends(get_current_user),
    workflow: WorkflowService = Depends(get_workflow_service),
) -> list[PickupStatusResponse]:
    """List authorized pickups for the current user or staff desk."""
    return workflow.list_pickups(user=user)


@router.post("/{pickup_id}/confirm", response_model=PickupStatusResponse)
def confirm_pickup(
    pickup_id: str,
    body: PickupConfirmRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    workflow: WorkflowService = Depends(get_workflow_service),
) -> PickupStatusResponse:
    """Confirm claimant or staff handoff readiness; closes case when both sides confirm."""
    if not body.confirmed_in_hand:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Confirm the checkbox before submitting handoff readiness.",
        )
    try:
        return workflow.confirm_pickup_side(user=user, pickup_id=pickup_id)
    except DomainNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except DomainValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except PickupRedeemError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.reason) from exc


@router.post("/{pickup_id}/redeem", response_model=PickupRedeemResponse)
def redeem_pickup_token(
    pickup_id: str,
    body: PickupRedeemRequest,
    staff_user: AuthenticatedUser = Depends(require_staff),
    workflow: WorkflowService = Depends(get_workflow_service),
) -> PickupRedeemResponse:
    """Atomically verify and retire a single-use pickup token presented at the campus desk."""
    try:
        redeemed = workflow.redeem_pickup_with_token(
            staff_user=staff_user,
            pickup_id=pickup_id,
            raw_token=body.token,
        )
        return PickupRedeemResponse(
            pickup_id=pickup_id,
            redeemed=True,
            state=CaseState(redeemed["state"]),
            message="Pickup token verified and retired. Item marked Returned.",
        )
    except PickupRedeemError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.reason) from exc
    except PermissionDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.post("/{pickup_id}/cancel", response_model=PickupStatusResponse)
def cancel_pickup(
    pickup_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    workflow: WorkflowService = Depends(get_workflow_service),
) -> PickupStatusResponse:
    """Cancel an active pickup and invalidate its token."""
    try:
        return workflow.cancel_pickup(user=user, pickup_id=pickup_id)
    except DomainNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except (DomainValidationError, InvalidStateTransitionError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
