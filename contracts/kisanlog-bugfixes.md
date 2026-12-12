# Contract: KisanLog Bug Fixes and AWS Bedrock Multi-Model Compatibility

## Purpose
Define expected input-output behavior for fixing verified bugs across the AWS Bedrock LLM gateway (`llm.py`), guardrails (`guardrail.py`), normalizer/extractor (`normalize.py`, `extract.py`), escalation and dialogue state machine (`escalation.py`, `dialog.py`), WebSocket STT proxy (`stt_proxy.py`), and PWA client (`app.js`), plus corresponding regression tests.

## Inputs
- Farmer utterances (text, REST audio clip, or WebSocket PCM stream) in Hindi, Hinglish, or English across one or more turns.
- Runtime configuration (`Settings`), including `AWS_BEDROCK_MODEL_ID` pointing to Amazon Nova, Moonshot Kimi (`kimi-k2.5`, `kimi-k2-thinking`, `kimi-k3`, `kimi-k3.1`), Qwen (`qwen3-*`), or DeepSeek (`deepseek.v3.2`).
- AWS credentials (including `aws login` / `login_session` via `botocore[crt]`).

## Outputs
- Validated JSON extractions and escalation second opinions across all supported Bedrock Converse models without `ValidationException` or silent permanent session poisoning.
- Guarded template replies, extracted `FieldReport` fields, `EscalationDecision` flags, and `SessionView` state transitions matching `spec.md`.

## Behavior cases (input -> expected output)
| # | Input | Expected output | Notes |
|---|---|---|---|
| 1 | `LlmGateway._call_bedrock` with `AWS_BEDROCK_MODEL_ID=us.moonshotai.kimi-k3.1` | Succeeds without `ValidationException` (omits or strips `temperature` when unsupported); does not permanently set `_aws_session_checked=False` on model/timeout errors | Only credential/auth errors invalidate cached session status; `maxTokens` supports reasoning models and retry occurs on invalid JSON |
| 2 | `LlmGateway.check_aws_session_sync` / `/api/health` with `aws login` (`login_session`) | Succeeds with `botocore[crt]` installed in `pyproject.toml`; `/api/health` does not block the async event loop | Run STS check in thread or async-safe wrapper; clear distinction between credential check and transient inference error |
| 3 | `sanitize_symptom("Imidacloprid ke baad patte peele", lang="hi-IN")` -> `get_full_readback` -> `check_outgoing_text(..., lang="hi-IN")` | Symptom placeholder is safe against `guardrail_blocklist.json`; outgoing read-back passes `check_outgoing_text` with `blocked=False` | Replace `"ek dawa"` with a safe non-blocklisted placeholder (e.g., `"ek padarth"` / `"ek cheez"` / `"a chemical"`) and sanitize `treatment_phrases` in symptom slots |
| 4 | Turn in `COLLECTING` or `IDLE`: `"Haan, dhan hai"` or `"Haan, 2 acre"` or `"Haan poore khet mein"` | Does NOT return `intent="confirm"` prematurely; extracts `crop="rice"` / `area_affected=2 acre` / escalates if whole-plot | Only treat pure confirmation phrases (or non-data confirmations) as `"confirm"` |
| 5 | Turn 1: `"Mere dhan ke poore khet mein patte peele pad gaye hain, pandrah November ko boya tha, ab tillering stage hai, teen hafte se."` -> Turn 2: `"Nahi, poore khet mein nahi, sirf ek kone mein kuch patte peele hain."` | Turn 1 `escalate=True`; Turn 2 clears escalation (`escalate=False`, `flagged=False`, clears stale whole-plot area/rules) | Explicit outbreak scope denial in correction mode must clear prior whole-plot rules and stale `area_affected` |
| 6 | Turn 1: `"Mere dhan ke poore khet mein patte peele pad gaye, kaunsi dawa daalein?"` followed by `"Haan, sahi hai"` | Turn 1 extracts `crop="rice"`, `area_affected`, `symptom`, triggers escalation (`sess.state="ESCALATED"`), and responds with escalation/deflection template; Turn 2 logs report (`state="LOGGED"`) | Keep `sess.state` synchronized with returned `SessionView.state` |
| 7 | `normalize_transcript` + `extract_area` + `evaluate_rules` on `"Aadha khet peela hai"`, `"आधा खेत में पत्ते पीले हैं"`, `"Half the field is yellow"` | `area_affected` extracts `unit="fraction"`, `share_of_plot=0.5`; `E11` matches when scope >= 0.5; `"60% khet"` sets `share_of_plot=0.6` | Preserve half-field scope phrases before or alongside numeric normalization |
| 8 | `normalize_transcript("twenty five acre")`, `regex_extract_fields("2.5 acre mein patte peele")`, `extract_sowing_date("do mahine pehle boya tha")`, `extract_sowing_date("31 February")`, `extract_duration("boya tha 2 mahine pehle, patte peele 3 hafte se")` | `"25 acre"`; symptom preserves `"2.5 acre mein patte peele"`; `"do mahine pehle boya tha"` returns valid relative `DateValue`; `"31 February"` does not emit `"2026-02-31"`; `since_when` extracts `3 week` rather than sowing offset `2 month` | Keep decimal numbers intact during clause splitting |
| 9 | Mid-turn Gnani upstream WebSocket closes (`ConnectionClosed`) while `turn_pcm` is buffered, OR opening mic frames arrived while `wsReady === false` | `handle_stt_websocket` catches upstream close and runs REST fallback; `app.js` marks `turnMissedWsFrames` and cancels incomplete WS stream to send full `turnPcmChunks` via `/api/stt-clip` | Prevents silent clipping of opening speech words |
| 10 | Frontend `New Report` / `Reset Demo` while WS is open, plus quick `<400ms` release before `getUserMedia` resolves | Reconnects WS with the new `sessionId`; aborts mic startup if `stopRecording` happened while awaiting `getUserMedia`; uses `setPointerCapture` and `sessionEpoch` | Prevents turns after `New Report` from hitting old logged sessions |
| 11 | Correction turn `"Nahi, paanch acre"` where LLM hallucinates `deniesOutbreakSign: true` | `extract_turn_patch` ignores LLM `deniesOutbreakSign` unless deterministic denial regex also matches; active outbreak escalation stays `True` | LLM can never cancel a rule-based escalation (`spec.md` §14.2) |
| 13 | Transcript is only a question with no answer: `"नमस्ते, अपनी फसल की समस्या बताएँ। कौन सी फसल है, लक्षण क्या हैं और कितने हिस्से में समस्या है?"` and the LLM returns `crop=wheat`, `symptom=yellowing leaves`, `area_affected=2 acre` (real 2026-12-12 call turn) | `extract_turn_patch` returns no field changes; no escalation can follow | An LLM field is kept only if its `raw` evidence appears in the transcript (case-folded, punctuation ignored; whole phrase, or at least 60% of its words). Regex hits are unaffected |
| 14 | Devanagari transcript `"मेरे गेहूं के पत्ते पीले हो रहे हैं"`, LLM returns `crop={value: wheat, raw: गेहूं}`, `symptom={value: पत्ते पीले, raw: पत्ते पीले}` | Both fields kept | Grounding must not drop real Devanagari evidence |
| 15 | Question with a unit word and no number (`"kitne acre mein samasya hai?"`, Hindi and English area-question echoes); LLM `area_affected` raw `"2 acre"` | Area dropped | Every number in the evidence must occur as a whole word in the transcript |
| 16 | Statements that contain ask words: `"फसल खराब हो गई क्या करूं"`, `"batata kharab ho gaya, kya karu"`, `"कबूतरों से फसल का नुकसान हो रहा है"` | Heuristic symptom kept | Generic cues are skipped only when the clause has `?`, starts with a question word, or ends with a "tell me" verb; Devanagari matched on word edges |
| 17 | Grounded stop-word raw (`"meri fasal"`) with invented value `"locust swarm eating whole field"` | Symptom dropped; when raw is grounded, the stored symptom is the raw words, never the model's value | Evidence needs at least one non-stop word; symptom value = raw |
| 18 | Raw `"मूंग"` vs transcript `"मूँग"` (also nukta and zero-width differences) | Crop kept | NFD, strip nukta and ZWJ/ZWNJ, NFC, fold chandrabindu to anusvara before matching |
| 19 | `"Which part of the whole field has a problem?"`, `"kya yeh galat hai ya sahi samasya hai?"` | No heuristic symptom | Latin cues start on a word boundary; `gal` / `गल` do not match `galat` / `गलत` |
| 20 | Question-only turn; LLM escalation vote E1 quoting `"पूरी फसल में पीलापन"` (not said) | No escalation; a vote quoting real words still escalates | LLM escalation vote is dropped when its non-empty evidence is not grounded in the turns |
| 21 | The app's own prompts picked up by the mic (greeting hi/en, field questions with or without `?`, escalation message, growth-stage question) | No field from those sentences | `strip_bot_echo` removes a sentence (or a 4+ word part) when 80% of its words belong to one prompt; transcript unchanged otherwise |
| 22 | `"kitna nuksan ho gaya fasal ko"`, `"meri fasal kharab ho gayi hai bataiye"` | Heuristic symptom kept | Ask words anywhere make a generic-cue clause a question, unless a damage verb (ho gaya / hua / jaati …) is present |
| 23 | `"kitne acre mein samasya hai?"` with LLM value `2 acre`, raw `"acre"` | Area dropped | Numbers in the model's value must also occur in the turn |
| 24 | LLM escalation vote with empty evidence on a question-only turn; translated quote on a turn with a real symptom | First: no escalation. Second: escalates | Vote kept when a symptom is on record or the quote is grounded; Bedrock vote needs a symptom on record |
| 25 | Raw `"2 acres"` vs `"2 acre"`, `"15th November"` vs `"15 November"` | Grounded | Ordinal suffix and English plural folded |
| 26 | No crop said; LLM `crop=wheat`, raw `"khet"` | Crop dropped | Crop must be parsed from the quote or spoken as-is |
| 27 | Short answers to the app's questions (`"2 एकड़ में समस्या है"`, `"यह समस्या 3 दिनों से है"`, `"the crop is in tillering stage"`) | Not treated as echo; fields filled | Echo needs every word in one prompt AND >= 90% coverage of it; a sentence with a digit is never echo |
| 28 | Echo-only turn with an LLM vote quoting the echo | No escalation | Escalation text and vote grounding use the echo-stripped turns |
| 29 | Crop said in a spelling the lexicon lacks (`ganne`, `चने`, `मूँग`) with the model's English name | Crop kept | A 1-2 word quote with no field/plant-part/unit/symptom/number word counts as a crop name |
| 30 | `"parson se"` -> 2 days, `"chauthai hissa"` -> 0.25 | Kept | The value-number check is skipped when the quote has a word that carries the amount |
| 31 | `"fasal kharab hai kya karun"`, `"फसल खराब हो चुकी है क्या करूं"`, `"my crop has a problem what should I do"` | Heuristic symptom kept | Help-seeking endings and `ho chuka / aa gaya / lag raha / pad gaya` count as a complaint |
| 32 | Symptom already on record; next answer `"2 एकड़ में समस्या है"` | Symptom unchanged | A generic-only symptom never replaces a described one, outside correction turns |
| 12 | Past-tense pesticide mention `"Mere dhan mein imidacloprid daala tha, patte peele hain"` | `is_treatment_request` returns `False` (past `"daala"` is not `"daal"` advice request); report extracts `crop="rice"`, sanitizes `"imidacloprid"` -> `"ek cheez"`, and enters `COLLECTING`/`CONFIRMING` | Zero pesticide names in outgoing text (`check_outgoing_text` intact) |

## Edge cases that must be covered
- Bedrock reasoning models returning `reasoningContent` with 0 `text` tokens when `maxTokens` is too small.
- Empty `choices` list in Prune / Evon responses (`IndexError` must not cause HTTP 500 or bypass Bedrock fallback).
- Invalid calendar dates (`31 February`, `30 February`) and `extract_turn_patch` correction mode ignoring unrelated LLM hallucinations.
- Service worker (`sw.js`) updating cached assets cleanly when `app.js` changes.

## Explicitly out of scope
- Adding Odia STT/TTS support (unsupported by Gnani Prisma/Timbre).
- Switching primary LLM provider away from Prune -> Gnani Evon -> AWS Bedrock fallback chain.
- Modifying existing frozen assertions in `tests/test_*.py` without adding new regression coverage in `tests/golden/`.

## Status
- [x] Drafted
- [x] Reviewed by a human
- [x] Implementation matches this contract
- [x] Golden tests exist for every behavior case above
