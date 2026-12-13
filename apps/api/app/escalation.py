"""Hybrid recall-first outbreak escalation engine (rules OR LLM/Bedrock OR recall guards)."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from functools import cache, lru_cache
from pathlib import Path

from app.schemas import DecidedBySource, EscalationDecision, FieldReport, MatchedRule
from app.templates import get_escalation_message, get_non_escalated_close

_RULES_PATH = Path(__file__).resolve().parent / "escalation_rules.json"


@lru_cache(maxsize=1)
def load_escalation_rules() -> dict:
    return json.loads(_RULES_PATH.read_text(encoding="utf-8"))


def _tokens_with_spans(text: str) -> list[tuple[str, int, int]]:
    return [(m.group(0).lower(), m.start(), m.end()) for m in re.finditer(r"[^\s,।.?!]+", text)]


def _has_window_match(text: str, pos_start: int, pos_end: int, words: list[str], window_tokens: int = 6) -> bool:
    """Check if any scope limiter or negation appears within ±window_tokens around match span."""
    tokens = _tokens_with_spans(text)
    if not tokens:
        return False

    match_tok_indices = [
        idx for idx, (_tok, s, e) in enumerate(tokens) if not (e <= pos_start or s >= pos_end)
    ]
    if not match_tok_indices:
        return False
    lo = max(0, min(match_tok_indices) - window_tokens)
    hi = min(len(tokens), max(match_tok_indices) + window_tokens + 1)
    window_str = " ".join(tok for tok, _, _ in tokens[lo:hi])
    for w in words:
        if re.search(rf"(?<!\w){re.escape(w.lower())}(?!\w)", window_str):
            return True
    return False


def _find_trigger_match(text: str, triggers: list[str]) -> tuple[str, int, int] | None:
    low = text.lower()
    for trig in sorted(triggers, key=len, reverse=True):
        m = re.search(rf"(?<!\w){re.escape(trig.lower())}(?!\w)", low)
        if m:
            return trig, m.start(), m.end()
    return None


def evaluate_rules(
    full_text: str,
    report: FieldReport,
) -> tuple[bool, str, list[MatchedRule]]:
    """Run deterministic 12-rule escalation table + scope/negation checks."""
    cfg = load_escalation_rules()
    rules = cfg["rules"]
    limiters: list[str] = cfg["scope_limiters"]
    negations: list[str] = cfg["negations"]

    # Evaluate across full text and normalized symptom
    combined = " . ".join(
        part
        for part in (
            full_text,
            report.symptom.value or "",
            report.symptom.raw or "",
            report.area_affected.raw or "",
        )
        if part
    )

    matched_escalate: list[MatchedRule] = []
    matched_watch: list[MatchedRule] = []
    has_spread_mod = False
    has_large_share_mod = False

    # Check modifiers E10, E11 first
    for rule in rules:
        if rule["ruleId"] not in {"E10", "E11"}:
            continue
        hit = _find_trigger_match(combined, rule["triggers"])
        if hit:
            trig, start, end = hit
            if _has_window_match(combined, start, end, negations, window_tokens=5):
                continue
            if rule["ruleId"] == "E10":
                has_spread_mod = True
                matched_watch.append(
                    MatchedRule(ruleId="E10", sourceIds=rule["sources"], evidence=trig)
                )
            elif rule["ruleId"] == "E11":
                if not _has_window_match(combined, start, end, limiters, window_tokens=5):
                    has_large_share_mod = True
                    matched_watch.append(
                        MatchedRule(ruleId="E11", sourceIds=rule["sources"], evidence=trig)
                    )

    if report.area_affected.value and report.area_affected.value.share_of_plot is not None:
        if report.area_affected.value.share_of_plot >= 0.5:
            has_large_share_mod = True

    widespread_words = [
        "whole", "entire", "poora", "poore", "saara", "puri", "पूरा", "पूरे", "सारा", "पूरी",
        "all over", "spreading", "phail", "फैल", "zyada", "bahut", "extensive", "ज्यादा", "बहुत",
    ]

    for rule in rules:
        rid = rule["ruleId"]
        if rid in {"E10", "E11"}:
            continue
        hit = _find_trigger_match(combined, rule["triggers"])
        if not hit:
            continue
        trig, start, end = hit

        # Check negation near the symptom phrase (e.g., "poore khet mein nahi hai")
        if _has_window_match(combined, start, end, negations, window_tokens=5):
            continue

        limited = _has_window_match(combined, start, end, limiters, window_tokens=6)
        level = rule["level"]

        if level == "escalate":
            if limited and not has_spread_mod and rid != "E3":
                matched_watch.append(
                    MatchedRule(ruleId=rid, sourceIds=rule["sources"], evidence=trig)
                )
            else:
                matched_escalate.append(
                    MatchedRule(ruleId=rid, sourceIds=rule["sources"], evidence=trig)
                )
        elif level == "escalate_if_widespread":
            has_wide = any(w in trig.lower() for w in widespread_words) or has_spread_mod or has_large_share_mod
            if limited and not has_spread_mod:
                matched_watch.append(
                    MatchedRule(ruleId=rid, sourceIds=rule["sources"], evidence=trig)
                )
            elif has_wide:
                matched_escalate.append(
                    MatchedRule(ruleId=rid, sourceIds=rule["sources"], evidence=trig)
                )
            else:
                matched_watch.append(
                    MatchedRule(ruleId=rid, sourceIds=rule["sources"], evidence=trig)
                )
        elif level == "watch_escalate_if_severe":
            severe_cue = (
                has_spread_mod
                or has_large_share_mod
                or any(w in combined.lower() for w in ("severe", "burnt", "kresek", "died", "extensive", "bahut", "zyada", "बहुत", "ज्यादा", "मर गए"))
            )
            if limited and not has_spread_mod:
                matched_watch.append(
                    MatchedRule(ruleId=rid, sourceIds=rule["sources"], evidence=trig)
                )
            elif severe_cue:
                matched_escalate.append(
                    MatchedRule(ruleId=rid, sourceIds=rule["sources"], evidence=trig)
                )
            else:
                matched_watch.append(
                    MatchedRule(ruleId=rid, sourceIds=rule["sources"], evidence=trig)
                )
        else:  # "watch"
            if (has_spread_mod or has_large_share_mod) and not limited:
                matched_escalate.append(
                    MatchedRule(ruleId=rid, sourceIds=rule["sources"], evidence=trig)
                )
            else:
                matched_watch.append(
                    MatchedRule(ruleId=rid, sourceIds=rule["sources"], evidence=trig)
                )

    if matched_escalate:
        combined_rules = matched_escalate + [
            r for r in matched_watch if r.ruleId not in {m.ruleId for m in matched_escalate}
        ]
        return True, "escalate", combined_rules
    if matched_watch:
        # Watch + spread/large share modifier => escalate!
        if has_spread_mod and any(r.ruleId not in {"E10", "E11"} for r in matched_watch):
            return True, "escalate", matched_watch
        return False, "watch", matched_watch
    return False, "none", []


_CUES_PATH = Path(__file__).resolve().parent / "escalation_cues.json"


@lru_cache(maxsize=1)
def load_escalation_cues() -> dict:
    return json.loads(_CUES_PATH.read_text(encoding="utf-8"))


@cache
def _cue_regex(group: str) -> re.Pattern[str]:
    """Latin cues match as word prefixes; other scripts match as plain substrings."""
    g = load_escalation_cues()[group]
    parts = [rf"(?<!\w){re.escape(w.lower())}" for w in g.get("latin", [])]
    parts += [re.escape(w) for w in g.get("script", [])]
    return re.compile("|".join(parts))


def _has_cue(low: str, group: str) -> str | None:
    m = _cue_regex(group).search(low)
    return m.group(0).strip() if m else None


def evaluate_multilingual_guards(low: str, explicit_narrow: bool) -> list[MatchedRule]:
    """Language-agnostic recall guards driven by escalation_cues.json (10 languages + Hinglish)."""
    out: list[MatchedRule] = []
    if _has_cue(low, "swarm"):
        out.append(MatchedRule(ruleId="E3", sourceIds=["S2", "S11", "S12"], evidence="multilingual swarm cue"))
    if _has_cue(low, "sudden") and _has_cue(low, "wilt_dry"):
        out.append(MatchedRule(ruleId="E2", sourceIds=["S1", "S6", "S7"], evidence="multilingual sudden wilt/dry cue"))
    # "every corner" / "all corners" mean widespread, not a scope limiter
    limiter_text = re.sub(r"(?:every|each|all)\s+(?:the\s+)?corners?(?:\s+of)?", " ", low)
    if not explicit_narrow and not _has_cue(limiter_text, "scope_limiters"):
        if _has_cue(low, "whole") and _has_cue(low, "damage"):
            out.append(MatchedRule(ruleId="E1", sourceIds=["S4", "S5"], evidence="multilingual whole-plot cue"))
        if _has_cue(low, "whole") and _has_cue(low, "pest") and _has_cue(low, "eaten"):
            out.append(MatchedRule(ruleId="E5", sourceIds=["S2"], evidence="pest eating whole plot cue"))
    if _has_cue(low, "burnt"):
        out.append(MatchedRule(ruleId="E7", sourceIds=["S6"], evidence="burnt-field cue"))
    return out


def evaluate_recall_guards(full_text: str, report: FieldReport) -> tuple[bool, list[MatchedRule]]:
    """Deterministic recall-first guards so zero true outbreaks are missed."""
    low = (
        f"{full_text} {report.symptom.value or ''} {report.symptom.raw or ''} "
        f"{report.area_affected.raw or ''}"
    ).lower()

    # Check if farmer explicitly negated whole-plot scope in latest clause
    explicit_narrow = any(
        p in low
        for p in ("poore khet mein nahi", "whole plot nahi", "sirf ek kone", "only one corner", "only a corner")
    )

    guards: list[MatchedRule] = []

    if any(w in low for w in ("swarm", "locust", "tiddi", "टिड्डी", "झुंड", "jhund")):
        guards.append(MatchedRule(ruleId="E3", sourceIds=["S2", "S11", "S12"], evidence="swarm/locust guard"))

    if any(w in low for w in ("sudden", "achanak", "अचानक", "ekdum", "एकदम")) and any(
        w in low for w in ("wilt", "murjha", "मुरझा", "sookh", "सूख", "dry")
    ):
        guards.append(MatchedRule(ruleId="E2", sourceIds=["S1", "S6", "S7"], evidence="sudden wilt/dry guard"))

    if not explicit_narrow:
        whole_area = (
            report.area_affected.value
            and report.area_affected.value.share_of_plot is not None
            and report.area_affected.value.share_of_plot >= 0.5
        ) or any(w in low for w in ("whole plot", "whole field", "entire field", "poora khet", "poore khet", "saara khet", "पूरा खेत", "पूरे खेत", "सारा खेत"))
        has_damage = any(
            w in low
            for w in ("yellow", "peel", "पील", "wilt", "murjha", "मुरझा", "dry", "sookh", "सूख", "pest", "keed", "कीड़", "burn", "jhulsa")
        )
        if whole_area and has_damage:
            guards.append(MatchedRule(ruleId="E1", sourceIds=["S4", "S5"], evidence="whole-plot symptom guard"))

        if any(w in low for w in ("barbaad", "sab khatam", "destroyed", "bahut nuksan", "बर्बाद", "सब खत्म")) and any(
            w in low for w in ("phail", "फैल", "spread", "all", "sab", "poora", "पूरा")
        ):
            guards.append(MatchedRule(ruleId="E10", sourceIds=["S2"], evidence="severe damage + spread guard"))

    have = {g.ruleId for g in guards}
    for g in evaluate_multilingual_guards(low, explicit_narrow):
        if g.ruleId not in have:
            guards.append(g)
            have.add(g.ruleId)

    return bool(guards), guards


_DENIED_SCOPE_PATTERN = re.compile(
    r"(?i)(?:poore\s+khet(?:\s+mein)?|poora\s+khet|saara\s+khet|puri\s+fasal|"
    r"whole\s+plot|whole\s+field|entire\s+field|all\s+leaves|"
    r"पूरा\s+खेत|पूरे\s+खेत(?:\s+में)?|सारा\s+खेत|पूरी\s+फसल)"
)


def _strip_denied_scope_cues(text: str) -> str:
    """Remove negated whole-plot scope phrases when farmer explicitly denies whole-field spread."""
    return " ".join(_DENIED_SCOPE_PATTERN.sub("", text).split())


def build_escalation_decision(
    *,
    full_text: str,
    report: FieldReport,
    lang: str,
    llm_escalate: bool = False,
    llm_rules: list[str] | None = None,
    llm_confidence: float | None = None,
    llm_evidence: str = "",
    bedrock_escalate: bool = False,
    bedrock_rules: list[str] | None = None,
    denies_outbreak: bool = False,
) -> EscalationDecision:
    """Combine rules OR LLM OR Bedrock OR recall guards (union logic; LLM cannot suppress rules)."""
    eval_text = _strip_denied_scope_cues(full_text) if denies_outbreak else full_text
    rules_hit, rule_level, matched_rules = evaluate_rules(eval_text, report)
    guard_hit, guard_rules = evaluate_recall_guards(eval_text, report)

    decided_by: list[DecidedBySource] = []
    if rules_hit:
        decided_by.append("rules")
    if guard_hit:
        decided_by.append("guard")

    # If farmer explicitly denied the outbreak sign in a correction, stale LLM opinions cannot keep it
    llm_active = bool(llm_escalate and (llm_confidence is None or llm_confidence >= 0.4) and not denies_outbreak)
    bedrock_active = bool(bedrock_escalate and not denies_outbreak)

    if llm_active:
        decided_by.append("llm")
    if bedrock_active:
        decided_by.append("bedrock")

    existing_ids = {m.ruleId for m in matched_rules}
    for gr in guard_rules:
        if gr.ruleId not in existing_ids:
            matched_rules.append(gr)
            existing_ids.add(gr.ruleId)

    all_rules_cfg = {r["ruleId"]: r for r in load_escalation_rules()["rules"]}
    for rid in (llm_rules or []) + (bedrock_rules or []):
        if rid in all_rules_cfg and rid not in existing_ids and not denies_outbreak:
            matched_rules.append(
                MatchedRule(
                    ruleId=rid,
                    sourceIds=all_rules_cfg[rid]["sources"],
                    evidence=llm_evidence or "model classification",
                )
            )
            existing_ids.add(rid)

    should_escalate = rules_hit or guard_hit or llm_active or bedrock_active
    if denies_outbreak and not should_escalate:
        matched_rules = []
        rule_level = "none"
    level = "escalate" if should_escalate else ("watch" if rule_level == "watch" else "none")
    message = get_escalation_message(lang) if should_escalate else get_non_escalated_close(lang)

    return EscalationDecision(
        escalate=should_escalate,
        level=level,  # type: ignore[arg-type]
        decidedBy=decided_by,
        matchedRules=matched_rules,
        llmConfidence=llm_confidence,
        farmerMessage=message,
        flagged=should_escalate,
        evaluatedAt=datetime.now(UTC).isoformat(),
    )
