"""Match search, dismissal, and abuse reporting routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.api.deps import get_current_user, get_workflow_service, require_staff
from app.schemas.auth import AuthenticatedUser
from app.schemas.matches import AbuseReportRequest, AbuseReportResponse, MatchListResponse
from app.security.auth import PermissionDeniedError
from app.security.rate_limit import RateLimitExceededError
from app.services.workflow import DomainNotFoundError, DomainValidationError, WorkflowService

router = APIRouter(prefix="/api/matches", tags=["matches"])


class AbuseResolveRequest(BaseModel):
    status: str = Field(pattern="^(resolved|dismissed)$")


@router.get("/{lost_report_id}", response_model=MatchListResponse)
def get_matches(
    lost_report_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    workflow: WorkflowService = Depends(get_workflow_service),
) -> MatchListResponse:
    """Run bounded candidate filtering and return explainable ranked leads."""
    try:
        return workflow.find_matches_for_lost_report(
            report_id=lost_report_id,
            actor_uid=user.uid,
            role=user.role,
        )
    except DomainNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except DomainValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/{lost_report_id}/dismiss/{found_report_id}", status_code=status.HTTP_204_NO_CONTENT)
def dismiss_match(
    lost_report_id: str,
    found_report_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    workflow: WorkflowService = Depends(get_workflow_service),
) -> None:
    """Dismiss a match suggestion as not yours."""
    try:
        workflow.dismiss_match(user=user, lost_report_id=lost_report_id, found_report_id=found_report_id)
    except DomainNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.post("/abuse", response_model=AbuseReportResponse, status_code=status.HTTP_201_CREATED)
def report_abuse(
    body: AbuseReportRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    workflow: WorkflowService = Depends(get_workflow_service),
) -> AbuseReportResponse:
    """Flag a suspicious report, match, or pickup for staff review."""
    try:
        return workflow.file_abuse_report(
            user=user,
            target_type=body.target_type,
            target_id=body.target_id,
            reason=body.reason,
        )
    except RateLimitExceededError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc
    except DomainNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.get("/abuse/queue", response_model=list[AbuseReportResponse])
def list_abuse_queue(
    _staff: AuthenticatedUser = Depends(require_staff),
    workflow: WorkflowService = Depends(get_workflow_service),
) -> list[AbuseReportResponse]:
    return [AbuseReportResponse(**a) for a in workflow.repo.list_abuse_reports()]


@router.post("/abuse/{abuse_id}/resolve", response_model=AbuseReportResponse)
def resolve_abuse(
    abuse_id: str,
    body: AbuseResolveRequest,
    staff_user: AuthenticatedUser = Depends(require_staff),
    workflow: WorkflowService = Depends(get_workflow_service),
) -> AbuseReportResponse:
    try:
        return workflow.resolve_abuse_report(
            staff_user=staff_user,
            abuse_id=abuse_id,
            status_value=body.status,
        )
    except DomainNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
