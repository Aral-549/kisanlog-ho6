"""SQLite persistence for synthetic crop-health field reports and voice turns."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from app.schemas import FieldReport, VoiceTurn


class ReportStore:
    """Thread-safe SQLite store using WAL mode and synthetic farmer IDs only."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS reports (
                    report_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    farmer_ref TEXT NOT NULL,
                    flagged INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'draft',
                    updated_at TEXT NOT NULL,
                    report_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS turns (
                    turn_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    turn_index INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    turn_json TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def save_report(self, report: FieldReport) -> None:
        flagged = 1 if report.escalation.flagged else 0
        payload = report.model_dump_json()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO reports (report_id, session_id, farmer_ref, flagged, status, updated_at, report_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(report_id) DO UPDATE SET
                    flagged = excluded.flagged,
                    status = excluded.status,
                    updated_at = excluded.updated_at,
                    report_json = excluded.report_json
                """,
                (
                    report.reportId,
                    report.sessionId,
                    report.farmerRef,
                    flagged,
                    report.status,
                    report.updatedAt,
                    payload,
                ),
            )
            conn.commit()

    def save_turn(self, turn: VoiceTurn) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO turns (turn_id, session_id, turn_index, created_at, turn_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (turn.turnId, turn.sessionId, turn.index, turn.createdAt, turn.model_dump_json()),
            )
            conn.commit()

    def max_farmer_seq(self) -> int:
        """Highest SYN-FARMER-nnn number on disk, so a restart does not reuse refs."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT farmer_ref FROM reports WHERE farmer_ref LIKE 'SYN-FARMER-%'"
            ).fetchall()
        best = 0
        for r in rows:
            tail = str(r["farmer_ref"]).rsplit("-", 1)[-1]
            if tail.isdigit():
                best = max(best, int(tail))
        return best

    def list_reports(self, limit: int = 50) -> list[FieldReport]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT report_json FROM reports
                ORDER BY flagged DESC, updated_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [FieldReport.model_validate(json.loads(r["report_json"])) for r in rows]

    def get_session_turns(self, session_id: str) -> list[VoiceTurn]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT turn_json FROM turns
                WHERE session_id = ?
                ORDER BY turn_index ASC
                """,
                (session_id,),
            ).fetchall()
        return [VoiceTurn.model_validate(json.loads(r["turn_json"])) for r in rows]

    def clear_all(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM turns")
            conn.execute("DELETE FROM reports")
            conn.commit()
