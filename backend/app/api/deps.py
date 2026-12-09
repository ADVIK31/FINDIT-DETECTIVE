"""FastAPI dependencies for authentication, authorization, and service access."""

from __future__ import annotations

from fastapi import Depends, Header, HTTPException, Request, status

from app.schemas.auth import AuthenticatedUser
from app.schemas.common import Role
from app.security.auth import AuthError, PermissionDeniedError, verify_bearer_token
from app.services.workflow import WorkflowService


def get_workflow_service(request: Request) -> WorkflowService:
    """Retrieve the configured WorkflowService from FastAPI app state."""
    return request.app.state.workflow  # type: ignore[no-any-return]


def get_current_user(
    authorization: str | None = Header(default=None),
    workflow: WorkflowService = Depends(get_workflow_service),
) -> AuthenticatedUser:
    """Authenticate caller from Authorization: Bearer <token> header."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Provide a Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = authorization.split(" ", 1)[1].strip()
    try:
        return verify_bearer_token(
            token,
            workflow.settings,
            role_lookup=lambda uid: (
                r.value if (r := workflow.repo.get_user_role(uid)) is not None else None
            ),
        )
    except AuthError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except PermissionDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


def require_staff(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
    """Ensure caller holds staff or admin role."""
    if user.role not in {Role.STAFF, Role.ADMIN}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Staff or administrator role required.",
        )
    return user


def require_admin(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
    """Ensure caller holds admin role."""
    if user.role != Role.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator role required.",
        )
    return user
