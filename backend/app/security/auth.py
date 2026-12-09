"""Authentication, role enforcement, OIDC verification, and cryptographic pickup token helpers."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass
from typing import Any

from app.config import Settings
from app.schemas.auth import AuthenticatedUser
from app.schemas.common import Role


class AuthError(Exception):
    """Authentication failure (401)."""


class PermissionDeniedError(Exception):
    """Authorization failure (403)."""


@dataclass(frozen=True)
class DemoAccountRecord:
    uid: str
    email: str
    password: str
    display_name: str
    role: Role


# Clearly labeled non-production demo directory.
# Role authority always comes from this server-side record, never from client input.
DEMO_ACCOUNTS: dict[str, DemoAccountRecord] = {
    "student@demo.campus": DemoAccountRecord(
        uid="demo-student-1",
        email="student@demo.campus",
        password="demo-only",
        display_name="Maya Chen (Demo Student)",
        role=Role.STUDENT,
    ),
    "student2@demo.campus": DemoAccountRecord(
        uid="demo-student-2",
        email="student2@demo.campus",
        password="demo-only",
        display_name="Liam Patel (Demo Student 2)",
        role=Role.STUDENT,
    ),
    "staff@demo.campus": DemoAccountRecord(
        uid="demo-staff-1",
        email="staff@demo.campus",
        password="demo-only",
        display_name="Jordan Reyes (Demo Campus Staff)",
        role=Role.STAFF,
    ),
    "admin@demo.campus": DemoAccountRecord(
        uid="demo-admin-1",
        email="admin@demo.campus",
        password="demo-only",
        display_name="Sora Vance (Demo Admin)",
        role=Role.ADMIN,
    ),
}


def _b64u_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64u_decode(data: str) -> bytes:
    pad = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + pad)


def authenticate_demo_account(
    email: str, password: str, requested_persona: str
) -> AuthenticatedUser:
    """Validate demo credentials against server-side seeded demo accounts.

    Prevents privilege escalation: a student account cannot obtain staff/admin
    authority by sending persona="staff".
    """
    acct = DEMO_ACCOUNTS.get(email.strip().lower())
    if acct is None or not hmac.compare_digest(password, acct.password):
        raise AuthError("Invalid demo email or password.")

    req = requested_persona.strip().lower()
    if req in {"staff", "admin"} and acct.role == Role.STUDENT:
        raise PermissionDeniedError(
            "Student accounts cannot sign in with staff or admin authority. "
            "Use the seeded staff@demo.campus account for staff review."
        )
    if req == "admin" and acct.role != Role.ADMIN:
        raise PermissionDeniedError("Only admin accounts can assume admin role.")

    return AuthenticatedUser(
        uid=acct.uid,
        email=acct.email,
        display_name=acct.display_name,
        role=acct.role,
        auth_provider="demo",
    )


def issue_demo_token(user: AuthenticatedUser, secret: str, ttl_seconds: int = 3600 * 8) -> str:
    """Sign a compact HMAC-SHA256 demo session token."""
    header = _b64u_encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode("utf-8"))
    now = int(time.time())
    payload = _b64u_encode(
        json.dumps(
            {
                "sub": user.uid,
                "email": user.email,
                "name": user.display_name,
                "role": user.role.value,
                "provider": "demo",
                "iat": now,
                "exp": now + ttl_seconds,
            }
        ).encode("utf-8")
    )
    signing_input = f"{header}.{payload}".encode("ascii")
    sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64u_encode(sig)}"


def verify_demo_token(token: str, secret: str) -> AuthenticatedUser:
    """Verify HMAC-SHA256 demo token signature and expiration."""
    parts = token.split(".")
    if len(parts) != 3:
        raise AuthError("Malformed session token.")
    header_b64, payload_b64, sig_b64 = parts
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    try:
        actual_sig = _b64u_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, actual_sig):
            raise AuthError("Invalid session token signature.")
        payload: dict[str, Any] = json.loads(_b64u_decode(payload_b64))
    except AuthError:
        raise
    except Exception as exc:
        raise AuthError("Unable to decode session token.") from exc

    if int(payload.get("exp", 0)) < int(time.time()):
        raise AuthError("Session token has expired.")

    try:
        role = Role(str(payload["role"]))
    except ValueError as exc:
        raise AuthError("Invalid role claim in token.") from exc

    return AuthenticatedUser(
        uid=str(payload["sub"]),
        email=str(payload["email"]),
        display_name=str(payload.get("name", payload["email"])),
        role=role,
        auth_provider="demo",
    )


def verify_firebase_id_token(
    token: str, settings: Settings, role_lookup: Any = None
) -> AuthenticatedUser:
    """Verify a Firebase ID token in production mode using firebase_admin.

    Server-side `user_roles/{uid}` takes precedence over token custom claims so
    role revocations take effect immediately without waiting for token expiry.
    """
    try:
        import firebase_admin
        from firebase_admin import auth as fb_auth
    except ImportError as exc:
        raise AuthError("firebase-admin SDK is not installed for production verification.") from exc

    if not firebase_admin._apps:
        firebase_admin.initialize_app(options={"projectId": settings.firebase_project_id})

    try:
        decoded: dict[str, Any] = fb_auth.verify_id_token(token, check_revoked=True)
    except Exception as exc:
        raise AuthError("Invalid or revoked Firebase ID token.") from exc

    uid = str(decoded.get("uid", ""))
    email = str(decoded.get("email", ""))
    if not uid:
        raise AuthError("Firebase token missing uid.")

    # Trusted server-side role store overrides stale JWT custom claims on revocation.
    raw_role: Any = None
    if callable(role_lookup):
        raw_role = role_lookup(uid)
    if raw_role is None:
        raw_role = decoded.get("role")

    try:
        role = Role(str(raw_role or Role.STUDENT.value))
    except ValueError:
        role = Role.STUDENT

    return AuthenticatedUser(
        uid=uid,
        email=email,
        display_name=str(decoded.get("name") or email or uid),
        role=role,
        auth_provider="firebase",
    )


def verify_google_oidc_token(
    token: str,
    *,
    audience: str,
    expected_service_account: str = "",
) -> dict[str, Any]:
    """Verify a Google-signed OIDC ID token sent by Cloud Tasks to Cloud Run."""
    try:
        from google.auth.transport import requests as google_requests
        from google.oauth2 import id_token as google_id_token
    except ImportError as exc:
        raise AuthError("google-auth library unavailable for OIDC verification.") from exc

    try:
        claims = dict(
            google_id_token.verify_oauth2_token(  # type: ignore[no-untyped-call]
                token,
                google_requests.Request(),
                audience=audience or None,
            )
        )
    except Exception as exc:
        raise AuthError("Invalid Google OIDC token for internal task.") from exc

    issuer = str(claims.get("iss", ""))
    if issuer not in {"https://accounts.google.com", "accounts.google.com"}:
        raise AuthError("Untrusted OIDC token issuer.")

    if expected_service_account:
        email = str(claims.get("email", ""))
        if not claims.get("email_verified") or not hmac.compare_digest(
            email, expected_service_account
        ):
            raise PermissionDeniedError("OIDC caller service account is not authorized.")

    return claims


def verify_bearer_token(
    token: str, settings: Settings, role_lookup: Any = None
) -> AuthenticatedUser:
    """Verify incoming Bearer token according to runtime environment."""
    if not token:
        raise AuthError("Missing bearer token.")
    if settings.app_env == "production":
        return verify_firebase_id_token(token, settings, role_lookup=role_lookup)
    return verify_demo_token(token, settings.demo_auth_secret)


# --- Cryptographic single-use pickup token helpers (domain-separated keys) ---


def generate_pickup_token() -> str:
    """Generate a cryptographically random 128-bit single-use pickup token."""
    return f"FD-{secrets.token_urlsafe(18)}"


def hash_pickup_token(raw_token: str, secret: str) -> str:
    """Compute HMAC-SHA256 digest of a pickup token using a hash-dedicated subkey."""
    hash_subkey = hashlib.sha256(b"findit-token-hash-v1:" + secret.encode("utf-8")).digest()
    return hmac.new(
        hash_subkey,
        raw_token.strip().encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _seal_key(secret: str) -> bytes:
    return hashlib.sha256(b"findit-token-seal-v1:" + secret.encode("utf-8")).digest()


def _keystream(secret: bytes, nonce: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        block = hashlib.sha256(secret + nonce + counter.to_bytes(4, "big")).digest()
        out.extend(block)
        counter += 1
    return bytes(out[:length])


def seal_pickup_token(raw_token: str, secret: str) -> str:
    """AEAD-encrypt pickup token (AES-GCM via cryptography, with HMAC-CTR fallback)."""
    key = _seal_key(secret)
    pt = raw_token.encode("utf-8")
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        nonce = secrets.token_bytes(12)
        ct = AESGCM(key).encrypt(nonce, pt, b"findit-pickup-v1")
        return "v2." + _b64u_encode(nonce + ct)
    except ImportError:
        nonce = secrets.token_bytes(16)
        ks = _keystream(key, nonce, len(pt))
        ct = bytes(a ^ b for a, b in zip(pt, ks, strict=True))
        tag = hmac.new(key, b"findit-seal:" + nonce + ct, hashlib.sha256).digest()
        return _b64u_encode(nonce + tag + ct)


def unseal_pickup_token(sealed: str, secret: str) -> str:
    """Verify authenticity and decrypt sealed pickup token."""
    key = _seal_key(secret)
    if sealed.startswith("v2."):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        raw = _b64u_decode(sealed[3:])
        if len(raw) < 28:
            raise ValueError("Invalid sealed token")
        nonce, ct = raw[:12], raw[12:]
        return AESGCM(key).decrypt(nonce, ct, b"findit-pickup-v1").decode("utf-8")

    raw = _b64u_decode(sealed)
    if len(raw) < 48:
        raise ValueError("Invalid sealed token")
    nonce, tag, ct = raw[:16], raw[16:48], raw[48:]
    expected_tag = hmac.new(key, b"findit-seal:" + nonce + ct, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected_tag):
        raise ValueError("Sealed token authentication failed")
    ks = _keystream(key, nonce, len(ct))
    pt = bytes(a ^ b for a, b in zip(ct, ks, strict=True))
    return pt.decode("utf-8")
