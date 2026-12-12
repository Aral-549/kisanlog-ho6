# Contract: KisanLog Field Notebook Landing + AI Chat Frontend (`apps/web/`)

## Undefault / Field Notebook Design Brief
1. Subject & Job: KisanLog outdoor crop-health intake PWA for Indian farmers (bright sunlight, low-end Android phones) and agriculture officers (projector-ready triage queue).
2. The Move: Warm Field Notebook / Krishi Journal (`#FAF7F0` paper base, `#14452F` canopy green, `#C85A17` terracotta recording, `#FEF3C7`/`#92400E` turmeric correction flash, `#FEF2F2`/`#B91C1C` escalation alerts) combining a 3-section hero (with CSS Before->After preview card) and a live 60/40 AI chat + 6-field report split.
3. The Real Thing: Real conversational turns (right-aligned `#14452F` farmer bubbles with duration tag, left-aligned `#FFFFFF` read-back cards with 44x44px Replay button), live 5-bar `AnalyserNode` waveform + `Wind Filter ON` badge, and real-time strikethrough correction flash (`2 acre` -> `5 acre`).
4. Accent Source: Canopy leaf green (`#14452F`) paired with terracotta clay (`#C85A17`), turmeric (`#92400E`), and alert crimson (`#B91C1C`) on warm unbleached paper (`#FAF7F0`).
5. Type Pair: Editorial serif display (`Georgia, 'Times New Roman', serif`) + clean Devanagari/Latin body (`system-ui, 'Noto Sans Devanagari', sans-serif`) + tabular numeric mono (`ui-monospace`, `tabular-nums`) — zero external font CDNs to satisfy strict `default-src 'self'` CSP.

## Purpose
Deliver the Field Notebook landing + AI chat + mobile thumb-dock frontend overhaul in `apps/web/` while preserving every backend API route, strict CSP (`script-src 'self'`, zero emojis per global rule 0), XSS-safe `textContent` rendering, and existing golden test invariants.

## Inputs
- User interactions: Hero `Start Voice Log` CTA, `Officer Dashboard` navigation, language toggle/select, Hold/Tap PTT (`76x76px` circular thumb dock with `touch-action: none` and `setPointerCapture`), 5-bar `AnalyserNode` audio meter, Type/Save Log flanking buttons, quick reply chips, `Alert Agriculture Officer Now` button, mobile `X/6 filled` report drawer toggle.
- Backend responses: `/api/session/reset`, `/api/turn-text`, `/api/stt-clip`, `/api/tts`, `/api/reports`, `/api/reports/reset`, `/api/metrics`, `/ws/stt`.

## Outputs
- 3-section Landing/Hero (56px top bar, editorial headline + Hindi subtitle + Before->After CSS preview card, 3-step strip).
- Desktop `>= 860px` / `>= 1024px`: 60/40 split with live AI chat + PTT dock on left and sticky 6-field report ledger + escalation alert on right.
- Mobile `360-480px`: sticky 52px sub-header with `X/6 filled` expandable report drawer, fixed bottom thumb dock with centered `76x76px` PTT mic + CSS pulse rings + 5-bar waveform + `Wind Filter ON` badge flanked by `Type` and `Save Log`.
- Persistent Web Audio (`AudioContext` / `decodeAudioData`) mobile TTS playback fallback alongside `new Audio()` and `speechSynthesis`, plus `turnMissedWsFrames` opening-speech protection and `sessionEpoch` isolation.

## Behavior cases (input -> expected output)
| # | Input | Expected output | Notes |
|---|---|---|---|
| 1 | Initial load at `1280x800` and `390x844` | Hero + Before->After preview + 3-step strip + live chat workspace render with `scrollWidth <= innerWidth`, zero JS/CSP errors, zero emojis | `Start Voice Log` scrolls/focuses live chat |
| 2 | Farmer speaks immediately while `wsReady === false` and WS becomes ready mid-turn | `turnMissedWsFrames` flags opening frames were missed; `stopRecording` cancels incomplete WS stream and posts full `turnPcmChunks` via `/api/stt-clip` | Zero clipped opening words |
| 3 | Voice correction updates `area_affected` (`2 acre` -> `5 acre`) | Field card flashes `#FEF3C7` and briefly displays `<del>2 acre</del> -> 5 acre` + `Updated` pill; assistant bubble lists delta | Flash respects `prefers-reduced-motion` |
| 4 | Outbreak escalation triggers | Full-width `#FEF2F2` card with `3px solid #B91C1C` border, solid `#B91C1C` header (`OUTBREAK ESCALATION · PRIORITY`), and 52px `Alert Agriculture Officer Now` CTA | Triggers subtle `navigator.vibrate` haptic if supported |
| 5 | `New Report` clicked while a previous `/api/turn-text` is in flight | `sessionEpoch` increments; stale response is discarded cleanly without corrupting new chat | Preserves `connectSttSocket(true)` and `suppressInitialGreeting` |

## Edge cases that must be covered
- Mobile autoplay policy blocking `new Audio().play()`: unlocked `AudioContext` `decodeAudioData` plays `/api/tts` WAV bytes before falling back to `speechSynthesis`.
- Strict CSP (`default-src 'self'`, `script-src 'self'`): zero external Google Font requests, zero inline scripts/handlers, zero unsafe `innerHTML`.
- All existing invariants in `test_golden_case10_frontend_reconnect_pointer_guard_and_sw_cache` and `test_golden_case10_chat_ui_contract_csp_and_xss_safety`.

## Status
- [x] Drafted
- [x] Reviewed by a human
- [x] Implementation matches this contract
- [x] Verified in headless browser (390px + 1280px) and golden tests
