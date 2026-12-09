"""Bounded candidate filtering and explainable similarity ranking."""

from __future__ import annotations

import math
import re
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from app.schemas.common import AREA_COORDS, CampusArea, CaseState, ItemCategory, ReportType
from app.schemas.matches import MatchCandidateResponse, MatchSignalBreakdown

STOP_WORDS = frozenset(
    {
        "the",
        "and",
        "with",
        "has",
        "was",
        "for",
        "from",
        "that",
        "this",
        "very",
        "small",
        "lost",
        "found",
        "near",
        "inside",
        "item",
    }
)

DEFAULT_WEIGHTS: dict[str, float] = {
    "category": 0.15,
    "description": 0.35,
    "time": 0.20,
    "location": 0.20,
    "visual": 0.10,
}


@dataclass(frozen=True)
class MatchableReport:
    id: str
    report_type: ReportType
    category: ItemCategory
    sanitized_description: str
    area: CampusArea
    hours_ago: float
    has_photo: bool
    color: str
    material_or_brand: str
    distinctive_feature: str
    state: CaseState
    verification_questions: list[str]
    occurred_at: datetime | None = None


def _hours_apart(lost: MatchableReport, found: MatchableReport) -> float:
    """Compute time difference using absolute incident timestamps when available (so old reports age)."""
    if lost.occurred_at is not None and found.occurred_at is not None:
        return abs((lost.occurred_at - found.occurred_at).total_seconds()) / 3600.0
    return abs(lost.hours_ago - found.hours_ago)


def tokenize(text: str) -> set[str]:
    """Extract normalized alphanumeric words excluding short and stop words."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {w for w in words if len(w) > 2 and w not in STOP_WORDS}


def area_distance(a: CampusArea, b: CampusArea) -> float:
    """Euclidean distance between two campus areas on the campus coordinate grid."""
    ax, ay = AREA_COORDS.get(a, (0.0, 0.0))
    bx, by = AREA_COORDS.get(b, (0.0, 0.0))
    return math.hypot(ax - bx, ay - by)


def filter_bounded_candidates(
    lost: MatchableReport,
    found_pool: list[MatchableReport],
    *,
    max_hours_delta: float = 96.0,
    max_area_distance: float = 6.0,
    max_candidates: int = 50,
) -> list[MatchableReport]:
    """Filter found reports by indexed category, active status, time window, and area radius."""
    active_states = {CaseState.REPORTED, CaseState.POSSIBLE_MATCH}
    bounded: list[MatchableReport] = []
    for item in found_pool:
        if item.report_type != ReportType.FOUND:
            continue
        if item.state not in active_states:
            continue
        if item.category != lost.category:
            continue
        if _hours_apart(lost, item) > max_hours_delta:
            continue
        if area_distance(lost.area, item.area) > max_area_distance:
            continue
        bounded.append(item)
        if len(bounded) >= max_candidates:
            break
    return bounded


def _score_visual_signal(lost: MatchableReport, found: MatchableReport) -> float | None:
    """Compute bounded visual/color compatibility signal without fabricating absent photo proof."""
    has_colors = bool(lost.color and found.color)
    same_color = has_colors and lost.color.lower() == found.color.lower()
    if lost.has_photo and found.has_photo:
        if not has_colors:
            return 0.5
        return 0.9 if same_color else 0.35
    if has_colors:
        return 0.75 if same_color else 0.25
    return None


def score_candidate(
    lost: MatchableReport,
    found: MatchableReport,
    weights: dict[str, float] | None = None,
) -> MatchCandidateResponse:
    """Compute explainable similarity score with safe missing-signal reweighting."""
    base_weights = dict(weights or DEFAULT_WEIGHTS)

    lost_tokens = tokenize(
        f"{lost.sanitized_description} {lost.color} {lost.material_or_brand} {lost.distinctive_feature}"
    )
    found_tokens = tokenize(
        f"{found.sanitized_description} {found.color} {found.material_or_brand} {found.distinctive_feature}"
    )
    shared = sorted(lost_tokens & found_tokens)
    union = lost_tokens | found_tokens

    cat_sig = 1.0 if lost.category == found.category else 0.0
    desc_sig = (len(shared) / len(union)) if union else 0.0
    time_delta = _hours_apart(lost, found)
    time_sig = max(0.0, 1.0 - (time_delta / 72.0))
    dist = area_distance(lost.area, found.area)
    loc_sig = max(0.0, 1.0 - (dist / 5.0))

    visual_sig = _score_visual_signal(lost, found)

    raw_signals: dict[str, float | None] = {
        "category": cat_sig,
        "description": desc_sig,
        "time": time_sig,
        "location": loc_sig,
        "visual": visual_sig,
    }

    active_weights: dict[str, float] = {}
    weighted_sum = 0.0
    total_weight = 0.0
    for key, weight in base_weights.items():
        sig = raw_signals.get(key)
        if sig is None:
            continue
        active_weights[key] = weight
        weighted_sum += weight * sig
        total_weight += weight

    normalized_weights = (
        {k: round(w / total_weight, 4) for k, w in active_weights.items()}
        if total_weight > 0
        else {}
    )

    final_score = round((weighted_sum / total_weight) * 100) if total_weight > 0 else 0
    final_score = max(0, min(100, final_score))

    reasons: list[str] = [f"Same category: {found.category.value}"]
    if shared:
        reasons.append(f"Shared descriptors: {', '.join(shared[:4])}")
    else:
        reasons.append("No overlapping description keywords; ranked on time and area")
    reasons.append(f"Reported {round(time_delta)} h apart within time window")
    if found.area == lost.area:
        reasons.append(f"Same campus area: {found.area.value}")
    else:
        reasons.append(f"Nearby campus area: {found.area.value}")
    if visual_sig is None:
        reasons.append("Visual/color signal missing; remaining signals re-weighted")
    else:
        reasons.append(f"Visual/color alignment: {round(visual_sig * 100)}%")

    return MatchCandidateResponse(
        id=f"{lost.id}__{found.id}",
        lost_report_id=lost.id,
        found_report_id=found.id,
        found_category=found.category,
        found_area=found.area,
        found_hours_ago=found.hours_ago,
        found_has_photo=found.has_photo,
        score=final_score,
        reasons=reasons,
        signals=MatchSignalBreakdown(
            category=round(cat_sig, 3),
            description=round(desc_sig, 3),
            time=round(time_sig, 3),
            location=round(loc_sig, 3),
            visual=round(visual_sig, 3) if visual_sig is not None else None,
        ),
        weights_used=normalized_weights,
        verification_questions=found.verification_questions,
        dismissed=False,
    )


def rank_matches(
    lost: MatchableReport,
    found_pool: list[MatchableReport],
    *,
    dismissed_found_ids: set[str] | None = None,
    weights: dict[str, float] | None = None,
) -> tuple[list[MatchCandidateResponse], int, float]:
    """Filter bounded candidates, score them, and return (ranked, bounded_count, latency_ms)."""
    started = time.perf_counter()
    bounded = filter_bounded_candidates(lost, found_pool)
    dismissed = dismissed_found_ids or set()
    candidates = [score_candidate(lost, found, weights=weights) for found in bounded]
    for candidate in candidates:
        if candidate.found_report_id in dismissed:
            candidate.dismissed = True
    candidates.sort(key=lambda c: c.score, reverse=True)
    latency_ms = round((time.perf_counter() - started) * 1000, 3)
    return candidates, len(bounded), latency_ms


def record_to_matchable(rec: dict[str, Any]) -> MatchableReport:
    """Convert a repository report dictionary into a MatchableReport."""
    attrs = rec.get("extracted_attributes") or {}
    created_at = rec.get("created_at")
    hours_ago = float(rec["hours_ago"])
    occurred_at: datetime | None = None
    if isinstance(created_at, datetime):
        c_utc = created_at if created_at.tzinfo is not None else created_at.replace(tzinfo=UTC)
        occurred_at = c_utc - timedelta(hours=hours_ago)
    return MatchableReport(
        id=str(rec["id"]),
        report_type=ReportType(rec["report_type"]),
        category=ItemCategory(rec["category"]),
        sanitized_description=str(rec["sanitized_description"]),
        area=CampusArea(rec["area"]),
        hours_ago=hours_ago,
        has_photo=bool(rec.get("has_photo", False)),
        color=str(attrs.get("color", "")),
        material_or_brand=str(attrs.get("material_or_brand", "")),
        distinctive_feature=str(attrs.get("distinctive_feature", "")),
        state=CaseState(rec["state"]),
        verification_questions=list(rec.get("verification_questions") or []),
        occurred_at=occurred_at,
    )
