"""FastAPI entrypoint serving the PS1 PWA, WS STT proxy, REST endpoints, and hardened middleware."""

from __future__ import annotations

import asyncio
import logging
import os
import time
from collections import defaultdict
from pathlib import Path
from typing import Annotated

from fastapi import (
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    WebSocket,
    status,
)
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response

from app.audio_quality import pcm16_snr_db
from app.cluster import find_clusters
from app.config import Settings, get_settings
from app.dialog import DialogManager
from app.gnani_tts import GnaniTtsQueue, TtsUnavailableError
from app.guardrail import check_outgoing_text
from app.llm import LlmGateway
from app.officer import officer_auth
from app.schemas import (
    CaseReceipt,
    FieldReport,
    HealthResponse,
    MetricsResponse,
    OutbreakCluster,
    DemoFarmerRequest,
    SessionResetRequest,
    SessionView,
    TextTurnRequest,
)
from app.store import ReportStore
from app.stt_proxy import handle_stt_websocket, language_options, reply_language, transcribe_clip_rest
from app.templates import get_deflection_reply, get_escalation_message, get_greeting

logger = logging.getLogger(__name__)

MAX_BODY_BYTES = 2 * 1024 * 1024
MAX_WS_PER_IP = 6

_CSP_HEADER = (
    "default-src 'self'; "
    "connect-src 'self' ws: wss:; "
    "media-src 'self' blob:; "
    "img-src 'self' data: blob:; "
    "style-src 'self' 'unsafe-inline'; "
    "script-src 'self'; "
    "object-src 'none'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'"
)


class IpRateLimiter:
    def __init__(self, rate_per_sec: float = 8.0, burst: float = 80.0) -> None:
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


def _error_json(code: str, message: str, status_code: int) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message}},
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    is_prod = cfg.ENVIRONMENT.lower() == "production"

    app = FastAPI(
        title="HackOdisha 6.0 PS1 — Crop Voice Log",
        version="0.1.0",
        docs_url=None if is_prod else "/docs",
        redoc_url=None if is_prod else "/redoc",
        openapi_url=None if is_prod else "/openapi.json",
    )

    store = ReportStore(cfg.SQLITE_PATH)
    llm = LlmGateway(cfg)
    dialog = DialogManager(cfg, store, llm)
    tts_queue = GnaniTtsQueue(cfg)

    app.state.settings = cfg
    app.state.store = store
    app.state.llm = llm
    app.state.dialog = dialog
    app.state.tts = tts_queue
    app.state.rate_limiter = IpRateLimiter()
    app.state.ws_conns_by_ip = defaultdict(int)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.ALLOWED_ORIGINS,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Accept"],
    )

    @app.middleware("http")
    async def security_headers_and_limits(request: Request, call_next):
        cl = request.headers.get("content-length")
        if cl and cl.isdigit() and int(cl) > MAX_BODY_BYTES:
            return _error_json("PAYLOAD_TOO_LARGE", "Request exceeds 2 MB limit", 413)

        client_ip = request.client.host if request.client else "unknown"
        if request.url.path.startswith("/api/") and not app.state.rate_limiter.allow(client_ip):
            return _error_json("RATE_LIMITED", "Too many requests", 429)

        response = await call_next(request)
        response.headers.setdefault("Content-Security-Policy", _CSP_HEADER)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy",
            "microphone=(self), camera=(), geolocation=()",
        )
        response.headers.setdefault(
            "Strict-Transport-Security",
            "max-age=31536000; includeSubDomains",
        )
        return response

    @app.exception_handler(HTTPException)
    async def http_err(_req: Request, exc: HTTPException) -> JSONResponse:
        if isinstance(exc.detail, dict) and "code" in exc.detail and "message" in exc.detail:
            return _error_json(str(exc.detail["code"]), str(exc.detail["message"]), exc.status_code)
        return _error_json("HTTP_ERROR", str(exc.detail), exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def val_err(_req: Request, exc: RequestValidationError) -> JSONResponse:
        msg = str(exc.errors()[0].get("msg", "Invalid request")) if exc.errors() else "Invalid request"
        return _error_json("VALIDATION_ERROR", msg, 422)

    @app.exception_handler(Exception)
    async def unhandled_err(_req: Request, _exc: Exception) -> JSONResponse:
        return _error_json(
            "INTERNAL_ERROR",
            "An unexpected internal error occurred",
            status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    @app.get("/api/health", response_model=HealthResponse)
    async def health() -> HealthResponse:
        return HealthResponse(
            ok=True,
            demoMode=cfg.DEMO_MODE,
            gnaniConfigured=bool(cfg.GNANI_API_KEY),
            pruneConfigured=bool(cfg.PRUNE_API_KEY and cfg.PRUNE_MODEL),
            awsBedrockEnabled=cfg.AWS_BEDROCK_ENABLED,
            awsSessionValid=await llm.check_aws_session(),
            streamingAvailable=not bool(os.environ.get("VERCEL")),
            temporaryStorage=bool(os.environ.get("VERCEL")),
        )

    @app.get("/project-source")
    async def project_source() -> RedirectResponse:
        return RedirectResponse("https://github.com/Aral-549/kisanlog-ho6")

    officer_router, require_officer = officer_auth(cfg.OFFICER_PASSWORD)
    app.include_router(officer_router)

    @app.post("/api/demo/farmer", dependencies=[Depends(require_officer)])
    async def demo_farmer(body: DemoFarmerRequest) -> dict[str, str]:
        # One synthetic farmer, all turns in this process: a serverless instance switch
        # between turns can no longer lose the session (it used to surface as a 409).
        sess = dialog.create_session(lang=body.lang, block=body.block)
        for text in body.turns:
            await dialog.process_turn(
                session_id=sess.session_id,
                request_id=None,
                transcript_raw=text,
                stt_path="text",
                lang=body.lang,
            )
        return {"sessionId": sess.session_id}
    officer_only = [Depends(require_officer)]

    @app.get("/api/metrics", response_model=MetricsResponse, dependencies=officer_only)
    async def metrics() -> MetricsResponse:
        return llm.get_metrics()

    @app.get("/api/reports", response_model=list[FieldReport], dependencies=officer_only)
    async def list_reports() -> list[FieldReport]:
        return store.list_reports()

    @app.get("/api/clusters", response_model=list[OutbreakCluster])
    async def list_clusters() -> list[OutbreakCluster]:
        return find_clusters(store.list_reports(limit=500))

    @app.get("/api/receipt/{session_id}", response_model=CaseReceipt)
    async def case_receipt(session_id: str) -> CaseReceipt:
        sess = dialog.sessions.get(session_id)
        if not sess:
            raise HTTPException(status_code=404, detail="Session expired; start a new report")
        if sess.state != "LOGGED":
            raise HTTPException(
                status_code=409,
                detail={"code": "NOT_LOGGED", "message": "Confirm the report before a receipt"},
            )
        return dialog.build_receipt(sess)

    @app.post("/api/reports/reset", dependencies=officer_only)
    async def reset_reports() -> dict[str, bool]:
        store.clear_all()
        return {"ok": True}

    @app.post("/api/session/reset", response_model=SessionView)
    async def reset_session(body: SessionResetRequest | None = None) -> SessionView:
        req = body or SessionResetRequest()
        sess = dialog.create_session(lang=req.lang, block=req.block)
        return dialog.initial_view(sess)

    @app.get("/api/session/{session_id}", response_model=SessionView)
    async def session_snapshot(session_id: str) -> SessionView:
        sess = dialog.sessions.get(session_id)
        if not sess:
            raise HTTPException(status_code=404, detail="Session expired; start a new report")
        return dialog.snapshot(sess)

    @app.post("/api/turn-text", response_model=SessionView)
    async def turn_text(body: TextTurnRequest) -> SessionView:
        if body.sessionId and body.sessionId not in dialog.sessions:
            raise HTTPException(status_code=409, detail="Session expired; start a new report")
        return await dialog.process_turn(
            session_id=body.sessionId,
            request_id=body.requestId,
            transcript_raw=body.text,
            stt_path="text",
            lang=body.lang,
        )

    @app.post("/api/stt-clip")
    async def stt_clip(
        audio_file: Annotated[UploadFile, File(...)],
        sessionId: Annotated[str | None, Form()] = None,
        lang: Annotated[str, Form()] = "hi-IN,en-IN",
        isRawPcm: Annotated[bool, Form()] = False,
        requestId: Annotated[str | None, Form(max_length=100)] = None,
    ) -> dict:
        if sessionId and sessionId not in dialog.sessions:
            raise HTTPException(status_code=409, detail="Session expired; start a new report")
        try:
            language_options(lang)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        raw = await audio_file.read()
        if len(raw) > MAX_BODY_BYTES:
            raise HTTPException(
                status_code=413,
                detail={"code": "PAYLOAD_TOO_LARGE", "message": "Audio clip exceeds 2 MB cap"},
            )
        if not raw:
            raise HTTPException(
                status_code=400,
                detail={"code": "EMPTY_AUDIO", "message": "Audio clip is empty"},
            )

        try:
            transcript, detected = await transcribe_clip_rest(
                cfg,
                raw,
                lang=lang,
                is_raw_pcm=isRawPcm,
            )
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail={"code": "STT_UNAVAILABLE", "message": f"REST STT failed: {exc}"},
            ) from exc

        speech_lang = reply_language(detected, lang)
        snr_db = await asyncio.to_thread(pcm16_snr_db, raw) if isRawPcm else None
        view = await dialog.process_turn(
            session_id=sessionId,
            request_id=requestId,
            transcript_raw=transcript,
            stt_path="rest",
            lang=speech_lang,
            detected_language=detected,
            # Raw clips are 16 kHz mono PCM16, so length is exact; WAV length is left at 0.
            audio_ms=int(len(raw) / 2 / 16000 * 1000) if isRawPcm else 0,
            snr_db=snr_db,
        )
        return {
            "turn_final": {
                "type": "turn_final",
                "text": transcript,
                "detectedLanguage": detected or speech_lang,
                "sttPath": "rest",
            },
            "state": view.model_dump(),
        }

    @app.get("/api/tts")
    async def get_tts(
        replyId: str | None = Query(default=None),
        sessionId: str | None = Query(default=None),
        phrase: str | None = Query(default=None),
        lang: str = Query(default="hi-IN"),
    ) -> Response:
        text_to_speak: str | None = None
        tts_lang = lang

        if replyId and sessionId and sessionId in dialog.sessions:
            sess = dialog.sessions[sessionId]
            pair = sess.replies.get(replyId)
            if pair:
                text_to_speak, tts_lang = pair
        # A fixed phrase is also the fallback when a serverless instance does not hold the
        # session (the page-load greeting used to answer 404 there).
        if not text_to_speak and phrase in {"greeting", "escalation", "deflection"}:
            tts_lang = lang
            if phrase == "greeting":
                text_to_speak = get_greeting(lang)
            elif phrase == "escalation":
                text_to_speak = get_escalation_message(lang)
            else:
                text_to_speak = get_deflection_reply(lang)

        if not text_to_speak:
            raise HTTPException(
                status_code=404,
                detail={"code": "REPLY_NOT_FOUND", "message": "Guarded reply ID not found"},
            )

        safe_text, _blocked, _rule = check_outgoing_text(text_to_speak, lang=tts_lang)
        try:
            wav = await tts_queue.synthesize(safe_text, lang=tts_lang)
        except TtsUnavailableError as exc:
            raise HTTPException(
                status_code=503,
                detail={"code": "TTS_UNAVAILABLE", "message": str(exc)},
            ) from exc

        return Response(content=wav, media_type="audio/wav")

    @app.websocket("/ws/stt")
    async def ws_stt(
        websocket: WebSocket,
        lang: str = Query(default="hi-IN,en-IN"),
        sessionId: str | None = Query(default=None),
    ) -> None:
        client_ip = websocket.client.host if websocket.client else "unknown"
        if app.state.ws_conns_by_ip[client_ip] >= MAX_WS_PER_IP:
            await websocket.close(code=1008, reason="Too many concurrent streams")
            return
        app.state.ws_conns_by_ip[client_ip] += 1
        try:
            await handle_stt_websocket(
                websocket,
                cfg,
                dialog,
                session_id=sessionId,
                lang=lang,
            )
        finally:
            app.state.ws_conns_by_ip[client_ip] = max(
                0, app.state.ws_conns_by_ip[client_ip] - 1
            )

    # Serve Vanilla PWA static assets from apps/web (single origin)
    static_files = {
        "/": ("index.html", "text/html; charset=utf-8"),
        "/index.html": ("index.html", "text/html; charset=utf-8"),
        "/logo.svg": ("logo.svg", "image/svg+xml"),
        "/icon-192.png": ("icon-192.png", "image/png"),
        "/icon-512.png": ("icon-512.png", "image/png"),
        "/officer": ("officer.html", "text/html; charset=utf-8"),
        "/officer.js": ("officer.js", "application/javascript; charset=utf-8"),
        "/app.js": ("app.js", "application/javascript; charset=utf-8"),
        "/audio-worklet.js": ("audio-worklet.js", "application/javascript; charset=utf-8"),
        "/sw.js": ("sw.js", "application/javascript; charset=utf-8"),
        "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
        "/robots.txt": ("robots.txt", "text/plain; charset=utf-8"),
        "/sitemap.xml": ("sitemap.xml", "application/xml; charset=utf-8"),
        "/styles.css": ("styles.css", "text/css; charset=utf-8"),
        "/claude-motion.css": ("claude-motion.css", "text/css; charset=utf-8"),
        "/minimal.css": ("minimal.css", "text/css; charset=utf-8"),
        "/theme-init.js": ("theme-init.js", "application/javascript; charset=utf-8"),
        "/claude-motion.js": ("claude-motion.js", "application/javascript; charset=utf-8"),
        "/officer-dashboard.css": ("officer-dashboard.css", "text/css; charset=utf-8"),
        "/officer-dashboard.js": ("officer-dashboard.js", "application/javascript; charset=utf-8"),
    }

    for route_path, (fname, media_type) in static_files.items():

        def _make_handler(file_name: str, mtype: str):
            async def _serve() -> FileResponse:
                target = (Path(cfg.WEB_DIR) / file_name).resolve()
                web_root = Path(cfg.WEB_DIR).resolve()
                if not target.is_relative_to(web_root) or not target.is_file():
                    raise HTTPException(
                        status_code=404,
                        detail={"code": "NOT_FOUND", "message": "Asset not found"},
                    )
                return FileResponse(target, media_type=mtype)

            return _serve

        app.add_api_route(route_path, _make_handler(fname, media_type), methods=["GET"])

    return app


app = create_app()
