"""Authentication endpoints (Firebase verification in prod, demo sessions in demo mode)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.api.deps import get_current_user, get_workflow_service
from app.schemas.auth import AuthenticatedUser, DemoLoginRequest, SessionResponse
from app.security.auth import (
    AuthError,
    PermissionDeniedError,
    authenticate_demo_account,
    issue_demo_token,
)
from app.security.rate_limit import RateLimitExceededError
from app.services.workflow import WorkflowService

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/demo-login", response_model=SessionResponse)
def demo_login(
    body: DemoLoginRequest,
    request: Request,
    workflow: WorkflowService = Depends(get_workflow_service),
) -> SessionResponse:
    """Issue a signed demo session token ONLY when APP_ENV=demo."""
    if workflow.settings.app_env != "demo":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo login is disabled in production. Use Firebase Authentication.",
        )
    client_ip = request.client.host if request.client else "unknown"
    try:
        workflow.rate_limiter.check_and_record(
            "demo_login", client_ip, limit=30, window_seconds=300
        )
        user = authenticate_demo_account(body.email, body.password, body.persona)
    except RateLimitExceededError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc
    except AuthError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    except PermissionDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    token = issue_demo_token(user, workflow.settings.demo_auth_secret)
    return SessionResponse(access_token=token, user=user, app_env=workflow.settings.app_env)


@router.get("/me", response_model=AuthenticatedUser)
def get_me(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
    """Return the authenticated user's server-verified identity and role."""
    return user
