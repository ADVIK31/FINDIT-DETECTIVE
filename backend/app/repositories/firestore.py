"""Cloud Firestore repository implementation for production and emulator deployments."""

from __future__ import annotations

import hmac
from datetime import UTC, datetime
from typing import Any, cast

from app.domain.state_machine import assert_transition
from app.repositories.base import ClaimLockConflictError, PickupRedeemError
from app.schemas.common import CaseState, ItemCategory, ReportType, Role


def _ensure_utc(dt: Any) -> datetime:
    """Normalize Firestore DatetimeWithNanoseconds / naive datetimes to UTC."""
    if isinstance(dt, datetime):
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)
    return datetime.now(UTC)


class FirestoreRepository:
    """Production Cloud Firestore adapter with bounded queries and transactional pickup redemption."""

    def __init__(self, project_id: str, database: str = "(default)") -> None:
        from google.cloud import firestore
        from google.cloud.firestore_v1.base_query import FieldFilter

        self._firestore = firestore
        self._FieldFilter = FieldFilter
        self._db = firestore.Client(project=project_id, database=database)

    def create_report(self, report: dict[str, Any], expected_answers: list[str]) -> dict[str, Any]:
        doc_ref = self._db.collection("reports").document(report["id"])
        doc_ref.set(report)
        if expected_answers:
            doc_ref.collection("private_verification").document("answers").set(
                {"expected_answers": list(expected_answers)}
            )
        return report

    def get_report(self, report_id: str) -> dict[str, Any] | None:
        snap = self._db.collection("reports").document(report_id).get()
        return cast(dict[str, Any], snap.to_dict()) if snap.exists else None

    def _count_query(self, query: Any) -> int:
        agg = query.count().get()
        return int(agg[0][0].value)

    def list_reports(
        self,
        *,
        owner_uid: str | None = None,
        report_type: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        capped_limit = max(1, min(50, limit))
        base_query: Any = self._db.collection("reports")
        if owner_uid is not None:
            base_query = base_query.where(filter=self._FieldFilter("owner_uid", "==", owner_uid))
        if report_type is not None:
            base_query = base_query.where(filter=self._FieldFilter("report_type", "==", report_type))
        total = self._count_query(base_query)
        ordered = base_query.order_by("created_at", direction=self._firestore.Query.DESCENDING)
        docs = [d.to_dict() or {} for d in ordered.offset(offset).limit(capped_limit).stream()]
        return docs, total

    def list_bounded_found_reports(self, *, category: ItemCategory, limit: int = 50) -> list[dict[str, Any]]:
        capped_limit = max(1, min(100, limit))
        query = (
            self._db.collection("reports")
            .where(filter=self._FieldFilter("report_type", "==", ReportType.FOUND.value))
            .where(filter=self._FieldFilter("category", "==", category.value))
            .where(
                filter=self._FieldFilter(
                    "state",
                    "in",
                    [CaseState.REPORTED.value, CaseState.POSSIBLE_MATCH.value],
                )
            )
            .order_by("created_at", direction=self._firestore.Query.DESCENDING)
            .limit(capped_limit)
        )
        return [d.to_dict() or {} for d in query.stream()]

    def update_report(self, report_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        ref = self._db.collection("reports").document(report_id)
        payload = dict(updates)
        payload.setdefault("updated_at", datetime.now(UTC))
        try:
            ref.update(payload)
        except Exception:
            if not ref.get().exists:
                return None
            raise
        snap = ref.get()
        return cast(dict[str, Any], snap.to_dict()) if snap.exists else None

    def get_expected_answers(self, report_id: str) -> list[str]:
        snap = (
            self._db.collection("reports")
            .document(report_id)
            .collection("private_verification")
            .document("answers")
            .get()
        )
        if not snap.exists:
            return []
        data = snap.to_dict() or {}
        return list(data.get("expected_answers", []))

    def purge_expired_reports(self, cutoff: datetime) -> tuple[int, list[str]]:
        terminal = [
            CaseState.RETURNED.value,
            CaseState.REJECTED.value,
            CaseState.EXPIRED.value,
            CaseState.CANCELLED.value,
        ]
        query = (
            self._db.collection("reports")
            .where(filter=self._FieldFilter("state", "in", terminal))
            .where(filter=self._FieldFilter("updated_at", "<", cutoff))
            .limit(100)
        )
        deleted = 0
        media_keys: list[str] = []
        for doc in query.stream():
            data = doc.to_dict() or {}
            for field in ("photo_object_key", "photo_thumb_key"):
                if data.get(field):
                    media_keys.append(str(data[field]))
            doc.reference.collection("private_verification").document("answers").delete()
            doc.reference.delete()
            deleted += 1
        return deleted, media_keys

    def dismiss_match(self, lost_report_id: str, found_report_id: str, user_uid: str) -> None:
        doc_id = f"{lost_report_id}__{user_uid}__{found_report_id}"
        self._db.collection("match_dismissals").document(doc_id).set(
            {
                "lost_report_id": lost_report_id,
                "found_report_id": found_report_id,
                "user_uid": user_uid,
            }
        )

    def get_dismissed_found_ids(self, lost_report_id: str, user_uid: str) -> set[str]:
        query = (
            self._db.collection("match_dismissals")
            .where(filter=self._FieldFilter("lost_report_id", "==", lost_report_id))
            .where(filter=self._FieldFilter("user_uid", "==", user_uid))
            .limit(100)
        )
        return {str((d.to_dict() or {}).get("found_report_id")) for d in query.stream()}

    def create_claim(self, claim: dict[str, Any]) -> dict[str, Any]:
        self._db.collection("claims").document(claim["id"]).set(claim)
        return claim

    def get_claim(self, claim_id: str) -> dict[str, Any] | None:
        snap = self._db.collection("claims").document(claim_id).get()
        return cast(dict[str, Any], snap.to_dict()) if snap.exists else None

    def list_claims_for_user(self, user_uid: str, limit: int = 20, offset: int = 0) -> list[dict[str, Any]]:
        query = (
            self._db.collection("claims")
            .where(filter=self._FieldFilter("claimant_uid", "==", user_uid))
            .order_by("created_at", direction=self._firestore.Query.DESCENDING)
            .offset(offset)
            .limit(max(1, min(50, limit)))
        )
        return [d.to_dict() or {} for d in query.stream()]

    def list_claims_for_staff(self, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        query = (
            self._db.collection("claims")
            .order_by("created_at", direction=self._firestore.Query.DESCENDING)
            .offset(offset)
            .limit(max(1, min(100, limit)))
        )
        return [d.to_dict() or {} for d in query.stream()]

    def update_claim(self, claim_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        ref = self._db.collection("claims").document(claim_id)
        payload = dict(updates)
        payload.setdefault("updated_at", datetime.now(UTC))
        try:
            ref.update(payload)
        except Exception:
            if not ref.get().exists:
                return None
            raise
        snap = ref.get()
        return cast(dict[str, Any], snap.to_dict()) if snap.exists else None

    def get_claim_attempts(self, found_report_id: str, user_uid: str) -> int:
        doc_id = f"{found_report_id}__{user_uid}"
        snap = self._db.collection("claim_attempts").document(doc_id).get()
        return int((snap.to_dict() or {}).get("count", 0)) if snap.exists else 0

    def check_and_increment_claim_attempts(
        self, found_report_id: str, user_uid: str, *, max_attempts: int
    ) -> tuple[bool, int]:
        doc_id = f"{found_report_id}__{user_uid}"
        ref = self._db.collection("claim_attempts").document(doc_id)
        transaction = self._db.transaction()

        @self._firestore.transactional
        def _inc(tx: Any) -> tuple[bool, int]:
            snap = ref.get(transaction=tx)
            cur = int((snap.to_dict() or {}).get("count", 0)) if snap.exists else 0
            if cur >= max_attempts:
                return False, cur
            nxt = cur + 1
            tx.set(ref, {"found_report_id": found_report_id, "user_uid": user_uid, "count": nxt})
            return True, nxt

        return cast(tuple[bool, int], _inc(transaction))

    def approve_claim_atomically(
        self,
        *,
        claim_id: str,
        staff_uid: str,
        note: str,
        pickup_doc: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        claim_ref = self._db.collection("claims").document(claim_id)
        pickup_ref = self._db.collection("pickups").document(pickup_doc["id"])
        transaction = self._db.transaction()

        @self._firestore.transactional
        def _approve(tx: Any) -> tuple[dict[str, Any], dict[str, Any]]:
            c_snap = claim_ref.get(transaction=tx)
            if not c_snap.exists:
                raise KeyError("Claim not found.")
            claim = dict(c_snap.to_dict() or {})
            assert_transition(CaseState(claim["state"]), CaseState.PICKUP_ARRANGED)

            found_ref = self._db.collection("reports").document(claim["found_report_id"])
            lost_ref = self._db.collection("reports").document(claim["lost_report_id"])
            f_snap = found_ref.get(transaction=tx)
            l_snap = lost_ref.get(transaction=tx)
            if not f_snap.exists or not l_snap.exists:
                raise KeyError("Associated report not found.")
            found = dict(f_snap.to_dict() or {})
            lost = dict(l_snap.to_dict() or {})
            if found["state"] not in {CaseState.REPORTED.value, CaseState.POSSIBLE_MATCH.value}:
                raise ClaimLockConflictError(
                    "This found item is already reserved for another approved pickup or closed."
                )
            assert_transition(CaseState(lost["state"]), CaseState.PICKUP_ARRANGED)

            now = datetime.now(UTC)
            tx.update(found_ref, {"state": CaseState.PICKUP_ARRANGED.value, "updated_at": now})
            tx.update(lost_ref, {"state": CaseState.PICKUP_ARRANGED.value, "updated_at": now})
            claim_updates = {
                "state": CaseState.PICKUP_ARRANGED.value,
                "staff_note": note,
                "reviewed_by_uid": staff_uid,
                "updated_at": now,
            }
            tx.update(claim_ref, claim_updates)
            tx.set(pickup_ref, pickup_doc)
            claim.update(claim_updates)
            return claim, dict(pickup_doc)

        return cast(tuple[dict[str, Any], dict[str, Any]], _approve(transaction))

    def create_pickup(self, pickup: dict[str, Any]) -> dict[str, Any]:
        self._db.collection("pickups").document(pickup["id"]).set(pickup)
        return pickup

    def get_pickup(self, pickup_id: str) -> dict[str, Any] | None:
        snap = self._db.collection("pickups").document(pickup_id).get()
        return cast(dict[str, Any], snap.to_dict()) if snap.exists else None

    def list_pickups_for_user(self, user_uid: str) -> list[dict[str, Any]]:
        query = (
            self._db.collection("pickups")
            .where(filter=self._FieldFilter("claimant_uid", "==", user_uid))
            .order_by("created_at", direction=self._firestore.Query.DESCENDING)
            .limit(20)
        )
        return [d.to_dict() or {} for d in query.stream()]

    def list_active_pickups(self) -> list[dict[str, Any]]:
        query = (
            self._db.collection("pickups")
            .order_by("created_at", direction=self._firestore.Query.DESCENDING)
            .limit(50)
        )
        return [d.to_dict() or {} for d in query.stream()]

    def update_pickup(self, pickup_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        ref = self._db.collection("pickups").document(pickup_id)
        try:
            ref.update(updates)
        except Exception:
            if not ref.get().exists:
                return None
            raise
        snap = ref.get()
        return cast(dict[str, Any], snap.to_dict()) if snap.exists else None

    def confirm_pickup_side_atomically(
        self,
        *,
        pickup_id: str,
        is_staff: bool,
        now: datetime,
    ) -> dict[str, Any]:
        pickup_ref = self._db.collection("pickups").document(pickup_id)
        transaction = self._db.transaction()
        now_utc = _ensure_utc(now)

        @self._firestore.transactional
        def _confirm(tx: Any) -> tuple[str, dict[str, Any]]:
            snap = pickup_ref.get(transaction=tx)
            if not snap.exists:
                return "not_found", {}
            rec = dict(snap.to_dict() or {})
            if rec.get("state") != CaseState.PICKUP_ARRANGED.value or rec.get("redeemed"):
                return "invalid_state", rec
            if _ensure_utc(rec["expires_at"]) <= now_utc:
                tx.update(pickup_ref, {"state": CaseState.EXPIRED.value, "sealed_token": None})
                tx.update(
                    self._db.collection("claims").document(rec["claim_id"]),
                    {"state": CaseState.EXPIRED.value, "updated_at": now_utc},
                )
                tx.update(
                    self._db.collection("reports").document(rec["lost_report_id"]),
                    {"state": CaseState.EXPIRED.value, "updated_at": now_utc},
                )
                tx.update(
                    self._db.collection("reports").document(rec["found_report_id"]),
                    {"state": CaseState.REPORTED.value, "updated_at": now_utc},
                )
                return "expired", rec

            if is_staff:
                rec["staff_confirmed"] = True
            else:
                rec["claimant_confirmed"] = True

            updates: dict[str, Any] = {
                "staff_confirmed": bool(rec["staff_confirmed"]),
                "claimant_confirmed": bool(rec["claimant_confirmed"]),
            }
            if rec["claimant_confirmed"] and rec["staff_confirmed"]:
                updates.update(
                    {
                        "redeemed": True,
                        "state": CaseState.RETURNED.value,
                        "sealed_token": None,
                        "redeemed_at": now_utc,
                    }
                )
                tx.update(
                    self._db.collection("claims").document(rec["claim_id"]),
                    {"state": CaseState.RETURNED.value, "updated_at": now_utc},
                )
                for rid in (rec["lost_report_id"], rec["found_report_id"]):
                    tx.update(
                        self._db.collection("reports").document(rid),
                        {"state": CaseState.RETURNED.value, "updated_at": now_utc},
                    )
            tx.update(pickup_ref, updates)
            rec.update(updates)
            return "ok", rec

        outcome, rec = _confirm(transaction)
        if outcome == "not_found":
            raise PickupRedeemError("Pickup not found.", status_code=404)
        if outcome == "invalid_state":
            raise PickupRedeemError(f"Pickup cannot be confirmed in state {rec.get('state')}.", status_code=409)
        if outcome == "expired":
            raise PickupRedeemError("Pickup token has expired.", status_code=410)
        return cast(dict[str, Any], rec)

    def redeem_pickup_atomically(
        self,
        *,
        pickup_id: str,
        token_hash: str,
        now: datetime,
    ) -> dict[str, Any]:
        pickup_ref = self._db.collection("pickups").document(pickup_id)
        transaction = self._db.transaction()
        now_utc = _ensure_utc(now)

        @self._firestore.transactional
        def _redeem(tx: Any) -> tuple[str, dict[str, Any]]:
            snap = pickup_ref.get(transaction=tx)
            if not snap.exists:
                return "not_found", {}
            rec = dict(snap.to_dict() or {})
            if rec.get("redeemed") or rec.get("state") == CaseState.RETURNED.value:
                return "replayed", rec
            if rec.get("state") != CaseState.PICKUP_ARRANGED.value:
                return "inactive", rec
            if _ensure_utc(rec["expires_at"]) <= now_utc:
                # Commit expiration & sealed_token wipe cleanly (do not raise inside transaction!)
                tx.update(pickup_ref, {"state": CaseState.EXPIRED.value, "sealed_token": None})
                tx.update(
                    self._db.collection("claims").document(rec["claim_id"]),
                    {"state": CaseState.EXPIRED.value, "updated_at": now_utc},
                )
                tx.update(
                    self._db.collection("reports").document(rec["lost_report_id"]),
                    {"state": CaseState.EXPIRED.value, "updated_at": now_utc},
                )
                tx.update(
                    self._db.collection("reports").document(rec["found_report_id"]),
                    {"state": CaseState.REPORTED.value, "updated_at": now_utc},
                )
                return "expired", rec
            if not hmac.compare_digest(str(rec.get("token_hash", "")), token_hash):
                return "invalid_token", rec

            updates = {
                "redeemed": True,
                "staff_confirmed": True,
                "claimant_confirmed": True,
                "state": CaseState.RETURNED.value,
                "sealed_token": None,
                "redeemed_at": now_utc,
            }
            tx.update(pickup_ref, updates)
            tx.update(
                self._db.collection("claims").document(rec["claim_id"]),
                {"state": CaseState.RETURNED.value, "updated_at": now_utc},
            )
            for rid in (rec["lost_report_id"], rec["found_report_id"]):
                tx.update(
                    self._db.collection("reports").document(rid),
                    {"state": CaseState.RETURNED.value, "updated_at": now_utc},
                )
            rec.update(updates)
            return "ok", rec

        outcome, rec = _redeem(transaction)
        if outcome == "not_found":
            raise PickupRedeemError("Pickup record not found.", status_code=404)
        if outcome == "replayed":
            raise PickupRedeemError("Pickup token has already been used (replay rejected).", status_code=409)
        if outcome == "inactive":
            raise PickupRedeemError("Pickup is no longer active.", status_code=409)
        if outcome == "expired":
            raise PickupRedeemError("Pickup token has expired.", status_code=410)
        if outcome == "invalid_token":
            raise PickupRedeemError("Invalid pickup token.", status_code=403)
        return cast(dict[str, Any], rec)

    def add_event(self, event: dict[str, Any]) -> dict[str, Any]:
        self._db.collection("case_events").document(event["id"]).set(event)
        return event

    def list_events(self, *, case_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        query: Any = self._db.collection("case_events")
        if case_id is not None:
            query = query.where(filter=self._FieldFilter("case_id", "==", case_id))
        query = query.order_by("created_at", direction=self._firestore.Query.DESCENDING).limit(
            max(1, min(100, limit))
        )
        return [d.to_dict() or {} for d in query.stream()]

    def list_events_for_cases(self, case_ids: list[str], limit: int = 30) -> list[dict[str, Any]]:
        if not case_ids:
            return []
        events: list[dict[str, Any]] = []
        # Firestore 'in' supports up to 30 items per query
        for idx in range(0, len(case_ids), 30):
            batch = case_ids[idx : idx + 30]
            q = (
                self._db.collection("case_events")
                .where(filter=self._FieldFilter("case_id", "in", batch))
                .order_by("created_at", direction=self._firestore.Query.DESCENDING)
                .limit(limit)
            )
            events.extend(d.to_dict() or {} for d in q.stream())
        events.sort(key=lambda e: _ensure_utc(e.get("created_at")), reverse=True)
        return events[:limit]

    def add_notification(self, notification: dict[str, Any]) -> dict[str, Any]:
        self._db.collection("notifications").document(notification["id"]).set(notification)
        return notification

    def list_notifications(self, user_id: str, limit: int = 30) -> list[dict[str, Any]]:
        query = (
            self._db.collection("notifications")
            .where(filter=self._FieldFilter("user_id", "==", user_id))
            .order_by("created_at", direction=self._firestore.Query.DESCENDING)
            .limit(max(1, min(50, limit)))
        )
        return [d.to_dict() or {} for d in query.stream()]

    def mark_notification_read(self, notification_id: str, user_id: str) -> bool:
        ref = self._db.collection("notifications").document(notification_id)
        snap = ref.get()
        if not snap.exists or (snap.to_dict() or {}).get("user_id") != user_id:
            return False
        ref.update({"read": True})
        return True

    def create_abuse_report(self, abuse: dict[str, Any]) -> dict[str, Any]:
        self._db.collection("abuse_reports").document(abuse["id"]).set(abuse)
        return abuse

    def get_abuse_report(self, abuse_id: str) -> dict[str, Any] | None:
        snap = self._db.collection("abuse_reports").document(abuse_id).get()
        return cast(dict[str, Any], snap.to_dict()) if snap.exists else None

    def list_abuse_reports(self, limit: int = 50) -> list[dict[str, Any]]:
        query = (
            self._db.collection("abuse_reports")
            .order_by("created_at", direction=self._firestore.Query.DESCENDING)
            .limit(max(1, min(100, limit)))
        )
        return [d.to_dict() or {} for d in query.stream()]

    def resolve_abuse_report(self, abuse_id: str, status: str, reviewer_uid: str) -> dict[str, Any] | None:
        ref = self._db.collection("abuse_reports").document(abuse_id)
        try:
            ref.update({"status": status, "reviewed_by_uid": reviewer_uid})
        except Exception:
            if not ref.get().exists:
                return None
            raise
        snap = ref.get()
        return cast(dict[str, Any], snap.to_dict()) if snap.exists else None

    def get_user_role(self, uid: str) -> Role | None:
        snap = self._db.collection("user_roles").document(uid).get()
        if not snap.exists:
            return None
        raw = str((snap.to_dict() or {}).get("role", Role.STUDENT.value))
        try:
            return Role(raw)
        except ValueError:
            return Role.STUDENT

    def set_user_fcm_token(self, uid: str, fcm_token: str) -> None:
        self._db.collection("fcm_tokens").document(uid).set({"token": fcm_token, "updated_at": datetime.now(UTC)})

    def get_user_fcm_token(self, uid: str) -> str | None:
        snap = self._db.collection("fcm_tokens").document(uid).get()
        if not snap.exists:
            return None
        return str((snap.to_dict() or {}).get("token", "")) or None

    def count_found_reports(self) -> int:
        query = self._db.collection("reports").where(
            filter=self._FieldFilter("report_type", "==", ReportType.FOUND.value)
        )
        return self._count_query(query)

    def expire_stale_pickups(self, now: datetime) -> list[dict[str, Any]]:
        now_utc = _ensure_utc(now)
        query = (
            self._db.collection("pickups")
            .where(filter=self._FieldFilter("state", "==", CaseState.PICKUP_ARRANGED.value))
            .where(filter=self._FieldFilter("expires_at", "<=", now_utc))
            .limit(50)
        )
        expired: list[dict[str, Any]] = []
        for doc in query.stream():
            transaction = self._db.transaction()

            @self._firestore.transactional
            def _expire(tx: Any, pickup_id: str = doc.id) -> dict[str, Any] | None:
                p_ref = self._db.collection("pickups").document(pickup_id)
                snap = p_ref.get(transaction=tx)
                if not snap.exists:
                    return None
                rec = dict(snap.to_dict() or {})
                if rec.get("state") != CaseState.PICKUP_ARRANGED.value or rec.get("redeemed"):
                    return None
                tx.update(p_ref, {"state": CaseState.EXPIRED.value, "sealed_token": None})
                tx.update(
                    self._db.collection("claims").document(rec["claim_id"]),
                    {"state": CaseState.EXPIRED.value, "updated_at": now_utc},
                )
                tx.update(
                    self._db.collection("reports").document(rec["lost_report_id"]),
                    {"state": CaseState.EXPIRED.value, "updated_at": now_utc},
                )
                tx.update(
                    self._db.collection("reports").document(rec["found_report_id"]),
                    {"state": CaseState.REPORTED.value, "updated_at": now_utc},
                )
                rec["state"] = CaseState.EXPIRED.value
                return rec

            done = _expire(transaction)
            if done is not None:
                expired.append(done)
        return expired

    def transition_case_state(self, report_id: str, target: CaseState) -> dict[str, Any] | None:
        ref = self._db.collection("reports").document(report_id)
        transaction = self._db.transaction()

        @self._firestore.transactional
        def _tx(tx: Any) -> dict[str, Any] | None:
            snap = ref.get(transaction=tx)
            if not snap.exists:
                return None
            rec = dict(snap.to_dict() or {})
            assert_transition(CaseState(rec["state"]), target)
            now = datetime.now(UTC)
            tx.update(ref, {"state": target.value, "updated_at": now})
            rec["state"] = target.value
            rec["updated_at"] = now
            return rec

        return cast(dict[str, Any] | None, _tx(transaction))

    def get_cached_attributes(self, content_hash: str) -> dict[str, Any] | None:
        snap = self._db.collection("ai_attribute_cache").document(content_hash).get()
        return cast(dict[str, Any], snap.to_dict()) if snap.exists else None

    def set_cached_attributes(self, content_hash: str, attrs: dict[str, Any]) -> None:
        self._db.collection("ai_attribute_cache").document(content_hash).set(attrs)
