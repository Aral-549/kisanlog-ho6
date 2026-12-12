"""Gnani Timbre v3.0 TTS service with 1 req/sec spacing and sha1 audio cache."""

from __future__ import annotations

import asyncio
import hashlib
import struct
import time
from collections.abc import Awaitable, Callable
from pathlib import Path

import httpx

from app.config import Settings

DEFAULT_MIN_INTERVAL = 1.05
RETRY_BACKOFF = 1.2
MAX_RETRIES = 2


class TtsUnavailableError(RuntimeError):
    """Raised when Gnani TTS cannot return audio."""


def build_silent_wav(duration_seconds: float = 0.2, sample_rate: int = 24000) -> bytes:
    """Valid 44-byte header PCM16 mono WAV buffer for offline/demo cache fallback."""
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


class GnaniTtsQueue:
    """Rate-limited (<= 1 req/s) TTS queue backed by local sha1 WAV cache."""

    def __init__(
        self,
        settings: Settings,
        *,
        client: httpx.AsyncClient | None = None,
        min_interval: float = DEFAULT_MIN_INTERVAL,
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
        self.cache_dir: Path = settings.FIXTURES_DIR / "audio"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.mem_cache: dict[str, bytes] = {}

    def cache_key(self, text: str, voice: str, lang: str) -> str:
        return hashlib.sha1(f"{text.strip()}|{voice}|{lang}".encode()).hexdigest()

    def _normalize_tts_lang(self, lang: str) -> str:
        allowed = {
            "hi-IN", "en-IN", "ta-IN", "te-IN", "kn-IN",
            "ml-IN", "mr-IN", "pa-IN", "bn-IN", "gu-IN", "auto",
        }
        if lang in allowed:
            return lang
        if lang.lower().startswith("hi"):
            return "hi-IN"
        if lang.lower().startswith("en"):
            return "en-IN"
        return "auto"

    async def _wait_slot(self) -> None:
        now = self._now()
        if self._last_call_at is not None:
            elapsed = now - self._last_call_at
            if elapsed < self._min_interval:
                await self._sleep(self._min_interval - elapsed)
        self._last_call_at = self._now()

    async def synthesize(self, text: str, lang: str = "hi-IN", voice: str | None = None) -> bytes:
        clean_text = text.strip()[:2048]
        if not clean_text:
            raise TtsUnavailableError("Empty TTS text")

        chosen_voice = (voice or self.settings.GNANI_TTS_VOICE or "Sunaina").strip()
        tts_lang = self._normalize_tts_lang(lang)
        key = self.cache_key(clean_text, chosen_voice, tts_lang)

        if key in self.mem_cache:
            return self.mem_cache[key]

        disk_path = self.cache_dir / f"{key}.wav"
        if disk_path.exists():
            data = disk_path.read_bytes()
            self.mem_cache[key] = data
            return data

        if self.settings.DEMO_MODE or not self.settings.GNANI_API_KEY:
            raise TtsUnavailableError("Gnani TTS offline/demo fallback")

        payload = {
            "text": clean_text,
            "voice": chosen_voice,
            "model": "timbre-v3.0",
            "language": tts_lang,
            "audio_config": {"sample_rate": 24000, "container": "wav"},
            "speed": 1.0,
        }
        headers = {"X-API-Key-ID": self.settings.GNANI_API_KEY}

        async with self._lock:
            # Re-check cache after acquiring lock
            if key in self.mem_cache:
                return self.mem_cache[key]

            last_err: Exception | None = None
            for attempt in range(MAX_RETRIES + 1):
                await self._wait_slot()
                try:
                    if self._client is not None:
                        resp = await self._client.post(
                            self.settings.GNANI_TTS_URL,
                            headers=headers,
                            json=payload,
                            timeout=60.0,
                        )
                    else:
                        async with httpx.AsyncClient(timeout=60.0) as client:
                            resp = await client.post(
                                self.settings.GNANI_TTS_URL,
                                headers=headers,
                                json=payload,
                            )
                except httpx.HTTPError as exc:
                    last_err = exc
                    if attempt < MAX_RETRIES:
                        await self._sleep(RETRY_BACKOFF)
                        continue
                    raise TtsUnavailableError(f"Gnani TTS error: {exc}") from exc

                if resp.status_code == 429 and attempt < MAX_RETRIES:
                    await self._sleep(RETRY_BACKOFF)
                    continue
                if resp.status_code >= 400:
                    raise TtsUnavailableError(f"Gnani TTS HTTP {resp.status_code}")

                audio = resp.content
                if len(audio) < 44:
                    raise TtsUnavailableError("Gnani TTS returned short audio")

                self.mem_cache[key] = audio
                try:
                    disk_path.write_bytes(audio)
                except OSError:
                    pass
                return audio

            raise TtsUnavailableError(f"Gnani TTS failed: {last_err}")
