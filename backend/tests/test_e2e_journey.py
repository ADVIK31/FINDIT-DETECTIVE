"""End-to-end journey test: Lost -> Analyze -> Match -> Claim -> Staff Approve -> Pickup -> Replay Reject."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import login_as


def test_complete_lost_to_returned_journey_and_replay_rejection(client: TestClient) -> None:
    student_tok = login_as(client, "student@demo.campus", "student")
    staff_tok = login_as(client, "staff@demo.campus", "staff")
    s_hdr = {"Authorization": f"Bearer {student_tok}"}
    st_hdr = {"Authorization": f"Bearer {staff_tok}"}

    # 1. Student submits Lost report with PII that must be redacted
    rep = client.post(
        "/api/reports",
        headers=s_hdr,
        data={
            "report_type": "Lost",
            "category": "Wallet",
            "description": "Black leather wallet worn corner call 9988776655",
            "hours_ago": "5",
            "area": "Library",
            "location_precision": "area_only",
        },
    )
    assert rep.status_code == 201
    report_data = rep.json()
    lost_id = report_data["id"]
    assert "9988776655" not in report_data["sanitized_description"]
    assert report_data["extracted_attributes"]["color"] == "black"

    # 2. Student confirms/edits extracted attributes
    patch = client.patch(
        f"/api/reports/{lost_id}/attributes",
        headers=s_hdr,
        json={"color": "black", "material_or_brand": "leather", "distinctive_feature": "worn corner"},
    )
    assert patch.status_code == 200
    assert patch.json()["state"] == "possible_match"

    # 3. Student reviews bounded ranked matches
    matches = client.get(f"/api/matches/{lost_id}", headers=s_hdr)
    assert matches.status_code == 200
    cands = matches.json()["candidates"]
    assert len(cands) >= 1
    assert cands[0]["found_report_id"] == "F-102"
    assert cands[0]["is_lead_only"] is True
    assert len(cands[0]["reasons"]) >= 3

    # 4. Student verifies private ownership questions
    claim = client.post(
        "/api/claims",
        headers=s_hdr,
        json={"lost_report_id": lost_id, "found_report_id": "F-102", "answers": ["bus ticket", "left corner"]},
    )
    assert claim.status_code == 201
    claim_data = claim.json()
    assert claim_data["state"] == "claim_review"
    assert claim_data["verification_band"] == "consistent"
    claim_id = claim_data["id"]

    # 5. Staff inspects queue and approves handoff
    queue = client.get("/api/claims/staff", headers=st_hdr).json()
    assert any(c["id"] == claim_id and c["matched_answer_count"] == 2 for c in queue)

    decision = client.post(
        f"/api/claims/{claim_id}/decision",
        headers=st_hdr,
        json={"decision": "approve", "note": "Verified details match"},
    )
    assert decision.status_code == 200
    # Staff response does not reveal claimant's sealed token directly
    assert decision.json()["pickup"]["pickup_token"] is None
    pickup_id = decision.json()["pickup"]["id"]

    # 6. Student retrieves single-use pickup token + QR payload and confirms receipt
    pickups = client.get("/api/pickups", headers=s_hdr).json()
    active_pickup = next(p for p in pickups if p["id"] == pickup_id)
    raw_token = active_pickup["pickup_token"]
    assert raw_token and raw_token.startswith("FD-")
    assert raw_token in active_pickup["qr_payload"]

    confirm_student = client.post(
        f"/api/pickups/{pickup_id}/confirm",
        headers=s_hdr,
        json={"confirmed_in_hand": True},
    )
    assert confirm_student.status_code == 200
    assert confirm_student.json()["claimant_confirmed"] is True
    assert confirm_student.json()["state"] == "pickup_arranged"

    # 7. Staff redeems single-use pickup token at desk -> Returned
    redeem = client.post(
        f"/api/pickups/{pickup_id}/redeem",
        headers=st_hdr,
        json={"token": raw_token},
    )
    assert redeem.status_code == 200
    assert redeem.json()["redeemed"] is True
    assert redeem.json()["state"] == "returned"

    # 8. Replay attempt MUST be rejected
    replay = client.post(
        f"/api/pickups/{pickup_id}/redeem",
        headers=st_hdr,
        json={"token": raw_token},
    )
    assert replay.status_code == 409
    assert "replay" in replay.json()["detail"].lower()


def test_dispute_reject_cancel_pickup_and_abuse_branches(client: TestClient) -> None:
    s1 = login_as(client, "student@demo.campus", "student")
    staff = login_as(client, "staff@demo.campus", "staff")
    s_hdr = {"Authorization": f"Bearer {s1}"}
    st_hdr = {"Authorization": f"Bearer {staff}"}

    # Report 1 -> uncertain claim (1 of 2 answers) -> staff marks disputed -> rejects
    r1 = client.post(
        "/api/reports",
        headers=s_hdr,
        data={
            "report_type": "Lost",
            "category": "Backpack",
            "description": "Navy backpack lost in main block",
            "hours_ago": "18",
            "area": "Main block",
        },
    ).json()["id"]

    c1 = client.post(
        "/api/claims",
        headers=s_hdr,
        json={"lost_report_id": r1, "found_report_id": "F-117", "answers": ["laptop", "wrong"]},
    )
    assert c1.status_code == 201
    assert c1.json()["verification_band"] == "uncertain"
    c1_id = c1.json()["id"]

    disp = client.post(
        f"/api/claims/{c1_id}/decision",
        headers=st_hdr,
        json={"decision": "dispute", "note": "Need receipt check"},
    )
    assert disp.status_code == 200
    assert disp.json()["claim"]["state"] == "disputed"

    rej = client.post(
        f"/api/claims/{c1_id}/decision",
        headers=st_hdr,
        json={"decision": "reject", "note": "Could not verify"},
    )
    assert rej.status_code == 200
    assert rej.json()["claim"]["state"] == "rejected"

    # Report 2 -> approve -> cancel pickup -> token invalidated & report returned to possible_match
    r2 = client.post(
        "/api/reports",
        headers=s_hdr,
        data={
            "report_type": "Lost",
            "category": "Keys",
            "description": "Silver keys on blue lanyard in canteen",
            "hours_ago": "24",
            "area": "Canteen",
        },
    ).json()["id"]

    c2_id = client.post(
        "/api/claims",
        headers=s_hdr,
        json={"lost_report_id": r2, "found_report_id": "F-131", "answers": ["bike", "blue"]},
    ).json()["id"]

    pk_id = client.post(
        f"/api/claims/{c2_id}/decision",
        headers=st_hdr,
        json={"decision": "approve", "note": "Approved"},
    ).json()["pickup"]["id"]

    raw_tok = next(
        p["pickup_token"] for p in client.get("/api/pickups", headers=s_hdr).json() if p["id"] == pk_id
    )
    cancel = client.post(f"/api/pickups/{pk_id}/cancel", headers=s_hdr)
    assert cancel.status_code == 200
    assert cancel.json()["state"] == "cancelled"

    # Cancelled token cannot be redeemed
    redeem_cancelled = client.post(
        f"/api/pickups/{pk_id}/redeem",
        headers=st_hdr,
        json={"token": raw_tok},
    )
    assert redeem_cancelled.status_code == 409

    # Abuse report visible to staff, forbidden to students
    ab = client.post(
        "/api/matches/abuse",
        headers=s_hdr,
        json={"target_type": "report", "target_id": "F-131", "reason": "Suspicious duplicate listing"},
    )
    assert ab.status_code == 201
    assert client.get("/api/matches/abuse/queue", headers=s_hdr).status_code == 403
    queue = client.get("/api/matches/abuse/queue", headers=st_hdr).json()
    assert any(item["target_id"] == "F-131" for item in queue)
