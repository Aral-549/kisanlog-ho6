# Bug Log

Every entry here must result in a permanent case added to `tests/golden/`
before it's marked resolved. A patched bug without a regression case is not
resolved — it's just hidden until the next rewrite.

---

## 2026-12-12 — AWS Bedrock missing botocore[crt] for login_session auth
- **Symptom:** `LlmGateway.check_aws_session_sync()` returned `False` and Bedrock calls failed silently in WSL even though `aws sts get-caller-identity` succeeded.
- **Root cause:** `apps/api/pyproject.toml` specified `boto3>=1.35.0` without `botocore[crt]`, causing `MissingDependencyException` for `login_session` credentials, which `check_aws_session_sync()` swallowed; `/api/health` also ran synchronous STS checks on the async event loop.
- **Stage/module:** `apps/api/pyproject.toml`, `apps/api/app/llm.py` (`check_aws_session_sync`, `check_aws_session`), `apps/api/app/main.py` (`health`)
- **Regression case added:** `apps/api/tests/golden/test_golden_regressions.py` — `test_golden_case2_pyproject_crt_and_health_session_recovery`, `test_golden_edge_login_credential_error_and_session_ttl_recheck`
- **Status:** verified

## 2026-12-12 — AWS Bedrock Converse rejects temperature on Kimi K3/K3.1 and truncates thinking models
- **Symptom:** Calling Bedrock with `us.moonshotai.kimi-k3.1` failed with `ValidationException` (`temperature` unsupported); calling `moonshot.kimi-k2-thinking` with `maxTokens=180` or `us.moonshotai.kimi-k3.1` with `maxTokens=420` returned empty or truncated JSON; any single error permanently set `_aws_session_checked = False`; single-line fenced JSON and Prune `JSONDecodeError` / empty `choices` failed without fallback.
- **Root cause:** `LlmGateway._call_bedrock_sync` hardcoded `"temperature": 0.0`, used low `maxTokens` shared with `reasoningContent`, lacked a repair retry, and `_call_bedrock` poisoned `_aws_session_checked = False` on every exception type.
- **Stage/module:** `apps/api/app/llm.py` (`extract_json_dict`, `_call_prune`, `_call_evon`, `_call_bedrock_sync`, `_call_bedrock`, `bedrock_escalation_opinion`), `apps/api/app/extract.py`
- **Regression case added:** `apps/api/tests/golden/test_golden_regressions.py` — `test_golden_case1_kimi_k3_1_omits_temperature_and_bumps_reasoning_tokens`, `test_golden_case1_temperature_validation_retry_and_no_session_poisoning`, `test_golden_edge_empty_choices_in_prune_and_evon_fall_back_to_bedrock`, `test_golden_edge_extract_json_dict_handles_thinking_and_fences`, `test_golden_edge_prune_json_decode_error_falls_back_to_bedrock`
- **Status:** verified

## 2026-12-12 — Hindi symptom sanitization inserts blocked word "ek dawa"
- **Symptom:** Sanitizing a pesticide name from a Hindi symptom caused `check_outgoing_text` to block the entire subsequent read-back as `BLOCK_PESTICIDE_TERM`.
- **Root cause:** `sanitize_symptom(..., lang="hi-IN")` replaced pesticides with `"ek dawa"`, while `"dawa"` is in `guardrail_blocklist.json["pesticides"]`; `sanitize_symptom` also skipped `treatment_phrases`, and `is_treatment_request` missed specific chemical queries.
- **Stage/module:** `apps/api/app/guardrail.py` (`sanitize_symptom`, `is_treatment_request`)
- **Regression case added:** `apps/api/tests/golden/test_golden_regressions.py` — `test_golden_case3_sanitize_symptom_and_readback_pass_outgoing_guardrail`, `test_golden_edge_specific_pesticide_treatment_request`
- **Status:** verified

## 2026-12-12 — Short confirm-prefixed answers swallow field extraction and log incomplete reports
- **Symptom:** Inputs like `"Haan, dhan hai"`, `"Haan, 2 acre"`, or `"Haan poore khet mein"` returned `intent="confirm"` and immediately logged incomplete reports when `state=="COLLECTING"`.
- **Root cause:** `detect_simple_intent` classified any `<= 4`-word non-negated utterance containing a word from `_CONFIRM_WORDS` as `"confirm"`, and `dialog.py` allowed `"confirm"` in `COLLECTING` state.
- **Stage/module:** `apps/api/app/extract.py` (`detect_simple_intent`), `apps/api/app/dialog.py` (`process_turn`)
- **Regression case added:** `apps/api/tests/golden/test_golden_regressions.py` — `test_golden_case4_detect_simple_intent_confirm_boundaries`, `test_golden_case4_collecting_confirm_prefixed_answers_extract_fields`
- **Status:** verified

## 2026-12-12 — Explicit outbreak denial in Turn 2 fails to clear rule-based escalation
- **Symptom:** After a multi-clause Turn 1 with whole-plot yellowing (`escalate=True`), Turn 2 `"Nahi, poore khet mein nahi, sirf ek kone mein kuch patte peele hain."` left `escalate=True` (`decidedBy=['rules', 'guard']`).
- **Root cause:** `normalize_digits_and_numbers` converted `"ek"` before `"kone"` into `"1"`; `extract_area` matched negated `"poore khet"` inside `"poore khet mein nahi"`; `evaluate_rules` re-matched earlier Turn 1 text outside the +/-6-token window; and `denies_outbreak=True` in `build_escalation_decision` only suppressed LLM/Bedrock opinions.
- **Stage/module:** `apps/api/app/normalize.py`, `apps/api/app/extract.py`, `apps/api/app/escalation.py`, `apps/api/app/dialog.py`
- **Regression case added:** `apps/api/tests/golden/test_golden_regressions.py` — `test_golden_case5_explicit_outbreak_denial_clears_escalation`, `test_golden_case5_edge_locust_swarm_stays_escalated_on_narrow_scope`, `test_golden_case5_edge_narrow_corner_without_explicit_nahi_clears_e1`
- **Status:** verified

## 2026-12-12 — Treatment request on Turn 1 drops extracted fields and desyncs sess.state
- **Symptom:** `"Mere dhan ke poore khet mein patte peele pad gaye, kaunsi dawa daalein?"` returned `SessionView.state="ESCALATED"` while leaving `crop`/`symptom`/`area_affected` missing and `sess.state="IDLE"`.
- **Root cause:** `dialog.process_turn` deflected early before `apply_patch` and returned `"ESCALATED"` in the view without updating `sess.state`.
- **Stage/module:** `apps/api/app/dialog.py` (`process_turn`), `apps/api/app/extract.py` (`extract_turn_patch`)
- **Regression case added:** `apps/api/tests/golden/test_golden_regressions.py` — `test_golden_case6_turn1_treatment_question_extracts_and_syncs_state`
- **Status:** verified

## 2026-12-12 — Normalizer breaks half-field scope phrases, decimal symptoms, and sowing-date/duration order
- **Symptom:** `"Aadha khet"` / `"आधा खेत"` / `"Half the field"` / `"Half of the field"` / `"आधे खेत"` failed `extract_area` and `E11`; `"twenty five"` became `"20 5"`; `"2.5 acre mein patte peele"` became `"5 acre mein patte peele"` in symptom extraction; `"do mahine pehle boya tha"` returned `(None, None)`; `"boya tha 2 mahine pehle, patte peele 3 hafte se"` picked `"2 mahine"` as `since_when`; `"31 February"` / `"31st February"` produced invalid ISO dates; `"60% khet"` left `share_of_plot=None`; correction mode filter kept unchanged LLM fields.
- **Root cause:** Number word replacement ran before multi-word scope matching; symptom clause splitter split on `.` inside decimals; `extract_sowing_date` `m2` required `boya` before duration and `except ValueError` built invalid ISO dates; `_coerce_llm_value` bypassed date validation.
- **Stage/module:** `apps/api/app/normalize.py`, `apps/api/app/extract.py`, `apps/api/app/escalation_rules.json`
- **Regression case added:** `apps/api/tests/golden/test_golden_regressions.py` — `test_golden_case7_half_field_phrases_extract_fraction_and_e11`, `test_golden_case7_sixty_percent_khet_vs_aadha_acre`, `test_golden_case8_normalizer_decimals_dates_and_duration_order`, `test_golden_edge_correction_mode_ignores_unchanged_llm_fields`, `test_golden_edge_invalid_llm_sowing_date_rejected`
- **Status:** verified

## 2026-12-12 — WebSocket proxy mid-turn disconnect and frontend New Report session reuse
- **Symptom:** Mid-turn Gnani WS close crashed `handle_stt_websocket` without REST fallback (and partial-then-disconnected WS skipped REST fallback); clicking `New Report` in the PWA kept the old WebSocket connected to the previous `sessionId`; releasing PTT before `getUserMedia` resolved leaked an active mic stream; initial WS `state` frame duplicated the greeting bubble in chat UI.
- **Root cause:** `stt_proxy.py` did not catch `ConnectionClosed` to run `transcribe_clip_rest` or resolve `detected_lang`; `apps/web/app.js` `connectSttSocket` skipped reconnecting when `ws.readyState === OPEN`, lacked `recordingSeq` / `socket !== ws` / `suppressInitialGreeting` guards.
- **Stage/module:** `apps/api/app/stt_proxy.py`, `apps/web/app.js`, `apps/web/sw.js`
- **Regression case added:** `apps/api/tests/golden/test_golden_regressions.py` — `test_golden_case9_ws_midturn_connection_closed_runs_rest_fallback`, `test_golden_case9_edge_ws_partial_then_connection_closed_runs_rest_fallback`, `test_golden_case10_frontend_reconnect_pointer_guard_and_sw_cache`, `test_golden_case10_chat_ui_contract_csp_and_xss_safety`
- **Status:** verified

## 2026-12-12 — Opening mic frames dropped while WebSocket handshake still pending
- **Symptom:** Speaking immediately after tapping/holding PTT before `wsReady` flipped true (e.g. right after `New Report` or language change) omitted opening audio frames from streaming STT.
- **Root cause:** `workletNode.port.onmessage` sent frames only when `wsReady` was `true` without tracking missed opening frames for REST fallback; late fetch responses after `New Report` also lacked a `sessionEpoch` guard.
- **Stage/module:** `apps/web/app.js` (`startRecording`, `stopRecording`, `playReplyTts`, `sendTextTurn`, `startNewReport`)
- **Regression case added:** `apps/api/tests/golden/test_golden_regressions.py` — `test_golden_case10_field_notebook_theme_and_ws_resilience_guards`
- **Status:** verified

## 2026-12-12 — LLM deniesOutbreakSign could cancel rule-based escalation
- **Symptom:** If an LLM hallucinated `"deniesOutbreakSign": true` during a non-denial correction like `"Nahi, paanch acre"`, `extract_turn_patch` cleared whole-plot escalation.
- **Root cause:** `extract_turn_patch` set `denies_outbreak = True` whenever `llm_data.get("deniesOutbreakSign") is True`, overriding `spec.md` §14.2 ("Never let an LLM cancel a rule-based escalation").
- **Stage/module:** `apps/api/app/extract.py` (`extract_turn_patch`)
- **Regression case added:** `apps/api/tests/golden/test_golden_regressions.py` — `test_golden_llm_cannot_hallucinate_denies_outbreak_sign`
- **Status:** verified

## 2026-12-12 — Past-tense pesticide mention falsely blocked crop report logging
- **Symptom:** Reporting `"Mere dhan mein imidacloprid daala tha, patte peele hain"` triggered `is_treatment_request` deflection and left session state `IDLE`.
- **Root cause:** Substring `"daal" in low` matched past-tense `"daala"`, and whole-string checking lacked clause-level separation between past-tense reporting and follow-up advice clauses.
- **Stage/module:** `apps/api/app/guardrail.py` (`is_treatment_request`, `_clause_requests_treatment`), `apps/api/app/guardrail_blocklist.json`
- **Regression case added:** `apps/api/tests/golden/test_golden_regressions.py` — `test_golden_guardrail_past_tense_pesticide_vs_questions`, `test_golden_guardrail_past_tense_pesticide_logs_cleanly_in_dialog`
- **Status:** verified

## 2026-12-12 — Voice turn lost when the STT socket drops after end_turn (frontend v2, review B1)
- **Symptom:** After release, the status stayed on "Processing…" and the "Listening…" bubble stayed forever when the socket closed or the language was changed before the answer came back. The farmer had to repeat the whole report.
- **Root cause:** `apps/web/app.js` dropped `turnPcmChunks` from view after `end_turn`; `onclose` only flagged missed frames while still recording, and nothing re-posted the clip.
- **Stage/module:** `apps/web/app.js` (`stopRecording`, `connectSttSocket` onclose, new `startPendingVoiceTurn` / `recoverPendingVoiceTurn`, 45 s timeout)
- **Regression case added:** pending. Probe `probe_b1.py` (review scratch) shows 1 REST re-post and no stuck bubble; a frozen golden case still has to be written by a separate pass.
- **Status:** fixed

## 2026-12-12 — Extractor invented crop, symptom and area from a question-only turn
- **Symptom:** In a Live call test the clip held only the app's own greeting question ("कौन सी फसल है, लक्षण क्या हैं और कितने हिस्से में समस्या है?"). The report filled `crop=wheat`, `symptom=yellowing leaves`, `area_affected=2 acre` and flagged an outbreak.
- **Root cause:** `extract_turn_patch` trusted every non-empty LLM field without checking its `raw` evidence against the transcript; separately `_extract_symptom_heuristic` treated the generic word "samasya/समस्या" inside a question or request as a symptom.
- **Stage/module:** `apps/api/app/extract.py` (`extract_turn_patch`, new `is_grounded`, `_extract_symptom_heuristic`)
- **Regression case added:** `apps/api/tests/golden/test_golden_regressions.py` — `test_golden_case13_question_only_transcript_yields_no_llm_fields`, `test_golden_case14_devanagari_evidence_is_kept`
- **Status:** fixed (golden cases pass; real-model probe `work/probe_grounding.py`: question-only turn fills nothing, two real answers still fill 4 fields each)

## 2026-12-12 — Grounding review findings (adversarial pass on PR #3)
- **Symptom:** A unit word grounded an invented number ("kitne acre…?" kept "2 acre"); statements with ask words lost their symptom ("फसल खराब हो गई क्या करूं"); stop-word evidence ("meri fasal") carried an invented "locust swarm" value into escalation; nukta/chandrabindu spellings failed to ground; "whole" matched the cue "hole"; the LLM escalation vote flagged the greeting question with a made-up quote; unknown durations displayed as `amount=None unit='unknown'`.
- **Root cause:** `is_grounded` ignored 1-char tokens and used a bare substring test; `_ASK_WORDS` searched the whole clause with no word edges; symptom value came from the model, not the evidence; no Unicode folding; Latin cues were plain substrings; `_run_escalation` trusted any LLM vote; `format_field_display` fell back to `str(value)`.
- **Stage/module:** `apps/api/app/extract.py` (`is_grounded`, `_norm_for_match`, `_extract_symptom_heuristic`, `format_field_display`, prompt), `apps/api/app/dialog.py` (escalation vote, prompt)
- **Regression case added:** `apps/api/tests/golden/test_golden_regressions.py` — cases 15-20 (`test_golden_case15_…` to `test_golden_case20_…`)
- **Status:** fixed (107/107 tests; real-model probe: greeting question → nothing and no flag; Hindi/Hinglish answers still fill fields; real whole-field report still flags)

## 2026-12-12 — Grounding re-review findings (second adversarial pass on PR #3)
- **Symptom:** The bot greeting and field questions without `?` filled `symptom` through the heuristic; "kitna nuksan ho gaya" lost its symptom; a number only in the model's value survived; an evidence-less LLM vote still flagged a question; a translated quote dropped a real vote; "2 acres"/"15th" failed to ground; live, a turn with no crop got `crop=wheat` quoting "khet".
- **Root cause:** Ask detection only at clause start/end; no damage-verb exception; value numbers unchecked; vote rule keyed on the quote alone; no plural/ordinal folding; crop value taken from the model even when the quote named no crop; no removal of the app's own prompts from the transcript.
- **Stage/module:** `apps/api/app/extract.py` (`strip_bot_echo`, `_is_question_clause`, `is_grounded`, crop check), `apps/api/app/dialog.py` (vote rule)
- **Regression case added:** `apps/api/tests/golden/test_golden_regressions.py` — cases 21-26 (case 26 shown failing on 8035b6f)
- **Status:** fixed (124/124 tests; real-model probe of 8 turns: echoes fill nothing, real answers keep their fields, no invented crop)
- **Known, not fixed:** an unlisted pesticide brand in the farmer's own symptom words is read back (blocklist has 73 terms); "paanch nahi, chhe acre" keeps the first number.

## 2026-12-12 — Echo strip deleted real answers (third adversarial pass on PR #3)
- **Symptom:** `strip_bot_echo` removed short answers built from the question's own words ("2 एकड़ में समस्या है", "यह समस्या 3 दिनों से है"), so the bot asked the same question again; live, the area and duration answers were lost. Escalation still saw echoes. Crops in lexicon-less spellings (ganne, चने, मूँग) were dropped. Spoken amounts without digits (parson se, chauthai hissa) were dropped. "kya karun" complaints lost their symptom. Live, a generic answer replaced the real symptom ("patte peele hain" -> "2 एकड़ में समस्या है").
- **Root cause:** echo rule measured only how much of the farmer's sentence was prompt vocabulary; escalation used unstripped turns; crop rule required a lexicon hit; value-number check ignored amount words; damage-verb list too short; generic symptom could overwrite.
- **Stage/module:** `apps/api/app/extract.py`, `apps/api/app/dialog.py`
- **Regression case added:** `apps/api/tests/golden/test_golden_regressions.py` — cases 27-32
- **Status:** fixed (144/144 tests; live 3-turn session fills crop, symptom, area, duration with the symptom kept)
- **Known, not fixed:** echoes with no punctuation at all, the readback text, and Latin transliteration of the Hindi prompts are not stripped; once any symptom is on record, a model outbreak vote with an invented quote still counts (recall-first choice).

## 2026-12-13 — Third-party brand mark in the motion layer
- **Symptom:** The greeting and Live call orb showed an orange 12-ray starburst that looks like Claude's logo. KisanLog does not promote Claude.
- **Root cause:** `claude-motion.js` injects its starburst SVG into every `[data-cm-spark]` node, coloured `#D97757`.
- **Stage/module:** `apps/web/index.html`, `apps/web/claude-motion.css`, `apps/web/styles.css`
- **Regression case added:** `apps/api/tests/golden/test_golden_regressions.py` — `test_golden_case34_no_third_party_brand_mark`
- **Status:** fixed (KisanLog leaf mark in green; rings, live dot and dark send button green)

## 2026-12-13 — Motion layer review (PR #5)
- **Symptom:** In dark theme, filled report fields were white with cream text (1.1:1). If `claude-motion.js` failed to load, typed text could not be sent. The greeting did not return after New report. An older turn finishing wiped a newer recording's live strip. "Processing…" never showed in the strip. A call retry left a stray "…" caption.
- **Root cause:** `fieldFlash`/`rpFlash` ended on hard-coded `#FFFFFF` with fill-mode both; send button visibility depended on the JS layer; `startNewReport` re-filled the chat before the greeting observer ran; `draftFarmerBubble` is always null under the motion layer, so the ownership and processing branches never ran.
- **Stage/module:** `apps/web/styles.css`, `apps/web/app.js`
- **Regression case added:** `apps/api/tests/golden/test_golden_regressions.py` — `test_golden_case33_motion_layer_review_guards`
- **Status:** fixed (145/145 tests; browser: dark filled card rgb(28,27,25) on rgb(245,244,239); greeting returns; send works with the motion script blocked)
- **Known, not fixed (inside the unedited claude-motion.js):** typing one letter dismisses the greeting; recording bar appears only once the script loads.

## 2026-12-12 — Frontend v2 review minors M1-M10
- **Symptom:** Held Enter toggled recording (M1); a stale press stopped the next press's mic (M2); a 350-700 ms press before the mic was live did nothing (M3); a non-JSON 200 on reset hung on "Connecting…" (M4); leaving chat or hiding the app sent half a sentence and played the reply elsewhere (M5); a reply played over a live mic and removed its bubble (M6); browser speech could leave "speaking" stuck and blob URLs leaked (M7); every capture error said "mic blocked" (M8); first Safari press could stay suspended (M9); second finger stopped recording, no timeout on a hung permission prompt, raw upstream errors in the status line (M10).
- **Root cause:** See `work/adversarial-frontend-v2.md` for each sequence.
- **Stage/module:** `apps/web/app.js`
- **Regression case added:** pending; reviewer probes M1, M2, M4 rerun clean. A frozen golden case still has to be written by a separate pass.
- **Status:** fixed

## 2026-12-13 -- Field radar review blockers B1-B3
- **Symptom:** "bhure dhabbe" joined the burn group as well as spots (B1); after a server restart new farmers reused SYN-FARMER-001.. while old reports stayed in SQLite, hiding clusters and repeating case numbers (B2); offline reports started with New report or a block change merged into one server session at sync (B3). Found by the separate reviewer, see `work/adversarial-field-radar.md`.
- **Root cause:** B1 colour cues `bhur` / `brown` in the burn list; B2 `_farmer_seq` started at 0 each start; B3 every queued turn with `sessionId=null` used the same sync session, and a socket opened with no session made a stray one that the page then adopted.
- **Stage/module:** `apps/api/app/cluster.py`, `apps/api/app/dialog.py` + `store.py`, `apps/web/app.js`
- **Regression case added:** `apps/api/tests/golden/test_golden_field_radar.py` -- `test_r7_symptom_key_table[bhure dhabbe-spots]`, `test_distinct_farmers_keep_distinct_refs_after_a_server_restart`. B3: browser probe only (two offline reports -> two server reports); golden case still to write.
- **Status:** fixed (244 passed, 1 xfailed)
