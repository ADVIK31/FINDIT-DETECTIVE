"""Unit tests for bounded filtering, weighted scoring, and missing-signal reweighting."""

from __future__ import annotations

from app.domain.matching import (
    MatchableReport,
    filter_bounded_candidates,
    rank_matches,
    score_candidate,
)
from app.schemas.common import CampusArea, CaseState, ItemCategory, ReportType


def _make_report(
    rid: str,
    *,
    report_type: ReportType = ReportType.FOUND,
    category: ItemCategory = ItemCategory.WALLET,
    desc: str = "Black leather wallet with worn corner",
    area: CampusArea = CampusArea.LIBRARY,
    hours_ago: float = 6.0,
    has_photo: bool = True,
    color: str = "black",
    state: CaseState = CaseState.REPORTED,
) -> MatchableReport:
    return MatchableReport(
        id=rid,
        report_type=report_type,
        category=category,
        sanitized_description=desc,
        area=area,
        hours_ago=hours_ago,
        has_photo=has_photo,
        color=color,
        material_or_brand="leather",
        distinctive_feature="worn corner",
        state=state,
        verification_questions=["Q1?"],
    )


def test_bounded_filter_excludes_wrong_category_state_and_time_window() -> None:
    lost = _make_report("L-1", report_type=ReportType.LOST, hours_ago=10.0)
    pool = [
        _make_report("F-ok", hours_ago=12.0),
        _make_report("F-wrong-cat", category=ItemCategory.KEYS, hours_ago=12.0),
        _make_report("F-too-old", hours_ago=200.0),
        _make_report("F-returned", state=CaseState.RETURNED, hours_ago=12.0),
    ]
    bounded = filter_bounded_candidates(lost, pool)
    assert [b.id for b in bounded] == ["F-ok"]


def test_missing_visual_signal_reweights_cleanly() -> None:
    lost = _make_report("L-1", report_type=ReportType.LOST, has_photo=False, color="")
    found = _make_report("F-1", has_photo=False, color="")
    res = score_candidate(lost, found)
    assert res.signals.visual is None
    assert "visual" not in res.weights_used
    assert abs(sum(res.weights_used.values()) - 1.0) < 0.01
    assert any("re-weighted" in r.lower() for r in res.reasons)
    assert res.score > 70


def test_closer_area_and_time_rank_higher() -> None:
    lost = _make_report("L-1", report_type=ReportType.LOST, area=CampusArea.LIBRARY, hours_ago=5.0)
    near = _make_report("F-near", area=CampusArea.LIBRARY, hours_ago=5.0)
    far = _make_report(
        "F-far",
        area=CampusArea.SPORTS_GROUND,
        hours_ago=45.0,
        color="brown",
        desc="Brown slim card holder",
    )
    ranked, count, latency = rank_matches(lost, [far, near])
    assert count == 2
    assert latency >= 0.0
    assert ranked[0].found_report_id == "F-near"
    assert ranked[0].score > ranked[1].score
