"""Health, readiness, overview, FCM registration, and admin endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field

from app.api.deps import get_current_user, get_workflow_service, require_admin
from app.schemas.auth import AuthenticatedUser
from app.schemas.common import HealthResponse, NotificationResponse, ServiceStatusItem
from app.services.workflow import WorkflowService

router = APIRouter(tags=["health"])


class FcmTokenRequest(BaseModel):
    fcm_token: str = Field(min_length=8, max_length=512)


@router.get("/healthz", response_model=HealthResponse)
def healthz(workflow: WorkflowService = Depends(get_workflow_service)) -> HealthResponse:
    """Liveness probe for Cloud Run and local development."""
    raw = workflow.settings.service_status()
    return HealthResponse(
        status="ok",
        app_env=workflow.settings.app_env,
        services={k: ServiceStatusItem(**v) for k, v in raw.items()},
    )


@router.get("/readyz", response_model=HealthResponse)
def readyz(workflow: WorkflowService = Depends(get_workflow_service)) -> HealthResponse:
    """Readiness probe verifying repository connectivity."""
    _ = workflow.repo.count_found_reports()
    raw = workflow.settings.service_status()
    return HealthResponse(
        status="ready",
        app_env=workflow.settings.app_env,
        services={k: ServiceStatusItem(**v) for k, v in raw.items()},
    )


@router.get("/api/overview")
def overview_summary(
    found_report_id: str | None = Query(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
    workflow: WorkflowService = Depends(get_workflow_service),
) -> dict[str, object]:
    """Return user's scoped timeline, notifications, found count, and honest service status."""
    reports, total = workflow.repo.list_reports(owner_uid=user.uid, limit=20)
    claims = workflow.repo.list_claims_for_user(user.uid, limit=20)
    pickups = workflow.list_pickups(user=user)
    notifications = [
        NotificationResponse(**n) for n in workflow.repo.list_notifications(user.uid, limit=20)
    ]

    if user.role.value in {"staff", "admin"}:
        events = workflow.repo.list_events(limit=40)
    else:
        my_case_ids = [r["id"] for r in reports]
        events = workflow.repo.list_events_for_cases(my_case_ids, limit=30)

    attempts_used = 0
    if found_report_id:
        attempts_used = workflow.repo.get_claim_attempts(found_report_id, user.uid)
    elif claims:
        attempts_used = max(
            workflow.repo.get_claim_attempts(c["found_report_id"], user.uid) for c in claims
        )

    return {
        "found_count": workflow.repo.count_found_reports(),
        "my_reports_total": total,
        "claim_attempts_remaining": max(0, workflow.settings.max_claim_attempts - attempts_used),
        "services": workflow.settings.service_status(),
        "events": events,
        "notifications": notifications,
        "claims_count": len(claims),
        "pickups_count": len(pickups),
    }


@router.post("/api/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    workflow: WorkflowService = Depends(get_workflow_service),
) -> dict[str, bool]:
    return {"marked": workflow.repo.mark_notification_read(notification_id, user.uid)}


@router.post("/api/notifications/fcm-token")
def register_fcm_token(
    body: FcmTokenRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    workflow: WorkflowService = Depends(get_workflow_service),
) -> dict[str, object]:
    workflow.repo.set_user_fcm_token(user.uid, body.fcm_token.strip())
    return {"registered": True, "fcm_enabled": workflow.settings.enable_fcm}


@router.post("/api/admin/retention-sweep")
def trigger_retention_sweep(
    admin_user: AuthenticatedUser = Depends(require_admin),
    workflow: WorkflowService = Depends(get_workflow_service),
) -> dict[str, int]:
    purged = workflow.run_retention_sweep(admin_user=admin_user)
    return {"purged_reports": purged}
