"""Shared pytest fixtures for FindIt Detective backend tests."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.adapters.ai import DemoAttributeExtractor
from app.adapters.storage import LocalMemoryMediaStorage
from app.adapters.tasks import LocalAsyncTaskDispatcher
from app.config import Settings
from app.main import create_app
from app.repositories.memory import InMemoryRepository


@pytest.fixture()
def settings() -> Settings:
    return Settings(
        app_env="demo",
        demo_auth_secret="test-demo-secret-key-at-least-32-chars",
        pickup_token_hmac_secret="test-pickup-hmac-secret-at-least-32-chars",
        pickup_ttl_seconds=600,
    )


@pytest.fixture()
def repo() -> InMemoryRepository:
    return InMemoryRepository(seed=True)


@pytest.fixture()
def client(settings: Settings, repo: InMemoryRepository) -> TestClient:
    app = create_app(
        settings=settings,
        repo=repo,
        extractor=DemoAttributeExtractor(),
        storage=LocalMemoryMediaStorage(),
        task_dispatcher=LocalAsyncTaskDispatcher(),
    )
    return TestClient(app)


def login_as(client: TestClient, email: str, persona: str = "student") -> str:
    resp = client.post(
        "/api/auth/demo-login",
        json={"email": email, "password": "demo-only", "persona": persona},
    )
    assert resp.status_code == 200, resp.text
    return str(resp.json()["access_token"])
