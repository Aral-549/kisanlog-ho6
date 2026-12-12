"""Prune telemetry metrics router."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request

from app.schemas import PruneMetrics
from app.services.analysis_store import AnalysisStore

router = APIRouter(prefix="/api", tags=["metrics"])


@router.get("/metrics", response_model=PruneMetrics, response_model_exclude_none=True)
async def get_metrics(
    request: Request,
    analysisId: str | None = Query(default=None),
) -> PruneMetrics:
    store: AnalysisStore = request.app.state.store
    return store.metrics.snapshot(analysis_id=analysisId)
