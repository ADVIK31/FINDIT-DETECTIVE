"""Internal Cloud Tasks worker endpoint with OIDC verification and idempotency protection."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field

from app.adapters.tasks import LocalAsyncTaskDispatcher
from app.api.deps import get_workflow_service
from app.logging_utils import job_id_var
from app.schemas.common import Role
from app.security.auth import AuthError, PermissionDeniedError, verify_bearer_token, verify_google_oidc_token
from app.services.workflow import WorkflowService

router = APIRouter(prefix="/api/internal/tasks", tags=["internal-tasks"])


class MatchTaskPayload(BaseModel):
    report_id: str = Field(min_length=2, max_length=64)
    idempotency_key: str = Field(min_length=4, max_length=128)


@router.post("/process")
async def process_task(
    body: MatchTaskPayload,
    authorization: str | None = Header(default=None),
    workflow: WorkflowService = Depends(get_workflow_service),
) -> dict[str, object]:
    """Handle idempotent async matching jobs triggered by Cloud Tasks (OIDC) or authorized staff."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Bearer token required for internal task handler.",
        )
    raw_token = authorization.split(" ", 1)[1].strip()

    if workflow.settings.app_env == "production":
        try:
            verify_google_oidc_token(
                raw_token,
                audience=workflow.settings.cloud_tasks_handler_url,
                expected_service_account=workflow.settings.cloud_tasks_invoker_sa,
            )
        except AuthError as exc:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
        except PermissionDeniedError as exc:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    else:
        try:
            caller = verify_bearer_token(raw_token, workflow.settings)
        except AuthError as exc:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
        if caller.role not in {Role.STAFF, Role.ADMIN}:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only staff/admin demo callers can trigger internal task handler in demo mode.",
            )

    token = job_id_var.set(body.idempotency_key)
    try:
        if isinstance(workflow.tasks, LocalAsyncTaskDispatcher):
            is_new = workflow.tasks.mark_if_new(body.idempotency_key)
            if not is_new:
                return {"status": "duplicate_skipped", "idempotency_key": body.idempotency_key}
        res = await workflow.process_match_job(body.report_id, body.idempotency_key)
        return {
            "status": "processed",
            "report_id": body.report_id,
            "candidates": len(res.candidates) if res else 0,
        }
    finally:
        job_id_var.reset(token)
