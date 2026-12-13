# KisanLog handoff (running checkpoint)

## Rule from owner
If usage limits reach ~80%: stop development, zip the repo, hand over this context, stop.

## Plan order (owner request)
1. All-language escalation support  <- DONE (checkpoint 1)
2. Held-out escalation phrases + first-sign escalation  <- DONE (checkpoint 2)
3. Noise test harness, numbers/dates tests, corrections, guardrail traps, speed/judge view, README eval table

## Done
- apps/api/app/escalation_cues.json: cue sets for hi/hinglish/en + bn mr ta te kn gu ml pa or (AI-written, NEEDS native review)
- apps/api/app/escalation.py: evaluate_multilingual_guards wired into evaluate_recall_guards
- eval: `cd apps/api && python -m eval.run_escalation_eval` -> 56/56 recall, 2 false alarms (negation, left as safe false alarms pending owner decision)
- 165 existing tests pass (`python -m pytest -q`)

## Checkpoint 2
- fixtures/escalation_heldout.json (54 fresh phrases, 10 langs). Run: `python -m eval.run_escalation_eval --heldout` -> 98/98 recall, 2 negation false alarms
- tests/test_escalation_multilingual.py; first-sign escalation confirmed (already in dialog.py) and tested
- 244 tests pass
- Caveat: all non-Hindi/English phrases + cues are AI-written -> need native-speaker review
- Open owner decision: should negated phrases ('swarm nahi hai') stop escalating? Currently kept as safe false alarms.
## Checkpoint 3
- Guardrail: 39 bait questions in 10 langs + Hinglish; was missing 30/39, now 39/39. blocklist.json got treatment_terms_multilingual; guardrail.py is_treatment_request checks them (substring). Tests: tests/test_guardrail_multilingual.py. 288 tests pass.
## Checkpoint 4 (ALL-LANGUAGE SUPPORT, owner's first priority) - DONE
- apps/api/app/templates_i18n.json: greeting, escalation, close, deflection, didnt-hear, deny-all, 6 questions, read-back + delta read-back for bn mr ta te kn gu ml pa or (AI-written, NEEDS native review). templates.py dispatches via _tr(); hi/en code paths unchanged.
- Escalation message now tells farmer to CONTACT THE OFFICER NOW (brief requires it) in all langs; still says not a diagnosis / no notification sent (existing test asserts that).
- Tests: test_templates_all_languages.py, test_dialog_all_languages.py (11 langs e2e). 322 tests pass.
- Known limits: Odia has no Gnani STT/TTS (not in SUPPORTED_LOCALES / TTS allowed list) -> typed text only; TTS falls back to 'auto'.
## Checkpoint 5 - numbers/dates + README eval table - DONE
- normalize.py: all Indic digits -> ASCII, number words 1-10 (+half forms) for bn mr ta te kn gu ml pa or, area units in every script + katha (AreaUnit literal extended), duration units in every script, unit regex no longer blocks inflected Indic suffixes, festival sowing anchors (approx, precision=relative) + 'last month/week'. lexicon.json extended.
- tests/test_numbers_all_languages.py (area, duration, sowing). README has eval table + caveats.
- (old NEXT list superseded by checkpoint 6 below)
## Checkpoint 6 - corrections + shaky values - DONE (425 tests pass, ruff clean)
- Negation policy DECIDED: keep 'swarm nahi hai' as a safe false alarm (a miss costs double). Eval unchanged (56/56, 98/98 recall, 2 negation false alarms).
- app/corrections.py: detects corrections with NO usable new value. Kinds: named ('sowing date galat hai' -> ask only that field), vague ('area thoda kam hai' -> ask exact figure), which ('galat hai, do hai' -> bare number, ask area or duration; number kept in ActiveSession.pending_number and re-attached with the stored unit when the farmer answers 'area' / 'kitne din').
- Corrections WITH a value already worked (extractor) and still do; delta read-back unchanged.
- dialog.py: new `elif clar is not None` branch after the escalation re-run (escalation still fires and is prepended); state is NOT changed by a clarification, questions_asked not incremented; nothing is asked if the field has no recorded value yet.
- templates.py get_correction_reply(); templates_i18n.json keys fix_ack, fix_vague, fix_which, shaky for 9 languages (AI-written, NEEDS native review). hi/en live in templates.py.
- app/shaky.py + get_shaky_note(): read-back (full and delta) now starts with 'Please double-check: <field value>' when area >50 acre (bigha>100, hectare>20 ...), duration >60 days/8 weeks/2 months, or LLM field confidence <0.6. Pure rules, no LLM.
- Tests: tests/test_corrections.py (36), tests/test_shaky.py (18). Also fixed two ruff issues from checkpoint 5.
- Known limits: field-NAME words (area, sowing, kab se ...) exist only for Hindi/Hinglish/English. Other 9 languages get the 'which' path only (correction word + bare number). Add field words per language after native review. Shaky fields are not yet exposed in SessionView/JSON, so the web UI cannot highlight them yet (needs a `shakyFields` field + app.js change).
- Env note: tests need `pip install pytest pytest-asyncio fastapi httpx pydantic python-dotenv python-multipart websockets openai boto3 ruff`; run from apps/api (`python -m pytest -q`).
## Checkpoint 7 - shaky highlight + judge view + latency - DONE (427 tests pass, ruff clean)
- schemas.SessionView: computed `shakyFields` (from app/shaky.py) and `processingMs` (set in DialogManager.process_turn). Both reach the browser via model_dump on REST and WebSocket.
- apps/web: doubtful field card gets an orange edge, 'Please check' pill and a Fix button (sends 'area is wrong' etc. as a text turn, which triggers the checkpoint-6 correction flow). Cards cloned into the live-call sheet have no listeners, so Fix only works in the main report card.
- Judge view: 'Judge view' button in the topbar (or open /?judge=1). Panel shows heard + normalized transcript, intent, changed fields, doubtful fields, escalation level, matched rule + evidence, per-field value and confidence, server time, speech-end -> reply-text and speech-end -> reply-audio latency. `window.__kisanJudge()` returns the same data for scripts.
- Latency start marks: stopRecording() (speech end) and sendTextTurn(). Audio mark: first audio.play()/buffer start in playReplyTts. NOT yet marked: live-call (VAD) mode; its latency shows '-'. Without a TTS key audio latency shows '-'.
- Verified in headless Chromium (apps/web/tests/judge_smoke.py, run manually with the API on :8011): shaky card, Fix click, judge panel, no page errors. The old apps/web/tests/browser.cjs was NOT run (needs work/browser-tools, not in the zip).
- Judge panel overlaps the report card on small screens (bottom-right, max 55vh); it is toggleable.
## Checkpoint 8 - Odia typed-only mode + live-call latency mark - DONE (429 tests pass, ruff clean)
- apps/web/index.html: new language option 'ଓଡ଼ିଆ (type only)' (value or-IN, data-typed-only). apps/web/app.js: isTypedOnly(), applyTypedOnlyMode() disables the mic and live-call buttons, opens the text box, sets an Odia placeholder, closes the STT socket, and autoPlayReply/playReplyTts return early (no TTS requests). Switching back re-enables everything and reconnects STT. COPY strings typedOnly/typedOnlyPlaceholder added (en + hi).
- Verified in headless Chromium (apps/web/tests/odia_smoke.py, manual): controls disabled, Odia locust sentence escalates with an Odia reply, zero /api/tts requests, switching back restores the mic, no page errors.
- Live-call latency: markTurnStart(offsetMs) is back-dated by vad.quietRun*FRAME_MS in the call path, so 'speech end -> reply' counts from real end of speech, not VAD firing. Untested against real audio (no Gnani key here).
- Tests: tests/test_odia_typed.py (REST turn in Odia + a static check that the web offers the typed-only option).
- Known: the Odia UI hint is only in English/Hindi (no Odia UI copy). Quick-reply chips (Haan sahi hai / Nahi / Repeat) send Hinglish text, which the extractor understands, but they are not Odia.
## Checkpoint 9 - phone layout fixes + browser.cjs triage (429 tests pass, ruff clean)
- REAL BUGS FIXED (apps/web/styles.css): the top bar was wider than the screen on phones (checkpoint 7's Judge view button pushed it out). Now: #judge-toggle hidden <=480px (superseded by checkpoint 10: hidden everywhere unless /?judge=1), home language select narrower, chat language select capped, tighter spacing <=400px, brand name hidden <=360px on all views. Verified no sideways scroll at 320/340/360/375/390/400/412/480.
- New apps/web/tests/overflow_smoke.py (landing + chat at 390/375/360/320; run manually with API up, KISANLOG_URL defaults to :8011). odia_smoke.py and judge_smoke.py still pass.
- browser.cjs now runs on Linux: `cd work/browser-tools && npm i playwright`, then from repo root `KISANLOG_URL=http://127.0.0.1:8000 CHROME_PATH=<chromium path> node apps/web/tests/browser.cjs` (python playwright's chromium is at /opt/pw-browsers/chromium-1243/chrome-linux64/chrome here). It no longer aborts at the first failure (reports PASS/FAIL per check, non-zero exit on any failure); page-load API calls (session/reset, reports) are allowed, anything else is flagged.
- browser.cjs is STALE against the redesigned UI: 0 of 12 checks pass. Cause is the old test, not (except the overflow) the app: selectors gone (#btn-hero-call, #call-start, #call-screen, #call-send, #call-time, #call-notice, #report-state, .example-correction) and the skip link / #main-content landmark no longer exist (first Tab lands on the brand link). Open decision: re-add a skip link (accessibility) or drop that assertion. The call-flow checks (mic denied/missing/pending, mute, TTS failure, network failure, escalation alert) must be rewritten against the new call sheet.
## Checkpoint 10 - FINAL: UI restored to match the original upload (429 tests pass, ruff clean)
- Owner asked to keep the UI as close to the original (kisanlog-ho6-main.zip, pre-checkpoint-1) as possible.
- apps/web/index.html is now the ORIGINAL file plus only: the Odia 'type only' language option, a hidden Judge view button, and the judge panel. The earlier landing-copy edits (removed small all-caps labels, '1 · Speak', 'Example report') were reverted to the original wording.
- Judge view button is hidden by default; it appears only when the app is opened with /?judge=1 (app.js reveals it). Normal users see the original top bar.
- styles.css = original + judge/doubtful-field styles (appended) + small phone-only top-bar tweaks (<=480 / <=400 / <=360px). The ORIGINAL already scrolled sideways on phones (landing at 320-375px, chat at 375px); the tweaks fix that and nothing is wider than the original at any width 320-480.
- Verified: overflow_smoke.py, odia_smoke.py, judge_smoke.py pass; browser.cjs is still stale (see checkpoint 9).
## NEXT (in order)
1. Real latency numbers: needs a Gnani key (STT + TTS). Run the app with the key, open /?judge=1, record speech-end -> reply-text/audio for voice and live-call; put them in the README eval table.
2. Noise test: needs generated/recorded audio + Gnani key (fixtures/audio is empty).
3. Native-speaker review of ALL non-Hindi/English text (escalation cues, templates, correction/shaky strings, Odia placeholders).
4. Per-language field-name words for corrections (after review).
5. Rewrite the call-flow checks in apps/web/tests/browser.cjs for the new call sheet (see Checkpoint 9); decide on the skip link. Python smoke scripts (judge, Odia, overflow) cover the rest.
6. Odia UI copy (labels) and localised quick-reply chips.
