"""Application configuration parsed from environment variables."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, Field

REPO_ROOT = Path(__file__).resolve().parents[3]


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_csv(value: str | None, default: list[str]) -> list[str]:
    if not value:
        return list(default)
    items = [item.strip() for item in value.split(",") if item.strip()]
    return items or list(default)


class Settings(BaseModel):
    """Runtime settings for VoiceSec War Room backend."""

    PRUNE_API_KEY: str = ""
    PRUNE_BASE_URL: str = "https://api.withprune.com/v1"
    PRUNE_MODEL_FAST: str = ""
    PRUNE_MODEL_STRONG: str = ""

    GNANI_API_KEY: str = ""
    GNANI_STT_URL: str = "https://api.vachana.ai/stt/v3"
    GNANI_TTS_URL: str = "https://api.vachana.ai/api/v1/tts/inference"
    GNANI_VOICE: str = "Shivani"

    ARGOSX_CAMPAIGN: str = "voicesec-war-room"
    ARGOSX_API_KEY: str = ""
    ARGOSX_EVENT_CODE: str = ""

    GRAPHIFY_BIN: str = "graphify"
    WORK_DIR: Path = Field(default_factory=lambda: REPO_ROOT / "work")
    FIXTURES_DIR: Path = Field(default_factory=lambda: REPO_ROOT / "fixtures")
    ALLOWED_ORIGINS: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])
    DEMO_MODE: bool = False
    ENVIRONMENT: str = "development"
    STRICT_KEYS: bool = False

    def validate_required_keys(self) -> None:
        """Fail fast when live mode requires keys that are not configured."""
        if self.DEMO_MODE:
            return
        missing: list[str] = []
        if not self.PRUNE_API_KEY:
            missing.append("PRUNE_API_KEY")
        if not self.PRUNE_MODEL_FAST:
            missing.append("PRUNE_MODEL_FAST")
        if not self.GNANI_API_KEY:
            missing.append("GNANI_API_KEY")
        if missing:
            raise RuntimeError(
                f"Missing required keys for live mode (set DEMO_MODE=1 or configure): {', '.join(missing)}"
            )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load settings once from environment and optional root .env file."""
    load_dotenv(REPO_ROOT / ".env", override=False)

    work_dir_raw = os.environ.get("WORK_DIR", "./work").strip() or "./work"
    work_dir = Path(work_dir_raw)
    if not work_dir.is_absolute():
        work_dir = (REPO_ROOT / work_dir).resolve()

    fixtures_raw = os.environ.get("FIXTURES_DIR", "").strip()
    fixtures_dir = Path(fixtures_raw).resolve() if fixtures_raw else REPO_ROOT / "fixtures"

    settings = Settings(
        PRUNE_API_KEY=os.environ.get("PRUNE_API_KEY", "").strip(),
        PRUNE_BASE_URL=os.environ.get("PRUNE_BASE_URL", "https://api.withprune.com/v1").strip(),
        PRUNE_MODEL_FAST=os.environ.get("PRUNE_MODEL_FAST", "").strip(),
        PRUNE_MODEL_STRONG=os.environ.get("PRUNE_MODEL_STRONG", "").strip(),
        GNANI_API_KEY=os.environ.get("GNANI_API_KEY", "").strip(),
        GNANI_STT_URL=os.environ.get("GNANI_STT_URL", "https://api.vachana.ai/stt/v3").strip(),
        GNANI_TTS_URL=os.environ.get(
            "GNANI_TTS_URL", "https://api.vachana.ai/api/v1/tts/inference"
        ).strip(),
        GNANI_VOICE=os.environ.get("GNANI_VOICE", "Shivani").strip() or "Shivani",
        ARGOSX_CAMPAIGN=os.environ.get("ARGOSX_CAMPAIGN", "voicesec-war-room").strip()
        or "voicesec-war-room",
        ARGOSX_API_KEY=os.environ.get("ARGOSX_API_KEY", "").strip(),
        ARGOSX_EVENT_CODE=os.environ.get("ARGOSX_EVENT_CODE", "").strip(),
        GRAPHIFY_BIN=os.environ.get("GRAPHIFY_BIN", "graphify").strip() or "graphify",
        WORK_DIR=work_dir,
        FIXTURES_DIR=fixtures_dir,
        ALLOWED_ORIGINS=_parse_csv(os.environ.get("ALLOWED_ORIGINS"), ["http://localhost:3000"]),
        DEMO_MODE=_parse_bool(os.environ.get("DEMO_MODE"), False),
        ENVIRONMENT=os.environ.get("ENVIRONMENT", "development").strip() or "development",
        STRICT_KEYS=_parse_bool(os.environ.get("STRICT_KEYS"), False),
    )
    if settings.STRICT_KEYS:
        settings.validate_required_keys()
    return settings
