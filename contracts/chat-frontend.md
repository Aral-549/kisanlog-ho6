# Contract: KisanLog Chat-First Voice & Text Frontend (`apps/web/`)

## Undefault Design Brief
1. Subject & Job: KisanLog crop-health intake PWA for farmers (mobile-first outdoor use) and agriculture officers (flagged-first review queue), centered on a chronological voice-and-text chat interface.
2. The Move: Live conversation thread as the primary spine paired with a real-time 6-field structured ledger (collapsible summary strip on mobile, side rail on desktop).
3. The Real Thing: Actual farmer voice/text message bubbles (with live partial STT streaming bubble), guarded assistant read-back bubbles with per-message TTS replay, inline outbreak alert cards, and Officer Log tab.
4. Accent Source: Paddy-leaf green (`#3ddc84`) on deep soil (`#10130e`), harvest amber (`#ffb703`) for updated fields, outbreak crimson (`#ff4d4f`) for escalation alerts.
5. Type Pair: Native `system-ui` (zero-download Devanagari/Indic/Latin legibility >= 16px) + `ui-monospace` for field keys, STT badges, and rule IDs.

## Purpose
Replace the static single-turn form appearance of `apps/web/` with a conversational chat thread and sticky voice/text composer while preserving every existing backend API contract (`/api/session/reset`, `/api/turn-text`, `/api/stt-clip`, `/api/tts`, `/api/reports`, `/api/reports/reset`, `/api/metrics`, `/ws/stt`), CSP rules (`script-src 'self'`, `style-src 'self'`), offline SW cache, and security guarantees.

## Inputs
- User interactions: Hold-to-speak or Tap-to-speak PTT mic, text chat input submit, quick reply chips (`Haan / Sahi hai`, `Nahi / Correction`, `Repeat`, `New Report`), language selector, Farmer Chat / Officer Log tab switch.
- Backend responses: `SessionView`, WebSocket messages (`ready`, `fallback`, `partial`, `turn_final`, `state`, `error`), `/api/tts` WAV audio, `/api/reports`, `/api/metrics`.

## Outputs
- Chronological chat thread (`#chat-messages`) showing farmer bubbles, live partial transcription draft bubble, assistant reply bubbles with per-reply TTS play buttons and changed-field delta tags, and inline outbreak escalation warnings.
- Live 6-field report ledger (`#fields-grid`) synced after every turn and highlighted on `changedFields`.
- Responsive layout passing at `390x844` mobile (zero horizontal overflow, >=16px body text, thumb-reachable composer) and desktop `1280+`.

## Behavior cases (input -> expected output)
| # | Input | Expected output | Notes |
|---|---|---|---|
| 1 | Page load / `New Report` | `POST /api/session/reset` clears chat thread to initial assistant greeting bubble with replay button, resets 6 field cards, forces fresh WS reconnect | Previous session bubbles do not bleed into new report |
| 2 | Farmer sends text turn (`"Mera dhan hai..."`) or quick chip | Right-aligned farmer bubble (`TEXT` badge) appends immediately; typing/thinking indicator appears; left-aligned assistant reply bubble appends with `Play` button and fields update | Works offline from mic denial fallback and disables double-submit while sending if needed |
| 3 | Farmer holds/taps PTT mic via WS stream | Live partial transcript updates inside a right-aligned draft voice bubble with mic meter; `turn_final` locks it with `STREAM`/`REST` badge; assistant reply bubble appends and auto-plays TTS | Preserves `MIN_RECORD_MS = 400`, `setPointerCapture`, `recordingSeq` abort guard, and `socket === ws` stale guard |
| 4 | Multi-turn correction (`"Nahi, paanch acre"`) | Chat appends farmer correction bubble + assistant delta-readback bubble listing `Area Affected: 5 acre`; corresponding field card highlights amber | Other unchanged fields remain untouched |
| 5 | Outbreak escalation (`escalate=true`) | Crimson outbreak alert banner + inline escalation alert card inside chat + flagged report at top of Officer Log tab | Zero pesticide names/doses rendered; all DOM text set via `textContent` (XSS-safe) |
| 6 | Mobile `390px` viewport | No horizontal scroll (`scrollWidth <= innerWidth`), sticky bottom chat composer reachable by thumb, collapsible/compact 6-field ledger accessible without hiding chat | Respects `prefers-reduced-motion` |

## Edge cases that must be covered
- Network error on `/api/turn-text` removes/updates thinking bubble cleanly without breaking future turns.
- Clicking `Play` on an older assistant bubble in the same session replays that exact `replyId` via `/api/tts?replyId=...&sessionId=...`.
- CSP compliance: zero inline `<script>` or `onclick=` attributes; zero `innerHTML` with untrusted transcript strings.
- Existing `test_golden_case10_frontend_reconnect_pointer_guard_and_sw_cache` assertions and `node --check` continue to pass.

## Explicitly out of scope
- External npm/React/CSS frameworks (vanilla HTML/CSS/JS only per `spec.md` §6.4).
- Persisting chat transcripts in `localStorage` across sessions (synthetic server state only).

## Status
- [x] Drafted
- [x] Reviewed by a human
- [x] Implementation matches this contract
- [x] Verified in headless browser (390px + desktop) and golden tests
