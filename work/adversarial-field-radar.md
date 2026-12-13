# Adversarial review: field-radar (PR #7, commit 3d262a6)

Reviewer: separate test pass (did not write the implementation). No implementation file was edited.
Tests: `apps/api/tests/golden/test_golden_field_radar.py` (79 cases, expected values derived by hand from `contracts/field-radar.md`).

Full run (`cd apps\api; .venv\Scripts\python.exe -m pytest -q`): **242 passed, 2 failed, 1 xfailed** (244 + 1 xfail; 165 existing + 79 new).
The 2 failures are BLOCKER B1 and B2 below. The xfail is MINOR M3 (strict, flips to a failure once fixed).

Scope covered by reading only (no browser available): `apps/web/app.js` offline queue, `syncQueue`, `showReceipt`, `renderClusters`, `historyDiffs`.

## BLOCKER

### B1. `symptom_keys("bhure dhabbe")` returns `{"burn","spots"}`, contract R7 says `spots`
- Where: `apps/api/app/cluster.py`, burn cue `"bhur"` matches the Hindi word *bhure* (brown).
- Repro: `symptom_keys("bhure dhabbe")` -> `{'burn', 'spots'}`. Also `"brown spots"` -> `{'burn','spots'}` (cue `"brown"`).
- Effect: a spots report also joins the `burn` group, so a spots farmer and a hopper-burn farmer in one block form a false "burn" cluster, and the card label is wrong.
- Test: `test_r7_symptom_key_table[bhure dhabbe-spots]` (fails).
- Fix direction: drop `"bhur"`/`"brown"` from burn, or let the more specific spots cue win.

### B2. Farmer counter restarts at `SYN-FARMER-001` on every server start while SQLite persists
- Where: `apps/api/app/dialog.py` `_farmer_seq` starts at 0 in `DialogManager.__init__`; `store.py` keeps old rows.
- Repro: two `DialogManager` lifetimes on one db file, one report each, same block, same symptom -> both reports have `farmerRef="SYN-FARMER-001"`, `find_clusters` returns `[]` (R4 treats them as one farmer).
- Effect: after any restart (or `uvicorn --reload`) new farmers collide with old ones. Real clusters are silently missed. Case numbers also repeat (`KL-001` twice), so a receipt no longer identifies one case.
- Test: `test_distinct_farmers_keep_distinct_refs_after_a_server_restart` (fails).
- Fix direction: seed the counter from `max(farmerRef)` in the store at startup, or use a random suffix.

### B3. Offline reports with `sessionId=null` merge into one server session (app.js, read only)
- Where: `startNewReport()` (offline branch sets `sessionId = null`, never touches the queue) and `syncQueue()` / `ensureSessionForSync()` (`if (sessionId) return true; ... item.sessionId = sessionId`).
- Repro A (by reading): go offline, say two turns for report 1, tap New report (or change the block select, which calls `startNewReport()`), say two turns for report 2, go online. All four queued items have `sessionId=null`; the first sync creates one session and all four turns go into it. Two different cases become one report, later values overwrite earlier ones, and the block is whatever `elBlockSelect.value` shows at sync time, not at recording time.
- Repro B: queued null-session turns, signal returns, user taps New report before sync finishes. `sessionId` is now the new session, so `ensureSessionForSync()` returns true at once and the old turns land in the new report.
- Effect: cross-farmer data mix, wrong block on the report, and wrong cluster membership. This breaks the R1-R6 inputs at their source.
- Fix direction: give each offline report a local `reportKey` (and its block) stored on every queued item; at sync, create one session per key with that block; clear or finish the queue for an abandoned report.

## MINOR

- M1. Cluster IDs are not stable: `clusterId=f"clu-{block[-1]}-{len(out)+1}"` counts up in sorted-group order, so a new cluster in block A renames block B's `clu-B-1` to `clu-B-2` (probed). Harmless today because the UI does not key on it; breaks any future link or dismiss state.
- M2. Draft/unconfirmed reports count as cluster members. Probed: two reports with `status="readback"` in one block cluster. `/api/clusters` reads `store.list_reports(limit=500)` with no status filter. Decide whether clusters should wait for `logged`.
- M3. Precomposed nukta (U+095C ड़, U+095D ढ़, ...) is not matched by the Devanagari cues, the decomposed form (U+0921 U+093C) is. `symptom_keys("की\u095cे")` -> `{'text:कीड़े'}` while the decomposed spelling gives `pests`. Two farmers whose STT outputs differ in form will not cluster. Fix: `unicodedata.normalize("NFD", ...)` on both the text and the cues. Test: `test_r7_hindi_with_precomposed_nukta_matches` (xfail strict).
- M4. Latin cue false positives from word-start matching: `"rotation"` -> rot, `"peeling bark"` -> yellowing, `"dry"` matches any word starting `dry`. Own keyword table, low impact; note only.
- M5. A blocked receipt loses its content. If the guardrail trips, `build_receipt` returns the fixed deflection ("I can't give medicine or treatment advice...") as `text` while `caseNo` stays. The card then shows `#KL-xxx` with a deflection body, and "Copy for WhatsApp/SMS" copies that sentence. It is safe, but useless. In normal flow `sanitize_symptom` strips pesticide names before they reach the report, so this needs an old DB row or a model-written value (test `test_r12_receipt_text_with_pesticide_in_symptom_is_guarded` bypasses extraction on purpose). Also the deflection template itself contains the blocklist words "medicine"/"treatment", so `check_outgoing_text(deflection)` reports `blocked=True`; harmless because `/api/tts` swaps it for the same sentence.
- M6. `caseNo` keeps only the last 3 digits (`KL-{digits[-3:]}`): farmer 1001 and farmer 001 both get `KL-001`.
- M7. Each `GET /api/receipt/{sid}` creates a new `replyId` and stores it in `sess.replies`; nothing is evicted. Not idempotent, slow memory growth (the 80-request rate bucket limits abuse).
- M8. Cluster card text says "N farmers within 48 h of each other", but R6 chains allow 80+ h between first and last report. Wording should say "reports within 48 h of the next one" or show the span.
- M9. `syncQueue` poison-item stall: a 5xx or 429 returns `retry` and the loop stops with no attempt count, so one deterministic server error on item 1 blocks every later turn (all new turns also queue, because `mustQueue()` is true while `queuedCount > 0`). Add an attempt counter, or move past after N tries.
- M10. After a 409 drop (server restarted) the page keeps the stale `sessionId`, so every later online turn gets 409 and the status shows "offline" until the user taps New report. The drop path should reset the session.
- M11. Narrow queue races (read only): (a) `queueAll()` overwrites `queuedCount` while a `queuePut` is still writing, so `mustQueue()` can briefly be false and a new turn can overtake a queued one. (b) A turn enqueued after the last `queueAll()` of a running sync but before `queueSyncing=false` waits for the 15 s interval. (c) `seq = Date.now()*1000 + queueSeq%1000` goes backwards if the phone clock is set back. Server dedup by `requestId` covers duplicates but not order.
- M12. `showReceipt` clears `receiptShownFor` on a failed fetch but nothing retries it until the next `renderSession`. A receipt requested at the moment signal drops is not shown.
- M13. Gnani `confidence` field name is assumed (`data.get("confidence")`, 0..1). It is not in the contract's cited sources; if Gnani does not send it, R9's confidence branch never fires. The minimum over all transcript events, including interim ones, may also flag good turns. Check against a real stream capture.
- M14. Restart-safe dedup is in memory only (`completed_requests`). A clip retried after a restart gets 409 and is dropped; a clip retried on the same server re-runs STT before the dedup check (`stt_clip` transcribes first), so the cost is paid twice and `turn_final.text` may differ from the cached view.
- M15. `historyDiffs` shows any non-null `old` as a "Voice correction", including a second description of the same field, not only spoken corrections.
- M16. Reports created lazily by `process_turn` (no prior `/api/session/reset`) get `block=None`, so they never cluster. The web app always resets first, so only API callers are affected.

## Checked and fine
- R13: `Mumbai`, lowercase, `SYN-BLOCK-D`, `SYN-BLOCK-AA`, leading space, trailing newline and empty string all give 422 (`VALIDATION_ERROR`). `None` and omitted body give 200 with `block=None`.
- R11: IDLE, COLLECTING and CONFIRMING sessions give 409 `NOT_LOGGED`; unknown session gives 404.
- Bad `createdAt` is skipped (also through `/api/clusters` on saved rows); naive and offset timestamps compare as one clock; year 0001 and 9999 do not crash.
- SNR: empty, odd-length, all-zero, full-scale (+/-32767), 9 versus 10 frames behave as the contract says; a 30 s clip takes about 20 ms.
- Text turns never carry `snrDb` or `sttConfidence`, even if the caller passes them. A noisy "Yes, correct" turn flags nothing, because only changed fields are marked.
- Receipt text is built from the sanitised report, the pesticide-in-symptom turn gives a clean receipt, and the receipt `replyId` is found by `/api/tts` (503 only because no TTS key is set in tests).
- Cluster and cluster-card strings use `textContent` (no HTML injection through a symptom such as `"<img onerror>"`).
- Existing suite untouched: 165 tests still pass.

## Not checked
- No browser run: B3 and M9-M12 come from reading `app.js`, not from driving IndexedDB or the `online` event.
- Real Gnani WebSocket and real TTS were not exercised.
