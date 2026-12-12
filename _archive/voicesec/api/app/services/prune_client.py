"""Prune OpenAI-compatible gateway client with real metadata/header telemetry tap."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, Protocol

import openai
from openai import AsyncOpenAI

from app.schemas import PruneCallReceipt, PruneFeature, VoiceTurn
from app.services.analysis_store import MetricsRegistry
from app.settings import Settings

logger = logging.getLogger(__name__)


class PruneShieldBlockedError(RuntimeError):
    """Raised when Prune Shield blocks a payload (must not retry same payload)."""

    def __init__(self, shield_code: str, message: str) -> None:
        super().__init__(message)
        self.shield_code = shield_code


class PruneUnavailableError(RuntimeError):
    """Raised when Prune returns 401/402/429/502 or network failure."""


@dataclass
class LlmResult:
    text: str
    receipt: PruneCallReceipt


class LlmProvider(Protocol):
    async def complete(
        self,
        *,
        feature: PruneFeature,
        analysis_id: str,
        messages: list[dict[str, str]],
        tier: Literal["fast", "strong"],
        cache: Literal["default", "off"] = "default",
        max_tokens: int = 600,
        run_id: str | None = None,
        budget_usd: float | None = None,
        max_steps: int | None = None,
    ) -> LlmResult: ...


def _parse_bool_header(val: str | None) -> bool | None:
    if val is None:
        return None
    low = val.strip().lower()
    if low in {"true", "1", "yes"}:
        return True
    if low in {"false", "0", "no"}:
        return False
    return None


def _read_float(meta: dict[str, Any], *keys: str) -> float | None:
    for key in keys:
        val = meta.get(key)
        if isinstance(val, (int, float)):
            return float(val)
        if isinstance(val, str):
            try:
                return float(val)
            except ValueError:
                pass
    for nested_key in ("cost", "costs", "pricing", "savings"):
        nested = meta.get(nested_key)
        if isinstance(nested, dict):
            for key in keys:
                val = nested.get(key)
                if isinstance(val, (int, float)):
                    return float(val)
    return None


def _read_int(meta: dict[str, Any], *keys: str) -> int | None:
    for key in keys:
        val = meta.get(key)
        if isinstance(val, int) and not isinstance(val, bool):
            return val
        if isinstance(val, float):
            return int(val)
    return None


def build_prune_receipt(
    *,
    feature: PruneFeature,
    requested_model: str,
    headers: Any,
    meta: dict[str, Any],
    shield_code: str | None = None,
) -> PruneCallReceipt:
    """Extract Prune call telemetry defensively from response headers and prune_metadata."""
    h_lower = {str(k).lower(): str(v) for k, v in dict(headers or {}).items()}

    cache_hit_hdr = _parse_bool_header(h_lower.get("x-prune-cache-hit"))
    cache_hit_meta = meta.get("cache_hit") if isinstance(meta.get("cache_hit"), bool) else None
    cache_hit = bool(cache_hit_meta if cache_hit_meta is not None else (cache_hit_hdr or False))

    route_hdr = _parse_bool_header(h_lower.get("x-prune-route-applied"))
    route_meta = meta.get("route_applied") if isinstance(meta.get("route_applied"), bool) else None
    route_applied = route_meta if route_meta is not None else route_hdr

    original_model = (
        meta.get("original_model")
        or h_lower.get("x-prune-original-model")
        or requested_model
    )
    routed_model = (
        meta.get("routed_model")
        or h_lower.get("x-prune-routed-model")
        or original_model
    )
    tokens_saved = _read_int(meta, "tokens_saved")
    cost_with = _read_float(meta, "cost_with_prune_usd", "with_prune_usd", "actual_cost_usd")
    cost_without = _read_float(
        meta, "cost_without_prune_usd", "without_prune_usd", "baseline_cost_usd"
    )
    if cost_without is None and cost_with is not None:
        saved_hdr = _read_float({"saved": h_lower.get("x-prune-cost-saved")}, "saved")
        if saved_hdr is not None:
            cost_without = round(cost_with + max(0.0, saved_hdr), 6)

    return PruneCallReceipt(
        feature=feature,
        cacheHit=cache_hit,
        cacheType=h_lower.get("x-prune-cache-type") or meta.get("cache_type"),
        originalModel=str(original_model) if original_model else None,
        routedModel=str(routed_model) if routed_model else None,
        routeApplied=route_applied,
        tokensSaved=tokens_saved,
        costWithPruneUsd=cost_with,
        costWithoutPruneUsd=cost_without,
        shieldCode=shield_code,
        receiptSignature=meta.get("receipt_signature"),
        receiptSigningKeyId=meta.get("receipt_signing_key_id"),
        at=datetime.now(UTC).isoformat(),
    )


class PruneLlmProvider:
    """Routes all non-streaming chat completions through Prune's OpenAI-compatible gateway."""

    def __init__(
        self,
        settings: Settings,
        metrics: MetricsRegistry,
        client: AsyncOpenAI | None = None,
    ) -> None:
        self.settings = settings
        self.metrics = metrics
        self._client = client

    def _get_client(self) -> AsyncOpenAI:
        if self._client is not None:
            return self._client
        if not self.settings.PRUNE_API_KEY:
            raise PruneUnavailableError("PRUNE_API_KEY is not configured")
        self._client = AsyncOpenAI(
            base_url=self.settings.PRUNE_BASE_URL,
            api_key=self.settings.PRUNE_API_KEY,
            timeout=45.0,
        )
        return self._client

    def _model_for_tier(self, tier: Literal["fast", "strong"]) -> str:
        if tier == "strong":
            model = self.settings.PRUNE_MODEL_STRONG or self.settings.PRUNE_MODEL_FAST
        else:
            model = self.settings.PRUNE_MODEL_FAST or self.settings.PRUNE_MODEL_STRONG
        if not model:
            raise PruneUnavailableError("PRUNE_MODEL_FAST / PRUNE_MODEL_STRONG is not configured")
        return model

    def _alt_model(self, current_model: str) -> str | None:
        fast = self.settings.PRUNE_MODEL_FAST
        strong = self.settings.PRUNE_MODEL_STRONG
        if current_model == fast and strong and strong != fast:
            return strong
        if current_model == strong and fast and fast != strong:
            return fast
        return None

    async def complete(
        self,
        *,
        feature: PruneFeature,
        analysis_id: str,
        messages: list[dict[str, str]],
        tier: Literal["fast", "strong"],
        cache: Literal["default", "off"] = "default",
        max_tokens: int = 600,
        run_id: str | None = None,
        budget_usd: float | None = None,
        max_steps: int | None = None,
    ) -> LlmResult:
        client = self._get_client()
        model = self._model_for_tier(tier)

        extra_headers: dict[str, str] = {
            "X-Prune-Feature-Id": feature,
            "X-Prune-Customer-Id": analysis_id,
        }
        if cache == "off":
            extra_headers["X-Prune-Cache"] = "off"
        if run_id:
            extra_headers["X-Prune-Run-Id"] = run_id
        if budget_usd is not None:
            extra_headers["X-Prune-Run-Budget-Usd"] = f"{budget_usd:.2f}"
        if max_steps is not None:
            extra_headers["X-Prune-Max-Steps"] = str(max_steps)

        attempted_alt = False
        while True:
            try:
                raw = await client.chat.completions.with_raw_response.create(
                    model=model,
                    messages=messages,  # type: ignore[arg-type]
                    temperature=0,
                    max_tokens=max_tokens,
                    extra_headers=extra_headers,
                )
                parsed = raw.parse()
                dumped = parsed.model_dump()
                meta = dumped.get("prune_metadata")
                if not isinstance(meta, dict):
                    meta = {}
                receipt = build_prune_receipt(
                    feature=feature,
                    requested_model=model,
                    headers=raw.headers,
                    meta=meta,
                )
                self.metrics.record(analysis_id, receipt)
                content = parsed.choices[0].message.content or ""
                return LlmResult(text=content, receipt=receipt)

            except openai.APIStatusError as exc:
                resp = exc.response
                hdrs = dict(resp.headers) if resp is not None else {}
                shield_code = next(
                    (str(v) for k, v in hdrs.items() if str(k).lower() == "x-prune-shield-code"),
                    None,
                )
                if shield_code:
                    receipt = build_prune_receipt(
                        feature=feature,
                        requested_model=model,
                        headers=hdrs,
                        meta={},
                        shield_code=shield_code,
                    )
                    self.metrics.record(analysis_id, receipt)
                    raise PruneShieldBlockedError(
                        shield_code,
                        f"Prune Shield blocked request ({shield_code})",
                    ) from exc

                if exc.status_code == 502 and not attempted_alt:
                    alt = self._alt_model(model)
                    if alt:
                        attempted_alt = True
                        model = alt
                        continue

                raise PruneUnavailableError(
                    f"Prune HTTP {exc.status_code}: {exc.message}"
                ) from exc

            except openai.OpenAIError as exc:
                raise PruneUnavailableError(f"Prune client error: {exc}") from exc


class FixtureLlmProvider:
    """Offline replay LLM provider returning recorded fixtures without fabricating savings."""

    def __init__(self, fixtures_dir: Path, metrics: MetricsRegistry) -> None:
        self.fixtures_dir = fixtures_dir
        self.metrics = metrics

    async def complete(
        self,
        *,
        feature: PruneFeature,
        analysis_id: str,
        messages: list[dict[str, str]],
        tier: Literal["fast", "strong"],
        cache: Literal["default", "off"] = "default",
        max_tokens: int = 600,
        run_id: str | None = None,
        budget_usd: float | None = None,
        max_steps: int | None = None,
    ) -> LlmResult:
        text = "{}"
        narration_path = self.fixtures_dir / "demo-target.narration.json"
        if feature == "narrate" and narration_path.exists():
            turn = VoiceTurn.model_validate(
                json.loads(narration_path.read_text(encoding="utf-8"))
            )
            text = json.dumps(
                {
                    "segments": [
                        seg.model_dump(exclude_none=True)
                        for seg in (turn.segments or [])
                    ]
                }
            )
        receipt = PruneCallReceipt(
            feature=feature,
            cacheHit=True,
            cacheType="replay",
            originalModel="replay",
            routedModel="replay",
            routeApplied=False,
            tokensSaved=0,
            costWithPruneUsd=0.0,
            costWithoutPruneUsd=0.0,
            at=datetime.now(UTC).isoformat(),
        )
        self.metrics.record(analysis_id, receipt)
        return LlmResult(text=text, receipt=receipt)
