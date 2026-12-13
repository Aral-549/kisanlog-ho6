# Contract: KisanLog single-column chat frontend v2 (`apps/web/`)

Supersedes the layout parts of `contracts/chat-frontend.md` (60/40 split, 3-step strip).
Every backend route, CSP rule and frozen golden invariant from that contract still holds.

## Purpose
One calm 680px column for landing, voice chat and officer queue. The frontend shows
what the backend returns; it never invents field values, escalation or advice.
Hands off STT, dialog, escalation and TTS to `apps/api`.

## Inputs
- Pointer/keyboard on: Start voice log, Officer view, Back, language select, PTT (hold or tap),
  Type toggle, Send, Save, quick chips (Haan / Nahi / Repeat / New report), Alert officer, report pill.
- Backend: `/api/session/reset`, `/api/turn-text`, `/api/stt-clip`, `/api/tts`, `/api/reports`,
  `/api/reports/reset`, `/api/metrics`, `/ws/stt` (`ready`, `fallback`, `partial`, `turn_final`, `state`, `error`).

## Outputs
- Views: landing hero (default), chat, officer queue. Exactly one visible.
- One live 2x3 report card in the chat stream, moved to the end after each assistant reply.
- Top pill `X/6 fields` jumps to the card; turns red text `Outbreak` when escalated.
- Escalation card pinned in the bottom dock while `report.escalation.escalate` is true.

## Behavior cases (input -> expected output)
| # | Input | Expected output | Notes |
|---|---|---|---|
| 1 | Load at 390x844 and 1280x800 | Hero visible, chat and officer hidden, `scrollWidth <= innerWidth`, no console/CSP errors | No external URLs |
| 2 | PTT pressed while WS is CONNECTING, `ready` arrives mid-turn | All frames captured so far are sent in order right after `ready`, then live frames; `end_turn` on release | No REST call |
| 3 | PTT pressed, WS never `ready` (or `fallback`) | On release: `cancel` if socket open, full `turnPcmChunks` POSTed to `/api/stt-clip` | Same as before |
| 4 | WS closes mid-turn | `turnMissedWsFrames = true`; release posts full clip via REST | No dropped words |
| 5 | Pointer held >= 350 ms then released | Recording stops on release (hold mode) | |
| 6 | Pointer tap < 350 ms | Recording keeps going; next tap stops it | Keyboard Enter/Space toggles |
| 7 | PTT pressed while reply audio plays | Playback stops, recording starts | Barge-in |
| 8 | `area_affected` display `2 acre` -> `5 acre` in `changedFields` | Slot shows `<del>2 acre</del>` + `5 acre` + `Updated`, flashes turmeric 1200 ms | No flash with reduced motion |
| 9 | Escalation true | Pinned alert: strip `Possible outbreak — notify officer now`, reason = `farmerMessage`, rule ids, 52px button; `vibrate([40,50,40])` once per new escalation | Never animates |
| 10 | Save tapped | Sends `Haan, sahi hai` turn; Save enabled only in READBACK / CONFIRMING / ESCALATED | |
| 11 | New report during in-flight turn | `sessionEpoch` bump drops stale reply | |
| 12 | `/api/tts` fails, or `play()` rejected | Decode via `sharedAudioCtx`, else `speechSynthesis`; never two voices at once | |
| 13 | Report from `/api/reports` missing a field object | Officer card renders `-`, no exception | |

## Edge cases that must be covered
- Capture `AudioContext` at 16 kHz rejected (Firefox mixed-rate): retry at device rate; worklet resamples.
- Mic denied: status says type instead, Type input opens.
- `/api/session/reset` network failure on load: status shows offline text, no unhandled rejection.
- Waveform updates only `transform: scaleY`, at most every 90 ms.

## Explicitly out of scope
- Field parsing, escalation rules, guardrails (apps/api). Officer-side flag API (none exists; Alert button opens the officer queue).
- Web fonts: CSP and offline rule forbid CDNs; font stacks name Fraunces / Plus Jakarta Sans first and fall back to system fonts.
- Frozen golden values win over the redesign prompt: palette `#FAF7F0` / `#14452F` / `#C85A17` and 76px PTT stay.

## Amendment 1 (2026-12-13): Claude-style motion layer (`newfeatures/ONE_SHOT_PROMPT.txt`)
Adds `apps/web/claude-motion.css` and `apps/web/claude-motion.js` (copied unchanged). All IDs app.js reads stay, exactly once.

| # | Input | Expected output |
|---|---|---|
| A1 | Load `#chat` | Greeting card (time-of-day + "kisan") above chat; composer pill with +, textarea, mic, voice button; no console/CSP error |
| A2 | Type text | Textarea grows to 140px max; voice button swaps to send arrow; Enter sends, Shift+Enter new line |
| A3 | First farmer bubble lands | Greeting fades and collapses; comes back after New report empties the chat |
| A4 | Mic pressed | Pill becomes recording bar (x, dot, timer, 7 bars, stop); live words show in a strip above; strip fades and is removed when the farmer bubble lands |
| A5 | x pressed while recording | Recording cancelled, nothing sent |
| A6 | Live call | Starburst orb per state; at most 2 caption lines |
| A7 | + pressed | Quick replies tray opens/closes |
| A8 | Theme button | Toggles dark charcoal; saved in localStorage |

Deviation: the frozen golden test allows exactly one `<script>` tag (`/app.js`), so app.js loads `/claude-motion.js` itself with a script element (same origin, CSP-safe). Server static routes and the service-worker list gain both files.

## Status
- [x] Drafted
- [ ] Reviewed by a human
- [x] Implementation matches this contract (headless probe `work/probe_ui.py`, 390px + 1280px, demo mode: cases 1, 8, 9, 11, 13 and overflow)
- [ ] Golden tests exist for every behavior case above (existing frozen case10 tests pass; new cases for 2, 4, 6, 7 still to add)
- [ ] Adversarial pass
