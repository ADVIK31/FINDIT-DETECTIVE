"""Claim verification and staff review schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import CampusArea, CaseState, ItemCategory


class ClaimSubmitRequest(BaseModel):
    lost_report_id: str = Field(min_length=2, max_length=64)
    found_report_id: str = Field(min_length=2, max_length=64)
    answers: list[str] = Field(min_length=1, max_length=3)


class ClaimPublicResponse(BaseModel):
    """Safe claim summary returned to claimant; never exposes expected answers."""

    id: str
    lost_report_id: str
    found_report_id: str
    claimant_uid: str
    found_category: ItemCategory
    found_area: CampusArea
    state: CaseState
    attempts_used: int
    attempts_remaining: int
    verification_band: str
    created_at: datetime
    updated_at: datetime


class StaffClaimSummary(ClaimPublicResponse):
    """Staff review projection; shows match count, consistency band & item details, never expected secrets."""

    matched_answer_count: int
    total_questions: int
    similarity_score: int
    lost_description: str = ""
    found_description: str = ""
    lost_has_photo: bool = False
    found_has_photo: bool = False
    lost_color: str = ""
    found_color: str = ""
    staff_note: str | None = None
    reviewed_by_uid: str | None = None


class StaffDecisionRequest(BaseModel):
    decision: str = Field(pattern="^(approve|dispute|reject)$")
    note: str = Field(default="", max_length=300)
    reveal_exact_location: bool = False
