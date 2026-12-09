"""Common domain enums, constants, and status schemas."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class Role(StrEnum):
    STUDENT = "student"
    STAFF = "staff"
    ADMIN = "admin"


class ReportType(StrEnum):
    LOST = "Lost"
    FOUND = "Found"


class ItemCategory(StrEnum):
    WALLET = "Wallet"
    BACKPACK = "Backpack"
    KEYS = "Keys"
    PHONE = "Phone"
    ID_CARD = "ID card"
    LAPTOP = "Laptop"
    WATER_BOTTLE = "Water bottle"
    UMBRELLA = "Umbrella"
    OTHER = "Other"


class CampusArea(StrEnum):
    LIBRARY = "Library"
    MAIN_BLOCK = "Main block"
    CANTEEN = "Canteen"
    HOSTEL_COURT = "Hostel court"
    SPORTS_GROUND = "Sports ground"
    SCIENCE_BLOCK = "Science block"
    ADMIN_BUILDING = "Admin building"


class LocationPrecision(StrEnum):
    AREA_ONLY = "area_only"
    BUILDING = "building"
    EXACT_SPOT = "exact_spot"


class CaseState(StrEnum):
    REPORTED = "reported"
    POSSIBLE_MATCH = "possible_match"
    CLAIM_REVIEW = "claim_review"
    PICKUP_ARRANGED = "pickup_arranged"
    RETURNED = "returned"
    REJECTED = "rejected"
    DISPUTED = "disputed"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


AREA_COORDS: dict[CampusArea, tuple[float, float]] = {
    CampusArea.LIBRARY: (0.0, 0.0),
    CampusArea.MAIN_BLOCK: (1.0, 0.0),
    CampusArea.CANTEEN: (2.0, 1.0),
    CampusArea.HOSTEL_COURT: (3.0, -2.0),
    CampusArea.SPORTS_GROUND: (4.0, 3.0),
    CampusArea.SCIENCE_BLOCK: (1.5, 2.0),
    CampusArea.ADMIN_BUILDING: (0.5, -1.0),
}


class CaseEventResponse(BaseModel):
    id: str
    case_id: str
    event_type: str
    message: str
    actor_role: str
    created_at: datetime


class NotificationResponse(BaseModel):
    id: str
    user_id: str
    title: str
    body: str
    case_id: str | None = None
    read: bool = False
    created_at: datetime


class ServiceStatusItem(BaseModel):
    label: str
    mode: str
    detail: str


class HealthResponse(BaseModel):
    status: str
    app_env: str
    services: dict[str, ServiceStatusItem] = Field(default_factory=dict)
