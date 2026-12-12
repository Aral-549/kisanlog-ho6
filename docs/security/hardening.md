# Security & Guardrail Hardening Checklist (PS1 Voice Crop-Health Log)

## API & Secret Isolation
- All vendor API keys (`GNANI_API_KEY`, `PRUNE_API_KEY`, AWS credentials) are stored server-side only; zero keys exist in `apps/web/`.
- Gnani Realtime STT (`wss://api.vachana.ai/stt/v3/stream`) is proxied through FastAPI `/ws/stt` so `x-api-key-id` never reaches the browser.
- `/api/tts` only speaks text stored under server-issued guarded `replyId` tokens or fixed template phrases (`greeting`, `escalation`, `deflection`), and re-runs the deterministic guardrail filter before synthesis.

## HTTP & WebSocket Surface
- Single-origin PWA served by FastAPI (`/` + `/ws/stt` + `/api/*`), with CORS restricted to `ALLOWED_ORIGINS`.
- Strict HTTP security headers on all responses:
  - `Content-Security-Policy` (`default-src 'self'`, `script-src 'self'`, `frame-ancestors 'none'`, `object-src 'none'`, `media-src 'self' blob:`)
  - `Strict-Transport-Security: max-age=31536000; includeSubDomains`
  - `X-Content-Type-Options: nosniff`
  - `X-Frame-Options: DENY`
  - `Referrer-Policy: strict-origin-when-cross-origin`
  - `Permissions-Policy: microphone=(self), camera=(), geolocation=()`
- Upload cap (`2 MB`), per-IP token-bucket rate limiter on `/api/*`, concurrent WebSocket limit per IP (`MAX_WS_PER_IP = 6`), JSON-only error responses without stack traces, and OpenAPI `/docs` disabled when `ENVIRONMENT=production`.

## PS1 Guardrails & Synthetic Data
- Zero pesticide names, doses, or chemical/treatment advice across spoken TTS, screen UI, SQLite storage, and logs (`apps/api/app/guardrail.py`).
- Synthetic farmer identifiers (`SYN-FARMER-*`) only; no real phone numbers, names, or PII stored.
- No raw farmer audio files persisted by default (`DEMO_MODE` caches only fixed template WAV phrases).
