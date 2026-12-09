"""Workflow orchestration service connecting repositories, AI, media, matching, and security."""

from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from app.adapters.ai import AttributeExtractor
from app.adapters.notifications import NotificationService
from app.adapters.storage import MediaStorage
from app.adapters.tasks import TaskDispatcher
from app.config import Settings
from app.domain.matching import rank_matches, record_to_matchable
from app.domain.media import validate_and_sanitize_image
from app.domain.state_machine import assert_transition
from app.domain.verification import evaluate_claim_answers
from app.repositories.base import Repository
from app.schemas.auth import AuthenticatedUser
from app.schemas.claims import ClaimPublicResponse, StaffClaimSummary
from app.schemas.common import (
    CampusArea,
    CaseEventResponse,
    CaseState,
    ItemCategory,
    LocationPrecision,
    ReportType,
    Role,
)
from app.schemas.matches import AbuseReportResponse, MatchListResponse
from app.schemas.pickups import PickupStatusResponse
from app.schemas.reports import (
    ExtractedAttributes,
    ReportAttributesUpdateRequest,
    ReportCreateRequest,
    ReportOwnerView,
)
from app.security.auth import (
    PermissionDeniedError,
    generate_pickup_token,
    hash_pickup_token,
    seal_pickup_token,
    unseal_pickup_token,
)
from app.security.rate_limit import RateLimiter
from app.security.sanitize import sanitize_public_description

logger = logging.getLogger(__name__)


class DomainNotFoundError(LookupError):
    """Raised when a requested resource does not exist."""


class DomainValidationError(ValueError):
    """Raised when business invariants reject a request."""


class WorkflowService:
    """Coordinates all FindIt Detective workflows with server-enforced authorization."""

    def __init__(
        self,
        *,
        settings: Settings,
        repo: Repository,
        extractor: AttributeExtractor,
        storage: MediaStorage,
        tasks: TaskDispatcher,
        notifications: NotificationService,
        rate_limiter: RateLimiter,
    ) -> None:
        self.settings = settings
        self.repo = repo
        self.extractor = extractor
        self.storage = storage
        self.tasks = tasks
        self.notifications = notifications
        self.rate_limiter = rate_limiter

    def _record_event(
        self, *, case_id: str, event_type: str, message: str, actor_role: Role
    ) -> CaseEventResponse:
        ev = {
            "id": f"EV-{uuid.uuid4().hex[:10]}",
            "case_id": case_id,
            "event_type": event_type,
            "message": message,
            "actor_role": actor_role.value,
            "created_at": datetime.now(UTC),
        }
        self.repo.add_event(ev)
        return CaseEventResponse(**ev)

    def _notify_user(
        self, *, user_id: str, title: str, body: str, case_id: str, dedupe_key: str
    ) -> None:
        if not self.notifications.should_send(dedupe_key):
            return
        payload = self.notifications.create_notification_payload(
            notif_id=f"NT-{uuid.uuid4().hex[:10]}",
            user_id=user_id,
            title=title,
            body=body,
            case_id=case_id,
        )
        self.repo.add_notification(payload)
        fcm_token = self.repo.get_user_fcm_token(user_id)
        self.notifications.send_push_if_enabled(fcm_token=fcm_token, title=title, body=body)

    def to_owner_view(self, rec: dict[str, Any], *, viewer: AuthenticatedUser) -> ReportOwnerView:
        is_staff = viewer.role in {Role.STAFF, Role.ADMIN}
        is_owner = rec["owner_uid"] == viewer.uid
        if not (is_staff or is_owner):
            raise PermissionDeniedError("You are not authorized to inspect this report.")
        return ReportOwnerView(
            id=rec["id"],
            owner_uid=rec["owner_uid"],
            report_type=ReportType(rec["report_type"]),
            category=ItemCategory(rec["category"]),
            area=CampusArea(rec["area"]),
            hours_ago=float(rec["hours_ago"]),
            has_photo=bool(rec.get("has_photo", False)),
            state=CaseState(rec["state"]),
            created_at=rec["created_at"],
            updated_at=rec["updated_at"],
            sanitized_description=rec["sanitized_description"],
            location_precision=LocationPrecision(rec["location_precision"]),
            extracted_attributes=ExtractedAttributes(**(rec.get("extracted_attributes") or {})),
            photo_redacted_available=bool(rec.get("photo_thumb_key")),
            exact_location_note=rec.get("exact_location_note") if (is_staff or is_owner) else None,
            verification_questions=list(rec.get("verification_questions") or []),
        )

    async def submit_report(
        self,
        *,
        user: AuthenticatedUser,
        payload: ReportCreateRequest,
        photo_bytes: bytes | None = None,
        photo_mime: str | None = None,
    ) -> ReportOwnerView:
        self.rate_limiter.check_and_record(
            "report_create",
            user.uid,
            limit=12,
            window_seconds=600,
        )

        sanitized_desc, was_redacted = sanitize_public_description(payload.description)
        if len(sanitized_desc) < 12:
            raise DomainValidationError(
                "Description must retain at least 12 characters after sanitization."
            )

        object_key: str | None = None
        thumb_key: str | None = None
        clean_photo_bytes: bytes | None = None
        clean_mime: str | None = None

        if photo_bytes is not None:
            sanitized_media = validate_and_sanitize_image(
                photo_bytes,
                photo_mime,
                max_bytes=self.settings.max_upload_bytes,
                max_dimension=self.settings.max_image_dimension,
            )
            object_key = sanitized_media.object_key
            thumb_key = sanitized_media.thumbnail_key
            clean_photo_bytes = sanitized_media.clean_bytes
            clean_mime = sanitized_media.mime_type
            self.storage.put_object(object_key, clean_photo_bytes, clean_mime)
            self.storage.put_object(thumb_key, sanitized_media.thumbnail_bytes, "image/webp")

        # Deduplicate repeated identical image/description extraction using sha256 content hash.
        hasher = hashlib.sha256()
        hasher.update(f"{payload.category.value}:{sanitized_desc}:".encode())
        if clean_photo_bytes:
            hasher.update(clean_photo_bytes)
        content_hash = hasher.hexdigest()

        cached_attrs = self.repo.get_cached_attributes(content_hash)
        if cached_attrs is not None:
            attrs = ExtractedAttributes(**cached_attrs)
        else:
            attrs = await self.extractor.extract(
                category=payload.category.value,
                description=sanitized_desc,
                image_bytes=clean_photo_bytes,
                image_mime=clean_mime,
            )
            # Never cache transient fallback errors/timeouts in shared attribute cache
            if attrs.source in {"vertex_ai_gemini", "demo_adapter"}:
                self.repo.set_cached_attributes(content_hash, attrs.model_dump())

        questions: list[str] = []
        expected_answers: list[str] = []
        if payload.report_type == ReportType.FOUND:
            if payload.verification_answer_1.strip():
                q1 = (
                    payload.verification_question_1.strip()
                    or "Which private detail identifies this item?"
                )
                questions.append(q1)
                expected_answers.append(payload.verification_answer_1.strip())
            if payload.verification_answer_2.strip():
                q2 = (
                    payload.verification_question_2.strip()
                    or "What distinctive mark or colour is on it?"
                )
                questions.append(q2)
                expected_answers.append(payload.verification_answer_2.strip())

        now = datetime.now(UTC)
        prefix = "L" if payload.report_type == ReportType.LOST else "F"
        report_id = f"{prefix}-{uuid.uuid4().hex[:6].upper()}"
        record: dict[str, Any] = {
            "id": report_id,
            "owner_uid": user.uid,
            "report_type": payload.report_type.value,
            "category": payload.category.value,
            "sanitized_description": sanitized_desc,
            "hours_ago": payload.hours_ago,
            "area": payload.area.value,
            "location_precision": payload.location_precision.value,
            "exact_location_note": (
                payload.exact_location_note.strip()
                if payload.location_precision != LocationPrecision.AREA_ONLY
                else ""
            ),
            "has_photo": object_key is not None,
            "photo_mime_type": clean_mime,
            "photo_object_key": object_key,
            "photo_thumb_key": thumb_key,
            "state": CaseState.REPORTED.value,
            "extracted_attributes": attrs.model_dump(),
            "verification_questions": questions,
            "created_at": now,
            "updated_at": now,
        }

        created = self.repo.create_report(record, expected_answers)
        redaction_note = " Sensitive numbers/contacts were redacted." if was_redacted else ""
        self._record_event(
            case_id=report_id,
            event_type="report_submitted",
            message=(
                f"{payload.report_type.value} {payload.category.value} report validated and "
                f"stored privately.{redaction_note}"
            ),
            actor_role=user.role,
        )

        if payload.report_type == ReportType.LOST:
            await self.tasks.enqueue_match_job(
                report_id=report_id,
                idempotency_key=f"match-{report_id}-initial",
            )
        else:
            self._notify_user(
                user_id=user.uid,
                title="Found report recorded",
                body=(
                    f"Your {payload.category.value} found report ({report_id}) "
                    "is stored privately for matching."
                ),
                case_id=report_id,
                dedupe_key=f"found-created-{report_id}",
            )

        refreshed = self.repo.get_report(report_id) or created
        return self.to_owner_view(refreshed, viewer=user)

    async def process_match_job(self, report_id: str, idempotency_key: str) -> MatchListResponse | None:
        """Idempotent background job handler that runs bounded matching for a Lost report."""
        _ = idempotency_key
        lost_rec = self.repo.get_report(report_id)
        if lost_rec is None or lost_rec["report_type"] != ReportType.LOST.value:
            return None
        match_resp = self.find_matches_for_lost_report(
            report_id=report_id,
            actor_uid=lost_rec["owner_uid"],
            role=Role.STAFF,
        )
        if match_resp.candidates and lost_rec["state"] == CaseState.REPORTED.value:
            self.repo.transition_case_state(report_id, CaseState.POSSIBLE_MATCH)
            self._record_event(
                case_id=report_id,
                event_type="matches_found",
                message=(
                    f"Searched {match_resp.bounded_candidate_count} bounded "
                    f"{lost_rec['category']} candidates in {match_resp.search_latency_ms} ms; "
                    f"{len(match_resp.candidates)} leads ranked."
                ),
                actor_role=Role.STAFF,
            )
            self._notify_user(
                user_id=lost_rec["owner_uid"],
                title="Possible match found",
                body=f"We found {len(match_resp.candidates)} possible match lead(s) for {report_id}.",
                case_id=report_id,
                dedupe_key=f"match-found-{report_id}-{len(match_resp.candidates)}",
            )
        return match_resp

    def update_extracted_attributes(
        self,
        *,
        user: AuthenticatedUser,
        report_id: str,
        payload: ReportAttributesUpdateRequest,
    ) -> ReportOwnerView:
        rec = self.repo.get_report(report_id)
        if rec is None:
            raise DomainNotFoundError("Report not found.")
        if rec["owner_uid"] != user.uid and user.role not in {Role.STAFF, Role.ADMIN}:
            raise PermissionDeniedError("Only the report owner or staff can edit attributes.")

        attrs = dict(rec.get("extracted_attributes") or {})
        attrs["color"] = payload.color.strip().lower()
        attrs["material_or_brand"] = payload.material_or_brand.strip().lower()
        attrs["distinctive_feature"] = payload.distinctive_feature.strip().lower()
        attrs["low_confidence"] = False
        attrs["warning"] = None
        updated = self.repo.update_report(report_id, {"extracted_attributes": attrs})
        if updated is None:
            raise DomainNotFoundError("Report not found.")

        self._record_event(
            case_id=report_id,
            event_type="attributes_confirmed",
            message="User reviewed and confirmed item attributes.",
            actor_role=user.role,
        )

        # Re-run bounded match search if report is in REPORTED or POSSIBLE_MATCH
        if rec["report_type"] == ReportType.LOST.value and rec["state"] in {
            CaseState.REPORTED.value,
            CaseState.POSSIBLE_MATCH.value,
        }:
            resp = self.find_matches_for_lost_report(
                report_id=report_id, actor_uid=user.uid, role=user.role
            )
            if resp.candidates and rec["state"] == CaseState.REPORTED.value:
                self.repo.transition_case_state(report_id, CaseState.POSSIBLE_MATCH)
                updated = self.repo.get_report(report_id) or updated

        return self.to_owner_view(updated, viewer=user)

    def find_matches_for_lost_report(
        self,
        *,
        report_id: str,
        actor_uid: str,
        role: Role,
    ) -> MatchListResponse:
        lost_rec = self.repo.get_report(report_id)
        if lost_rec is None:
            raise DomainNotFoundError("Lost report not found.")
        if lost_rec["owner_uid"] != actor_uid and role not in {Role.STAFF, Role.ADMIN}:
            raise PermissionDeniedError("You are not authorized to view matches for this report.")
        if lost_rec["report_type"] != ReportType.LOST.value:
            raise DomainValidationError("Matches can only be searched for a Lost report.")

        lost = record_to_matchable(lost_rec)
        bounded_found_dicts = self.repo.list_bounded_found_reports(category=lost.category, limit=100)
        found_pool = [record_to_matchable(d) for d in bounded_found_dicts]
        dismissed_ids = self.repo.get_dismissed_found_ids(report_id, lost_rec["owner_uid"])
        candidates, bounded_count, latency_ms = rank_matches(
            lost,
            found_pool,
            dismissed_found_ids=dismissed_ids,
        )
        visible_candidates = [c for c in candidates if not c.dismissed]
        return MatchListResponse(
            lost_report_id=report_id,
            searched_pool_size=self.repo.count_found_reports(),
            bounded_candidate_count=bounded_count,
            search_latency_ms=latency_ms,
            candidates=visible_candidates,
        )

    def dismiss_match(
        self, *, user: AuthenticatedUser, lost_report_id: str, found_report_id: str
    ) -> None:
        lost_rec = self.repo.get_report(lost_report_id)
        if lost_rec is None:
            raise DomainNotFoundError("Lost report not found.")
        if lost_rec["owner_uid"] != user.uid and user.role not in {Role.STAFF, Role.ADMIN}:
            raise PermissionDeniedError("Only the report owner can dismiss matches.")
        self.repo.dismiss_match(lost_report_id, found_report_id, user.uid)
        self._record_event(
            case_id=lost_report_id,
            event_type="match_dismissed",
            message=f"Match suggestion {found_report_id} dismissed by user.",
            actor_role=user.role,
        )

    def submit_claim(
        self,
        *,
        user: AuthenticatedUser,
        lost_report_id: str,
        found_report_id: str,
        answers: list[str],
    ) -> ClaimPublicResponse:
        self.rate_limiter.check_and_record(
            "claim_attempt",
            user.uid,
            limit=6,
            window_seconds=900,
        )

        lost_rec = self.repo.get_report(lost_report_id)
        found_rec = self.repo.get_report(found_report_id)
        if lost_rec is None or found_rec is None:
            raise DomainNotFoundError("Lost or found report not found.")
        if lost_rec["owner_uid"] != user.uid:
            raise PermissionDeniedError("You can only file a claim for your own lost report.")
        if found_rec["report_type"] != ReportType.FOUND.value:
            raise DomainValidationError("Target item must be a Found report.")
        if CaseState(found_rec["state"]) not in {CaseState.REPORTED, CaseState.POSSIBLE_MATCH}:
            raise DomainValidationError(
                "This found item is already reserved for pickup or closed."
            )
        if CaseState(lost_rec["state"]) not in {CaseState.REPORTED, CaseState.POSSIBLE_MATCH}:
            raise DomainValidationError(
                f"Report is already in state {lost_rec['state']} and cannot accept a new claim."
            )

        # Atomic per-(found_report_id, user_uid) attempt limit prevents multi-lost-report brute force
        allowed, attempts_now = self.repo.check_and_increment_claim_attempts(
            found_report_id,
            user.uid,
            max_attempts=self.settings.max_claim_attempts,
        )
        if not allowed:
            raise DomainValidationError(
                "Maximum verification attempts reached for this item. "
                "Please visit the campus lost-and-found desk in person."
            )

        expected = self.repo.get_expected_answers(found_report_id)
        evaluation = evaluate_claim_answers(answers, expected)

        if evaluation.total_questions > 0 and evaluation.matched_count == 0:
            self._record_event(
                case_id=lost_report_id,
                event_type="claim_attempt_failed",
                message=(
                    f"Claim verification attempt {attempts_now} of "
                    f"{self.settings.max_claim_attempts} did not match."
                ),
                actor_role=user.role,
            )
            remaining = max(0, self.settings.max_claim_attempts - attempts_now)
            raise DomainValidationError(
                f"Those details do not match our protected record. {remaining} attempt(s) left."
                if remaining > 0
                else "Maximum verification attempts reached for this item. Please visit the campus desk in person."
            )

        match_resp = self.find_matches_for_lost_report(
            report_id=lost_report_id, actor_uid=user.uid, role=user.role
        )
        sim_score = next(
            (c.score for c in match_resp.candidates if c.found_report_id == found_report_id),
            0,
        )

        assert_transition(CaseState(lost_rec["state"]), CaseState.CLAIM_REVIEW)
        self.repo.transition_case_state(lost_report_id, CaseState.CLAIM_REVIEW)

        now = datetime.now(UTC)
        claim_id = f"CL-{uuid.uuid4().hex[:6].upper()}"
        claim_doc = {
            "id": claim_id,
            "lost_report_id": lost_report_id,
            "found_report_id": found_report_id,
            "claimant_uid": user.uid,
            "found_category": found_rec["category"],
            "found_area": found_rec["area"],
            "state": CaseState.CLAIM_REVIEW.value,
            "attempts_used": attempts_now,
            "attempts_remaining": max(0, self.settings.max_claim_attempts - attempts_now),
            "verification_band": evaluation.verification_band,
            "matched_answer_count": evaluation.matched_count,
            "total_questions": evaluation.total_questions,
            "similarity_score": sim_score,
            "staff_note": None,
            "reviewed_by_uid": None,
            "created_at": now,
            "updated_at": now,
        }
        self.repo.create_claim(claim_doc)
        self._record_event(
            case_id=lost_report_id,
            event_type="claim_submitted",
            message=(
                f"Claim {claim_id} queued for staff review "
                f"(verification status: {evaluation.verification_band})."
            ),
            actor_role=user.role,
        )
        self._notify_user(
            user_id=user.uid,
            title="Claim sent for staff review",
            body=f"Claim {claim_id} is awaiting campus staff verification.",
            case_id=lost_report_id,
            dedupe_key=f"claim-submitted-{claim_id}",
        )
        return self.to_claim_public(claim_doc)

    def to_claim_public(self, doc: dict[str, Any]) -> ClaimPublicResponse:
        return ClaimPublicResponse(
            id=doc["id"],
            lost_report_id=doc["lost_report_id"],
            found_report_id=doc["found_report_id"],
            claimant_uid=doc["claimant_uid"],
            found_category=ItemCategory(doc["found_category"]),
            found_area=CampusArea(doc["found_area"]),
            state=CaseState(doc["state"]),
            attempts_used=int(doc["attempts_used"]),
            attempts_remaining=int(doc["attempts_remaining"]),
            verification_band=str(doc["verification_band"]),
            created_at=doc["created_at"],
            updated_at=doc["updated_at"],
        )

    def list_staff_claims(self, *, staff_user: AuthenticatedUser) -> list[StaffClaimSummary]:
        if staff_user.role not in {Role.STAFF, Role.ADMIN}:
            raise PermissionDeniedError("Staff or admin role required.")
        docs = self.repo.list_claims_for_staff()
        summaries: list[StaffClaimSummary] = []
        for d in docs:
            lost = self.repo.get_report(d["lost_report_id"]) or {}
            found = self.repo.get_report(d["found_report_id"]) or {}
            lost_attrs = lost.get("extracted_attributes") or {}
            found_attrs = found.get("extracted_attributes") or {}
            summaries.append(
                StaffClaimSummary(
                    **self.to_claim_public(d).model_dump(),
                    matched_answer_count=int(d["matched_answer_count"]),
                    total_questions=int(d["total_questions"]),
                    similarity_score=int(d["similarity_score"]),
                    lost_description=str(lost.get("sanitized_description", "")),
                    found_description=str(found.get("sanitized_description", "")),
                    lost_has_photo=bool(lost.get("photo_object_key")),
                    found_has_photo=bool(found.get("photo_object_key")),
                    lost_color=str(lost_attrs.get("color", "")),
                    found_color=str(found_attrs.get("color", "")),
                    staff_note=d.get("staff_note"),
                    reviewed_by_uid=d.get("reviewed_by_uid"),
                )
            )
        return summaries

    def decide_claim(
        self,
        *,
        staff_user: AuthenticatedUser,
        claim_id: str,
        decision: str,
        note: str,
        reveal_exact_location: bool,
    ) -> tuple[ClaimPublicResponse, PickupStatusResponse | None]:
        if staff_user.role not in {Role.STAFF, Role.ADMIN}:
            raise PermissionDeniedError(
                "Only campus staff or admins can approve, dispute, or reject claims."
            )
        claim = self.repo.get_claim(claim_id)
        if claim is None:
            raise DomainNotFoundError("Claim not found.")

        current_state = CaseState(claim["state"])
        if decision == "approve":
            raw_token = generate_pickup_token()
            token_hash = hash_pickup_token(raw_token, self.settings.pickup_token_hmac_secret)
            sealed = seal_pickup_token(raw_token, self.settings.pickup_token_hmac_secret)
            now = datetime.now(UTC)
            expires_at = now + timedelta(seconds=self.settings.pickup_ttl_seconds)
            found_rec = self.repo.get_report(claim["found_report_id"])
            exact_note = (
                (found_rec or {}).get("exact_location_note") if reveal_exact_location else None
            )
            pickup_id = f"PK-{uuid.uuid4().hex[:6].upper()}"
            pickup_doc = {
                "id": pickup_id,
                "claim_id": claim_id,
                "lost_report_id": claim["lost_report_id"],
                "found_report_id": claim["found_report_id"],
                "claimant_uid": claim["claimant_uid"],
                "found_category": claim["found_category"],
                "found_area": claim["found_area"],
                "exact_location_note": exact_note,
                "state": CaseState.PICKUP_ARRANGED.value,
                "token_hash": token_hash,
                "sealed_token": sealed,
                "expires_at": expires_at,
                "claimant_confirmed": False,
                "staff_confirmed": False,
                "redeemed": False,
                "created_at": now,
            }
            updated_claim, created_pickup = self.repo.approve_claim_atomically(
                claim_id=claim_id,
                staff_uid=staff_user.uid,
                note=note,
                pickup_doc=pickup_doc,
            )
            self._record_event(
                case_id=claim["lost_report_id"],
                event_type="pickup_arranged",
                message=(
                    f"Staff approved claim {claim_id}. Single-use pickup token issued (10 min expiry)."
                ),
                actor_role=staff_user.role,
            )
            self._notify_user(
                user_id=claim["claimant_uid"],
                title="Claim approved — pickup ready",
                body=(
                    f"Your claim {claim_id} was approved. Present your single-use pickup code at the desk."
                ),
                case_id=claim["lost_report_id"],
                dedupe_key=f"claim-approved-{claim_id}",
            )
            return self.to_claim_public(updated_claim), self._to_pickup_response(
                created_pickup, viewer=staff_user, override_token=None
            )

        target = CaseState.DISPUTED if decision == "dispute" else CaseState.REJECTED
        assert_transition(current_state, target)
        self.repo.transition_case_state(claim["lost_report_id"], target)
        updated = self.repo.update_claim(
            claim_id,
            {
                "state": target.value,
                "staff_note": note,
                "reviewed_by_uid": staff_user.uid,
            },
        )
        if updated is None:
            raise DomainNotFoundError("Claim not found.")
        self._record_event(
            case_id=claim["lost_report_id"],
            event_type=f"claim_{decision}",
            message=f"Staff marked claim {claim_id} as {target.value}. Item remains secured.",
            actor_role=staff_user.role,
        )
        self._notify_user(
            user_id=claim["claimant_uid"],
            title=f"Claim {target.value}",
            body=f"Campus staff marked claim {claim_id} as {target.value}.",
            case_id=claim["lost_report_id"],
            dedupe_key=f"claim-{target.value}-{claim_id}",
        )
        return self.to_claim_public(updated), None

    def _to_pickup_response(
        self,
        doc: dict[str, Any],
        *,
        viewer: AuthenticatedUser,
        override_token: str | None = None,
    ) -> PickupStatusResponse:
        is_claimant = doc["claimant_uid"] == viewer.uid
        token_to_show: str | None = None
        if override_token is not None and is_claimant:
            token_to_show = override_token
        elif (
            is_claimant
            and doc["state"] == CaseState.PICKUP_ARRANGED.value
            and not doc["redeemed"]
            and doc.get("sealed_token")
        ):
            try:
                token_to_show = unseal_pickup_token(
                    str(doc["sealed_token"]),
                    self.settings.pickup_token_hmac_secret,
                )
            except Exception:
                token_to_show = None

        qr_payload = (
            f"findit://pickup?pickup_id={doc['id']}&token={token_to_show}"
            if token_to_show
            else None
        )
        return PickupStatusResponse(
            id=doc["id"],
            claim_id=doc["claim_id"],
            lost_report_id=doc["lost_report_id"],
            found_report_id=doc["found_report_id"],
            found_category=ItemCategory(doc["found_category"]),
            found_area=CampusArea(doc["found_area"]),
            exact_location_note=doc.get("exact_location_note"),
            state=CaseState(doc["state"]),
            pickup_token=token_to_show,
            qr_payload=qr_payload,
            expires_at=doc["expires_at"],
            claimant_confirmed=bool(doc["claimant_confirmed"]),
            staff_confirmed=bool(doc["staff_confirmed"]),
            redeemed=bool(doc["redeemed"]),
            created_at=doc["created_at"],
        )

    def list_pickups(self, *, user: AuthenticatedUser) -> list[PickupStatusResponse]:
        self._sweep_expired_pickups()
        if user.role in {Role.STAFF, Role.ADMIN}:
            docs = self.repo.list_active_pickups()
        else:
            docs = self.repo.list_pickups_for_user(user.uid)
        return [self._to_pickup_response(d, viewer=user) for d in docs]

    def _sweep_expired_pickups(self) -> None:
        expired = self.repo.expire_stale_pickups(datetime.now(UTC))
        for p in expired:
            self._record_event(
                case_id=p["lost_report_id"],
                event_type="pickup_expired",
                message=f"Pickup {p['id']} expired unused.",
                actor_role=Role.STAFF,
            )

    def confirm_pickup_side(
        self, *, user: AuthenticatedUser, pickup_id: str
    ) -> PickupStatusResponse:
        self._sweep_expired_pickups()
        doc = self.repo.get_pickup(pickup_id)
        if doc is None:
            raise DomainNotFoundError("Pickup not found.")
        is_staff = user.role in {Role.STAFF, Role.ADMIN}
        is_claimant = doc["claimant_uid"] == user.uid
        if not (is_staff or is_claimant):
            raise PermissionDeniedError("Not authorized to confirm this pickup.")

        updated = self.repo.confirm_pickup_side_atomically(
            pickup_id=pickup_id,
            is_staff=is_staff,
            now=datetime.now(UTC),
        )
        self._record_event(
            case_id=updated["lost_report_id"],
            event_type="pickup_side_confirmed",
            message=(
                f"{'Staff' if is_staff else 'Claimant'} confirmed handoff readiness for {pickup_id}."
            ),
            actor_role=user.role,
        )

        if updated.get("redeemed"):
            self._record_event(
                case_id=updated["lost_report_id"],
                event_type="item_returned",
                message=(
                    f"Dual confirmation complete. Pickup {pickup_id} retired and item marked Returned."
                ),
                actor_role=user.role,
            )
            self._notify_user(
                user_id=updated["claimant_uid"],
                title="Item returned",
                body=f"Case {updated['lost_report_id']} is closed. Pickup token retired.",
                case_id=updated["lost_report_id"],
                dedupe_key=f"returned-{pickup_id}",
            )

        return self._to_pickup_response(updated, viewer=user)

    def redeem_pickup_with_token(
        self,
        *,
        staff_user: AuthenticatedUser,
        pickup_id: str,
        raw_token: str,
    ) -> dict[str, Any]:
        if staff_user.role not in {Role.STAFF, Role.ADMIN}:
            raise PermissionDeniedError("Only campus staff can redeem a pickup token at the desk.")
        token_hash = hash_pickup_token(raw_token, self.settings.pickup_token_hmac_secret)
        redeemed = self.repo.redeem_pickup_atomically(
            pickup_id=pickup_id,
            token_hash=token_hash,
            now=datetime.now(UTC),
        )
        self._record_event(
            case_id=redeemed["lost_report_id"],
            event_type="pickup_token_redeemed",
            message=(
                f"Single-use token verified and redeemed at desk for {pickup_id}. Case closed."
            ),
            actor_role=staff_user.role,
        )
        self._notify_user(
            user_id=redeemed["claimant_uid"],
            title="Item returned",
            body=f"Pickup {pickup_id} verified at desk and marked Returned.",
            case_id=redeemed["lost_report_id"],
            dedupe_key=f"returned-token-{pickup_id}",
        )
        return redeemed

    def cancel_pickup(self, *, user: AuthenticatedUser, pickup_id: str) -> PickupStatusResponse:
        doc = self.repo.get_pickup(pickup_id)
        if doc is None:
            raise DomainNotFoundError("Pickup not found.")
        if doc["claimant_uid"] != user.uid and user.role not in {Role.STAFF, Role.ADMIN}:
            raise PermissionDeniedError("Not authorized to cancel this pickup.")
        if doc["state"] != CaseState.PICKUP_ARRANGED.value or doc["redeemed"]:
            raise DomainValidationError("Only an active unredeemed pickup can be cancelled.")

        updated = self.repo.update_pickup(
            pickup_id,
            {"state": CaseState.CANCELLED.value, "sealed_token": None},
        )
        if updated is None:
            raise DomainNotFoundError("Pickup not found.")
        self.repo.update_claim(doc["claim_id"], {"state": CaseState.CANCELLED.value})
        self.repo.transition_case_state(doc["lost_report_id"], CaseState.POSSIBLE_MATCH)
        found = self.repo.get_report(doc["found_report_id"])
        if found and found["state"] == CaseState.PICKUP_ARRANGED.value:
            self.repo.transition_case_state(doc["found_report_id"], CaseState.REPORTED)
        self._record_event(
            case_id=doc["lost_report_id"],
            event_type="pickup_cancelled",
            message=(
                f"Pickup {pickup_id} cancelled; token invalidated and report returned to matching."
            ),
            actor_role=user.role,
        )
        return self._to_pickup_response(updated, viewer=user)

    def file_abuse_report(
        self,
        *,
        user: AuthenticatedUser,
        target_type: str,
        target_id: str,
        reason: str,
    ) -> AbuseReportResponse:
        self.rate_limiter.check_and_record(
            "abuse_report",
            user.uid,
            limit=5,
            window_seconds=600,
        )
        if target_type in {"report", "match"} and self.repo.get_report(target_id) is None:
            raise DomainNotFoundError("Target report does not exist.")
        if target_type == "pickup":
            pk = self.repo.get_pickup(target_id)
            if pk is None:
                raise DomainNotFoundError("Target pickup does not exist.")
            if pk["claimant_uid"] != user.uid and user.role not in {Role.STAFF, Role.ADMIN}:
                raise PermissionDeniedError("Not authorized to flag this pickup.")

        abuse_id = f"AB-{uuid.uuid4().hex[:6].upper()}"
        abuse = {
            "id": abuse_id,
            "target_type": target_type,
            "target_id": target_id,
            "reason": reason.strip(),
            "reporter_uid": user.uid,
            "status": "open",
            "created_at": datetime.now(UTC),
        }
        self.repo.create_abuse_report(abuse)
        # Log under isolated ABUSE-* case_id so callers cannot inject events into another user's timeline
        self._record_event(
            case_id=abuse_id,
            event_type="abuse_reported",
            message=f"Abuse report {abuse_id} submitted for {target_type} {target_id}.",
            actor_role=user.role,
        )
        return AbuseReportResponse(**abuse)

    def resolve_abuse_report(
        self,
        *,
        staff_user: AuthenticatedUser,
        abuse_id: str,
        status_value: str,
    ) -> AbuseReportResponse:
        if staff_user.role not in {Role.STAFF, Role.ADMIN}:
            raise PermissionDeniedError("Staff or admin role required.")
        updated = self.repo.resolve_abuse_report(abuse_id, status_value, staff_user.uid)
        if updated is None:
            raise DomainNotFoundError("Abuse report not found.")
        self._record_event(
            case_id=abuse_id,
            event_type="abuse_resolved",
            message=f"Staff marked abuse report {abuse_id} as {status_value}.",
            actor_role=staff_user.role,
        )
        return AbuseReportResponse(**updated)

    def get_authorized_photo_signed_url(
        self,
        *,
        user: AuthenticatedUser,
        report_id: str,
        thumbnail: bool = True,
    ) -> str | None:
        rec = self.repo.get_report(report_id)
        if rec is None:
            raise DomainNotFoundError("Report not found.")
        is_staff = user.role in {Role.STAFF, Role.ADMIN}
        is_owner = rec["owner_uid"] == user.uid
        if not (is_staff or is_owner):
            raise PermissionDeniedError("Photos are private before authorized approval.")
        key = rec.get("photo_thumb_key") if thumbnail else rec.get("photo_object_key")
        if not key:
            raise DomainNotFoundError("Photo not found.")
        return self.storage.get_signed_read_url(str(key), self.settings.signed_url_ttl_seconds)

    def get_authorized_photo_bytes(
        self,
        *,
        user: AuthenticatedUser,
        report_id: str,
        thumbnail: bool = True,
    ) -> tuple[bytes, str]:
        rec = self.repo.get_report(report_id)
        if rec is None:
            raise DomainNotFoundError("Report not found.")
        is_staff = user.role in {Role.STAFF, Role.ADMIN}
        is_owner = rec["owner_uid"] == user.uid
        if not (is_staff or is_owner):
            raise PermissionDeniedError("Full and thumbnail photos are private before authorized approval.")
        key = rec.get("photo_thumb_key") if thumbnail else rec.get("photo_object_key")
        if not key:
            raise DomainNotFoundError("Photo not found.")
        data = self.storage.get_bytes(str(key))
        if data is None:
            raise DomainNotFoundError("Photo bytes unavailable.")
        mime = "image/webp" if thumbnail else str(rec.get("photo_mime_type") or "image/jpeg")
        return data, mime

    def run_retention_sweep(self, *, admin_user: AuthenticatedUser) -> int:
        if admin_user.role != Role.ADMIN:
            raise PermissionDeniedError("Admin role required for retention cleanup.")
        cutoff = datetime.now(UTC) - timedelta(days=self.settings.retention_days)
        purged, media_keys = self.repo.purge_expired_reports(cutoff)
        for key in media_keys:
            try:
                self.storage.delete_object(key)
            except Exception as exc:
                logger.warning("Failed deleting expired media key=%s: %s", key, type(exc).__name__)
        self._record_event(
            case_id="SYSTEM",
            event_type="retention_sweep",
            message=(
                f"Retention sweep purged {purged} closed report(s) and {len(media_keys)} "
                f"media object(s) older than {self.settings.retention_days} days."
            ),
            actor_role=admin_user.role,
        )
        return purged
