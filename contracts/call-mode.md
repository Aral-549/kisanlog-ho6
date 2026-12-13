# Contract: Hands-free Live Call mode (`apps/web/`)

## Purpose
A calm full-screen voice call on top of the existing chat. The farmer just talks; the app
detects the end of each sentence, sends it, speaks the reply, and listens again.
Push-to-talk stays the default. Field parsing, escalation, guardrails and TTS stay in `apps/api`.

## Design decision: no new `/ws/call`
The outside plan proposed a `/ws/call` socket bridging Gnani streaming STT and a Gnani TTS
WebSocket. Not taken, because:
1. Vercel (current host) has no WebSockets; `/ws/stt` already falls back to REST there.
2. Gnani streaming STT timed out from this laptop on 2026-12-12 (`fallback`, `TimeoutError`).
3. The TTS WebSocket URL and the `x-min-speech-ms` / `x-vad-threshold` headers are not in any
   source read for this project, so they would be guesses.
Instead the browser does turn detection (energy VAD) and reuses `POST /api/stt-clip` and
`GET /api/tts`, which work locally and on Vercel. Half-duplex: the mic is ignored while
the app thinks or speaks, so it never hears itself.

## Inputs
- Entry: `Live call` chip in the chat dock. Controls: orb tap, Mute, End call, Report, `x/6 fields` pill, `Use PTT`.
- Mic frames from `audio-worklet.js` (512 samples at 16 kHz = 32 ms, with RMS).
- Backend: `/api/stt-clip` (`turn_final`, `state`), `/api/tts`.

## Outputs
- View `#call`: top bar (dot + `mm:ss` timer, fields pill, Use PTT), 128px orb, state label,
  delta pill / outbreak bar, caption (current turn only), dock (Mute 52px, End 64px red, Report 52px).
- Slide-up report sheet with the same 6 fields; backdrop tap or Report button closes it.
- Every turn is also appended to the normal chat log, so ending the call loses nothing.

## VAD rules (own values, tune on device)
- Frame RMS vs threshold `max(0.015, noiseFloor * 3)`; noise floor = slow EMA of quiet frames.
- Speech starts after 3 loud frames in a row (~96 ms); 10 frames (~320 ms) of pre-roll are kept.
- Turn ends after 22 quiet frames (~700 ms) once at least 400 ms of speech was heard; hard cap 28 s.

## Behavior cases (input -> expected output)
| # | Input | Expected output |
|---|---|---|
| 1 | Tap `Live call` | Mic opens once, view `#call`, orb `listening`, timer runs from 00:00 |
| 2 | Speak 2 s, then 0.7 s silence | Orb `thinking`, clip POSTed once to `/api/stt-clip`, caption shows farmer text |
| 3 | Reply arrives | Report updates, caption shows reply, orb `speaking`, TTS plays; after it ends orb `listening` |
| 4 | Room noise only, no speech | No clip is sent |
| 5 | Mic frames while `thinking` or `speaking` | Ignored (no self-hearing) |
| 6 | Tap orb while `speaking` | Playback stops, orb `listening` |
| 7 | Mute | Frames ignored, orb `muted`; unmute resumes listening |
| 8 | Field changed with an old value | Delta pill `Area: 2 acre -> 5 acre` for 3 s |
| 9 | Escalation true | Steady crimson bar, never auto-dismissed, replaces delta pill |
| 10 | End call / Use PTT / back / app hidden | Mic tracks stopped, playback stopped, view `#chat` with the turns in the log |
| 11 | `/api/stt-clip` fails or empty text | Caption says so, orb back to `listening` |
| 12 | Mic denied | Call does not open; chat status shows the mic error |

## Explicitly out of scope
- Full-duplex barge-in by voice, server-side VAD, Gnani streaming TTS, LiveKit.

## Status
- [x] Drafted
- [ ] Reviewed by a human
- [x] Implementation matches this contract (headless probe `work/probe_call.py` with a real Hindi speech file as fake mic: cases 1, 2, 3, 4, 7, 10 seen; sheet opens and closes)
- [ ] Golden tests exist for every behavior case above
- [ ] Adversarial pass
