"""Pickup token issuance, dual confirmation, redemption, and cancellation schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import CampusArea, CaseState, ItemCategory


class PickupStatusResponse(BaseModel):
    id: str
    claim_id: str
    lost_report_id: str
    found_report_id: str
    found_category: ItemCategory
    found_area: CampusArea
    exact_location_note: str | None = None
    state: CaseState
    pickup_token: str | None = Field(
        default=None,
        description="Single-use token shown only to authorized claimant while active.",
    )
    qr_payload: str | None = None
    expires_at: datetime
    claimant_confirmed: bool
    staff_confirmed: bool
    redeemed: bool
    created_at: datetime


class PickupConfirmRequest(BaseModel):
    confirmed_in_hand: bool = True


class PickupRedeemRequest(BaseModel):
    token: str = Field(min_length=8, max_length=128)


class PickupRedeemResponse(BaseModel):
    pickup_id: str
    redeemed: bool
    state: CaseState
    message: str
