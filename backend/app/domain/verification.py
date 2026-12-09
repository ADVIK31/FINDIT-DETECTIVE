"""Server-side ownership claim answer normalization and comparison."""

from __future__ import annotations

import re
from dataclasses import dataclass

_ARTICLES = {"a", "an", "the", "my", "some"}


def normalize_answer(raw: str) -> str:
    """Normalize free-text claim answers for deterministic server-side comparison."""
    cleaned = re.sub(r"[^a-z0-9\s]", " ", raw.lower()).strip()
    tokens = [tok for tok in cleaned.split() if tok and tok not in _ARTICLES]
    return " ".join(tokens)


@dataclass(frozen=True)
class ClaimEvaluation:
    matched_count: int
    total_questions: int
    verification_band: str


def evaluate_claim_answers(
    submitted_answers: list[str],
    expected_keywords: list[str],
) -> ClaimEvaluation:
    """Compare submitted answers against server-held expected keywords.

    Returns counts and an advisory band only. Never exposes expected values
    and never grants approval authority to automation.
    """
    total = len(expected_keywords)
    if total == 0:
        return ClaimEvaluation(
            matched_count=0,
            total_questions=0,
            verification_band="manual_review_required",
        )

    matched = 0
    for idx, expected_raw in enumerate(expected_keywords):
        submitted_raw = submitted_answers[idx] if idx < len(submitted_answers) else ""
        sub_norm = normalize_answer(submitted_raw)
        exp_norm = normalize_answer(expected_raw)
        if not sub_norm or not exp_norm:
            continue
        sub_tokens = set(sub_norm.split())
        exp_tokens = set(exp_norm.split())
        if (
            sub_norm == exp_norm
            or exp_norm in sub_norm
            or (exp_tokens and exp_tokens.issubset(sub_tokens))
        ):
            matched += 1

    if matched == total:
        band = "consistent"
    elif matched > 0:
        band = "uncertain"
    else:
        band = "mismatch"

    return ClaimEvaluation(
        matched_count=matched,
        total_questions=total,
        verification_band=band,
    )
