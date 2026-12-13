# Contract: Field radar features (block clusters, offline queue, correction diff, case receipt, green mic)

## Purpose
Four officer- and farmer-facing additions on top of the existing 6-field log. None of them
gives pesticide, dose or treatment advice; every farmer-facing string still passes
`check_outgoing_text`. Field parsing and per-report escalation stay in `extract.py` /
`escalation.py`; this contract only reads their output.

## Inputs
- `POST /api/session/reset` body gains optional `block`: one of `SYN-BLOCK-A`, `SYN-BLOCK-B`, `SYN-BLOCK-C` (synthetic only).
- Saved `FieldReport`s (`block`, `farmerRef`, `symptom`, `createdAt`, `history`).
- Voice turn PCM16 16 kHz mono (REST clip or WS turn buffer) and an optional numeric `confidence` on Gnani transcript events.
- Browser: `navigator.onLine`, `online` / `offline` events, the "Simulate bad signal" toggle, IndexedDB.

## Outputs
- `FieldReport.block: str | None` (default `None`).
- `GET /api/clusters` -> list of `OutbreakCluster {clusterId, block, symptomKey, farmerRefs, reportIds, firstAt, lastAt}`.
- `FieldValue.lowConfidence: bool` (default `False`) and `FieldValue.verifyReason: str | None`.
- `VoiceTurn.snrDb: float | None`, `VoiceTurn.sttConfidence: float | None`.
- `GET /api/receipt/{sessionId}` -> `CaseReceipt {caseNo, text, replyId, lang, escalated}`; `replyId` plays through `/api/tts`.

## Behavior cases (input -> expected output)
| # | Input | Expected output | Notes |
|---|---|---|---|
| R1 | 2 reports, different `farmerRef`, same block `SYN-BLOCK-A`, symptoms "patte peele ho rahe hain" and "yellow leaves", 10 h apart, neither escalated | 1 cluster: block A, `symptomKey="yellowing"`, both farmer refs | Mild reports still cluster |
| R2 | Same as R1 but 49 h apart | No cluster | Window 48 h (consecutive gap) |
| R3 | Same as R1 but blocks A and B | No cluster | |
| R4 | 2 reports, same `farmerRef`, same block and symptom | No cluster | Needs 2 distinct farmers |
| R5 | Reports with `block=None` or missing symptom | Never in a cluster | Old reports keep working |
| R6 | A at t0, B at t0+40 h, C at t0+80 h, all same block/symptom, 3 farmers | 1 cluster with A, B, C | Chained: each gap <= 48 h |
| R7 | Symptom keys: "पत्ते पीले" -> yellowing; "paudhe murjha gaye" -> wilting; "keede lag gaye", "tiddi dal" -> pests; "patton mein ched" -> holes; "bhure dhabbe" -> spots; "jhulsa hua" -> burn; "sad gaya" -> rot | As listed | Own keyword table; unmatched symptom keys by its case-folded text |
| R8 | `pcm16_snr_db` on a clip of loud tone over near-silence | >= 20 dB; tone over equal-level noise < 12 dB; < 10 frames -> `None` | 20 ms frames, p90/p10 RMS; 12 dB threshold is our own value |
| R9 | Voice turn with `snrDb < 12` (or `sttConfidence < 0.6`) fills `area_affected` | That field has `lowConfidence=True`, `verifyReason` names the cause | Text turns are never flagged |
| R10 | Later clean turn corrects that field | New value has `lowConfidence=False`; history keeps `old -> new` | History is append-only |
| R11 | `GET /api/receipt/{sid}` while state is not `LOGGED` | 409 | |
| R12 | Logged report, farmer `SYN-FARMER-042`, crop paddy, area 5 acre, escalated, lang `en-IN` | `caseNo="KL-042"`, text starts `Case #KL-042 · rice · 5 acre · Escalated`, `blocked=False` from guardrail, `/api/tts?replyId=...&sessionId=...` finds it | Hindi text for `hi-*` |
| R13 | `block="Mumbai"` on reset | 422 | Synthetic block ids only |
| F1 | Browser offline (or toggle on) and farmer sends a text turn or voice clip | Turn stored in IndexedDB, pill `Saved on phone · Syncs when signal returns`, farmer bubble shown | No network call |
| F2 | Signal returns (`online` event or toggle off) | Queued turns POSTed in order with their saved `requestId`; replies render; pill clears | Server dedups by `requestId` |
| F3 | Officer view with a cluster | Cluster card above the list, member reports tagged `Block cluster` | |
| F4 | Report history has `old` not null | Officer card shows `Area affected: 2 acre -> 5 acre` | |
| F5 | Field with `lowConfidence` | Officer card shows `Verify` tag with the reason | |
| F6 | State `LOGGED` | Receipt card with case line, Play audio summary, Copy for WhatsApp/SMS | Copy uses the guarded text |
| F7 | Mic idle / recording / waveform / call orb | Green only, no orange | `#C85A17` stays defined (frozen golden test) but is no longer used by voice UI |

## Edge cases that must be covered
- Clock skew: `createdAt` that does not parse is skipped, not a crash.
- Offline with no session yet: queue keeps `sessionId=null`; sync starts a session first.
- A queued turn answered with 409 (server restarted): dropped from the queue, status says so.
- IndexedDB unavailable (private mode): queue falls back to memory for this page.

## Explicitly out of scope
- Real villages, GPS or farmer identity: blocks are synthetic ids.
- Any advice in receipts or cluster cards; clusters do not change a report's own `escalation`.
- Sending SMS or WhatsApp: the app only copies or shares text.

## Amendment 1 (2026-12-13): officer dashboard package (`newfeatures/OFFICER_ONE_SHOT_PROMPT.txt`)
Adds `apps/web/officer-dashboard.css` (unchanged) and `apps/web/officer-dashboard.js` (edited), mounted at `#od-mount` above the cluster cards; the old queue sits in `details.od-raw-queue`.

| # | Input | Expected output |
|---|---|---|
| D1 | Officer view, no reports | Empty graph and feed; no seed or simulated logs; no "Simulate live farmer log" button |
| D2 | `/api/reports` + `/api/clusters` | One dot per report; outbreak hubs, badge and KPI count come from server clusters only |
| D3 | Report not flagged | Severity "Not rated" (never Medium/Low) |
| D4 | Report history with `old` | Inspector shows the latest correction `old -> new` |
| D5 | Inspector | No waveform (no audio is stored); transcript line says it is not stored |
| D6 | Trend | Real report counts per day, last 7 days |

Deviation: the frozen golden test allows one `<script>` tag, so app.js loads `/officer-dashboard.js` itself.

## Status
- [x] Drafted
- [ ] Reviewed by a human
- [ ] Implementation matches this contract
- [ ] Golden tests exist for every behavior case above
