"""API security, authorization, privacy, rate-limit, and token replay/expiry tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.adapters.ai import DemoAttributeExtractor
from app.adapters.storage import LocalMemoryMediaStorage
from app.adapters.tasks import LocalAsyncTaskDispatcher
from app.config import Settings
from app.main import create_app
from app.repositories.memory import InMemoryRepository
from app.security.rate_limit import SlidingWindowRateLimiter
from tests.conftest import login_as


def test_unauthenticated_requests_rejected(client: TestClient) -> None:
    assert client.get("/api/overview").status_code == 401
    assert client.get("/api/reports").status_code == 401
    assert client.get("/api/claims/staff").status_code == 401
    assert client.get("/api/pickups").status_code == 401


def test_student_cannot_escalate_to_staff_or_access_staff_endpoints(client: TestClient) -> None:
    # Attempting to request staff persona with a student email must be rejected
    esc_resp = client.post(
        "/api/auth/demo-login",
        json={"email": "student@demo.campus", "password": "demo-only", "persona": "staff"},
    )
    assert esc_resp.status_code == 403

    student_tok = login_as(client, "student@demo.campus", "student")
    headers = {"Authorization": f"Bearer {student_tok}"}
    assert client.get("/api/claims/staff", headers=headers).status_code == 403
    assert client.get("/api/matches/abuse/queue", headers=headers).status_code == 403
    assert client.post("/api/admin/retention-sweep", headers=headers).status_code == 403


def test_production_mode_disables_demo_login() -> None:
    prod_settings = Settings(
        app_env="production",
        gcp_project_id="prod-proj",
        firebase_project_id="prod-fb",
        gcs_bucket_name="prod-bucket",
        demo_auth_secret="real-prod-secret-at-least-32-characters-long",
        pickup_token_hmac_secret="real-prod-pickup-secret-at-least-32-chars",
    )
    prod_client = TestClient(
        create_app(
            settings=prod_settings,
            repo=InMemoryRepository(seed=False),
            extractor=DemoAttributeExtractor(),
            storage=LocalMemoryMediaStorage(),
            task_dispatcher=LocalAsyncTaskDispatcher(),
            rate_limiter=SlidingWindowRateLimiter(),
        )
    )
    resp = prod_client.post(
        "/api/auth/demo-login",
        json={"email": "student@demo.campus", "password": "demo-only", "persona": "student"},
    )
    assert resp.status_code == 403


def test_private_answers_and_cross_student_isolation(client: TestClient) -> None:
    s1 = login_as(client, "student@demo.campus")
    s2 = login_as(client, "student2@demo.campus")

    # Student 1 creates a Found report with private expected answers
    found_resp = client.post(
        "/api/reports",
        headers={"Authorization": f"Bearer {s1}"},
        data={
            "report_type": "Found",
            "category": "Phone",
            "description": "Black smartphone in clear case near library",
            "hours_ago": "4",
            "area": "Library",
            "location_precision": "exact_spot",
            "exact_location_note": "Desk 14 hidden corner",
            "verification_question_1": "What wallpaper image is on the lock screen?",
            "verification_answer_1": "golden retriever dog",
        },
    )
    assert found_resp.status_code == 201
    found_body = found_resp.json()
    assert "golden retriever" not in str(found_body)

    # Student 2 submits Lost Phone report
    lost_resp = client.post(
        "/api/reports",
        headers={"Authorization": f"Bearer {s2}"},
        data={
            "report_type": "Lost",
            "category": "Phone",
            "description": "Lost black smartphone around library",
            "hours_ago": "5",
            "area": "Library",
            "location_precision": "area_only",
        },
    )
    assert lost_resp.status_code == 201
    lost_id = lost_resp.json()["id"]

    # Matches must NOT expose exact location, owner_uid, or expected answers
    matches = client.get(f"/api/matches/{lost_id}", headers={"Authorization": f"Bearer {s2}"})
    assert matches.status_code == 200
    text_dump = matches.text.lower()
    assert "golden retriever" not in text_dump
    assert "desk 14" not in text_dump
    assert "demo-student-1" not in text_dump

    # Student 1 cannot read Student 2's match list
    forbidden = client.get(f"/api/matches/{lost_id}", headers={"Authorization": f"Bearer {s1}"})
    assert forbidden.status_code == 403


def test_upload_validation_rejects_svg_via_api(client: TestClient) -> None:
    tok = login_as(client, "student@demo.campus")
    resp = client.post(
        "/api/reports",
        headers={"Authorization": f"Bearer {tok}"},
        data={
            "report_type": "Lost",
            "category": "Wallet",
            "description": "Black leather wallet lost near library",
            "hours_ago": "6",
            "area": "Library",
            "location_precision": "area_only",
        },
        files={"photo": ("evil.jpg", b"<svg><script>alert(1)</script></svg>", "image/jpeg")},
    )
    assert resp.status_code == 400
    assert "signature" in resp.json()["detail"].lower()


def test_claim_attempt_limit_and_pickup_expiry(client: TestClient, repo: InMemoryRepository) -> None:
    s1 = login_as(client, "student@demo.campus")
    staff = login_as(client, "staff@demo.campus", "staff")

    lost_resp = client.post(
        "/api/reports",
        headers={"Authorization": f"Bearer {s1}"},
        data={
            "report_type": "Lost",
            "category": "Wallet",
            "description": "Black leather wallet with worn corner",
            "hours_ago": "5",
            "area": "Library",
            "location_precision": "area_only",
        },
    )
    lost_id = lost_resp.json()["id"]

    # 3 wrong attempts fail and lock out
    for _ in range(3):
        bad = client.post(
            "/api/claims",
            headers={"Authorization": f"Bearer {s1}"},
            json={"lost_report_id": lost_id, "found_report_id": "F-102", "answers": ["wrong", "wrong"]},
        )
        assert bad.status_code == 400

    locked = client.post(
        "/api/claims",
        headers={"Authorization": f"Bearer {s1}"},
        json={"lost_report_id": lost_id, "found_report_id": "F-102", "answers": ["ticket", "left"]},
    )
    assert locked.status_code == 400
    assert "maximum" in locked.json()["detail"].lower()

    # Fresh report for expiry test
    lost2 = client.post(
        "/api/reports",
        headers={"Authorization": f"Bearer {s1}"},
        data={
            "report_type": "Lost",
            "category": "Backpack",
            "description": "Navy backpack with red zip pull",
            "hours_ago": "18",
            "area": "Main block",
            "location_precision": "area_only",
        },
    ).json()["id"]

    claim = client.post(
        "/api/claims",
        headers={"Authorization": f"Bearer {s1}"},
        json={"lost_report_id": lost2, "found_report_id": "F-117", "answers": ["laptop", "red"]},
    )
    assert claim.status_code == 201
    claim_id = claim.json()["id"]

    approve = client.post(
        f"/api/claims/{claim_id}/decision",
        headers={"Authorization": f"Bearer {staff}"},
        json={"decision": "approve", "note": "Verified"},
    )
    assert approve.status_code == 200
    pickup_id = approve.json()["pickup"]["id"]

    # Student fetches active token
    pickups = client.get("/api/pickups", headers={"Authorization": f"Bearer {s1}"}).json()
    raw_token = next(p["pickup_token"] for p in pickups if p["id"] == pickup_id)

    # Simulate expiry in repo
    repo.update_pickup(pickup_id, {"expires_at": datetime.now(UTC) - timedelta(seconds=5)})
    redeem_expired = client.post(
        f"/api/pickups/{pickup_id}/redeem",
        headers={"Authorization": f"Bearer {staff}"},
        json={"token": raw_token},
    )
    assert redeem_expired.status_code == 410


def test_multi_report_claim_attempt_bypass_and_double_approval_blocked(client: TestClient) -> None:
    s1 = login_as(client, "student@demo.campus")
    s2 = login_as(client, "student2@demo.campus")
    staff = login_as(client, "staff@demo.campus", "staff")

    # Student 1 creates TWO lost reports targeting the same found item F-102
    l1 = client.post(
        "/api/reports",
        headers={"Authorization": f"Bearer {s1}"},
        data={
            "report_type": "Lost",
            "category": "Wallet",
            "description": "Black leather wallet report one",
            "hours_ago": "5",
            "area": "Library",
        },
    ).json()["id"]
    l2 = client.post(
        "/api/reports",
        headers={"Authorization": f"Bearer {s1}"},
        data={
            "report_type": "Lost",
            "category": "Wallet",
            "description": "Black leather wallet report two",
            "hours_ago": "5",
            "area": "Library",
        },
    ).json()["id"]

    # Exhaust 3 wrong attempts on l1 -> l2 is ALSO locked out for F-102
    for _ in range(3):
        assert (
            client.post(
                "/api/claims",
                headers={"Authorization": f"Bearer {s1}"},
                json={"lost_report_id": l1, "found_report_id": "F-102", "answers": ["wrong", "wrong"]},
            ).status_code
            == 400
        )

    bypass = client.post(
        "/api/claims",
        headers={"Authorization": f"Bearer {s1}"},
        json={"lost_report_id": l2, "found_report_id": "F-102", "answers": ["ticket", "left"]},
    )
    assert bypass.status_code == 400
    assert "maximum" in bypass.json()["detail"].lower()

    # Double-approval check: Student 2 & Student 1 (new item F-117) both claim F-117
    b1 = client.post(
        "/api/reports",
        headers={"Authorization": f"Bearer {s1}"},
        data={
            "report_type": "Lost",
            "category": "Backpack",
            "description": "Navy backpack lost near main block",
            "hours_ago": "19",
            "area": "Main block",
        },
    ).json()["id"]
    b2 = client.post(
        "/api/reports",
        headers={"Authorization": f"Bearer {s2}"},
        data={
            "report_type": "Lost",
            "category": "Backpack",
            "description": "Navy backpack with red zip pull lost",
            "hours_ago": "19",
            "area": "Main block",
        },
    ).json()["id"]

    c1 = client.post(
        "/api/claims",
        headers={"Authorization": f"Bearer {s1}"},
        json={"lost_report_id": b1, "found_report_id": "F-117", "answers": ["laptop", "red"]},
    ).json()["id"]
    c2 = client.post(
        "/api/claims",
        headers={"Authorization": f"Bearer {s2}"},
        json={"lost_report_id": b2, "found_report_id": "F-117", "answers": ["laptop", "red"]},
    ).json()["id"]

    assert (
        client.post(
            f"/api/claims/{c1}/decision",
            headers={"Authorization": f"Bearer {staff}"},
            json={"decision": "approve", "note": "First approved"},
        ).status_code
        == 200
    )
    second_approve = client.post(
        f"/api/claims/{c2}/decision",
        headers={"Authorization": f"Bearer {staff}"},
        json={"decision": "approve", "note": "Double approve attempt"},
    )
    assert second_approve.status_code == 409


def test_abuse_endpoint_validates_target_and_isolates_timelines(client: TestClient) -> None:
    s1 = login_as(client, "student@demo.campus")
    s2 = login_as(client, "student2@demo.campus")
    r1 = client.post(
        "/api/reports",
        headers={"Authorization": f"Bearer {s1}"},
        data={
            "report_type": "Lost",
            "category": "Keys",
            "description": "Silver keys lost in canteen",
            "hours_ago": "4",
            "area": "Canteen",
        },
    ).json()["id"]

    # Non-existent target returns 404
    missing = client.post(
        "/api/matches/abuse",
        headers={"Authorization": f"Bearer {s2}"},
        json={"target_type": "report", "target_id": "DOES-NOT-EXIST", "reason": "Spam injection"},
    )
    assert missing.status_code == 404

    # Filing abuse on r1 must NOT pollute Student 1's overview timeline
    ab = client.post(
        "/api/matches/abuse",
        headers={"Authorization": f"Bearer {s2}"},
        json={"target_type": "report", "target_id": r1, "reason": "Suspicious report check"},
    )
    assert ab.status_code == 201
    ov = client.get("/api/overview", headers={"Authorization": f"Bearer {s1}"}).json()
    assert not any(ev["event_type"] == "abuse_reported" for ev in ov["events"])
