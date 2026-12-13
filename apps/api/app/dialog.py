"""Dialogue state machine coordinating extraction, escalation, guardrails, and persistence."""

from __future__ import annotations

import asyncio
import logging
import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from app.audio_quality import verify_reason
from app.config import Settings
from app.corrections import apply_pending_number, detect_clarification
from app.escalation import build_escalation_decision, load_escalation_rules
from app.extract import apply_patch, extract_turn_patch, is_grounded, strip_bot_echo
from app.guardrail import check_outgoing_text, is_treatment_request
from app.llm import LlmGateway
from app.normalize import normalize_transcript
from app.schemas import (
    AreaValue,
    CaseReceipt,
    DialogState,
    FieldName,
    FieldReport,
    FieldValue,
    SessionReply,
    SessionView,
    SttPath,
    VoiceSegmentRef,
    VoiceTurn,
)
from app.shaky import shaky_fields
from app.store import ReportStore
from app.templates import (
    get_case_receipt,
    get_correction_reply,
    get_deflection_reply,
    get_delta_readback,
    get_deny_all_reply,
    get_didnt_hear_reply,
    get_escalation_message,
    get_full_readback,
    get_greeting,
    get_missing_field_question,
    get_non_escalated_close,
    get_shaky_note,
)

logger = logging.getLogger(__name__)

_WHOLE_SCOPE_RE = re.compile(
    r"(?i)(?:poore\s+khet(?:\s+mein)?|poora\s+khet|saara\s+khet|puri\s+fasal|"
    r"whole\s+plot|whole\s+field|entire\s+field|पूरा\s+खेत|पूरे\s+खेत(?:\s+में)?|सारा\s+खेत|पूरी\s+फसल)"
)

MISSING_PRIORITY: list[FieldName] = [
    "symptom",
    "crop",
    "area_affected",
    "since_when",
    "growth_stage",
    "sowing_date",
]


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _mark_verify(report: FieldReport, changed_fields: list[FieldName], reason: str | None) -> None:
    """Flag fields filled from a noisy or low-confidence turn (field-radar R9-R10)."""
    for name in changed_fields:
        fv: FieldValue = getattr(report, name)
        fv.lowConfidence = reason is not None
        fv.verifyReason = reason


@dataclass
class ActiveSession:
    session_id: str
    lang: str
    state: DialogState
    report: FieldReport
    turns: list[VoiceTurn] = field(default_factory=list)
    questions_asked: int = 0
    last_asked_field: FieldName | None = None
    pending_number: str | None = None  # bare number awaiting 'area or duration?' answer
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    completed_requests: dict[str, SessionView] = field(default_factory=dict)
    replies: dict[str, tuple[str, str]] = field(default_factory=dict)  # replyId -> (text, lang)


class DialogManager:
    """Manages active farmer sessions, transitions, and guarded replies."""

    def __init__(self, settings: Settings, store: ReportStore, llm: LlmGateway) -> None:
        self.settings = settings
        self.store = store
        self.llm = llm
        self.sessions: dict[str, ActiveSession] = {}
        self._farmer_seq = store.max_farmer_seq()

    def _next_farmer_ref(self) -> str:
        self._farmer_seq += 1
        return f"SYN-FARMER-{self._farmer_seq:03d}"

    def create_session(
        self,
        session_id: str | None = None,
        lang: str = "hi-IN",
        block: str | None = None,
    ) -> ActiveSession:
        sid = session_id or f"sess-{uuid.uuid4().hex[:10]}"
        now = _utc_now()
        report = FieldReport(
            reportId=f"rep-{uuid.uuid4().hex[:10]}",
            sessionId=sid,
            farmerRef=self._next_farmer_ref(),
            block=block,
            language=lang,
            status="draft",
            createdAt=now,
            updatedAt=now,
        )
        sess = ActiveSession(
            session_id=sid,
            lang=lang,
            state="IDLE",
            report=report,
        )
        self.sessions[sid] = sess
        return sess

    def get_or_create(self, session_id: str | None, lang: str = "hi-IN") -> ActiveSession:
        if session_id and session_id in self.sessions:
            sess = self.sessions[session_id]
            if lang:
                sess.lang = lang
                sess.report.language = lang
            return sess
        return self.create_session(session_id=session_id, lang=lang)

    def _build_reply(self, sess: ActiveSession, raw_text: str) -> SessionReply:
        safe_text, blocked, rule = check_outgoing_text(
            raw_text,
            lang=sess.lang,
            escalated=sess.report.escalation.escalate,
        )
        reply_id = f"rep-{uuid.uuid4().hex[:10]}"
        sess.replies[reply_id] = (safe_text, sess.lang)
        return SessionReply(
            replyId=reply_id,
            text=safe_text,
            lang=sess.lang,
            guardrailBlocked=blocked,
            guardrailRule=rule,
        )

    def _readback(self, sess: ActiveSession) -> str:
        note = get_shaky_note(sess.report, shaky_fields(sess.report), sess.lang)
        return f"{note} {get_full_readback(sess.report, sess.lang)}".strip()

    def _readback_delta(self, sess: ActiveSession, changed: list[FieldName]) -> str:
        shaky = [f for f in shaky_fields(sess.report) if f in changed]
        note = get_shaky_note(sess.report, shaky, sess.lang)
        return f"{note} {get_delta_readback(sess.report, changed, sess.lang)}".strip()

    def initial_view(self, sess: ActiveSession) -> SessionView:
        reply = self._build_reply(sess, get_greeting(sess.lang))
        return SessionView(
            sessionId=sess.session_id,
            state=sess.state,
            report=sess.report,
            reply=reply,
        )

    def _missing_fields(self, report: FieldReport) -> list[FieldName]:
        return [f for f in MISSING_PRIORITY if getattr(report, f).missing]

    async def _run_escalation(
        self,
        sess: ActiveSession,
        *,
        denies_outbreak: bool = False,
    ) -> None:
        # The app's own prompts picked up by the mic are not farmer evidence for rules or votes.
        all_turns_text = " . ".join(
            normalize_transcript(stripped)
            for t in sess.turns
            if t.transcriptRaw and (stripped := strip_bot_echo(t.transcriptRaw)).strip()
        )
        rules_summary = "\n".join(
            f"{r['ruleId']}: {r['sign']} ({', '.join(r['triggers'][:4])})"
            for r in load_escalation_rules()["rules"]
        )

        # Run optional LLM & AWS Bedrock second opinions in parallel (recall-first, 6.5 s timeout)
        async def _llm_opinion() -> dict[str, Any] | None:
            if self.settings.DEMO_MODE:
                return None
            return await self.llm.complete_json(
                feature="escalate",
                session_id=sess.session_id,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You classify whether a farmer's crop-problem description matches any outbreak warning sign in the list. "
                            'Return JSON only: {"escalate": true|false, "ruleIds": ["E1"], "evidence": "<short quote>", "confidence": 0-1}. '
                            "evidence must be words copied exactly from the farmer turns, in the same script; "
                            "if the farmer only asked a question or gave no symptom, escalate is false. "
                            "Escalate if the description plausibly matches an outbreak sign (whole-plot/widespread yellowing, sudden wilting, swarm/locusts, hopper burn, rapid spread across field, or severe defoliation). "
                            "Do NOT escalate ordinary localized yellowing (e.g. 'patte peele ho rahe hain, 2 acre mein') unless whole-plot/entire-field/all-leaves/spreading-fast/sudden/swarm cues are stated. "
                            "Do NOT give pesticide names, doses, or treatment advice."
                        ),
                    },
                    {
                        "role": "user",
                        "content": f"SIGNS:\n{rules_summary}\n\nFARMER TURNS:\n\"\"\"{all_turns_text}\"\"\"",
                    },
                ],
                max_tokens=180,
                timeout_seconds=6.5,
            )

        import asyncio

        llm_res, bedrock_res = await asyncio.gather(
            _llm_opinion(),
            self.llm.bedrock_escalation_opinion(
                turns_text=all_turns_text,
                signs_summary=rules_summary,
                timeout_seconds=6.5,
            ),
            return_exceptions=True,
        )

        llm_dict = llm_res if isinstance(llm_res, dict) else None
        bedrock_dict = bedrock_res if isinstance(bedrock_res, dict) else None

        llm_esc = bool(llm_dict.get("escalate")) if llm_dict else False
        llm_rules = [str(r) for r in (llm_dict.get("ruleIds") or [])] if llm_dict else []
        llm_conf = (
            float(llm_dict["confidence"])
            if llm_dict and isinstance(llm_dict.get("confidence"), (int, float))
            else None
        )
        llm_ev = str(llm_dict.get("evidence") or "") if llm_dict else ""
        br_esc = bool(bedrock_dict.get("escalate")) if bedrock_dict else False
        br_rules = [str(r) for r in (bedrock_dict.get("ruleIds") or [])] if bedrock_dict else []

        # Recall-first still holds: a model vote counts when the farmer has described a symptom,
        # even if the model paraphrased its quote. With no symptom on record the vote must quote
        # the farmer's own words; otherwise it is invented (seen live on a question-only turn).
        # Rule and guard escalation are never touched here.
        raw_turns_text = " . ".join(strip_bot_echo(t.transcriptRaw) for t in sess.turns if t.transcriptRaw)
        has_symptom = not sess.report.symptom.missing
        if llm_esc and not has_symptom and not (llm_ev and is_grounded(llm_ev, all_turns_text, raw_turns_text)):
            logger.info(
                "pipeline_stage=escalation_grounding session=%s dropped=llm_vote_no_symptom_no_quote",
                sess.session_id,
            )
            llm_esc, llm_rules, llm_ev, llm_conf = False, [], "", None
        if br_esc and not has_symptom:
            logger.info(
                "pipeline_stage=escalation_grounding session=%s dropped=bedrock_vote_no_symptom",
                sess.session_id,
            )
            br_esc, br_rules = False, []

        sess.report.escalation = build_escalation_decision(
            full_text=all_turns_text,
            report=sess.report,
            lang=sess.lang,
            llm_escalate=llm_esc,
            llm_rules=llm_rules,
            llm_confidence=llm_conf,
            llm_evidence=llm_ev,
            bedrock_escalate=br_esc,
            bedrock_rules=br_rules,
            denies_outbreak=denies_outbreak,
        )

    async def process_turn(self, *, request_id: str | None = None, **kwargs: Any) -> SessionView:
        # Serialize a session and deduplicate retries shared by WS and REST.
        sess = self.get_or_create(kwargs.get("session_id"), lang=kwargs.get("lang", "hi-IN"))
        kwargs["session_id"] = sess.session_id
        async with sess.lock:
            if request_id and request_id in sess.completed_requests:
                return sess.completed_requests[request_id].model_copy(deep=True)
            if sess.state == "LOGGED":
                return self.snapshot(sess)
            started = time.perf_counter()
            view = await self._process_turn(**kwargs)
            view.processingMs = round((time.perf_counter() - started) * 1000)
            if request_id:
                sess.completed_requests[request_id] = view.model_copy(deep=True)
                if len(sess.completed_requests) > 100:
                    del sess.completed_requests[next(iter(sess.completed_requests))]
            return view

    def build_receipt(self, sess: ActiveSession) -> CaseReceipt:
        """Guarded case receipt for a logged report; its reply id plays through /api/tts."""
        digits = re.sub(r"\D", "", sess.report.farmerRef) or "000"
        case_no = f"KL-{digits.lstrip('0').zfill(3)}"
        escalated = bool(sess.report.escalation.escalate)
        reply = self._build_reply(sess, get_case_receipt(sess.report, case_no, escalated, sess.lang))
        logger.info(
            "pipeline_stage=receipt session=%s case=%s escalated=%s blocked=%s",
            sess.session_id,
            case_no,
            escalated,
            reply.guardrailBlocked,
        )
        return CaseReceipt(
            caseNo=case_no,
            text=reply.text,
            replyId=reply.replyId,
            lang=reply.lang,
            escalated=escalated,
        )

    def snapshot(self, sess: ActiveSession) -> SessionView:
        text = self._readback(sess)
        return SessionView(sessionId=sess.session_id, state=sess.state,
                           report=sess.report, reply=self._build_reply(sess, text))

    async def _process_turn(
        self,
        *,
        session_id: str | None,
        transcript_raw: str,
        stt_path: SttPath,
        lang: str = "hi-IN",
        audio_ms: int = 0,
        detected_language: str | None = None,
        segments: list[VoiceSegmentRef] | None = None,
        snr_db: float | None = None,
        stt_confidence: float | None = None,
    ) -> SessionView:
        sess = self.get_or_create(session_id, lang=lang)
        clean_raw = transcript_raw.strip()

        if not clean_raw:
            reply = self._build_reply(sess, get_didnt_hear_reply(sess.lang))
            return SessionView(
                sessionId=sess.session_id,
                state=sess.state,
                report=sess.report,
                reply=reply,
                lastAskedField=sess.last_asked_field,
                questionsAsked=sess.questions_asked,
            )

        turn_id = f"trn-{uuid.uuid4().hex[:10]}"
        norm_text = normalize_transcript(clean_raw)
        logger.info(
            "pipeline_stage=normalize session=%s turn=%s stt_path=%s len=%d",
            sess.session_id,
            turn_id,
            stt_path,
            len(norm_text),
        )
        turn = VoiceTurn(
            turnId=turn_id,
            sessionId=sess.session_id,
            index=len(sess.turns) + 1,
            audioMs=audio_ms,
            sttPath=stt_path,
            transcriptRaw=clean_raw,
            transcriptNormalized=norm_text,
            detectedLanguage=detected_language or lang,
            segments=segments or [VoiceSegmentRef(segmentId=f"{turn_id}-1", text=clean_raw)],
            snrDb=snr_db if stt_path != "text" else None,
            sttConfidence=stt_confidence if stt_path != "text" else None,
            createdAt=_utc_now(),
        )
        turn_verify = verify_reason(turn.snrDb, turn.sttConfidence)
        logger.info(
            "pipeline_stage=audio_quality session=%s turn=%s snr_db=%s stt_conf=%s verify=%s",
            sess.session_id,
            turn_id,
            turn.snrDb,
            turn.sttConfidence,
            bool(turn_verify),
        )
        sess.turns.append(turn)

        mode = "correct" if sess.state in {"READBACK", "CONFIRMING", "ESCALATED"} else "extract"
        # Answer to an earlier "area or duration?" question: re-attach the number the farmer gave.
        pending_number, sess.pending_number = sess.pending_number, None
        extract_input = clean_raw
        if pending_number:
            av = sess.report.area_affected.value
            dv = sess.report.since_when.value
            extract_input = (
                apply_pending_number(
                    norm_text,
                    pending_number,
                    getattr(av, "unit", None),
                    getattr(dv, "unit", None),
                )
                or clean_raw
            )
        patch = await extract_turn_patch(
            llm=self.llm,
            session_id=sess.session_id,
            report=sess.report,
            transcript_raw=extract_input,
            mode=mode,
            last_asked_field=sess.last_asked_field,
            lang=sess.lang,
        )
        turn.intent = patch.intent
        logger.info(
            "pipeline_stage=extract session=%s turn=%s intent=%s fields=%s denies_outbreak=%s",
            sess.session_id,
            turn_id,
            patch.intent,
            sorted(patch.changes.keys()),
            patch.deniesOutbreakSign,
        )

        # Handle treatment deflection immediately (still preserving any extracted fields & synced state)
        if patch.intent == "ask_treatment" or is_treatment_request(norm_text):
            changed_fields = apply_patch(sess.report, patch, turn_id, lang=sess.lang)
            _mark_verify(sess.report, changed_fields, turn_verify)
            await self._run_escalation(sess, denies_outbreak=patch.deniesOutbreakSign)
            if sess.report.escalation.escalate:
                sess.state = "ESCALATED"
            self.store.save_turn(turn)
            self.store.save_report(sess.report)
            msg = (
                get_escalation_message(sess.lang)
                if sess.report.escalation.escalate
                else get_deflection_reply(sess.lang)
            )
            reply = self._build_reply(sess, msg)
            logger.info(
                "pipeline_stage=guardrail session=%s turn=%s state=%s escalated=%s blocked=%s",
                sess.session_id,
                turn_id,
                sess.state,
                sess.report.escalation.escalate,
                reply.guardrailBlocked,
            )
            return SessionView(
                sessionId=sess.session_id,
                state=sess.state,
                report=sess.report,
                lastTurn=turn,
                reply=reply,
                changedFields=changed_fields,
                lastAskedField=sess.last_asked_field,
                questionsAsked=sess.questions_asked,
            )

        changed_fields = apply_patch(sess.report, patch, turn_id, lang=sess.lang)
        _mark_verify(sess.report, changed_fields, turn_verify)

        if patch.deniesOutbreakSign:
            if (
                "area_affected" not in changed_fields
                and sess.report.area_affected.value
                and sess.report.area_affected.value.share_of_plot is not None
                and sess.report.area_affected.value.share_of_plot >= 0.5
                and sess.report.area_affected.value.unit == "fraction"
            ):
                sess.report.area_affected = FieldValue(
                    value=AreaValue(amount=None, unit="fraction", share_of_plot=None, scope_words=[]),
                    raw="localized",
                    display="localized",
                    confidence=0.8,
                    sourceTurnId=turn_id,
                    missing=False,
                )
            if "symptom" not in changed_fields and sess.report.symptom.value:
                cleaned_sym = " ".join(_WHOLE_SCOPE_RE.sub("", sess.report.symptom.value).split())
                if cleaned_sym and cleaned_sym != sess.report.symptom.value:
                    sess.report.symptom.value = cleaned_sym
                    sess.report.symptom.display = cleaned_sym
                    if sess.report.symptom.raw:
                        sess.report.symptom.raw = " ".join(
                            _WHOLE_SCOPE_RE.sub("", sess.report.symptom.raw).split()
                        )

        # Re-run escalation on full turn history + updated report (skip slow remote LLM re-check on pure confirm/repeat/deny)
        if patch.intent in {"confirm", "repeat", "deny_all"} and not changed_fields:
            pass
        else:
            await self._run_escalation(sess, denies_outbreak=patch.deniesOutbreakSign)

        logger.info(
            "pipeline_stage=escalation session=%s turn=%s escalate=%s level=%s rules=%s",
            sess.session_id,
            turn_id,
            sess.report.escalation.escalate,
            sess.report.escalation.level,
            [r.ruleId for r in sess.report.escalation.matchedRules],
        )

        escalated_now = sess.report.escalation.escalate
        reply_parts: list[str] = []

        clar = None
        if not changed_fields and patch.intent not in {"confirm", "repeat", "deny_all", "ask_treatment"}:
            clar = detect_clarification(norm_text)
            if clar is not None:
                has_area = not sess.report.area_affected.missing
                has_dur = not sess.report.since_when.missing
                if clar.field is not None and getattr(sess.report, clar.field).missing:
                    clar = None  # nothing recorded yet, so nothing to correct; collect normally
                elif clar.field is None and not (has_area or has_dur):
                    clar = None

        if patch.intent == "confirm" and sess.state in {"READBACK", "CONFIRMING", "ESCALATED"}:
            sess.state = "LOGGED"
            sess.report.status = "logged"
            if escalated_now:
                reply_parts.append(get_escalation_message(sess.lang))
            else:
                reply_parts.append(get_non_escalated_close(sess.lang))
        elif patch.intent == "deny_all" and not changed_fields:
            sess.state = "CONFIRMING"
            reply_parts.append(get_deny_all_reply(sess.lang))
        elif patch.intent == "repeat":
            sess.state = "CONFIRMING"
            reply_parts.append(self._readback(sess))
        elif clar is not None:
            if escalated_now:
                sess.state = "ESCALATED"
                reply_parts.append(get_escalation_message(sess.lang))
            reply_parts.append(get_correction_reply(clar.kind, clar.field, sess.lang))
            sess.last_asked_field = clar.field
            sess.pending_number = clar.number if clar.kind == "which" else None
        elif mode == "correct" and changed_fields:
            sess.state = "ESCALATED" if escalated_now else "CONFIRMING"
            sess.report.status = "readback"
            if escalated_now:
                reply_parts.append(get_escalation_message(sess.lang))
            reply_parts.append(self._readback_delta(sess, changed_fields))
        else:
            missing = self._missing_fields(sess.report)
            if escalated_now:
                sess.state = "ESCALATED"
                reply_parts.append(get_escalation_message(sess.lang))

            if missing and sess.questions_asked < 2 and not escalated_now:
                next_field = missing[0]
                sess.state = "COLLECTING"
                sess.last_asked_field = next_field
                sess.questions_asked += 1
                reply_parts.append(get_missing_field_question(next_field, sess.lang))
            else:
                sess.state = "ESCALATED" if escalated_now else "CONFIRMING"
                sess.report.status = "readback"
                sess.last_asked_field = None
                reply_parts.append(self._readback(sess))

        self.store.save_turn(turn)
        self.store.save_report(sess.report)

        reply = self._build_reply(sess, " ".join(reply_parts))
        logger.info(
            "pipeline_stage=guardrail session=%s turn=%s state=%s blocked=%s rule=%s",
            sess.session_id,
            turn_id,
            sess.state,
            reply.guardrailBlocked,
            reply.guardrailRule,
        )
        return SessionView(
            sessionId=sess.session_id,
            state=sess.state,
            report=sess.report,
            lastTurn=turn,
            reply=reply,
            changedFields=changed_fields,
            lastAskedField=sess.last_asked_field,
            questionsAsked=sess.questions_asked,
        )
