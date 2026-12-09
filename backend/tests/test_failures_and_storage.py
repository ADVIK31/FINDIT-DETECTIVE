"""Failure-mode, signed GCS URL, deduplication, and production fail-closed tests."""

from __future__ import annotations

import io
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.adapters.ai import DemoAttributeExtractor, VertexGeminiAttributeExtractor
from app.adapters.notifications import NotificationService
from app.adapters.storage import GCSMediaStorage, LocalMemoryMediaStorage, clamp_signed_ttl
from app.adapters.tasks import LocalAsyncTaskDispatcher
from app.config import Settings
from app.main import create_app
from app.repositories.memory import InMemoryRepository
from app.security.rate_limit import SlidingWindowRateLimiter
from tests.conftest import login_as


def _make_png_bytes() -> bytes:
    img = Image.new("RGB", (32, 32), color=(10, 20, 30))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_production_startup_fails_closed_without_required_config() -> None:
    with pytest.raises(RuntimeError, match="DEMO_AUTH_SECRET"):
        Settings(app_env="production").validate_startup()

    with pytest.raises(RuntimeError, match="GCS_BUCKET_NAME"):
        Settings(
            app_env="production",
            demo_auth_secret="real-prod-secret-at-least-32-characters-long",
            pickup_token_hmac_secret="real-prod-pickup-secret-at-least-32-chars",
            firebase_project_id="proj-1",
            gcp_project_id="proj-1",
            gcs_bucket_name="",
        ).validate_startup()


def test_signed_gcs_urls_and_ttl_clamping() -> None:
    calls: list[dict[str, Any]] = []

    class _StubBlob:
        def __init__(self, key: str) -> None:
            self.key = key

        def generate_signed_url(self, **kwargs: Any) -> str:
            calls.append({"key": self.key, **kwargs})
            return f"https://storage.googleapis.com/fake-bucket/{self.key}?X-Goog-Expires={int(kwargs['expiration'].total_seconds())}"

    class _StubBucket:
        def blob(self, key: str) -> _StubBlob:
            return _StubBlob(key)

    class _StubClient:
        def bucket(self, _name: str) -> _StubBucket:
            return _StubBucket()

    gcs = GCSMediaStorage("fake-bucket", "proj-1", client=_StubClient())
    assert clamp_signed_ttl(5) == 60
    assert clamp_signed_ttl(50000) == 900

    read_url = gcs.get_signed_read_url("private/reports/abc.jpg", ttl_seconds=99999)
    upload_url = gcs.get_signed_upload_url("private/reports/abc.jpg", "image/jpeg", ttl_seconds=10)
    assert read_url and "X-Goog-Expires=900" in read_url
    assert upload_url and "X-Goog-Expires=60" in upload_url
    assert calls[0]["method"] == "GET" and calls[0]["version"] == "v4"
    assert calls[1]["method"] == "PUT" and calls[1]["content_type"] == "image/jpeg"


def test_photo_url_endpoint_enforces_owner_only_access(client: TestClient) -> None:
    s1 = login_as(client, "student@demo.campus")
    s2 = login_as(client, "student2@demo.campus")
    staff = login_as(client, "staff@demo.campus", "staff")

    created = client.post(
        "/api/reports",
        headers={"Authorization": f"Bearer {s1}"},
        data={
            "report_type": "Lost",
            "category": "Wallet",
            "description": "Black leather wallet with photo",
            "hours_ago": "3",
            "area": "Library",
        },
        files={"photo": ("wallet.png", _make_png_bytes(), "image/png")},
    )
    assert created.status_code == 201
    rid = created.json()["id"]

    # Owner and staff succeed; other student gets 403
    assert client.get(f"/api/reports/{rid}/photo-url", headers={"Authorization": f"Bearer {s1}"}).status_code == 200
    assert client.get(f"/api/reports/{rid}/photo-url", headers={"Authorization": f"Bearer {staff}"}).status_code == 200
    assert client.get(f"/api/reports/{rid}/photo-url", headers={"Authorization": f"Bearer {s2}"}).status_code == 403
    assert client.get(f"/api/reports/{rid}/photo", headers={"Authorization": f"Bearer {s2}"}).status_code == 403


@pytest.mark.asyncio
async def test_unavailable_ai_provider_degrades_gracefully() -> None:
    settings = Settings(app_env="demo", use_vertex_ai=True, gcp_project_id="proj-1")

    class _BrokenClient:
        @property
        def models(self) -> Any:
            raise ConnectionError("Vertex endpoint unreachable")

    ext = VertexGeminiAttributeExtractor(settings, client=_BrokenClient())
    attrs = await ext.extract(category="Wallet", description="Black leather wallet")
    assert attrs.source == "fallback_unavailable"
    assert attrs.warning is not None


def test_duplicate_task_and_repeated_image_analysis_are_deduplicated(settings: Settings) -> None:
    calls = 0

    class _CountingExtractor:
        async def extract(self, **kwargs: Any) -> Any:
            nonlocal calls
            calls += 1
            from app.adapters.ai import deterministic_extract

            return deterministic_extract(category=kwargs["category"], description=kwargs["description"])

    repo = InMemoryRepository(seed=True)
    app = create_app(
        settings=settings,
        repo=repo,
        extractor=_CountingExtractor(),
        storage=LocalMemoryMediaStorage(),
        task_dispatcher=LocalAsyncTaskDispatcher(),
    )
    c = TestClient(app)
    s1 = login_as(c, "student@demo.campus")
    png = _make_png_bytes()

    for _ in range(2):
        r = c.post(
            "/api/reports",
            headers={"Authorization": f"Bearer {s1}"},
            data={
                "report_type": "Lost",
                "category": "Wallet",
                "description": "Black leather wallet identical submission",
                "hours_ago": "4",
                "area": "Library",
            },
            files={"photo": ("w.png", png, "image/png")},
        )
        assert r.status_code == 201

    # Second identical image+description hit ai_attribute_cache instead of calling extractor twice
    assert calls == 1

    # Unauthenticated or student calls to internal task handler are rejected; staff succeeds & deduplicates
    assert (
        c.post(
            "/api/internal/tasks/process",
            json={"report_id": "F-102", "idempotency_key": "dup-job-key-1"},
        ).status_code
        == 401
    )
    assert (
        c.post(
            "/api/internal/tasks/process",
            headers={"Authorization": f"Bearer {s1}"},
            json={"report_id": "F-102", "idempotency_key": "dup-job-key-1"},
        ).status_code
        == 403
    )
    staff = login_as(c, "staff@demo.campus", "staff")
    first = c.post(
        "/api/internal/tasks/process",
        headers={"Authorization": f"Bearer {staff}"},
        json={"report_id": "F-102", "idempotency_key": "dup-job-key-1"},
    )
    second = c.post(
        "/api/internal/tasks/process",
        headers={"Authorization": f"Bearer {staff}"},
        json={"report_id": "F-102", "idempotency_key": "dup-job-key-1"},
    )
    assert first.json()["status"] == "processed"
    assert second.json()["status"] == "duplicate_skipped"


def test_production_tasks_rejects_forged_bearer_token() -> None:
    prod_settings = Settings(
        app_env="production",
        gcp_project_id="prod-proj",
        firebase_project_id="prod-fb",
        gcs_bucket_name="prod-bucket",
        demo_auth_secret="real-prod-secret-at-least-32-characters-long",
        pickup_token_hmac_secret="real-prod-pickup-secret-at-least-32-chars",
        cloud_tasks_handler_url="https://api.example.com/api/internal/tasks/process",
    )
    c = TestClient(
        create_app(
            settings=prod_settings,
            repo=InMemoryRepository(seed=False),
            extractor=DemoAttributeExtractor(),
            storage=LocalMemoryMediaStorage(),
            task_dispatcher=LocalAsyncTaskDispatcher(),
            rate_limiter=SlidingWindowRateLimiter(),
        )
    )
    resp = c.post(
        "/api/internal/tasks/process",
        headers={"Authorization": "Bearer forged-arbitrary-token"},
        json={"report_id": "F-102", "idempotency_key": "task-1"},
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_transient_fallback_not_cached_and_redacted_color_bug_fixed(settings: Settings) -> None:
    from app.adapters.ai import deterministic_extract

    # '[redacted-number]' must never falsely extract color='red'
    attrs = deterministic_extract(category="Wallet", description="Leather wallet call 9988776655")
    assert attrs.color == ""

    # Unavailable AI fallback must NOT be written into ai_attribute_cache
    class _FailingExtractor:
        def __init__(self) -> None:
            self.calls = 0

        async def extract(self, **kwargs: Any) -> Any:
            self.calls += 1
            if self.calls == 1:
                return deterministic_extract(
                    category=kwargs["category"],
                    description=kwargs["description"],
                    source="fallback_unavailable",
                    warning="Outage",
                )
            return deterministic_extract(category=kwargs["category"], description=kwargs["description"])

    repo = InMemoryRepository(seed=True)
    ext = _FailingExtractor()
    app = create_app(
        settings=settings,
        repo=repo,
        extractor=ext,
        storage=LocalMemoryMediaStorage(),
        task_dispatcher=LocalAsyncTaskDispatcher(),
    )
    c = TestClient(app)
    s1 = login_as(c, "student@demo.campus")
    for _ in range(2):
        r = c.post(
            "/api/reports",
            headers={"Authorization": f"Bearer {s1}"},
            data={
                "report_type": "Lost",
                "category": "Wallet",
                "description": "Leather wallet with brass zipper",
                "hours_ago": "2",
                "area": "Library",
            },
        )
        assert r.status_code == 201
    assert ext.calls == 2  # First fallback was NOT cached


def test_uploaded_png_served_with_image_png_mime(client: TestClient) -> None:
    s1 = login_as(client, "student@demo.campus")
    r = client.post(
        "/api/reports",
        headers={"Authorization": f"Bearer {s1}"},
        data={
            "report_type": "Lost",
            "category": "Wallet",
            "description": "Black leather wallet with PNG photo",
            "hours_ago": "3",
            "area": "Library",
        },
        files={"photo": ("w.png", _make_png_bytes(), "image/png")},
    )
    rid = r.json()["id"]
    full = client.get(f"/api/reports/{rid}/photo?thumbnail=false", headers={"Authorization": f"Bearer {s1}"})
    assert full.status_code == 200
    assert full.headers["content-type"] == "image/png"


def test_failed_fcm_push_does_not_break_in_app_notifications(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(app_env="demo", enable_fcm=True, firebase_project_id="proj-1")
    svc = NotificationService(settings)

    def _boom(*_a: Any, **_kw: Any) -> None:
        raise RuntimeError("FCM outage")

    import firebase_admin.messaging as messaging

    monkeypatch.setattr(messaging, "send", _boom)
    assert svc.send_push_if_enabled(fcm_token="tok", title="Hi", body="Body") is False
    payload = svc.create_notification_payload(notif_id="N1", user_id="u1", title="Hi", body="Body")
    assert payload["user_id"] == "u1"


def test_fcm_token_registration_and_sanitized_push_delivery(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    unauth = client.post("/api/notifications/fcm-token", json={"fcm_token": "tok-unauth-123456"})
    assert unauth.status_code == 401

    s1 = login_as(client, "student@demo.campus")
    reg = client.post(
        "/api/notifications/fcm-token",
        headers={"Authorization": f"Bearer {s1}"},
        json={"fcm_token": "fcm-device-token-123456"},
    )
    assert reg.status_code == 200
    assert reg.json()["registered"] is True

    sent_messages: list[Any] = []
    import firebase_admin.messaging as messaging

    def _capture(msg: Any) -> str:
        sent_messages.append(msg)
        return "projects/proj-1/messages/fake-1"

    monkeypatch.setattr(messaging, "send", _capture)
    svc = NotificationService(Settings(app_env="demo", enable_fcm=True, firebase_project_id="proj-1"))
    ok = svc.send_push_if_enabled(
        fcm_token="fcm-device-token-123456",
        title="Pickup ready (FD-SECRETTOKEN123456)",
        body="Contact student@demo.campus or 9876543210 for handoff",
    )
    assert ok is True
    assert len(sent_messages) == 1
    assert "FD-SECRETTOKEN123456" not in sent_messages[0].notification.title
    assert "student@demo.campus" not in sent_messages[0].notification.body
    assert "9876543210" not in sent_messages[0].notification.body

    in_app = svc.create_notification_payload(
        notif_id="N2",
        user_id="u1",
        title="Code FD-SECRETTOKEN123456",
        body="Call 9876543210",
    )
    assert "FD-SECRETTOKEN123456" not in in_app["title"]
    assert "9876543210" not in in_app["body"]


@pytest.mark.asyncio
async def test_production_requires_vertex_and_adc_and_cloud_tasks_oidc_config(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.config as cfg_mod
    from app.adapters.tasks import CloudTasksDispatcher, build_task_dispatcher

    # Production startup fails clearly when USE_VERTEX_AI=false
    with pytest.raises(RuntimeError, match="USE_VERTEX_AI=true"):
        Settings(
            app_env="production",
            demo_auth_secret="real-prod-secret-at-least-32-characters-long",
            pickup_token_hmac_secret="real-prod-pickup-secret-at-least-32-chars",
            firebase_project_id="proj-1",
            gcp_project_id="proj-1",
            gcs_bucket_name="bucket-1",
            use_vertex_ai=False,
        ).validate_startup()

    # Production startup fails clearly when ADC credentials are missing
    monkeypatch.setattr(cfg_mod, "has_google_adc", lambda: False)
    with pytest.raises(RuntimeError, match="Application Default Credentials"):
        Settings(
            app_env="production",
            demo_auth_secret="real-prod-secret-at-least-32-characters-long",
            pickup_token_hmac_secret="real-prod-pickup-secret-at-least-32-chars",
            firebase_project_id="proj-1",
            gcp_project_id="proj-1",
            gcs_bucket_name="bucket-1",
            use_vertex_ai=True,
        ).validate_startup()

    # CloudTasksDispatcher creates task with OIDC audience and treats AlreadyExists as idempotent skip
    with pytest.raises(RuntimeError, match="CLOUD_TASKS_HANDLER_URL"):
        build_task_dispatcher(Settings(app_env="production", use_cloud_tasks=True, gcp_project_id="proj-1"))

    captured: list[dict[str, Any]] = []

    class _AlreadyExistsError(Exception):
        pass

    class _StubTasksClient:
        @staticmethod
        def queue_path(proj: str, loc: str, q: str) -> str:
            return f"projects/{proj}/locations/{loc}/queues/{q}"

        def create_task(self, request: dict[str, Any]) -> None:
            if len(captured) >= 1:
                raise _AlreadyExistsError("409 AlreadyExists")
            captured.append(request)

    dispatcher = CloudTasksDispatcher(
        Settings(
            app_env="production",
            gcp_project_id="proj-1",
            gcp_region="us-central1",
            use_cloud_tasks=True,
            cloud_tasks_queue="findit-matching-queue",
            cloud_tasks_handler_url="https://api.example.com/api/internal/tasks/process",
            cloud_tasks_invoker_sa="invoker@proj-1.iam.gserviceaccount.com",
        ),
        client=_StubTasksClient(),
    )
    assert await dispatcher.enqueue_match_job(report_id="L-1", idempotency_key="job-1") is True
    assert await dispatcher.enqueue_match_job(report_id="L-1", idempotency_key="job-1") is False
    oidc = captured[0]["task"]["http_request"]["oidc_token"]
    assert oidc["audience"] == "https://api.example.com/api/internal/tasks/process"
    assert oidc["service_account_email"] == "invoker@proj-1.iam.gserviceaccount.com"
