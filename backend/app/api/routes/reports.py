"""Report submission, attribute confirmation, pagination, and private media routes."""

from __future__ import annotations

import logging

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from pydantic import ValidationError

from app.api.deps import get_current_user, get_workflow_service
from app.domain.media import MediaValidationError
from app.schemas.auth import AuthenticatedUser
from app.schemas.common import CampusArea, ItemCategory, LocationPrecision, ReportType, Role
from app.schemas.reports import (
    ReportAttributesUpdateRequest,
    ReportCreateRequest,
    ReportListResponse,
    ReportOwnerView,
)
from app.security.auth import PermissionDeniedError
from app.security.rate_limit import RateLimitExceededError
from app.services.workflow import DomainNotFoundError, DomainValidationError, WorkflowService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/reports", tags=["reports"])


@router.post("", response_model=ReportOwnerView, status_code=status.HTTP_201_CREATED)
async def create_report(
    report_type: ReportType = Form(...),
    category: ItemCategory = Form(...),
    description: str = Form(...),
    hours_ago: float = Form(24.0),
    area: CampusArea = Form(...),
    location_precision: LocationPrecision = Form(LocationPrecision.AREA_ONLY),
    exact_location_note: str = Form(""),
    verification_question_1: str = Form(""),
    verification_answer_1: str = Form(""),
    verification_question_2: str = Form(""),
    verification_answer_2: str = Form(""),
    photo: UploadFile | None = File(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
    workflow: WorkflowService = Depends(get_workflow_service),
) -> ReportOwnerView:
    """Submit a Lost or Found report with optional validated image upload."""
    try:
        payload = ReportCreateRequest(
            report_type=report_type,
            category=category,
            description=description,
            hours_ago=hours_ago,
            area=area,
            location_precision=location_precision,
            exact_location_note=exact_location_note,
            verification_question_1=verification_question_1,
            verification_answer_1=verification_answer_1,
            verification_question_2=verification_question_2,
            verification_answer_2=verification_answer_2,
        )
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=exc.errors()[0]["msg"] if exc.errors() else "Invalid report input.",
        ) from exc

    photo_bytes: bytes | None = None
    photo_mime: str | None = None
    if photo is not None and photo.filename:
        photo_bytes = await photo.read(workflow.settings.max_upload_bytes + 1)
        photo_mime = photo.content_type

    try:
        return await workflow.submit_report(
            user=user,
            payload=payload,
            photo_bytes=photo_bytes,
            photo_mime=photo_mime,
        )
    except RateLimitExceededError as exc:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)) from exc
    except (MediaValidationError, DomainValidationError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("", response_model=ReportListResponse)
def list_my_reports(
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    user: AuthenticatedUser = Depends(get_current_user),
    workflow: WorkflowService = Depends(get_workflow_service),
) -> ReportListResponse:
    """List paginated reports authorized for the current user (staff sees all, student sees own)."""
    owner_filter = None if user.role in {Role.STAFF, Role.ADMIN} else user.uid
    rows, total = workflow.repo.list_reports(owner_uid=owner_filter, limit=limit, offset=offset)
    items = [workflow.to_owner_view(r, viewer=user) for r in rows]
    return ReportListResponse(items=items, total=total, limit=limit, offset=offset)


@router.patch("/{report_id}/attributes", response_model=ReportOwnerView)
def update_attributes(
    report_id: str,
    body: ReportAttributesUpdateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    workflow: WorkflowService = Depends(get_workflow_service),
) -> ReportOwnerView:
    """Allow report owner to confirm or correct extracted attributes before matching."""
    try:
        return workflow.update_extracted_attributes(user=user, report_id=report_id, payload=body)
    except DomainNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.get("/{report_id}/photo")
def get_report_photo(
    report_id: str,
    thumbnail: bool = Query(default=True),
    user: AuthenticatedUser = Depends(get_current_user),
    workflow: WorkflowService = Depends(get_workflow_service),
) -> Response:
    """Serve sanitized photo bytes only to report owner or authorized staff."""
    try:
        data, mime = workflow.get_authorized_photo_bytes(
            user=user,
            report_id=report_id,
            thumbnail=thumbnail,
        )
        return Response(content=data, media_type=mime)
    except DomainNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.get("/{report_id}/photo-url")
def get_report_photo_signed_url(
    report_id: str,
    thumbnail: bool = Query(default=True),
    user: AuthenticatedUser = Depends(get_current_user),
    workflow: WorkflowService = Depends(get_workflow_service),
) -> dict[str, object]:
    """Return a short-lived signed GCS read URL for authorized viewers when GCS is active."""
    try:
        signed_url = workflow.get_authorized_photo_signed_url(
            user=user,
            report_id=report_id,
            thumbnail=thumbnail,
        )
    except DomainNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionDeniedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except Exception as exc:
        logger.warning("Signed photo URL unavailable for report=%s (%s)", report_id, type(exc).__name__)
        signed_url = None
    return {
        "report_id": report_id,
        "signed_url": signed_url,
        "ttl_seconds": workflow.settings.signed_url_ttl_seconds if signed_url else None,
        "fallback_endpoint": f"/api/reports/{report_id}/photo?thumbnail={'true' if thumbnail else 'false'}",
    }
