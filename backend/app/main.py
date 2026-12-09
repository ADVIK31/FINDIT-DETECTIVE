"""FastAPI application factory, middleware, security headers, and startup checks."""

from __future__ import annotations

import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.adapters.ai import AttributeExtractor, build_attribute_extractor
from app.adapters.notifications import NotificationService
from app.adapters.storage import MediaStorage, build_media_storage
from app.adapters.tasks import LocalAsyncTaskDispatcher, TaskDispatcher, build_task_dispatcher
from app.api.routes import auth, claims, health, matches, pickups, reports, tasks
from app.config import Settings, get_settings
from app.logging_utils import configure_logging, request_id_var
from app.repositories.base import Repository
from app.repositories.firestore import FirestoreRepository
from app.repositories.memory import InMemoryRepository
from app.security.rate_limit import RateLimiter, build_rate_limiter
from app.services.workflow import WorkflowService

logger = logging.getLogger(__name__)


def _build_repository(settings: Settings) -> Repository:
    if settings.app_env == "production":
        if not settings.gcp_project_id:
            raise RuntimeError("Production repository requires GCP_PROJECT_ID.")
        return FirestoreRepository(
            project_id=settings.gcp_project_id,
            database=settings.firestore_database,
        )
    return InMemoryRepository(seed=True)


def create_app(
    *,
    settings: Settings | None = None,
    repo: Repository | None = None,
    extractor: AttributeExtractor | None = None,
    storage: MediaStorage | None = None,
    task_dispatcher: TaskDispatcher | None = None,
    rate_limiter: RateLimiter | None = None,
) -> FastAPI:
    """Create and wire a FindIt Detective FastAPI application instance."""
    cfg = settings or get_settings()
    configure_logging(cfg.log_level)
    warnings = cfg.validate_startup(require_live_backends=(repo is None and extractor is None))

    repository = repo or _build_repository(cfg)
    ai_extractor = extractor or build_attribute_extractor(cfg)
    media_storage = storage or build_media_storage(cfg)
    dispatcher = task_dispatcher or build_task_dispatcher(cfg)
    notifications = NotificationService(cfg)
    limiter = rate_limiter or build_rate_limiter(cfg)

    workflow = WorkflowService(
        settings=cfg,
        repo=repository,
        extractor=ai_extractor,
        storage=media_storage,
        tasks=dispatcher,
        notifications=notifications,
        rate_limiter=limiter,
    )
    if isinstance(dispatcher, LocalAsyncTaskDispatcher):
        dispatcher.register_handler(workflow.process_match_job)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        for w in warnings:
            logger.warning(w)
        logger.info("FindIt Detective API started in %s mode", cfg.app_env)
        yield

    app = FastAPI(
        title="FindIt Detective API",
        version="1.0.0",
        description="Campus Lost & Found AI-assisted matching and verified return platform",
        lifespan=lifespan,
    )
    app.state.workflow = workflow

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )

    @app.middleware("http")
    async def request_context_and_security_headers(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        req_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
        token = request_id_var.set(req_id)
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = req_id
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
            response.headers["Cache-Control"] = "no-store"
            return response
        finally:
            request_id_var.reset(token)

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled server exception: %s", type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content={"detail": "An internal error occurred. Reference request_id in logs."},
        )

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(reports.router)
    app.include_router(matches.router)
    app.include_router(claims.router)
    app.include_router(pickups.router)
    app.include_router(tasks.router)
    return app


app = create_app()
