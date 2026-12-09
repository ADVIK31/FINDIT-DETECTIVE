"""Report creation, attribute extraction, and projection schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import (
    CampusArea,
    CaseState,
    ItemCategory,
    LocationPrecision,
    ReportType,
)


class ExtractedAttributes(BaseModel):
    category: str = ""
    color: str = ""
    color_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    material_or_brand: str = ""
    distinctive_feature: str = ""
    source: str = "demo_adapter"
    model_latency_ms: float = 0.0
    low_confidence: bool = False
    warning: str | None = None


class ReportCreateRequest(BaseModel):
    report_type: ReportType
    category: ItemCategory
    description: str = Field(min_length=12, max_length=600)
    hours_ago: float = Field(default=24.0, ge=0.5, le=720.0)
    area: CampusArea
    location_precision: LocationPrecision = LocationPrecision.AREA_ONLY
    exact_location_note: str = Field(default="", max_length=160)
    verification_question_1: str = Field(
        default="",
        max_length=160,
        description="Optional private ownership check question for Found reports.",
    )
    verification_answer_1: str = Field(
        default="",
        max_length=120,
        description="Protected expected answer stored server-side only.",
    )
    verification_question_2: str = Field(default="", max_length=160)
    verification_answer_2: str = Field(default="", max_length=120)


class ReportAttributesUpdateRequest(BaseModel):
    color: str = Field(default="", max_length=30)
    material_or_brand: str = Field(default="", max_length=40)
    distinctive_feature: str = Field(default="", max_length=80)


class ReportPublicView(BaseModel):
    """Minimum safe projection returned to non-owning users / match cards."""

    id: str
    report_type: ReportType
    category: ItemCategory
    area: CampusArea
    hours_ago: float
    has_photo: bool
    state: CaseState
    created_at: datetime
    # Notice: no owner_uid, no email, no exact_location_note, no full photo URL, no verification answers


class ReportOwnerView(ReportPublicView):
    """Projection returned to the report owner or staff."""

    owner_uid: str
    sanitized_description: str
    location_precision: LocationPrecision
    extracted_attributes: ExtractedAttributes
    photo_redacted_available: bool = False
    exact_location_note: str | None = None
    verification_questions: list[str] = Field(default_factory=list)
    updated_at: datetime


class ReportListResponse(BaseModel):
    items: list[ReportOwnerView]
    total: int
    limit: int
    offset: int
