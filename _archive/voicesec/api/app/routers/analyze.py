"""Analysis, graph, findings, blast radius, SSE events, and demo fixture routes."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from app.schemas import (
    AnalysisStatusResponse,
    AnalyzeAccepted,
    AnalyzeRequest,
    BlastRadius,
    DemoFixtureResponse,
    RepoGraph,
    SecurityFinding,
)
from app.services.analysis_store import AnalysisRecord, AnalysisStore

router = APIRouter(prefix="/api", tags=["analyze"])


def _get_store(request: Request) -> AnalysisStore:
    return request.app.state.store


def _require_record(store: AnalysisStore, analysis_id: str) -> AnalysisRecord:
    record = store.get_record(analysis_id)
    if record is None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Analysis not found"})
    return record


@router.post("/analyze", status_code=202, response_model=AnalyzeAccepted)
async def start_analyze(body: AnalyzeRequest, request: Request) -> AnalyzeAccepted:
    store = _get_store(request)
    try:
        record = await store.start_analysis(body.repoUrl, body.liveUrl)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail={"code": "INVALID_URL", "message": str(exc)},
        ) from exc
    return AnalyzeAccepted(analysisId=record.analysis_id)


@router.get(
    "/analyze/{analysis_id}",
    response_model=AnalysisStatusResponse,
    response_model_exclude_none=True,
)
async def get_analyze_status(analysis_id: str, request: Request) -> AnalysisStatusResponse:
    record = _require_record(_get_store(request), analysis_id)
    return record.to_status()


@router.get("/analyze/{analysis_id}/events")
async def stream_analyze_events(analysis_id: str, request: Request) -> StreamingResponse:
    record = _require_record(_get_store(request), analysis_id)

    async def event_stream() -> AsyncIterator[str]:
        sent_idx = 0
        while True:
            if await request.is_disconnected():
                break

            async with record.event_cond:
                while sent_idx >= len(record.events) and record.status not in {"ready", "failed"}:
                    try:
                        await asyncio.wait_for(record.event_cond.wait(), timeout=15.0)
                    except TimeoutError:
                        yield ": keepalive\n\n"
                        if await request.is_disconnected():
                            return

                pending = record.events[sent_idx:]
                sent_idx = len(record.events)
                terminal = record.status in {"ready", "failed"}

            for event_name, payload in pending:
                yield f"event: {event_name}\ndata: {json.dumps(payload)}\n\n"

            if terminal and sent_idx >= len(record.events):
                break

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get(
    "/analyze/{analysis_id}/graph",
    response_model=RepoGraph,
    response_model_exclude_none=True,
)
async def get_analyze_graph(analysis_id: str, request: Request) -> RepoGraph:
    record = _require_record(_get_store(request), analysis_id)
    if record.graph is None:
        raise HTTPException(
            status_code=409,
            detail={"code": "GRAPH_NOT_READY", "message": f"Analysis status is {record.status}"},
        )
    return record.graph


@router.get(
    "/analyze/{analysis_id}/findings",
    response_model=list[SecurityFinding],
    response_model_exclude_none=True,
)
async def get_analyze_findings(analysis_id: str, request: Request) -> list[SecurityFinding]:
    record = _require_record(_get_store(request), analysis_id)
    if record.status not in {"ready", "scanning"} and not record.findings:
        raise HTTPException(
            status_code=409,
            detail={"code": "FINDINGS_NOT_READY", "message": f"Analysis status is {record.status}"},
        )
    return record.findings


@router.get(
    "/analyze/{analysis_id}/blast/{finding_id}",
    response_model=BlastRadius,
    response_model_exclude_none=True,
)
async def get_finding_blast(
    analysis_id: str, finding_id: str, request: Request
) -> BlastRadius:
    store = _get_store(request)
    record = _require_record(store, analysis_id)
    blast = store.get_blast_radius(record, finding_id)
    if blast is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "FINDING_NOT_FOUND", "message": "Finding not found"},
        )
    return blast


@router.get("/demo/fixture", response_model=DemoFixtureResponse)
async def load_demo_fixture(request: Request) -> DemoFixtureResponse:
    store = _get_store(request)
    record = await store.load_demo_fixture()
    return DemoFixtureResponse(analysisId=record.analysis_id)
