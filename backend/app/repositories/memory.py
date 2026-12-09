"""Thread-safe in-memory seeded repository for local demo mode and automated tests."""

from __future__ import annotations

import copy
import hmac
import threading
from datetime import UTC, datetime, timedelta
from typing import Any

from app.domain.state_machine import assert_transition
from app.repositories.base import ClaimLockConflictError, PickupRedeemError
from app.schemas.common import CampusArea, CaseState, ItemCategory, LocationPrecision, ReportType, Role


def _seed_reports() -> tuple[dict[str, dict[str, Any]], dict[str, list[str]]]:
    now = datetime.now(UTC)
    reports: dict[str, dict[str, Any]] = {
        "F-102": {
            "id": "F-102",
            "owner_uid": "demo-staff-1",
            "report_type": ReportType.FOUND.value,
            "category": ItemCategory.WALLET.value,
            "sanitized_description": "Black leather wallet with a worn left corner",
            "hours_ago": 5.0,
            "area": CampusArea.LIBRARY.value,
            "location_precision": LocationPrecision.AREA_ONLY.value,
            "exact_location_note": "2nd floor quiet reading desk near window 4",
            "has_photo": True,
            "photo_mime_type": None,
            "photo_object_key": None,
            "photo_thumb_key": None,
            "state": CaseState.REPORTED.value,
            "extracted_attributes": {
                "category": "Wallet",
                "color": "black",
                "color_confidence": 0.92,
                "material_or_brand": "leather",
                "distinctive_feature": "worn left corner",
                "source": "demo_seed",
                "model_latency_ms": 0.0,
                "low_confidence": False,
                "warning": None,
            },
            "verification_questions": [
                "Which small item is kept inside the wallet?",
                "Which side has the worn corner or distinctive mark?",
            ],
            "created_at": now - timedelta(hours=5),
            "updated_at": now - timedelta(hours=5),
        },
        "F-117": {
            "id": "F-117",
            "owner_uid": "demo-staff-1",
            "report_type": ReportType.FOUND.value,
            "category": ItemCategory.BACKPACK.value,
            "sanitized_description": "Navy backpack with a red zip pull",
            "hours_ago": 20.0,
            "area": CampusArea.MAIN_BLOCK.value,
            "location_precision": LocationPrecision.BUILDING.value,
            "exact_location_note": "Lecture hall B-204 back row",
            "has_photo": True,
            "photo_mime_type": None,
            "photo_object_key": None,
            "photo_thumb_key": None,
            "state": CaseState.REPORTED.value,
            "extracted_attributes": {
                "category": "Backpack",
                "color": "navy",
                "color_confidence": 0.89,
                "material_or_brand": "nylon",
                "distinctive_feature": "red zip pull",
                "source": "demo_seed",
                "model_latency_ms": 0.0,
                "low_confidence": False,
                "warning": None,
            },
            "verification_questions": [
                "Which device or accessory is inside the main sleeve?",
                "What colour is the zip pull?",
            ],
            "created_at": now - timedelta(hours=20),
            "updated_at": now - timedelta(hours=20),
        },
        "F-131": {
            "id": "F-131",
            "owner_uid": "demo-staff-1",
            "report_type": ReportType.FOUND.value,
            "category": ItemCategory.KEYS.value,
            "sanitized_description": "Silver keys on a blue lanyard",
            "hours_ago": 30.0,
            "area": CampusArea.CANTEEN.value,
            "location_precision": LocationPrecision.AREA_ONLY.value,
            "exact_location_note": "North counter tray return",
            "has_photo": False,
            "photo_mime_type": None,
            "photo_object_key": None,
            "photo_thumb_key": None,
            "state": CaseState.REPORTED.value,
            "extracted_attributes": {
                "category": "Keys",
                "color": "silver",
                "color_confidence": 0.84,
                "material_or_brand": "metal",
                "distinctive_feature": "blue lanyard",
                "source": "demo_seed",
                "model_latency_ms": 0.0,
                "low_confidence": False,
                "warning": None,
            },
            "verification_questions": [
                "What kind of lock or vehicle is the main key for?",
                "What colour is the lanyard?",
            ],
            "created_at": now - timedelta(hours=30),
            "updated_at": now - timedelta(hours=30),
        },
        "F-140": {
            "id": "F-140",
            "owner_uid": "demo-staff-1",
            "report_type": ReportType.FOUND.value,
            "category": ItemCategory.WALLET.value,
            "sanitized_description": "Brown slim card holder",
            "hours_ago": 44.0,
            "area": CampusArea.SPORTS_GROUND.value,
            "location_precision": LocationPrecision.AREA_ONLY.value,
            "exact_location_note": "East bleachers bench 2",
            "has_photo": False,
            "photo_mime_type": None,
            "photo_object_key": None,
            "photo_thumb_key": None,
            "state": CaseState.REPORTED.value,
            "extracted_attributes": {
                "category": "Wallet",
                "color": "brown",
                "color_confidence": 0.85,
                "material_or_brand": "leather",
                "distinctive_feature": "slim card holder",
                "source": "demo_seed",
                "model_latency_ms": 0.0,
                "low_confidence": False,
                "warning": None,
            },
            "verification_questions": [
                "Which paper slip or voucher is tucked inside?",
                "What colour is the card holder?",
            ],
            "created_at": now - timedelta(hours=44),
            "updated_at": now - timedelta(hours=44),
        },
    }
    secrets_map: dict[str, list[str]] = {
        "F-102": ["ticket", "left"],
        "F-117": ["laptop", "red"],
        "F-131": ["bike", "blue"],
        "F-140": ["coupon", "brown"],
    }
    return reports, secrets_map


class InMemoryRepository:
    """Thread-safe in-memory repository with protected private answer storage."""

    def __init__(self, seed: bool = True) -> None:
        self._lock = threading.Lock()
        self._seed = seed
        self._reports: dict[str, dict[str, Any]] = {}
        self._secrets: dict[str, list[str]] = {}
        self._dismissals: dict[tuple[str, str], set[str]] = {}
        self._claims: dict[str, dict[str, Any]] = {}
        self._attempts: dict[tuple[str, str], int] = {}
        self._pickups: dict[str, dict[str, Any]] = {}
        self._events: list[dict[str, Any]] = []
        self._notifications: list[dict[str, Any]] = []
        self._abuse_reports: list[dict[str, Any]] = []
        self._attr_cache: dict[str, dict[str, Any]] = {}
        self._fcm_tokens: dict[str, str] = {}
        self._roles: dict[str, Role] = {
            "demo-student-1": Role.STUDENT,
            "demo-student-2": Role.STUDENT,
            "demo-staff-1": Role.STAFF,
            "demo-admin-1": Role.ADMIN,
        }
        if seed:
            self.reset()

    def reset(self) -> None:
        with self._lock:
            self._reports, self._secrets = _seed_reports()
            self._dismissals.clear()
            self._claims.clear()
            self._attempts.clear()
            self._pickups.clear()
            self._events.clear()
            self._notifications.clear()
            self._abuse_reports.clear()
            self._attr_cache.clear()
            self._fcm_tokens.clear()

    def create_report(self, report: dict[str, Any], expected_answers: list[str]) -> dict[str, Any]:
        with self._lock:
            rec = copy.deepcopy(report)
            self._reports[rec["id"]] = rec
            if expected_answers:
                self._secrets[rec["id"]] = list(expected_answers)
            return copy.deepcopy(rec)

    def get_report(self, report_id: str) -> dict[str, Any] | None:
        with self._lock:
            rec = self._reports.get(report_id)
            return copy.deepcopy(rec) if rec else None

    def list_reports(
        self,
        *,
        owner_uid: str | None = None,
        report_type: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        with self._lock:
            items = list(self._reports.values())
            if owner_uid is not None:
                items = [r for r in items if r["owner_uid"] == owner_uid]
            if report_type is not None:
                items = [r for r in items if r["report_type"] == report_type]
            items.sort(key=lambda r: r["created_at"], reverse=True)
            total = len(items)
            sliced = [copy.deepcopy(r) for r in items[offset : offset + limit]]
            return sliced, total

    def list_bounded_found_reports(self, *, category: ItemCategory, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            active = {CaseState.REPORTED.value, CaseState.POSSIBLE_MATCH.value}
            items = [
                r
                for r in self._reports.values()
                if r["report_type"] == ReportType.FOUND.value
                and r["category"] == category.value
                and r["state"] in active
            ]
            items.sort(key=lambda r: r["created_at"], reverse=True)
            return [copy.deepcopy(r) for r in items[:limit]]

    def update_report(self, report_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        with self._lock:
            rec = self._reports.get(report_id)
            if rec is None:
                return None
            rec.update(copy.deepcopy(updates))
            rec["updated_at"] = datetime.now(UTC)
            return copy.deepcopy(rec)

    def get_expected_answers(self, report_id: str) -> list[str]:
        with self._lock:
            return list(self._secrets.get(report_id, []))

    def purge_expired_reports(self, cutoff: datetime) -> tuple[int, list[str]]:
        with self._lock:
            terminal = {
                CaseState.RETURNED.value,
                CaseState.REJECTED.value,
                CaseState.EXPIRED.value,
                CaseState.CANCELLED.value,
            }
            to_delete = [
                rid
                for rid, r in self._reports.items()
                if r["state"] in terminal and r["updated_at"] < cutoff and not rid.startswith("F-1")
            ]
            media_keys: list[str] = []
            for rid in to_delete:
                rec = self._reports.pop(rid, None)
                if rec:
                    for field in ("photo_object_key", "photo_thumb_key"):
                        if rec.get(field):
                            media_keys.append(str(rec[field]))
                self._secrets.pop(rid, None)
            return len(to_delete), media_keys

    def dismiss_match(self, lost_report_id: str, found_report_id: str, user_uid: str) -> None:
        with self._lock:
            self._dismissals.setdefault((lost_report_id, user_uid), set()).add(found_report_id)

    def get_dismissed_found_ids(self, lost_report_id: str, user_uid: str) -> set[str]:
        with self._lock:
            return set(self._dismissals.get((lost_report_id, user_uid), set()))

    def create_claim(self, claim: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            rec = copy.deepcopy(claim)
            self._claims[rec["id"]] = rec
            return copy.deepcopy(rec)

    def get_claim(self, claim_id: str) -> dict[str, Any] | None:
        with self._lock:
            rec = self._claims.get(claim_id)
            return copy.deepcopy(rec) if rec else None

    def list_claims_for_user(self, user_uid: str, limit: int = 20, offset: int = 0) -> list[dict[str, Any]]:
        with self._lock:
            items = [c for c in self._claims.values() if c["claimant_uid"] == user_uid]
            items.sort(key=lambda c: c["created_at"], reverse=True)
            return [copy.deepcopy(c) for c in items[offset : offset + limit]]

    def list_claims_for_staff(self, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._claims.values())
            items.sort(key=lambda c: c["created_at"], reverse=True)
            return [copy.deepcopy(c) for c in items[offset : offset + limit]]

    def update_claim(self, claim_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        with self._lock:
            rec = self._claims.get(claim_id)
            if rec is None:
                return None
            rec.update(copy.deepcopy(updates))
            rec["updated_at"] = datetime.now(UTC)
            return copy.deepcopy(rec)

    def get_claim_attempts(self, found_report_id: str, user_uid: str) -> int:
        with self._lock:
            return self._attempts.get((found_report_id, user_uid), 0)

    def check_and_increment_claim_attempts(
        self, found_report_id: str, user_uid: str, *, max_attempts: int
    ) -> tuple[bool, int]:
        with self._lock:
            key = (found_report_id, user_uid)
            cur = self._attempts.get(key, 0)
            if cur >= max_attempts:
                return False, cur
            nxt = cur + 1
            self._attempts[key] = nxt
            return True, nxt

    def approve_claim_atomically(
        self,
        *,
        claim_id: str,
        staff_uid: str,
        note: str,
        pickup_doc: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        with self._lock:
            claim = self._claims.get(claim_id)
            if claim is None:
                raise KeyError("Claim not found.")
            assert_transition(CaseState(claim["state"]), CaseState.PICKUP_ARRANGED)
            found = self._reports.get(claim["found_report_id"])
            if found is None or found["state"] not in {CaseState.REPORTED.value, CaseState.POSSIBLE_MATCH.value}:
                raise ClaimLockConflictError(
                    "This found item is already reserved for another approved pickup or closed."
                )
            lost = self._reports.get(claim["lost_report_id"])
            if lost is None:
                raise KeyError("Lost report not found.")
            assert_transition(CaseState(lost["state"]), CaseState.PICKUP_ARRANGED)

            now = datetime.now(UTC)
            found["state"] = CaseState.PICKUP_ARRANGED.value
            found["updated_at"] = now
            lost["state"] = CaseState.PICKUP_ARRANGED.value
            lost["updated_at"] = now
            claim["state"] = CaseState.PICKUP_ARRANGED.value
            claim["staff_note"] = note
            claim["reviewed_by_uid"] = staff_uid
            claim["updated_at"] = now

            pk = copy.deepcopy(pickup_doc)
            self._pickups[pk["id"]] = pk
            return copy.deepcopy(claim), copy.deepcopy(pk)

    def create_pickup(self, pickup: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            rec = copy.deepcopy(pickup)
            self._pickups[rec["id"]] = rec
            return copy.deepcopy(rec)

    def get_pickup(self, pickup_id: str) -> dict[str, Any] | None:
        with self._lock:
            rec = self._pickups.get(pickup_id)
            return copy.deepcopy(rec) if rec else None

    def list_pickups_for_user(self, user_uid: str) -> list[dict[str, Any]]:
        with self._lock:
            items = [p for p in self._pickups.values() if p["claimant_uid"] == user_uid]
            items.sort(key=lambda p: p["created_at"], reverse=True)
            return [copy.deepcopy(p) for p in items]

    def list_active_pickups(self) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._pickups.values())
            items.sort(key=lambda p: p["created_at"], reverse=True)
            return [copy.deepcopy(p) for p in items]

    def update_pickup(self, pickup_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        with self._lock:
            rec = self._pickups.get(pickup_id)
            if rec is None:
                return None
            rec.update(copy.deepcopy(updates))
            return copy.deepcopy(rec)

    def confirm_pickup_side_atomically(
        self,
        *,
        pickup_id: str,
        is_staff: bool,
        now: datetime,
    ) -> dict[str, Any]:
        with self._lock:
            rec = self._pickups.get(pickup_id)
            if rec is None:
                raise PickupRedeemError("Pickup not found.", status_code=404)
            if rec["state"] != CaseState.PICKUP_ARRANGED.value or rec["redeemed"]:
                raise PickupRedeemError(f"Pickup cannot be confirmed in state {rec['state']}.", status_code=409)
            if rec["expires_at"] <= now:
                self._expire_pickup_locked(rec, now)
                raise PickupRedeemError("Pickup token has expired.", status_code=410)

            if is_staff:
                rec["staff_confirmed"] = True
            else:
                rec["claimant_confirmed"] = True

            if rec["claimant_confirmed"] and rec["staff_confirmed"]:
                rec["redeemed"] = True
                rec["state"] = CaseState.RETURNED.value
                rec["sealed_token"] = None
                rec["redeemed_at"] = now
                claim = self._claims.get(rec["claim_id"])
                if claim:
                    claim["state"] = CaseState.RETURNED.value
                    claim["updated_at"] = now
                for rid in (rec["lost_report_id"], rec["found_report_id"]):
                    rep = self._reports.get(rid)
                    if rep:
                        rep["state"] = CaseState.RETURNED.value
                        rep["updated_at"] = now
            return copy.deepcopy(rec)

    def _expire_pickup_locked(self, rec: dict[str, Any], now: datetime) -> None:
        rec["state"] = CaseState.EXPIRED.value
        rec["sealed_token"] = None
        claim = self._claims.get(rec["claim_id"])
        if claim and claim["state"] == CaseState.PICKUP_ARRANGED.value:
            claim["state"] = CaseState.EXPIRED.value
            claim["updated_at"] = now
        lost = self._reports.get(rec["lost_report_id"])
        if lost and lost["state"] == CaseState.PICKUP_ARRANGED.value:
            lost["state"] = CaseState.EXPIRED.value
            lost["updated_at"] = now
        found = self._reports.get(rec["found_report_id"])
        if found and found["state"] == CaseState.PICKUP_ARRANGED.value:
            found["state"] = CaseState.REPORTED.value
            found["updated_at"] = now

    def redeem_pickup_atomically(
        self,
        *,
        pickup_id: str,
        token_hash: str,
        now: datetime,
    ) -> dict[str, Any]:
        with self._lock:
            rec = self._pickups.get(pickup_id)
            if rec is None:
                raise PickupRedeemError("Pickup record not found.", status_code=404)
            if rec["redeemed"] or rec["state"] == CaseState.RETURNED.value:
                raise PickupRedeemError("Pickup token has already been used (replay rejected).", status_code=409)
            if rec["state"] != CaseState.PICKUP_ARRANGED.value:
                raise PickupRedeemError(
                    f"Pickup is no longer active (current state: {rec['state']}).",
                    status_code=409,
                )
            if rec["expires_at"] <= now:
                self._expire_pickup_locked(rec, now)
                raise PickupRedeemError("Pickup token has expired.", status_code=410)
            if not hmac.compare_digest(rec["token_hash"], token_hash):
                raise PickupRedeemError("Invalid pickup token.", status_code=403)

            rec["redeemed"] = True
            rec["staff_confirmed"] = True
            rec["claimant_confirmed"] = True
            rec["state"] = CaseState.RETURNED.value
            rec["sealed_token"] = None
            rec["redeemed_at"] = now

            claim = self._claims.get(rec["claim_id"])
            if claim:
                claim["state"] = CaseState.RETURNED.value
                claim["updated_at"] = now
            for rid in (rec["lost_report_id"], rec["found_report_id"]):
                rep = self._reports.get(rid)
                if rep:
                    rep["state"] = CaseState.RETURNED.value
                    rep["updated_at"] = now
            return copy.deepcopy(rec)

    def add_event(self, event: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            rec = copy.deepcopy(event)
            self._events.insert(0, rec)
            return copy.deepcopy(rec)

    def list_events(self, *, case_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            items = self._events if case_id is None else [e for e in self._events if e["case_id"] == case_id]
            return [copy.deepcopy(e) for e in items[:limit]]

    def list_events_for_cases(self, case_ids: list[str], limit: int = 30) -> list[dict[str, Any]]:
        if not case_ids:
            return []
        wanted = set(case_ids)
        with self._lock:
            items = [e for e in self._events if e["case_id"] in wanted]
            return [copy.deepcopy(e) for e in items[:limit]]

    def add_notification(self, notification: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            rec = copy.deepcopy(notification)
            self._notifications.insert(0, rec)
            return copy.deepcopy(rec)

    def list_notifications(self, user_id: str, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock:
            items = [n for n in self._notifications if n["user_id"] == user_id]
            return [copy.deepcopy(n) for n in items[:limit]]

    def mark_notification_read(self, notification_id: str, user_id: str) -> bool:
        with self._lock:
            for n in self._notifications:
                if n["id"] == notification_id and n["user_id"] == user_id:
                    n["read"] = True
                    return True
            return False

    def create_abuse_report(self, abuse: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            rec = copy.deepcopy(abuse)
            self._abuse_reports.insert(0, rec)
            return copy.deepcopy(rec)

    def get_abuse_report(self, abuse_id: str) -> dict[str, Any] | None:
        with self._lock:
            for a in self._abuse_reports:
                if a["id"] == abuse_id:
                    return copy.deepcopy(a)
            return None

    def list_abuse_reports(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            return [copy.deepcopy(a) for a in self._abuse_reports[:limit]]

    def resolve_abuse_report(self, abuse_id: str, status: str, reviewer_uid: str) -> dict[str, Any] | None:
        with self._lock:
            for a in self._abuse_reports:
                if a["id"] == abuse_id:
                    a["status"] = status
                    a["reviewed_by_uid"] = reviewer_uid
                    return copy.deepcopy(a)
            return None

    def get_user_role(self, uid: str) -> Role | None:
        with self._lock:
            return self._roles.get(uid)

    def set_user_fcm_token(self, uid: str, fcm_token: str) -> None:
        with self._lock:
            self._fcm_tokens[uid] = fcm_token

    def get_user_fcm_token(self, uid: str) -> str | None:
        with self._lock:
            return self._fcm_tokens.get(uid)

    def count_found_reports(self) -> int:
        with self._lock:
            return sum(1 for r in self._reports.values() if r["report_type"] == ReportType.FOUND.value)

    def expire_stale_pickups(self, now: datetime) -> list[dict[str, Any]]:
        with self._lock:
            expired: list[dict[str, Any]] = []
            for p in self._pickups.values():
                if p["state"] == CaseState.PICKUP_ARRANGED.value and not p["redeemed"] and p["expires_at"] <= now:
                    self._expire_pickup_locked(p, now)
                    expired.append(copy.deepcopy(p))
            return expired

    def transition_case_state(self, report_id: str, target: CaseState) -> dict[str, Any] | None:
        with self._lock:
            rec = self._reports.get(report_id)
            if rec is None:
                return None
            current = CaseState(rec["state"])
            assert_transition(current, target)
            rec["state"] = target.value
            rec["updated_at"] = datetime.now(UTC)
            return copy.deepcopy(rec)

    def get_cached_attributes(self, content_hash: str) -> dict[str, Any] | None:
        with self._lock:
            cached = self._attr_cache.get(content_hash)
            return copy.deepcopy(cached) if cached else None

    def set_cached_attributes(self, content_hash: str, attrs: dict[str, Any]) -> None:
        with self._lock:
            self._attr_cache[content_hash] = copy.deepcopy(attrs)
