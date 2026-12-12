"""Narration, voice turn, patch generation, and IntentReceipt routes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from app.schemas import (
    IntentReceipt,
    NarrateRequest,
    PatchBundleResponse,
    PatchRequest,
    TurnRequest,
    VoiceTurn,
)
from app.services.analysis_store import AnalysisRecord, AnalysisStore
from app.services.orchestrator import Orchestrator

router = APIRouter(prefix="/api", tags=["voice"])


def _get_store(request: Request) -> AnalysisStore:
    return request.app.state.store


def _get_orchestrator(request: Request) -> Orchestrator:
    orch: Orchestrator | None = getattr(request.app.state, "orchestrator", None)
    if orch is None:
        orch = Orchestrator(_get_store(request))
        request.app.state.orchestrator = orch
    return orch


def _require_ready_record(store: AnalysisStore, analysis_id: str) -> AnalysisRecord:
    record = store.get_record(analysis_id)
    if record is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": "Analysis not found"},
        )
    if record.status != "ready":
        raise HTTPException(
            status_code=409,
            detail={"code": "NOT_READY", "message": f"Analysis status is {record.status}"},
        )
    return record


@router.post(
    "/analyze/{analysis_id}/narrate",
    response_model=VoiceTurn,
    response_model_exclude_none=True,
)
async def narrate_finding(
    analysis_id: str,
    body: NarrateRequest,
    request: Request,
) -> VoiceTurn:
    store = _get_store(request)
    record = _require_ready_record(store, analysis_id)
    orch = _get_orchestrator(request)
    try:
        return await orch.narrate(
            record,
            body.findingId,
            lang=body.lang,
            cache=body.cache,
        )
    except KeyError as exc:
        raise HTTPException(
            status_code=404,
            detail={"code": "FINDING_NOT_FOUND", "message": str(exc)},
        ) from exc


@router.post(
    "/analyze/{analysis_id}/turn",
    response_model=VoiceTurn,
    response_model_exclude_none=True,
)
async def voice_turn(
    analysis_id: str,
    body: TurnRequest,
    request: Request,
) -> VoiceTurn:
    store = _get_store(request)
    record = _require_ready_record(store, analysis_id)
    orch = _get_orchestrator(request)
    return await orch.handle_turn(
        record,
        body.transcript,
        focus_finding_id=body.focusFindingId,
        lang=body.lang,
        cache=body.cache,
    )


@router.post(
    "/analyze/{analysis_id}/patch",
    response_model=PatchBundleResponse,
    response_model_exclude_none=True,
)
async def propose_finding_patch(
    analysis_id: str,
    body: PatchRequest,
    request: Request,
) -> PatchBundleResponse:
    store = _get_store(request)
    record = _require_ready_record(store, analysis_id)
    orch = _get_orchestrator(request)
    try:
        patch, receipt = await orch.propose_patch(
            record,
            body.findingId,
            instruction=body.instruction,
        )
        return PatchBundleResponse(patch=patch, receipt=receipt)
    except KeyError as exc:
        raise HTTPException(
            status_code=404,
            detail={"code": "FINDING_NOT_FOUND", "message": str(exc)},
        ) from exc


@router.get(
    "/analyze/{analysis_id}/receipt/{patch_id}",
    response_model=IntentReceipt,
    response_model_exclude_none=True,
)
async def get_patch_receipt(
    analysis_id: str,
    patch_id: str,
    request: Request,
) -> IntentReceipt:
    store = _get_store(request)
    record = _require_ready_record(store, analysis_id)
    receipt = record.receipts.get(patch_id)
    if receipt is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "RECEIPT_NOT_FOUND", "message": "Intent receipt not found"},
        )
    return receipt
