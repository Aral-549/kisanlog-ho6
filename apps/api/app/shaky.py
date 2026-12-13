"""Doubtful values: flagged so the read-back can ask the farmer to double-check them.

Rules are deliberately simple and deterministic (no LLM): a wrong area or duration changes
the officer's triage, so an implausible-looking number is confirmed aloud, not trusted.
"""

from __future__ import annotations

from app.schemas import FieldName, FieldReport

# Above these, the number is unusual for one smallholder plot and is worth a second look.
_AREA_LIMIT = {"acre": 50, "bigha": 100, "hectare": 20, "katha": 200, "guntha": 2000, "decimal": 5000, "percent": 100}
_DURATION_LIMIT_DAYS = {"day": 60, "week": 8, "month": 2}
LOW_CONFIDENCE = 0.6


def shaky_fields(report: FieldReport) -> list[FieldName]:
    out: list[FieldName] = []
    area = report.area_affected.value
    amount = getattr(area, "amount", None)
    unit = getattr(area, "unit", None)
    if amount is not None and unit in _AREA_LIMIT and amount > _AREA_LIMIT[unit]:
        out.append("area_affected")
    dur = report.since_when.value
    d_amount = getattr(dur, "amount", None)
    d_unit = getattr(dur, "unit", None)
    if d_amount is not None and d_unit in _DURATION_LIMIT_DAYS and d_amount > _DURATION_LIMIT_DAYS[d_unit]:
        out.append("since_when")
    for name in ("crop", "sowing_date", "growth_stage", "symptom", "area_affected", "since_when"):
        fv = getattr(report, name)
        if not fv.missing and 0 < fv.confidence < LOW_CONFIDENCE and name not in out:
            out.append(name)  # type: ignore[arg-type]
    return out
