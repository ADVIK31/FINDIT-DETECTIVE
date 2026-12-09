"""Match candidate, scoring signal, dismissal, and abuse report schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import CampusArea, ItemCategory


class MatchSignalBreakdown(BaseModel):
    category: float
    description: float
    time: float
    location: float
    visual: float | None = None


class MatchCandidateResponse(BaseModel):
    id: str
    lost_report_id: str
    found_report_id: str
    found_category: ItemCategory
    found_area: CampusArea
    found_hours_ago: float
    found_has_photo: bool
    score: int = Field(ge=0, le=100)
    reasons: list[str]
    signals: MatchSignalBreakdown
    weights_used: dict[str, float]
    verification_questions: list[str]
    dismissed: bool = False
    is_lead_only: bool = True
    privacy_lock_notice: str = (
        "Finder contact, full-resolution photo, exact location, and private answers "
        "remain locked until staff approve a claim."
    )


class MatchListResponse(BaseModel):
    lost_report_id: str
    searched_pool_size: int
    bounded_candidate_count: int
    search_latency_ms: float
    candidates: list[MatchCandidateResponse]


class AbuseReportRequest(BaseModel):
    target_type: str = Field(pattern="^(report|match|pickup)$")
    target_id: str = Field(min_length=2, max_length=64)
    reason: str = Field(min_length=8, max_length=300)


class AbuseReportResponse(BaseModel):
    id: str
    target_type: str
    target_id: str
    reason: str
    reporter_uid: str
    status: str
    created_at: datetime
