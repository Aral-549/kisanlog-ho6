"""P0 Spike (b): Verify Gnani.ai TTS (Timbre v3.0) and STT (Prisma v3.0) with 1 req/s spacing."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    load_dotenv(root / ".env")

    api_key = os.environ.get("GNANI_API_KEY", "").strip()
    tts_url = os.environ.get(
        "GNANI_TTS_URL", "https://api.vachana.ai/api/v1/tts/inference"
    ).strip()
    stt_url = os.environ.get("GNANI_STT_URL", "https://api.vachana.ai/stt/v3").strip()
    voice = os.environ.get("GNANI_VOICE", "Shivani").strip() or "Shivani"

    if not api_key:
        print("Missing GNANI_API_KEY in .env", file=sys.stderr)
        return 1

    headers = {"X-API-Key-ID": api_key}
    out_wav = Path(__file__).resolve().parent / "out.wav"
    sample_wav = Path(sys.argv[1]) if len(sys.argv) > 1 else out_wav

    with httpx.Client(timeout=60.0) as client:
        # 1) TTS request
        tts_payload = {
            "text": "VoiceSec check. A hardcoded stripe key sits in auth and reaches checkout.",
            "voice": voice,
            "model": "timbre-v3.0",
            "language": "en-IN",
            "audio_config": {"sample_rate": 24000, "container": "wav"},
        }
        print("=== Gnani TTS ===")
        tts_resp = client.post(tts_url, headers=headers, json=tts_payload)
        print("TTS status:", tts_resp.status_code, tts_resp.headers.get("content-type"))
        tts_resp.raise_for_status()
        out_wav.write_bytes(tts_resp.content)
        print(f"Saved {len(tts_resp.content)} bytes to {out_wav}")

        # Respect 1 req/sec rate limit
        time.sleep(1.25)

        # 2) STT request (uses generated WAV or supplied WAV path)
        print("\n=== Gnani STT ===")
        with sample_wav.open("rb") as f:
            stt_resp = client.post(
                stt_url,
                headers=headers,
                data={"model": "prisma-v3.0", "language_code": "en-IN"},
                files={"audio_file": (sample_wav.name, f, "audio/wav")},
            )
        print("STT status:", stt_resp.status_code)
        print("STT body:", stt_resp.text)
        stt_resp.raise_for_status()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
