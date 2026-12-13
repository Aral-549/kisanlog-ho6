"""Unified LLM gateway: Prune (optional), Gnani Evon v3.5, and AWS Bedrock Converse."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from datetime import UTC, datetime
from typing import Any

import boto3
import httpx
import openai
from botocore.config import Config as BotoConfig
from botocore.exceptions import (
    BotoCoreError,
    ClientError,
    MissingDependencyException,
    NoCredentialsError,
    PartialCredentialsError,
)
from openai import AsyncOpenAI

from app.config import Settings
from app.schemas import LlmCallMetric, MetricsResponse

logger = logging.getLogger(__name__)

_AUTH_ERROR_CODES = frozenset(
    {
        "ExpiredToken",
        "ExpiredTokenException",
        "UnrecognizedClientException",
        "InvalidClientTokenId",
        "SignatureDoesNotMatch",
    }
)
_SESSION_RECHECK_SECONDS = 15.0
_SESSION_VALID_TTL_SECONDS = 300.0
_LOGIN_CREDENTIAL_EXC_NAMES = frozenset(
    {
        "LoginRefreshRequired",
        "LoginTokenLoadError",
        "CredentialRetrievalError",
        "TokenRetrievalError",
    }
)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def extract_json_dict(raw: str) -> dict[str, Any] | None:
    stripped = re.sub(r"(?is)<think>.*?</think>", "", raw).strip()
    if stripped.startswith("```"):
        stripped = re.sub(r"^```[a-zA-Z0-9_-]*\s*", "", stripped)
        stripped = re.sub(r"\s*```$", "", stripped).strip()
    try:
        obj = json.loads(stripped)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        decoder = json.JSONDecoder()
        for idx, ch in enumerate(stripped):
            if ch != "{":
                continue
            try:
                obj, _end = decoder.raw_decode(stripped, idx)
                if isinstance(obj, dict):
                    return obj
            except json.JSONDecodeError:
                continue
    return None


def _is_reasoning_model(model_id: str) -> bool:
    low = model_id.lower()
    return any(tok in low for tok in ("thinking", "kimi-k3", "deepseek.r1"))


def _supports_temperature(model_id: str) -> bool:
    low = model_id.lower()
    return "kimi-k3" not in low


def _build_bedrock_inference_config(
    model_id: str,
    max_tokens: int,
    *,
    include_temperature: bool = True,
) -> dict[str, Any]:
    effective_max = max(max_tokens, 1024) if _is_reasoning_model(model_id) else max_tokens
    cfg: dict[str, Any] = {"maxTokens": effective_max}
    if include_temperature and _supports_temperature(model_id):
        cfg["temperature"] = 0.0
    return cfg


def _is_credential_failure(exc: Exception) -> bool:
    if isinstance(exc, (NoCredentialsError, PartialCredentialsError, MissingDependencyException)):
        return True
    if type(exc).__name__ in _LOGIN_CREDENTIAL_EXC_NAMES:
        return True
    if isinstance(exc, ClientError):
        code = str(exc.response.get("Error", {}).get("Code") or "")
        return code in _AUTH_ERROR_CODES
    return False


class LlmGateway:
    """Routes structured extraction and escalation opinions across Prune, Evon v3.5, and AWS Bedrock."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.metrics_log: list[LlmCallMetric] = []
        self._prune_client: AsyncOpenAI | None = None
        self._bedrock_client: Any = None
        self._aws_session_checked: bool | None = None
        self._aws_session_checked_at: float = 0.0

    def _record_metric(
        self,
        *,
        provider: str,
        feature: str,
        model: str | None,
        cache_hit: bool = False,
        tokens_saved: int = 0,
    ) -> None:
        self.metrics_log.append(
            LlmCallMetric(
                provider=provider,
                feature=feature,
                model=model,
                cacheHit=cache_hit,
                tokensSaved=tokens_saved,
                at=_utc_now(),
            )
        )

    def get_metrics(self) -> MetricsResponse:
        by_provider: dict[str, int] = {}
        for m in self.metrics_log:
            by_provider[m.provider] = by_provider.get(m.provider, 0) + 1
        return MetricsResponse(
            calls=len(self.metrics_log),
            cacheHits=sum(1 for m in self.metrics_log if m.cacheHit),
            tokensSaved=sum(m.tokensSaved for m in self.metrics_log),
            byProvider=by_provider,
            last=list(reversed(self.metrics_log[-10:])),
        )

    def check_aws_session_sync(self) -> bool:
        """Check cleanly whether AWS credentials/login session is currently active."""
        if not self.settings.AWS_BEDROCK_ENABLED or self.settings.DEMO_MODE:
            return False
        now = time.monotonic()
        if (
            self._aws_session_checked is True
            and (now - self._aws_session_checked_at) < _SESSION_VALID_TTL_SECONDS
        ):
            return True
        if self._aws_session_checked is False and (now - self._aws_session_checked_at) < _SESSION_RECHECK_SECONDS:
            return False
        try:
            sts = boto3.client(
                "sts",
                region_name=self.settings.AWS_REGION,
                config=BotoConfig(connect_timeout=2, read_timeout=2, retries={"max_attempts": 1}),
            )
            sts.get_caller_identity()
            self._aws_session_checked = True
        except Exception as exc:
            logger.debug("AWS STS session check failed: %s", exc)
            self._aws_session_checked = False
        self._aws_session_checked_at = now
        return self._aws_session_checked

    async def check_aws_session(self) -> bool:
        """Non-blocking wrapper around check_aws_session_sync for async handlers."""
        if not self.settings.AWS_BEDROCK_ENABLED or self.settings.DEMO_MODE:
            return False
        return await asyncio.to_thread(self.check_aws_session_sync)

    async def complete_json(
        self,
        *,
        feature: str,
        session_id: str,
        messages: list[dict[str, str]],
        max_tokens: int = 450,
        timeout_seconds: float = 10.0,
    ) -> dict[str, Any] | None:
        """Call Prune -> Gnani Evon v3.5 -> AWS Bedrock Converse, with 1 JSON repair attempt."""
        if self.settings.DEMO_MODE:
            return None

        # 1) Prune (if configured with key + valid model)
        if self.settings.PRUNE_API_KEY and self.settings.PRUNE_MODEL:
            res = await self._call_prune(
                feature=feature,
                session_id=session_id,
                messages=messages,
                max_tokens=max_tokens,
                timeout_seconds=timeout_seconds,
            )
            if res is not None:
                return res
            if not self.settings.LLM_DIRECT_FALLBACK:
                return None

        # 2) Gnani Evon v3.5 (required Gnani LLM, OpenAI-compatible on api.vachana.ai)
        if self.settings.GNANI_API_KEY:
            res = await self._call_evon(
                feature=feature,
                messages=messages,
                max_tokens=max_tokens,
                timeout_seconds=timeout_seconds,
            )
            if res is not None:
                return res

        # 3) AWS Bedrock Converse fallback
        if self.settings.AWS_BEDROCK_ENABLED:
            res = await self._call_bedrock(
                feature=feature,
                messages=messages,
                max_tokens=max_tokens,
                timeout_seconds=timeout_seconds,
            )
            if res is not None:
                return res

        return None

    async def _call_prune(
        self,
        *,
        feature: str,
        session_id: str,
        messages: list[dict[str, str]],
        max_tokens: int,
        timeout_seconds: float,
    ) -> dict[str, Any] | None:
        try:
            if self._prune_client is None:
                self._prune_client = AsyncOpenAI(
                    base_url=self.settings.PRUNE_BASE_URL,
                    api_key=self.settings.PRUNE_API_KEY,
                    timeout=timeout_seconds,
                )
            raw = await self._prune_client.chat.completions.with_raw_response.create(
                model=self.settings.PRUNE_MODEL,
                messages=messages,  # type: ignore[arg-type]
                temperature=0,
                max_tokens=max_tokens,
                extra_headers={
                    "X-Prune-Feature-Id": feature,
                    "X-Prune-Customer-Id": session_id,
                },
            )
            parsed = raw.parse()
            if not parsed.choices:
                logger.warning("Prune returned empty choices (%s)", feature)
                return None
            dumped = parsed.model_dump()
            meta = dumped.get("prune_metadata") or {}
            hdrs = {str(k).lower(): str(v) for k, v in raw.headers.items()}
            cache_hit = bool(
                meta.get("cache_hit")
                or hdrs.get("x-prune-cache-hit", "").lower() == "true"
            )
            try:
                tokens_saved = int(meta.get("tokens_saved") or 0)
            except (TypeError, ValueError):
                tokens_saved = 0
            self._record_metric(
                provider="prune",
                feature=feature,
                model=str(meta.get("routed_model") or self.settings.PRUNE_MODEL),
                cache_hit=cache_hit,
                tokens_saved=tokens_saved,
            )
            content = parsed.choices[0].message.content or ""
            data = extract_json_dict(content)
            if data is not None:
                return data
            # One repair retry
            repair = await self._prune_client.chat.completions.create(
                model=self.settings.PRUNE_MODEL,
                messages=[
                    *messages,
                    {"role": "assistant", "content": content[:300]},
                    {"role": "user", "content": "Return only valid JSON."},
                ],  # type: ignore[arg-type]
                temperature=0,
                max_tokens=max_tokens,
            )
            if not repair.choices:
                return None
            return extract_json_dict(repair.choices[0].message.content or "")
        except (openai.OpenAIError, json.JSONDecodeError, ValueError, TypeError, AttributeError) as exc:
            logger.warning("Prune call failed (%s): %s", feature, exc)
            return None

    async def _call_evon(
        self,
        *,
        feature: str,
        messages: list[dict[str, str]],
        max_tokens: int,
        timeout_seconds: float,
    ) -> dict[str, Any] | None:
        headers = {
            "X-API-Key-ID": self.settings.GNANI_API_KEY,
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.settings.GNANI_EVON_MODEL,
            "messages": messages,
            "temperature": 0.0,
            "max_tokens": max_tokens,
            "reasoning_effort": "none",
            "stream": False,
        }
        try:
            async with httpx.AsyncClient(timeout=timeout_seconds) as client:
                resp = await client.post(
                    self.settings.GNANI_EVON_URL,
                    headers=headers,
                    json=payload,
                )
                if resp.status_code >= 400:
                    logger.warning("Gnani Evon returned %s", resp.status_code)
                    return None
                choices = resp.json().get("choices") or []
                if not choices:
                    logger.warning("Gnani Evon returned empty choices (%s)", feature)
                    return None
                content = (choices[0].get("message") or {}).get("content") or ""
                self._record_metric(
                    provider="evon",
                    feature=feature,
                    model=self.settings.GNANI_EVON_MODEL,
                )
                parsed = extract_json_dict(content)
                if parsed is not None:
                    return parsed

                # One repair retry
                payload_repair = {
                    **payload,
                    "messages": [
                        *messages,
                        {"role": "assistant", "content": content[:300]},
                        {"role": "user", "content": "Return only valid JSON."},
                    ],
                }
                resp2 = await client.post(
                    self.settings.GNANI_EVON_URL,
                    headers=headers,
                    json=payload_repair,
                )
                if resp2.status_code < 400:
                    choices2 = resp2.json().get("choices") or []
                    if not choices2:
                        return None
                    self._record_metric(
                        provider="evon",
                        feature=f"{feature}_repair",
                        model=self.settings.GNANI_EVON_MODEL,
                    )
                    c2 = (choices2[0].get("message") or {}).get("content") or ""
                    return extract_json_dict(c2)
        except Exception as exc:
            logger.warning("Gnani Evon error (%s): %s", feature, exc)
        return None

    def _get_bedrock_client(self) -> Any:
        if self._bedrock_client is None:
            self._bedrock_client = boto3.client(
                "bedrock-runtime",
                region_name=self.settings.AWS_REGION,
            )
        return self._bedrock_client

    def _converse_with_compat(self, client: Any, kwargs: dict[str, Any]) -> dict[str, Any]:
        try:
            return client.converse(**kwargs)
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code") or "")
            if (
                code == "ValidationException"
                and "temperature" in str(exc).lower()
                and "temperature" in kwargs.get("inferenceConfig", {})
            ):
                retry_kwargs = {
                    **kwargs,
                    "inferenceConfig": {
                        k: v for k, v in kwargs["inferenceConfig"].items() if k != "temperature"
                    },
                }
                return client.converse(**retry_kwargs)
            raise

    def _call_bedrock_sync(
        self,
        *,
        feature: str,
        messages: list[dict[str, str]],
        max_tokens: int,
    ) -> dict[str, Any] | None:
        system_blocks = [
            {"text": m["content"]} for m in messages if m.get("role") == "system" and m.get("content")
        ]
        converse_msgs = [
            {
                "role": "assistant" if m.get("role") == "assistant" else "user",
                "content": [{"text": m.get("content", "")}],
            }
            for m in messages
            if m.get("role") != "system"
        ]
        if not converse_msgs:
            return None

        client = self._get_bedrock_client()
        model_id = self.settings.AWS_BEDROCK_MODEL_ID
        kwargs: dict[str, Any] = {
            "modelId": model_id,
            "messages": converse_msgs,
            "inferenceConfig": _build_bedrock_inference_config(model_id, max_tokens),
        }
        if system_blocks:
            kwargs["system"] = system_blocks

        resp = self._converse_with_compat(client, kwargs)
        self._aws_session_checked = True
        self._aws_session_checked_at = time.monotonic()

        blocks = resp.get("output", {}).get("message", {}).get("content", [])
        text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict) and "text" in b)

        # If a thinking model exhausted maxTokens on reasoningContent before emitting text, bump budget once.
        if not text.strip() and resp.get("stopReason") == "max_tokens":
            expanded_cfg = {
                **kwargs["inferenceConfig"],
                "maxTokens": max(1536, int(kwargs["inferenceConfig"]["maxTokens"]) * 3),
            }
            resp = self._converse_with_compat(client, {**kwargs, "inferenceConfig": expanded_cfg})
            blocks = resp.get("output", {}).get("message", {}).get("content", [])
            text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict) and "text" in b)

        self._record_metric(
            provider="bedrock",
            feature=feature,
            model=model_id,
        )
        parsed = extract_json_dict(text)
        if parsed is not None:
            return parsed
        if not text.strip():
            return None

        repair_msgs = [
            *converse_msgs,
            {"role": "assistant", "content": [{"text": text[:300]}]},
            {"role": "user", "content": [{"text": "Return only valid JSON."}]},
        ]
        resp2 = self._converse_with_compat(client, {**kwargs, "messages": repair_msgs})
        blocks2 = resp2.get("output", {}).get("message", {}).get("content", [])
        text2 = "".join(b.get("text", "") for b in blocks2 if isinstance(b, dict) and "text" in b)
        self._record_metric(
            provider="bedrock",
            feature=f"{feature}_repair",
            model=model_id,
        )
        return extract_json_dict(text2)

    async def _call_bedrock(
        self,
        *,
        feature: str,
        messages: list[dict[str, str]],
        max_tokens: int,
        timeout_seconds: float,
    ) -> dict[str, Any] | None:
        if not self.settings.AWS_BEDROCK_ENABLED or self.settings.DEMO_MODE:
            return None
        now = time.monotonic()
        if (
            self._aws_session_checked is False
            and (now - self._aws_session_checked_at) < _SESSION_RECHECK_SECONDS
        ):
            return None
        try:
            return await asyncio.wait_for(
                asyncio.to_thread(
                    self._call_bedrock_sync,
                    feature=feature,
                    messages=messages,
                    max_tokens=max_tokens,
                ),
                timeout=timeout_seconds,
            )
        except (NoCredentialsError, ClientError, BotoCoreError, TimeoutError, Exception) as exc:
            if _is_credential_failure(exc):
                self._aws_session_checked = False
                self._aws_session_checked_at = time.monotonic()
            logger.warning("AWS Bedrock call failed (%s): %s: %s", feature, type(exc).__name__, exc)
            return None

    async def bedrock_escalation_opinion(
        self,
        *,
        turns_text: str,
        signs_summary: str,
        timeout_seconds: float = 4.0,
    ) -> dict[str, Any] | None:
        """Run optional parallel AWS Bedrock Converse second opinion for outbreak escalation."""
        if not self.settings.AWS_BEDROCK_ENABLED or self.settings.DEMO_MODE:
            return None
        messages = [
            {
                "role": "system",
                "content": (
                    "You classify whether a farmer's crop description matches an outbreak warning sign (whole-plot/widespread yellowing, sudden wilting, pest swarm/locusts, hopper burn, rapid spread). "
                    "Do NOT escalate ordinary yellowing unless whole-plot/entire-field/spreading-fast/sudden cues are present. "
                    'Return JSON only: {"escalate": true|false, "ruleIds": ["E1"], "evidence": "short quote", "confidence": 0.0}. '
                    "Never output pesticide names, doses, or treatment advice."
                ),
            },
            {
                "role": "user",
                "content": f"SIGNS:\n{signs_summary}\n\nFARMER TURNS:\n\"\"\"{turns_text}\"\"\"",
            },
        ]
        return await self._call_bedrock(
            feature="escalate_bedrock",
            messages=messages,
            max_tokens=180,
            timeout_seconds=timeout_seconds,
        )
