"""Vercel entry point: serves the FastAPI app (API + static web shell) as one function.

Vercel has no WebSocket support, so /ws/stt fails there and the web app falls back to
POST /api/stt-clip. SQLite lives in /tmp, which is per-instance and wiped on cold start.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "apps" / "api"))

os.environ.setdefault("SQLITE_PATH", "/tmp/kisanlog/reports.db")
os.environ.setdefault("ENVIRONMENT", "production")
os.environ.setdefault("COMPETITION_MODE", "1")

from app.main import app  # noqa: E402

__all__ = ["app"]
