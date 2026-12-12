"""FastAPI application factory, security middleware, error handlers, and health check."""

from __future__ import annotations

import shutil
import time
from collections import defaultdict
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.routers import analyze, metrics, voice
from app.schemas import HealthResponse, SponsorHealth, SponsorStatusMap
from app.services.analysis_store import AnalysisStore
from app.settings import Settings, get_settings

MAX_BODY_BYTES = 2 * 1024 * 1024  # 2 MB cap per spec section 9


class IpRateLimiter:
    """Simple in-memory per-IP token bucket."""

    def __init__(self, rate_per_sec: float = 5.0, burst: float = 60.0) -> None:
        self.rate_per_sec = rate_per_sec
        self.burst = burst
        self._buckets: dict[str, tuple[float, float]] = defaultdict(
            lambda: (burst, time.monotonic())
        )

    def allow(self, ip: str) -> bool:
        now = time.monotonic()
        tokens, last = self._buckets[ip]
        tokens = min(self.burst, tokens + (now - last) * self.rate_per_sec)
        if tokens < 1.0:
            self._buckets[ip] = (tokens, now)
            return False
        self._buckets[ip] = (tokens - 1.0, now)
        return True


def _check_graphify_health(settings: Settings) -> SponsorHealth:
    if settings.DEMO_MODE:
        return "degraded"
    found = shutil.which(settings.GRAPHIFY_BIN) or (
        Path.home() / ".local" / "bin" / settings.GRAPHIFY_BIN
    ).exists()
    return "ok" if found else "off"


def _check_argosx_health(settings: Settings) -> SponsorHealth:
    if settings.DEMO_MODE:
        return "degraded"
    return "ok" if shutil.which("npx") else "off"


def _error_json(code: str, message: str, status_code: int) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message}},
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    is_prod = cfg.ENVIRONMENT.lower() == "production"

    app = FastAPI(
        title="VoiceSec War Room API",
        version="0.1.0",
        docs_url=None if is_prod else "/docs",
        redoc_url=None if is_prod else "/redoc",
        openapi_url=None if is_prod else "/openapi.json",
    )

    app.state.settings = cfg
    app.state.store = AnalysisStore(cfg)
    app.state.rate_limiter = IpRateLimiter()

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.ALLOWED_ORIGINS,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Accept"],
    )

    @app.middleware("http")
    async def security_guards(request: Request, call_next):
        content_len = request.headers.get("content-length")
        if content_len and content_len.isdigit() and int(content_len) > MAX_BODY_BYTES:
            return _error_json("PAYLOAD_TOO_LARGE", "Request body exceeds 2 MB cap", 413)

        client_ip = request.client.host if request.client else "unknown"
        limiter: IpRateLimiter = request.app.state.rate_limiter
        if request.url.path.startswith("/api/") and not limiter.allow(client_ip):
            return _error_json("RATE_LIMITED", "Too many requests", 429)

        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    @app.exception_handler(HTTPException)
    async def http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
        if isinstance(exc.detail, dict) and "code" in exc.detail and "message" in exc.detail:
            return _error_json(str(exc.detail["code"]), str(exc.detail["message"]), exc.status_code)
        return _error_json("HTTP_ERROR", str(exc.detail), exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
        return _error_json("VALIDATION_ERROR", str(exc.errors()[0].get("msg", "Invalid request")), 422)

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, _exc: Exception) -> JSONResponse:
        return _error_json(
            "INTERNAL_ERROR",
            "An unexpected internal error occurred",
            status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    @app.get("/api/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        gnani_status: SponsorHealth = (
            "degraded" if cfg.DEMO_MODE else ("ok" if cfg.GNANI_API_KEY else "off")
        )
        prune_status: SponsorHealth = (
            "degraded"
            if cfg.DEMO_MODE
            else ("ok" if (cfg.PRUNE_API_KEY and cfg.PRUNE_MODEL_FAST) else "off")
        )
        return HealthResponse(
            ok=True,
            demoMode=cfg.DEMO_MODE,
            sponsors=SponsorStatusMap(
                graphify=_check_graphify_health(cfg),
                argosx=_check_argosx_health(cfg),
                gnani=gnani_status,
                prune=prune_status,
            ),
        )

    app.include_router(analyze.router)
    app.include_router(metrics.router)
    app.include_router(voice.router)
    return app


app = create_app()
