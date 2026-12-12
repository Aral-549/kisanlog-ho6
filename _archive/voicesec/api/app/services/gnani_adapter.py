"""Gnani.ai Speech REST adapter (Prisma STT v3.0 & Timbre TTS v3.0) with 1 req/s spacing."""

from __future__ import annotations

import asyncio
import hashlib
import struct
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Protocol

import httpx

from app.schemas import Lang
from app.settings import Settings

DEFAULT_MIN_INTERVAL_SECONDS = 1.05
RETRY_BACKOFF_SECONDS = 1.2
MAX_RATE_RETRIES = 2


class GnaniUnavailableError(RuntimeError):
    """Raised when Gnani STT/TTS fails, times out, or is unconfigured."""


class SpeechProvider(Protocol):
    async def transcribe(
        self, wav: bytes, lang_hint: str | None = None
    ) -> tuple[str, str | None]: ...

    async def synthesize(
        self, text: str, lang: Lang = "en-IN", voice: str | None = None
    ) -> bytes: ...


def build_silent_wav(duration_seconds: float = 0.25, sample_rate: int = 16000) -> bytes:
    """Create a valid 44-byte header PCM16 mono WAV buffer."""
    num_samples = max(1, int(duration_seconds * sample_rate))
    data_size = num_samples * 2
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        36 + data_size,
        b"WAVE",
        b"fmt ",
        16,
        1,
        1,
        sample_rate,
        sample_rate * 2,
        2,
        16,
        b"data",
        data_size,
    )
    return header + (b"\x00\x00" * num_samples)


class GnaniSpeechProvider:
    """Async Gnani REST client enforcing >= 1 req/sec global spacing and 429 retries."""

    def __init__(
        self,
        settings: Settings,
        *,
        client: httpx.AsyncClient | None = None,
        min_interval: float = DEFAULT_MIN_INTERVAL_SECONDS,
        now_fn: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.settings = settings
        self._client = client
        self._min_interval = min_interval
        self._now = now_fn
        self._sleep = sleep_fn
        self._lock = asyncio.Lock()
        self._last_call_at: float | None = None

    async def _wait_rate_slot(self) -> None:
        now = self._now()
        if self._last_call_at is not None:
            elapsed = now - self._last_call_at
            if elapsed < self._min_interval:
                await self._sleep(self._min_interval - elapsed)
        self._last_call_at = self._now()

    async def _post_with_spacing(
        self,
        url: str,
        *,
        headers: dict[str, str],
        json_body: dict | None = None,
        data: dict | None = None,
        files: dict | None = None,
    ) -> httpx.Response:
        async with self._lock:
            last_exc: Exception | None = None
            for attempt in range(MAX_RATE_RETRIES + 1):
                await self._wait_rate_slot()
                try:
                    if self._client is not None:
                        resp = await self._client.post(
                            url,
                            headers=headers,
                            json=json_body,
                            data=data,
                            files=files,
                            timeout=60.0,
                        )
                    else:
                        async with httpx.AsyncClient(timeout=60.0) as client:
                            resp = await client.post(
                                url,
                                headers=headers,
                                json=json_body,
                                data=data,
                                files=files,
                            )
                except httpx.HTTPError as exc:
                    last_exc = exc
                    if attempt < MAX_RATE_RETRIES:
                        await self._sleep(RETRY_BACKOFF_SECONDS)
                        continue
                    raise GnaniUnavailableError(f"Gnani HTTP error: {exc}") from exc

                if resp.status_code == 429 and attempt < MAX_RATE_RETRIES:
                    await self._sleep(RETRY_BACKOFF_SECONDS)
                    continue
                if resp.status_code >= 400:
                    raise GnaniUnavailableError(
                        f"Gnani returned HTTP {resp.status_code}"
                    )
                return resp

            raise GnaniUnavailableError(f"Gnani request failed: {last_exc}")

    async def transcribe(
        self, wav: bytes, lang_hint: str | None = None
    ) -> tuple[str, str | None]:
        if not self.settings.GNANI_API_KEY:
            raise GnaniUnavailableError("GNANI_API_KEY is not configured")

        lang_code = lang_hint or "en-IN,hi-IN"
        resp = await self._post_with_spacing(
            self.settings.GNANI_STT_URL,
            headers={"X-API-Key-ID": self.settings.GNANI_API_KEY},
            data={"model": "prisma-v3.0", "language_code": lang_code},
            files={"audio_file": ("clip.wav", wav, "audio/wav")},
        )
        payload = resp.json()
        transcript = str(payload.get("transcript") or "").strip()
        detected = payload.get("detected_language_code")
        return transcript, str(detected) if detected else None

    async def synthesize(
        self, text: str, lang: Lang = "en-IN", voice: str | None = None
    ) -> bytes:
        if not self.settings.GNANI_API_KEY:
            raise GnaniUnavailableError("GNANI_API_KEY is not configured")

        chosen_voice = (voice or self.settings.GNANI_VOICE or "Shivani").strip()
        resp = await self._post_with_spacing(
            self.settings.GNANI_TTS_URL,
            headers={"X-API-Key-ID": self.settings.GNANI_API_KEY},
            json_body={
                "text": text,
                "voice": chosen_voice,
                "model": "timbre-v3.0",
                "language": lang,
                "audio_config": {"sample_rate": 24000, "container": "wav"},
            },
        )
        audio = resp.content
        if not audio or len(audio) < 44:
            raise GnaniUnavailableError("Gnani TTS returned empty audio")
        return audio


class FixtureSpeechProvider:
    """Offline fixture speech provider backed by fixtures/audio/*.wav."""

    def __init__(self, fixtures_dir: Path) -> None:
        self.fixtures_dir = fixtures_dir

    async def transcribe(
        self, wav: bytes, lang_hint: str | None = None
    ) -> tuple[str, str | None]:
        if len(wav) < 44:
            raise GnaniUnavailableError("Audio clip too short")
        return "Walk me through the worst finding.", lang_hint or "en-IN"

    async def synthesize(
        self, text: str, lang: Lang = "en-IN", voice: str | None = None
    ) -> bytes:
        digest = hashlib.sha1(text.strip().encode("utf-8")).hexdigest()
        wav_path = self.fixtures_dir / "audio" / f"{digest}.wav"
        if wav_path.exists():
            return wav_path.read_bytes()
        raise GnaniUnavailableError("No cached fixture audio for phrase")
