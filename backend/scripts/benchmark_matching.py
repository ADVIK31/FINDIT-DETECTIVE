"""Reproducible bounded candidate-search benchmark across dataset scales.

Measures bounded candidate filtering + scoring latency separately from AI extraction latency.
Run: backend/.venv/Scripts/python.exe backend/scripts/benchmark_matching.py
"""

from __future__ import annotations

import argparse
import os
import platform
import random
import statistics
import sys
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.adapters.ai import deterministic_extract
from app.domain.matching import MatchableReport, rank_matches
from app.repositories.firestore import FirestoreRepository
from app.schemas.common import CampusArea, CaseState, ItemCategory, LocationPrecision, ReportType


def generate_synthetic_found_pool(count: int, seed: int = 42) -> list[MatchableReport]:
    rng = random.Random(seed)  # noqa: S311
    categories = list(ItemCategory)
    areas = list(CampusArea)
    colors = ["black", "navy", "brown", "silver", "red", "grey", "green"]
    materials = ["leather", "nylon", "metal", "canvas", "plastic"]
    features = ["worn corner", "zip pull", "lanyard", "sticker", "scratch", "engraved"]

    pool: list[MatchableReport] = []
    for i in range(count):
        cat = categories[i % len(categories)]
        col = colors[i % len(colors)]
        mat = materials[i % len(materials)]
        feat = features[i % len(features)]
        pool.append(
            MatchableReport(
                id=f"SYN-F-{i}",
                report_type=ReportType.FOUND,
                category=cat,
                sanitized_description=f"{col} {mat} {cat.value.lower()} with {feat}",
                area=areas[i % len(areas)],
                hours_ago=rng.uniform(1.0, 240.0),
                has_photo=(i % 2 == 0),
                color=col,
                material_or_brand=mat,
                distinctive_feature=feat,
                state=CaseState.REPORTED if (i % 5 != 0) else CaseState.RETURNED,
                verification_questions=["Private detail?"],
            )
        )
    return pool


def percentile(sorted_vals: list[float], p: float) -> float:
    idx = min(len(sorted_vals) - 1, max(0, int(round((p / 100.0) * (len(sorted_vals) - 1)))))
    return sorted_vals[idx]


def run_emulator_benchmark(size: int = 1000, iterations: int = 20) -> None:
    emu_host = os.environ.get("FIRESTORE_EMULATOR_HOST")
    if not emu_host:
        print("\nFirestore Emulator benchmark skipped (FIRESTORE_EMULATOR_HOST not set).")
        return

    project_id = os.environ.get("FIREBASE_PROJECT_ID", "findit-detective-rules-test")
    repo = FirestoreRepository(project_id=project_id)
    now = datetime.now(UTC)
    pool = generate_synthetic_found_pool(size)
    tag = uuid.uuid4().hex[:6]

    print(
        f"\nFirestore Emulator Bounded Query Benchmark (host={emu_host}, dataset={size}, "
        f"query=report_type==Found & category==Wallet & state in [reported,possible_match] "
        f"orderBy created_at DESC limit 50, NOT live Cloud Firestore):"
    )
    batch_writer = repo._db.batch()
    for i, item in enumerate(pool):
        doc_id = f"BENCH-{tag}-{i}"
        ref = repo._db.collection("reports").document(doc_id)
        batch_writer.set(
            ref,
            {
                "id": doc_id,
                "owner_uid": "bench-staff",
                "report_type": ReportType.FOUND.value,
                "category": item.category.value,
                "sanitized_description": item.sanitized_description,
                "hours_ago": item.hours_ago,
                "area": item.area.value,
                "location_precision": LocationPrecision.AREA_ONLY.value,
                "exact_location_note": "",
                "has_photo": item.has_photo,
                "photo_object_key": None,
                "photo_thumb_key": None,
                "state": item.state.value,
                "extracted_attributes": {"color": item.color},
                "verification_questions": item.verification_questions,
                "created_at": now - timedelta(hours=item.hours_ago),
                "updated_at": now,
            },
        )
        if (i + 1) % 400 == 0 or i == len(pool) - 1:
            batch_writer.commit()
            batch_writer = repo._db.batch()

    emu_latencies: list[float] = []
    fetched = 0
    for _ in range(iterations):
        t0 = time.perf_counter()
        docs = repo.list_bounded_found_reports(category=ItemCategory.WALLET, limit=50)
        emu_latencies.append((time.perf_counter() - t0) * 1000)
        fetched = len(docs)
    emu_latencies.sort()
    print(
        f"Emulator bounded fetch ({iterations} runs, fetched={fetched}/50): "
        f"p50={statistics.median(emu_latencies):.3f} ms, p95={percentile(emu_latencies, 95):.3f} ms"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="FindIt Detective bounded search benchmark")
    parser.add_argument("--emulator", action="store_true", help="Also run Firestore Emulator query benchmark")
    parser.add_argument("--emulator-size", type=int, default=1000, help="Synthetic reports to seed in emulator")
    args = parser.parse_args()
    print(
        f"Environment: Python {platform.python_version()} | "
        f"{platform.system()} {platform.release()} | {platform.machine()}"
    )
    print("Method: 50 iterations per dataset size, bounding by category/status/96h/area before scoring (cap=50).\n")

    lost = MatchableReport(
        id="SYN-L-1",
        report_type=ReportType.LOST,
        category=ItemCategory.WALLET,
        sanitized_description="Black leather wallet with worn corner near library",
        area=CampusArea.LIBRARY,
        hours_ago=12.0,
        has_photo=True,
        color="black",
        material_or_brand="leather",
        distinctive_feature="worn corner",
        state=CaseState.REPORTED,
        verification_questions=[],
    )

    # Measure deterministic local extractor separately from search
    ai_samples: list[float] = []
    for _ in range(50):
        t0 = time.perf_counter()
        deterministic_extract(category="Wallet", description=lost.sanitized_description)
        ai_samples.append((time.perf_counter() - t0) * 1000)
    ai_samples.sort()
    print(
        f"Local deterministic attribute extractor (50 runs): "
        f"p50={percentile(ai_samples, 50):.3f} ms, p95={percentile(ai_samples, 95):.3f} ms"
    )
    print("-" * 78)
    print(f"{'Dataset Size':>12} | {'Bounded Pool':>12} | {'Search p50 (ms)':>15} | {'Search p95 (ms)':>15}")
    print("-" * 78)

    for size in (500, 2000, 5000, 10000):
        pool = generate_synthetic_found_pool(size)
        latencies: list[float] = []
        bounded_count = 0
        for _ in range(50):
            _cands, b_count, lat_ms = rank_matches(lost, pool)
            bounded_count = b_count
            latencies.append(lat_ms)
        latencies.sort()
        p50 = statistics.median(latencies)
        p95 = percentile(latencies, 95)
        print(f"{size:>12} | {bounded_count:>12} | {p50:>15.3f} | {p95:>15.3f}")

    if args.emulator:
        run_emulator_benchmark(size=args.emulator_size)


if __name__ == "__main__":
    main()
