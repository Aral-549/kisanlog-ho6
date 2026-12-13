"""Runtime configuration for PS1 Voice Crop-Health Log."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, Field, model_validator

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
    GNANI_API_KEY: str = ""
    GNANI_STT_STREAM_URL: str = "wss://api.vachana.ai/stt/v3/stream"
    GNANI_STT_REST_URL: str = "https://api.vachana.ai/stt/v3"
    GNANI_TTS_URL: str = "https://api.vachana.ai/api/v1/tts/inference"
    GNANI_EVON_URL: str = "https://api.vachana.ai/v1/chat/completions"
    GNANI_EVON_MODEL: str = "evon-v3.5"
    GNANI_TTS_VOICE: str = "Sunaina"
    STT_LANGUAGE_CODE: str = "hi-IN,en-IN"
    STT_FORMAT: str = "transcribe"

    PRUNE_API_KEY: str = ""
    PRUNE_BASE_URL: str = "https://api.withprune.com/v1"
    PRUNE_MODEL: str = ""
    LLM_DIRECT_FALLBACK: bool = True

    AWS_REGION: str = "us-east-1"
    AWS_BEDROCK_MODEL_ID: str = "us.amazon.nova-lite-v1:0"
    AWS_BEDROCK_ENABLED: bool = False
    # get_settings enables competition mode by default for the running application.
    COMPETITION_MODE: bool = False
    OFFICER_PASSWORD: str = ""
    # Demo only: when "1", /officer shows the officer password so judges can sign in.
    OFFICER_SHOW_PASSWORD: bool = False

    SQLITE_PATH: Path = Field(default_factory=lambda: REPO_ROOT / "work" / "reports.db")
    FIXTURES_DIR: Path = Field(default_factory=lambda: REPO_ROOT / "fixtures")
    WEB_DIR: Path = Field(default_factory=lambda: REPO_ROOT / "apps" / "web")
    ALLOWED_ORIGINS: list[str] = Field(
        default_factory=lambda: ["http://localhost:8000", "http://127.0.0.1:8000"]
    )
    DEMO_MODE: bool = False
    ENVIRONMENT: str = "development"

    @model_validator(mode="after")
    def competition_providers(self) -> Settings:
        if self.COMPETITION_MODE:
            self.AWS_BEDROCK_ENABLED = False
            self.PRUNE_API_KEY = ""
            self.PRUNE_MODEL = ""
            self.LLM_DIRECT_FALLBACK = True
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    load_dotenv(REPO_ROOT / ".env", override=False)

    sqlite_raw = os.environ.get("SQLITE_PATH", "./work/reports.db").strip() or "./work/reports.db"
    sqlite_path = Path(sqlite_raw)
    if not sqlite_path.is_absolute():
        sqlite_path = (REPO_ROOT / sqlite_path).resolve()

    fixtures_raw = os.environ.get("FIXTURES_DIR", "").strip()
    fixtures_dir = Path(fixtures_raw).resolve() if fixtures_raw else REPO_ROOT / "fixtures"

    web_raw = os.environ.get("WEB_DIR", "").strip()
    web_dir = Path(web_raw).resolve() if web_raw else REPO_ROOT / "apps" / "web"

    return Settings(
        GNANI_API_KEY=os.environ.get("GNANI_API_KEY", "").strip(),
        GNANI_STT_STREAM_URL=os.environ.get(
            "GNANI_STT_STREAM_URL", "wss://api.vachana.ai/stt/v3/stream"
        ).strip(),
        GNANI_STT_REST_URL=os.environ.get(
            "GNANI_STT_REST_URL", "https://api.vachana.ai/stt/v3"
        ).strip(),
        GNANI_TTS_URL=os.environ.get(
            "GNANI_TTS_URL", "https://api.vachana.ai/api/v1/tts/inference"
        ).strip(),
        GNANI_EVON_URL=os.environ.get(
            "GNANI_EVON_URL", "https://api.vachana.ai/v1/chat/completions"
        ).strip(),
        GNANI_EVON_MODEL=os.environ.get("GNANI_EVON_MODEL", "evon-v3.5").strip() or "evon-v3.5",
        GNANI_TTS_VOICE=os.environ.get("GNANI_TTS_VOICE", "Sunaina").strip() or "Sunaina",
        STT_LANGUAGE_CODE=os.environ.get("STT_LANGUAGE_CODE", "hi-IN,en-IN").strip()
        or "hi-IN,en-IN",
        STT_FORMAT=os.environ.get("STT_FORMAT", "transcribe").strip() or "transcribe",
        PRUNE_API_KEY=os.environ.get("PRUNE_API_KEY", "").strip(),
        PRUNE_BASE_URL=os.environ.get("PRUNE_BASE_URL", "https://api.withprune.com/v1").strip(),
        PRUNE_MODEL=(
            os.environ.get("PRUNE_MODEL", "").strip()
            or os.environ.get("PRUNE_MODEL_FAST", "").strip()
        ),
        LLM_DIRECT_FALLBACK=_parse_bool(os.environ.get("LLM_DIRECT_FALLBACK"), True),
        AWS_REGION=os.environ.get("AWS_REGION", "us-east-1").strip() or "us-east-1",
        AWS_BEDROCK_MODEL_ID=os.environ.get(
            "AWS_BEDROCK_MODEL_ID", "us.amazon.nova-lite-v1:0"
        ).strip(),
        AWS_BEDROCK_ENABLED=_parse_bool(os.environ.get("AWS_BEDROCK_ENABLED"), False),
        OFFICER_PASSWORD=os.environ.get("OFFICER_PASSWORD", "").strip().strip("\"'"),
        OFFICER_SHOW_PASSWORD=_parse_bool(os.environ.get("OFFICER_SHOW_PASSWORD"), False),
        COMPETITION_MODE=_parse_bool(os.environ.get("COMPETITION_MODE"), True),
        SQLITE_PATH=sqlite_path,
        FIXTURES_DIR=fixtures_dir,
        WEB_DIR=web_dir,
        ALLOWED_ORIGINS=_parse_csv(
            os.environ.get("ALLOWED_ORIGINS"),
            ["http://localhost:8000", "http://127.0.0.1:8000"],
        ),
        DEMO_MODE=_parse_bool(os.environ.get("DEMO_MODE"), False),
        ENVIRONMENT=os.environ.get("ENVIRONMENT", "development").strip() or "development",
    )
