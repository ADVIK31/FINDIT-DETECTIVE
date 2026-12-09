"""Integration tests exercising real FirestoreRepository, FirestoreRateLimiter, Storage, Auth & FastAPI on Emulators.

Run via Firebase Emulator Suite:
  firebase emulators:exec --only auth,firestore,storage "pytest -v tests/test_firestore_emulator.py"
"""

from __future__ import annotations

import io
import os
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.adapters.storage import GCSMediaStorage
from app.config import Settings
from app.main import create_app
from app.repositories.base import PickupRedeemError
from app.repositories.firestore import FirestoreRepository
from app.schemas.common import CampusArea, CaseState, ItemCategory, LocationPrecision, ReportType, Role
from app.security.auth import (
    generate_pickup_token,
    hash_pickup_token,
    seal_pickup_token,
    verify_firebase_id_token,
)
from app.security.rate_limit import FirestoreRateLimiter, RateLimitExceededError

PROJECT_ID = os.getenv("GCLOUD_PROJECT") or os.getenv("GOOGLE_CLOUD_PROJECT") or "findit-detective-rules-test"
HAS_FIRESTORE_EMULATOR = bool(os.getenv("FIRESTORE_EMULATOR_HOST"))
HAS_AUTH_EMULATOR = bool(os.getenv("FIREBASE_AUTH_EMULATOR_HOST"))
HAS_STORAGE_EMULATOR = bool(os.getenv("STORAGE_EMULATOR_HOST") or os.getenv("FIREBASE_STORAGE_EMULATOR_HOST"))


def _make_png() -> bytes:
    img = Image.new("RGB", (32, 32), color=(40, 80, 120))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _emulator_signup(email: str) -> tuple[str, str]:
    emu_host = os.environ["FIREBASE_AUTH_EMULATOR_HOST"]
    res = httpx.post(
        f"http://{emu_host}/identitytoolkit.googleapis.com/v1/accounts:signUp?key=fake-api-key",
        json={"email": email, "password": "password123", "returnSecureToken": True},
        timeout=10.0,
    )
    assert res.status_code == 200, res.text
    data = res.json()
    return str(data["localId"]), str(data["idToken"])


@pytest.mark.skipif(not HAS_FIRESTORE_EMULATOR, reason="FIRESTORE_EMULATOR_HOST not set")
def test_firestore_repository_crud_bounded_queries_and_atomic_redeem() -> None:
    repo = FirestoreRepository(project_id=PROJECT_ID)
    now = datetime.now(UTC)
    uid = f"stu-{uuid.uuid4().hex[:6]}"
    found_id = f"F-{uuid.uuid4().hex[:6].upper()}"
    lost_id = f"L-{uuid.uuid4().hex[:6].upper()}"

    repo.create_report(
        {
            "id": found_id,
            "owner_uid": "staff-1",
            "report_type": ReportType.FOUND.value,
            "category": ItemCategory.WALLET.value,
            "sanitized_description": "Black leather wallet from emulator test",
            "hours_ago": 3.0,
            "area": CampusArea.LIBRARY.value,
            "location_precision": LocationPrecision.AREA_ONLY.value,
            "exact_location_note": "Desk 9",
            "has_photo": False,
            "photo_object_key": None,
            "photo_thumb_key": None,
            "state": CaseState.REPORTED.value,
            "extracted_attributes": {"color": "black"},
            "verification_questions": ["Inside?"],
            "created_at": now - timedelta(hours=3),
            "updated_at": now - timedelta(hours=3),
        },
        expected_answers=["metro card"],
    )
    repo.create_report(
        {
            "id": lost_id,
            "owner_uid": uid,
            "report_type": ReportType.LOST.value,
            "category": ItemCategory.WALLET.value,
            "sanitized_description": "Lost black leather wallet near library",
            "hours_ago": 4.0,
            "area": CampusArea.LIBRARY.value,
            "location_precision": LocationPrecision.AREA_ONLY.value,
            "exact_location_note": "",
            "has_photo": False,
            "photo_object_key": None,
            "photo_thumb_key": None,
            "state": CaseState.REPORTED.value,
            "extracted_attributes": {"color": "black"},
            "verification_questions": [],
            "created_at": now - timedelta(hours=2),
            "updated_at": now - timedelta(hours=2),
        },
        expected_answers=[],
    )

    assert repo.get_expected_answers(found_id) == ["metro card"]
    assert repo.get_report(found_id) is not None

    bounded = repo.list_bounded_found_reports(category=ItemCategory.WALLET, limit=10)
    assert any(r["id"] == found_id for r in bounded)
    assert len(bounded) <= 10

    listed, _total = repo.list_reports(owner_uid=uid, limit=5, offset=0)
    assert [r["id"] for r in listed] == [lost_id]

    assert repo.check_and_increment_claim_attempts(found_id, uid, max_attempts=5) == (True, 1)
    assert repo.get_claim_attempts(found_id, uid) == 1

    claim_id = f"CL-{uuid.uuid4().hex[:6].upper()}"
    repo.create_claim(
        {
            "id": claim_id,
            "lost_report_id": lost_id,
            "found_report_id": found_id,
            "claimant_uid": uid,
            "found_category": ItemCategory.WALLET.value,
            "found_area": CampusArea.LIBRARY.value,
            "state": CaseState.PICKUP_ARRANGED.value,
            "attempts_used": 1,
            "attempts_remaining": 2,
            "verification_band": "consistent",
            "matched_answer_count": 1,
            "total_questions": 1,
            "similarity_score": 90,
            "created_at": now,
            "updated_at": now,
        }
    )

    secret = "emu-pickup-secret-key-at-least-32-chars"
    raw_token = generate_pickup_token()
    token_hash = hash_pickup_token(raw_token, secret)
    pickup_id = f"PK-{uuid.uuid4().hex[:6].upper()}"
    repo.create_pickup(
        {
            "id": pickup_id,
            "claim_id": claim_id,
            "lost_report_id": lost_id,
            "found_report_id": found_id,
            "claimant_uid": uid,
            "found_category": ItemCategory.WALLET.value,
            "found_area": CampusArea.LIBRARY.value,
            "state": CaseState.PICKUP_ARRANGED.value,
            "token_hash": token_hash,
            "sealed_token": seal_pickup_token(raw_token, secret),
            "expires_at": now + timedelta(minutes=10),
            "claimant_confirmed": False,
            "staff_confirmed": False,
            "redeemed": False,
            "created_at": now,
        }
    )

    redeemed = repo.redeem_pickup_atomically(pickup_id=pickup_id, token_hash=token_hash, now=now)
    assert redeemed["state"] == CaseState.RETURNED.value
    with pytest.raises(PickupRedeemError) as exc:
        repo.redeem_pickup_atomically(pickup_id=pickup_id, token_hash=token_hash, now=now)
    assert exc.value.status_code == 409

    repo.set_cached_attributes("hash-123", {"color": "black", "color_confidence": 0.9})
    assert (repo.get_cached_attributes("hash-123") or {})["color"] == "black"
    assert repo.get_user_role("nonexistent-uid") is None


@pytest.mark.skipif(not HAS_FIRESTORE_EMULATOR, reason="FIRESTORE_EMULATOR_HOST not set")
def test_firestore_rate_limiter_shared_across_instances() -> None:
    worker_a = FirestoreRateLimiter(project_id=PROJECT_ID)
    worker_b = FirestoreRateLimiter(project_id=PROJECT_ID)
    subject = f"user-{uuid.uuid4().hex[:8]}"

    worker_a.check_and_record("claim_attempt", subject, limit=3, window_seconds=60)
    worker_b.check_and_record("claim_attempt", subject, limit=3, window_seconds=60)
    worker_a.check_and_record("claim_attempt", subject, limit=3, window_seconds=60)

    with pytest.raises(RateLimitExceededError):
        worker_b.check_and_record("claim_attempt", subject, limit=3, window_seconds=60)


@pytest.mark.skipif(not HAS_AUTH_EMULATOR, reason="FIREBASE_AUTH_EMULATOR_HOST not set")
def test_firebase_auth_emulator_id_token_verification() -> None:
    email = f"emu-{uuid.uuid4().hex[:6]}@campus.edu"
    _uid, id_token = _emulator_signup(email)

    settings = Settings(
        app_env="production",
        gcp_project_id=PROJECT_ID,
        firebase_project_id=PROJECT_ID,
        gcs_bucket_name=f"{PROJECT_ID}.appspot.com",
        demo_auth_secret="prod-secret-override-at-least-32-chars",
        pickup_token_hmac_secret="prod-pickup-override-at-least-32-chars",
    )
    user = verify_firebase_id_token(id_token, settings)
    assert user.email == email
    assert user.role == Role.STUDENT
    assert user.auth_provider == "firebase"


@pytest.mark.skipif(not HAS_STORAGE_EMULATOR, reason="STORAGE_EMULATOR_HOST not set")
def test_storage_emulator_put_get_delete() -> None:
    bucket_name = f"{PROJECT_ID}.appspot.com"
    storage = GCSMediaStorage(bucket_name=bucket_name, project_id=PROJECT_ID)
    key = f"private/reports/test-{uuid.uuid4().hex[:6]}.png"
    payload = _make_png()
    storage.put_object(key, payload, "image/png")
    downloaded = storage.get_bytes(key)
    assert downloaded == payload
    storage.delete_object(key)
    assert storage.get_bytes(key) is None


@pytest.mark.skipif(
    not (HAS_FIRESTORE_EMULATOR and HAS_AUTH_EMULATOR and HAS_STORAGE_EMULATOR),
    reason="Full Firebase Emulator Suite (auth, firestore, storage) not running",
)
def test_production_fastapi_app_end_to_end_on_emulators() -> None:
    prod_settings = Settings(
        app_env="production",
        gcp_project_id=PROJECT_ID,
        firebase_project_id=PROJECT_ID,
        gcs_bucket_name=f"{PROJECT_ID}.appspot.com",
        demo_auth_secret="prod-secret-override-at-least-32-chars",
        pickup_token_hmac_secret="prod-pickup-override-at-least-32-chars",
    )
    app = create_app(settings=prod_settings)
    client = TestClient(app)

    health = client.get("/healthz").json()
    assert health["app_env"] == "production"
    assert health["services"]["firebase_auth"]["mode"] == "emulator"
    assert health["services"]["cloud_firestore"]["mode"] == "emulator"
    assert health["services"]["cloud_storage"]["mode"] == "emulator"

    # Demo login strictly disabled in production mode
    assert (
        client.post(
            "/api/auth/demo-login",
            json={"email": "student@demo.campus", "password": "demo-only", "persona": "student"},
        ).status_code
        == 403
    )

    stu_uid, stu_token = _emulator_signup(f"stu-{uuid.uuid4().hex[:6]}@campus.edu")
    staff_uid, staff_token = _emulator_signup(f"staff-{uuid.uuid4().hex[:6]}@campus.edu")
    # Assign staff role in Firestore Emulator (trusted server-side role record)
    repo = app.state.workflow.repo
    repo._db.collection("user_roles").document(staff_uid).set({"role": "staff"})

    s_hdr = {"Authorization": f"Bearer {stu_token}"}
    st_hdr = {"Authorization": f"Bearer {staff_token}"}

    found_resp = client.post(
        "/api/reports",
        headers=st_hdr,
        data={
            "report_type": "Found",
            "category": "Keys",
            "description": "Silver keys on blue lanyard found in canteen",
            "hours_ago": "2",
            "area": "Canteen",
            "verification_question_1": "Key type?",
            "verification_answer_1": "locker",
        },
        files={"photo": ("keys.png", _make_png(), "image/png")},
    )
    assert found_resp.status_code == 201, found_resp.text
    found_id = found_resp.json()["id"]

    lost_resp = client.post(
        "/api/reports",
        headers=s_hdr,
        data={
            "report_type": "Lost",
            "category": "Keys",
            "description": "Lost silver keys on blue lanyard in canteen",
            "hours_ago": "3",
            "area": "Canteen",
        },
    )
    assert lost_resp.status_code == 201, lost_resp.text
    lost_id = lost_resp.json()["id"]
    assert lost_resp.json()["owner_uid"] == stu_uid

    matches = client.get(f"/api/matches/{lost_id}", headers=s_hdr).json()
    assert any(c["found_report_id"] == found_id for c in matches["candidates"])

    claim = client.post(
        "/api/claims",
        headers=s_hdr,
        json={"lost_report_id": lost_id, "found_report_id": found_id, "answers": ["locker"]},
    )
    assert claim.status_code == 201, claim.text
    claim_id = claim.json()["id"]

    decision = client.post(
        f"/api/claims/{claim_id}/decision",
        headers=st_hdr,
        json={"decision": "approve", "note": "Verified on emulator"},
    )
    assert decision.status_code == 200, decision.text
    pickup_id = decision.json()["pickup"]["id"]

    pickups = client.get("/api/pickups", headers=s_hdr).json()
    raw_token = next(p["pickup_token"] for p in pickups if p["id"] == pickup_id)

    redeem = client.post(
        f"/api/pickups/{pickup_id}/redeem",
        headers=st_hdr,
        json={"token": raw_token},
    )
    assert redeem.status_code == 200
    assert redeem.json()["state"] == "returned"

    replay = client.post(
        f"/api/pickups/{pickup_id}/redeem",
        headers=st_hdr,
        json={"token": raw_token},
    )
    assert replay.status_code == 409


@pytest.mark.skipif(not HAS_FIRESTORE_EMULATOR, reason="FIRESTORE_EMULATOR_HOST not set")
def test_firestore_emulator_expired_pickup_persists_state() -> None:
    repo = FirestoreRepository(project_id=PROJECT_ID)
    now = datetime.now(UTC)
    found_id = f"F-{uuid.uuid4().hex[:6].upper()}"
    lost_id = f"L-{uuid.uuid4().hex[:6].upper()}"
    claim_id = f"CL-{uuid.uuid4().hex[:6].upper()}"
    pickup_id = f"PK-{uuid.uuid4().hex[:6].upper()}"
    secret = "emu-pickup-secret-key-at-least-32-chars"
    raw_token = generate_pickup_token()
    token_hash = hash_pickup_token(raw_token, secret)

    repo.create_report(
        {
            "id": found_id,
            "owner_uid": "staff-1",
            "report_type": ReportType.FOUND.value,
            "category": ItemCategory.KEYS.value,
            "sanitized_description": "Keys found",
            "hours_ago": 1.0,
            "area": CampusArea.LIBRARY.value,
            "location_precision": LocationPrecision.AREA_ONLY.value,
            "exact_location_note": "",
            "has_photo": False,
            "state": CaseState.PICKUP_ARRANGED.value,
            "extracted_attributes": {},
            "verification_questions": [],
            "created_at": now,
            "updated_at": now,
        },
        [],
    )
    repo.create_report(
        {
            "id": lost_id,
            "owner_uid": "stu-1",
            "report_type": ReportType.LOST.value,
            "category": ItemCategory.KEYS.value,
            "sanitized_description": "Keys lost",
            "hours_ago": 1.0,
            "area": CampusArea.LIBRARY.value,
            "location_precision": LocationPrecision.AREA_ONLY.value,
            "exact_location_note": "",
            "has_photo": False,
            "state": CaseState.PICKUP_ARRANGED.value,
            "extracted_attributes": {},
            "verification_questions": [],
            "created_at": now,
            "updated_at": now,
        },
        [],
    )
    repo.create_claim(
        {
            "id": claim_id,
            "lost_report_id": lost_id,
            "found_report_id": found_id,
            "claimant_uid": "stu-1",
            "found_category": ItemCategory.KEYS.value,
            "found_area": CampusArea.LIBRARY.value,
            "state": CaseState.PICKUP_ARRANGED.value,
            "attempts_used": 1,
            "attempts_remaining": 2,
            "verification_band": "consistent",
            "matched_answer_count": 1,
            "total_questions": 1,
            "similarity_score": 80,
            "created_at": now,
            "updated_at": now,
        }
    )
    repo.create_pickup(
        {
            "id": pickup_id,
            "claim_id": claim_id,
            "lost_report_id": lost_id,
            "found_report_id": found_id,
            "claimant_uid": "stu-1",
            "found_category": ItemCategory.KEYS.value,
            "found_area": CampusArea.LIBRARY.value,
            "state": CaseState.PICKUP_ARRANGED.value,
            "token_hash": token_hash,
            "sealed_token": seal_pickup_token(raw_token, secret),
            "expires_at": now - timedelta(seconds=10),
            "claimant_confirmed": False,
            "staff_confirmed": False,
            "redeemed": False,
            "created_at": now - timedelta(minutes=15),
        }
    )

    with pytest.raises(PickupRedeemError) as exc:
        repo.redeem_pickup_atomically(pickup_id=pickup_id, token_hash=token_hash, now=now)
    assert exc.value.status_code == 410

    # Verify transaction COMMITTED the EXPIRED state & wiped sealed_token (not rolled back!)
    persisted = repo.get_pickup(pickup_id)
    assert persisted is not None
    assert persisted["state"] == CaseState.EXPIRED.value
    assert persisted["sealed_token"] is None


@pytest.mark.skipif(not (HAS_AUTH_EMULATOR and HAS_FIRESTORE_EMULATOR), reason="Emulators not running")
def test_firestore_emulator_role_revocation_immediate() -> None:
    uid, id_token = _emulator_signup(f"revoked-{uuid.uuid4().hex[:6]}@campus.edu")
    repo = FirestoreRepository(project_id=PROJECT_ID)
    # Revoke user in user_roles -> student even if token lookup falls back
    repo._db.collection("user_roles").document(uid).set({"role": "student"})
    settings = Settings(
        app_env="production",
        gcp_project_id=PROJECT_ID,
        firebase_project_id=PROJECT_ID,
        gcs_bucket_name=f"{PROJECT_ID}.appspot.com",
        demo_auth_secret="prod-secret-override-at-least-32-chars",
        pickup_token_hmac_secret="prod-pickup-override-at-least-32-chars",
    )
    user = verify_firebase_id_token(
        id_token,
        settings,
        role_lookup=lambda u: r.value if (r := repo.get_user_role(u)) is not None else None,
    )
    assert user.role == Role.STUDENT
