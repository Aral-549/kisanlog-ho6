"""FastAPI WebSocket proxy for Gnani Realtime STT + REST WAV fallback."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import struct
from typing import Any

import httpx
import websockets
from fastapi import WebSocket, WebSocketDisconnect

from app.audio_quality import pcm16_snr_db
from app.config import Settings
from app.dialog import DialogManager
from app.normalize import get_agri_keyterms
from app.schemas import VoiceSegmentRef

logger = logging.getLogger(__name__)

FRAME_BYTES = 1024
FRAME_PACE_SECONDS = 0.032
COMMIT_WAIT_SECONDS = 2.5
TOPIC_TEXT = (
    "An Indian farmer describing a crop problem in the field: crop name, "
    "sowing date, growth stage, symptoms, affected area and duration."
)

SUPPORTED_LOCALES = frozenset(
    "bn-IN en-IN gu-IN hi-IN kn-IN ml-IN mr-IN pa-IN ta-IN te-IN".split()
)


def language_options(lang: str) -> tuple[str, list[str]]:
    """UI selection -> single locale and optional candidates (official Python SDK contract)."""
    codes = list(dict.fromkeys(part.strip() for part in lang.split(",")))
    if codes == ["indic-auto"]:
        return "indic-auto", []
    if not 1 <= len(codes) <= 4 or any(code not in SUPPORTED_LOCALES for code in codes):
        raise ValueError("Choose one to four supported speech languages, or indic-auto")
    return (codes[0], []) if len(codes) == 1 else ("indic-auto", codes)


def reply_language(detected: str | None, selection: str) -> str:
    """Never pass auto or a locale list to dialogue/TTS."""
    if detected in SUPPORTED_LOCALES:
        return detected
    first = selection.split(",")[0].strip()
    return first if first in SUPPORTED_LOCALES else "hi-IN"


def wrap_pcm16_as_wav(pcm: bytes, sample_rate: int = 16000) -> bytes:
    """Wrap raw 16-bit mono PCM bytes with a standard 44-byte RIFF/WAVE header."""
    data_size = len(pcm)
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
    return header + pcm


def build_gnani_stream_headers(settings: Settings, lang: str) -> dict[str, str]:
    """Construct ASCII-safe Gnani Realtime STT handshake headers."""
    keyterms_json = json.dumps(get_agri_keyterms(), ensure_ascii=True)
    locale, candidates = language_options(lang or settings.STT_LANGUAGE_CODE)
    return {
        "x-api-key-id": settings.GNANI_API_KEY,
        "x-model": "prisma-v3.0",
        "lang_code": locale,
        **({"x-language-candidates": ",".join(candidates)} if candidates else {}),
        "x-sample-rate": "16000",
        "x-format": settings.STT_FORMAT or "transcribe",
        "x-keywords": keyterms_json,
        "x-min-silence-ms": "800",
        "x-idle-timeout-sec": "300",
    }


async def transcribe_clip_rest(
    settings: Settings,
    audio_bytes: bytes,
    *,
    lang: str,
    is_raw_pcm: bool = False,
    client: httpx.AsyncClient | None = None,
) -> tuple[str, str | None]:
    """REST STT fallback (POST /stt/v3) accepting WAV or raw 16 kHz PCM."""
    locale, candidates = language_options(lang or settings.STT_LANGUAGE_CODE)
    if settings.DEMO_MODE:
        return "Mera dhan hai, poore khet mein patte peele pad gaye hain.", lang

    if not settings.GNANI_API_KEY:
        raise RuntimeError("GNANI_API_KEY not configured")

    wav_bytes = (
        audio_bytes
        if audio_bytes[:4] == b"RIFF" and not is_raw_pcm
        else wrap_pcm16_as_wav(audio_bytes)
    )
    keyterms_json = json.dumps(get_agri_keyterms(), ensure_ascii=True)
    form_data = {
        "model": "prisma-v3.0",
        "language_code": locale,
        **({"multi_lang_codes": ",".join(candidates)} if candidates else {}),
        "format": settings.STT_FORMAT or "transcribe",
        "keyterms": keyterms_json,
        "topic": TOPIC_TEXT,
    }
    headers = {"X-API-Key-ID": settings.GNANI_API_KEY}

    if client is not None:
        resp = await client.post(
            settings.GNANI_STT_REST_URL,
            headers=headers,
            data=form_data,
            files={"audio_file": ("clip.wav", wav_bytes, "audio/wav")},
            timeout=35.0,
        )
    else:
        async with httpx.AsyncClient(timeout=35.0) as http_client:
            resp = await http_client.post(
                settings.GNANI_STT_REST_URL,
                headers=headers,
                data=form_data,
                files={"audio_file": ("clip.wav", wav_bytes, "audio/wav")},
            )

    if resp.status_code >= 400:
        raise RuntimeError(f"Gnani REST STT HTTP {resp.status_code}")

    payload = resp.json()
    if payload.get("success") is False or payload.get("error"):
        raise RuntimeError("Gnani REST STT rejected the request")
    transcript = str(payload.get("transcript") or "").strip()
    detected = payload.get("detected_language_code")
    return transcript, str(detected) if detected else None


async def handle_stt_websocket(
    browser: WebSocket,
    settings: Settings,
    dialog: DialogManager,
    *,
    session_id: str | None,
    lang: str,
) -> None:
    """Bridge browser PCM frames to Gnani Realtime STT with commit on release & REST fallback."""
    await browser.accept()
    try:
        language_options(lang or settings.STT_LANGUAGE_CODE)
    except ValueError as exc:
        await browser.send_json({"type": "error", "message": str(exc)})
        await browser.close(code=1008)
        return
    if session_id and session_id not in dialog.sessions:
        await browser.send_json({"type": "error", "message": "Session expired; start a new report"})
        await browser.close(code=1008)
        return
    sess = dialog.get_or_create(session_id, lang=reply_language(None, lang))

    if not settings.DEMO_MODE and not settings.GNANI_API_KEY:
        await browser.send_json({"type": "error", "message": "Speech service not configured"})
        await browser.close(code=1011)
        return

    if settings.DEMO_MODE:
        await browser.send_json({"type": "fallback", "mode": "rest", "reason": "demo_or_no_key"})
        await browser.send_json({"type": "state", "session": dialog.initial_view(sess).model_dump()})
        try:
            while True:
                msg = await browser.receive()
                if msg.get("type") == "websocket.disconnect":
                    break
                if msg.get("text"):
                    ctrl = json.loads(msg["text"])
                    if ctrl.get("type") == "end_turn":
                        sample_text = "Mera dhan hai, 15 November ko boya tha, tillering stage hai, patte peele ho rahe hain, 2 acre mein, 3 hafte se."
                        view = await dialog.process_turn(
                            session_id=sess.session_id,
                            transcript_raw=sample_text,
                            stt_path="fixture",
                            lang=lang,
                        )
                        await browser.send_json(
                            {
                                "type": "turn_final",
                                "text": sample_text,
                                "detectedLanguage": lang,
                                "sttPath": "fixture",
                            }
                        )
                        await browser.send_json({"type": "state", "session": view.model_dump()})
        except WebSocketDisconnect:
            return
        return

    headers = build_gnani_stream_headers(settings, lang)
    try:
        gnani_ws = await websockets.connect(
            settings.GNANI_STT_STREAM_URL,
            additional_headers=headers,
            open_timeout=5.0,
        )
    except Exception as exc:
        logger.warning("Gnani WS connect failed (%s); instructing browser REST fallback", type(exc).__name__)
        await browser.send_json({"type": "fallback", "mode": "rest", "reason": type(exc).__name__})
        await browser.close()
        return

    await browser.send_json({"type": "ready", "stt": "stream", "sessionId": sess.session_id})
    await browser.send_json({"type": "state", "session": dialog.initial_view(sess).model_dump()})

    pcm_buffer = bytearray()
    turn_pcm = bytearray()
    turn_segments: list[VoiceSegmentRef] = []
    turn_confidences: list[float] = []
    detected_lang: str | None = None
    last_transcript_event = asyncio.Event()
    gnani_dead = False

    async def _send_upstream(payload: bytes | str) -> None:
        nonlocal gnani_dead
        if gnani_dead:
            return
        try:
            await gnani_ws.send(payload)
        except Exception as exc:
            gnani_dead = True
            logger.warning("Gnani WS send failed mid-turn (%s); will fallback to REST", type(exc).__name__)

    async def upstream_reader() -> None:
        nonlocal detected_lang, gnani_dead
        try:
            async for raw_msg in gnani_ws:
                if not isinstance(raw_msg, str):
                    continue
                data: dict[str, Any] = json.loads(raw_msg)
                mtype = data.get("type")
                if mtype == "transcript":
                    text = str(data.get("text") or "").strip()
                    seg_id = str(data.get("segment_id") or f"seg-{len(turn_segments) + 1}")
                    if data.get("detected_language_code"):
                        detected_lang = str(data["detected_language_code"])
                    conf = data.get("confidence")
                    if text and isinstance(conf, (int, float)) and not isinstance(conf, bool) and 0 <= conf <= 1:
                        turn_confidences.append(float(conf))
                    if text:
                        turn_segments.append(VoiceSegmentRef(segmentId=seg_id, text=text))
                        await browser.send_json({"type": "partial", "text": text, "segmentId": seg_id})
                    last_transcript_event.set()
                elif mtype == "error":
                    gnani_dead = True
                    last_transcript_event.set()
                    await browser.send_json(
                        {"type": "fallback", "mode": "rest", "reason": "stream_error"}
                    )
        except Exception:
            pass
        finally:
            gnani_dead = True
            last_transcript_event.set()

    reader_task = asyncio.create_task(upstream_reader())

    try:
        while True:
            msg = await browser.receive()
            if msg.get("type") == "websocket.disconnect":
                break

            if msg.get("bytes"):
                chunk = msg["bytes"]
                pcm_buffer.extend(chunk)
                turn_pcm.extend(chunk)
                while len(pcm_buffer) >= FRAME_BYTES:
                    frame = bytes(pcm_buffer[:FRAME_BYTES])
                    del pcm_buffer[:FRAME_BYTES]
                    if not gnani_dead:
                        await _send_upstream(frame)
                        await asyncio.sleep(FRAME_PACE_SECONDS)

            elif msg.get("text"):
                ctrl = json.loads(msg["text"])
                ctype = ctrl.get("type")
                if ctype == "cancel":
                    pcm_buffer.clear()
                    turn_pcm.clear()
                    turn_segments.clear()
                    turn_confidences.clear()
                    continue

                if ctype == "end_turn":
                    if pcm_buffer and not gnani_dead:
                        padded = bytes(pcm_buffer) + b"\x00" * (FRAME_BYTES - len(pcm_buffer))
                        await _send_upstream(padded)
                    pcm_buffer.clear()

                    if not gnani_dead:
                        last_transcript_event.clear()
                        await _send_upstream(json.dumps({"type": "commit"}))
                        if not gnani_dead:
                            with contextlib.suppress(TimeoutError):
                                await asyncio.wait_for(
                                    last_transcript_event.wait(), timeout=COMMIT_WAIT_SECONDS
                                )

                    joined_text = " ".join(s.text for s in turn_segments).strip()
                    stt_path = "stream"

                    if (not joined_text or gnani_dead) and turn_pcm:
                        # Automatic REST fallback if WS commit returned empty or upstream WS died mid-turn
                        try:
                            rest_text, rest_lang = await transcribe_clip_rest(
                                settings,
                                bytes(turn_pcm),
                                lang=lang,
                                is_raw_pcm=True,
                            )
                            if rest_text:
                                joined_text = rest_text
                                detected_lang = rest_lang or detected_lang
                                stt_path = "rest"
                            elif not joined_text:
                                stt_path = "rest"
                        except Exception as exc:
                            if not joined_text:
                                stt_path = "rest"
                            logger.warning("REST fallback inside WS also failed: %s", exc)

                    audio_ms = int((len(turn_pcm) / 2 / 16000) * 1000)
                    snr_db = await asyncio.to_thread(pcm16_snr_db, bytes(turn_pcm))
                    # Lowest segment confidence, only when Gnani sent one and the stream text was used.
                    stt_conf = min(turn_confidences) if turn_confidences and stt_path == "stream" else None
                    segs_copy = list(turn_segments)
                    turn_pcm.clear()
                    turn_segments.clear()
                    turn_confidences.clear()

                    speech_lang = reply_language(detected_lang, lang)
                    await browser.send_json(
                        {
                            "type": "turn_final",
                            "text": joined_text,
                            "detectedLanguage": speech_lang,
                            "sttPath": stt_path,
                        }
                    )
                    view = await dialog.process_turn(
                        session_id=sess.session_id,
                        request_id=str(ctrl.get("requestId") or "")[:100] or None,
                        transcript_raw=joined_text,
                        stt_path=stt_path,  # type: ignore[arg-type]
                        lang=speech_lang,
                        audio_ms=audio_ms,
                        detected_language=detected_lang,
                        segments=segs_copy,
                        snr_db=snr_db,
                        stt_confidence=stt_conf,
                    )
                    await browser.send_json({"type": "state", "session": view.model_dump()})

    except WebSocketDisconnect:
        pass
    finally:
        reader_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await reader_task
        with contextlib.suppress(Exception):
            await gnani_ws.close()
