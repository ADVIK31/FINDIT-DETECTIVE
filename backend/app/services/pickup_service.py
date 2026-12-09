"""Pickup token lifecycle, dual confirmation, redemption, and expiry handling."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from app.config import Settings
from app.repositories.base import Repository
from app.schemas.auth import AuthenticatedUser
from app.schemas.common import CampusArea, CaseState, ItemCategory, Role
from app.schemas.pickups import PickupStatusResponse
from app.security.auth import (
    PermissionDeniedError,
    generate_pickup_token,
    hash_pickup_token,
    seal_pickup_token,
    unseal_pickup_token,
)
from app.services.errors import DomainNotFoundError, DomainValidationError

logger = logging.getLogger(__name__)


class PickupWorkflow:
    """Manages short-lived single-use pickup passes and atomic redemption."""

    def __init__(
        self,
        *,
        settings: Settings,
        repo: Repository,
        record_event: Callable[..., Any],
        notify_user: Callable[..., Any],
    ) -> None:
        self._settings = settings
        self._repo = repo
        self._record_event = record_event
        self._notify_user = notify_user

    def build_approved_pickup_doc(
        self,
        *,
        claim_id: str,
        claim: dict[str, Any],
        reveal_exact_location: bool,
    ) -> dict[str, Any]:
        """Generate cryptographic pickup token, HMAC digest, and initial pickup record."""
        raw_token = generate_pickup_token()
        token_hash = hash_pickup_token(raw_token, self._settings.pickup_token_hmac_secret)
        sealed = seal_pickup_token(raw_token, self._settings.pickup_token_hmac_secret)
        now = datetime.now(UTC)
        expires_at = now + timedelta(seconds=self._settings.pickup_ttl_seconds)
        found_rec = self._repo.get_report(claim["found_report_id"])
        exact_note = (found_rec or {}).get("exact_location_note") if reveal_exact_location else None
        return {
            "id": f"PK-{uuid.uuid4().hex[:6].upper()}",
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

    def to_pickup_response(
        self,
        doc: dict[str, Any],
        *,
        viewer: AuthenticatedUser,
        override_token: str | None = None,
    ) -> PickupStatusResponse:
        """Render pickup pass status while unsealing the raw token only for its active claimant."""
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
                    self._settings.pickup_token_hmac_secret,
                )
            except Exception as exc:
                logger.warning("Unable to unseal pickup token (%s)", type(exc).__name__)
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

    def sweep_expired_pickups(self) -> None:
        expired = self._repo.expire_stale_pickups(datetime.now(UTC))
        for pickup in expired:
            self._record_event(
                case_id=pickup["lost_report_id"],
                event_type="pickup_expired",
                message=f"Pickup {pickup['id']} expired unused.",
                actor_role=Role.STAFF,
            )

    def list_pickups(self, *, user: AuthenticatedUser) -> list[PickupStatusResponse]:
        self.sweep_expired_pickups()
        if user.role in {Role.STAFF, Role.ADMIN}:
            docs = self._repo.list_active_pickups()
        else:
            docs = self._repo.list_pickups_for_user(user.uid)
        return [self.to_pickup_response(doc, viewer=user) for doc in docs]

    def confirm_pickup_side(
        self, *, user: AuthenticatedUser, pickup_id: str
    ) -> PickupStatusResponse:
        self.sweep_expired_pickups()
        doc = self._repo.get_pickup(pickup_id)
        if doc is None:
            raise DomainNotFoundError("Pickup not found.")
        is_staff = user.role in {Role.STAFF, Role.ADMIN}
        is_claimant = doc["claimant_uid"] == user.uid
        if not (is_staff or is_claimant):
            raise PermissionDeniedError("Not authorized to confirm this pickup.")

        updated = self._repo.confirm_pickup_side_atomically(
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

        return self.to_pickup_response(updated, viewer=user)

    def redeem_pickup_with_token(
        self,
        *,
        staff_user: AuthenticatedUser,
        pickup_id: str,
        raw_token: str,
    ) -> dict[str, Any]:
        if staff_user.role not in {Role.STAFF, Role.ADMIN}:
            raise PermissionDeniedError("Only campus staff can redeem a pickup token at the desk.")
        token_hash = hash_pickup_token(raw_token, self._settings.pickup_token_hmac_secret)
        redeemed = self._repo.redeem_pickup_atomically(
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
        doc = self._repo.get_pickup(pickup_id)
        if doc is None:
            raise DomainNotFoundError("Pickup not found.")
        if doc["claimant_uid"] != user.uid and user.role not in {Role.STAFF, Role.ADMIN}:
            raise PermissionDeniedError("Not authorized to cancel this pickup.")
        if doc["state"] != CaseState.PICKUP_ARRANGED.value or doc["redeemed"]:
            raise DomainValidationError("Only an active unredeemed pickup can be cancelled.")

        updated = self._repo.update_pickup(
            pickup_id,
            {"state": CaseState.CANCELLED.value, "sealed_token": None},
        )
        if updated is None:
            raise DomainNotFoundError("Pickup not found.")
        self._repo.update_claim(doc["claim_id"], {"state": CaseState.CANCELLED.value})
        self._repo.transition_case_state(doc["lost_report_id"], CaseState.POSSIBLE_MATCH)
        found = self._repo.get_report(doc["found_report_id"])
        if found and found["state"] == CaseState.PICKUP_ARRANGED.value:
            self._repo.transition_case_state(doc["found_report_id"], CaseState.REPORTED)
        self._record_event(
            case_id=doc["lost_report_id"],
            event_type="pickup_cancelled",
            message=(
                f"Pickup {pickup_id} cancelled; token invalidated and report returned to matching."
            ),
            actor_role=user.role,
        )
        return self.to_pickup_response(updated, viewer=user)
