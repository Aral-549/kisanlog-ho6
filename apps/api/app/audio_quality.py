"""Rough per-turn audio quality from PCM16 16 kHz mono (contracts/field-radar.md R8-R9).

SNR here is p90 / p10 of 20 ms frame RMS, in dB. It is a heuristic for "check this
field when calling back", not a measurement standard. Thresholds are our own values.
"""

from __future__ import annotations

import math
from array import array

FRAME_SAMPLES = 320  # 20 ms at 16 kHz
MIN_FRAMES = 10
LOW_SNR_DB = 12.0
LOW_STT_CONFIDENCE = 0.6
MAX_SNR_DB = 60.0


def pcm16_snr_db(pcm: bytes) -> float | None:
    usable = len(pcm) - (len(pcm) % 2)
    if usable <= 0:
        return None
    samples = array("h")
    samples.frombytes(pcm[:usable])
    n_frames = len(samples) // FRAME_SAMPLES
    if n_frames < MIN_FRAMES:
        return None
    rms: list[float] = []
    for i in range(n_frames):
        frame = samples[i * FRAME_SAMPLES : (i + 1) * FRAME_SAMPLES]
        rms.append(math.sqrt(sum(s * s for s in frame) / FRAME_SAMPLES))
    rms.sort()
    p10 = rms[int(0.10 * (n_frames - 1))]
    p90 = rms[int(0.90 * (n_frames - 1))]
    if p90 <= 0:
        return None  # pure silence: nothing to judge
    if p10 <= 1.0:
        return MAX_SNR_DB
    return round(min(MAX_SNR_DB, 20.0 * math.log10(p90 / p10)), 1)


def verify_reason(snr_db: float | None, stt_confidence: float | None) -> str | None:
    """Why an officer should double-check fields from this turn, or None."""
    if stt_confidence is not None and stt_confidence < LOW_STT_CONFIDENCE:
        return f"Low speech-to-text confidence ({stt_confidence:.2f})"
    if snr_db is not None and snr_db < LOW_SNR_DB:
        return f"Noisy audio (about {snr_db:.0f} dB above background)"
    return None
