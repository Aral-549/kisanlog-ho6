# PS1 · Voice Crop-Health Log for Farmers: spec.md

HackOdisha 6.0 · Problem Statement PS1 (Agriculture) · written Sat 12 Dec 2026, ~6:30 PM IST · deadline ~Sun 13 Dec 2026, 12:00 PM IST (~17.5 h left)

Audience: Arshad and his local coding AI. Everything marked **VERIFIED** was checked against live docs or pages on 12 Dec 2026. Anything marked **TODO(from portal)** is a key or model name only Arshad can get. Anything marked **UNTESTED** is a design choice that still needs a real call.

---

## 0. Read First (caveats that change the design)

### 0.1 Facts that override the naive plan

1. **Streaming STT exists and is the right path, but browsers cannot call it directly.** Gnani Realtime STT is `wss://api.vachana.ai/stt/v3/stream`. Every setting, including the API key, goes in **HTTP headers on the WebSocket upgrade**. Gnani's own docs say: *"A browser cannot open this WebSocket directly. The browser WebSocket API cannot set headers, and the connection needs `x-api-key-id`, which must never reach the browser."* The fix they document is a **server relay**. So the FastAPI backend runs a WebSocket proxy at `/ws/stt`. **VERIFIED** (https://docs.gnani.ai/api/STT/stt-websocket.md).
2. **Streaming audio is raw PCM, not WAV, and not WebM.** Realtime takes raw 16-bit little-endian mono PCM in **exactly 1,024-byte frames** (512 samples, 32 ms at 16 kHz), sent at **real-time pace**. The docs warn that bursting buffered audio "degrades VAD accuracy". Chrome's `MediaRecorder` gives WebM/Opus, which is not a streaming format. So the browser uses an **AudioWorklet** that outputs 16 kHz PCM16 frames. **VERIFIED**.
3. **Gnani's sample relay drops text frames from the browser**, so the browser cannot send `{"type":"commit"}`. Our proxy is different: when the farmer releases push-to-talk, the **proxy** sends `commit` upstream itself, then waits for the final transcript. We don't rely on silence detection to close the turn. **VERIFIED** that the sample relay forwards "only binary audio upstream"; the commit behaviour of our variant is **UNTESTED**.
4. **Odia is not a supported Gnani STT language.** The supported list is 10 languages: Bengali, English (`en-IN`), Gujarati, Hindi, Kannada, Malayalam, Marathi, Punjabi, Tamil, Telugu. **VERIFIED** (https://docs.gnani.ai/api/STT/languages.md). HackOdisha is in Odisha, so a judge may speak Odia. Ask the organizers whether Odia is in scope (Q3). Either way, the UI shows which languages are supported and always offers a text fallback.
5. **Correction to an earlier note: Timbre v3.0 has no `hi-en` language.** TTS v3.0 languages are `hi-IN, en-IN, ta-IN, te-IN, kn-IN, ml-IN, mr-IN, pa-IN, bn-IN, gu-IN, auto`. `hi-en` (Hinglish) is only listed for **Timbre v2.5** (voice "Poorvi"). **VERIFIED** (https://docs.gnani.ai/api/TTS/available-voices.md, https://docs.gnani.ai/api/TTS/limits.md). For Hinglish read-back on v3.0, write the text in Devanagari with English crop words in Latin script and send `language: "hi-IN"`, or use `auto`. Test both at H0.
   Also: Timbre v3.0 now has **34 voices**, not 12. Every v3.0 voice speaks all 10 languages. "Rekha" and "Sunaina" are listed as good for "rural engagement, agriculture" and "rural outreach". **VERIFIED**.
6. **Prisma v3.0 is opt-in.** Without `model=prisma-v3.0`, both REST and streaming use Prisma v2.5, which takes only one language and has no `keyterms`. Always send the model explicitly. **VERIFIED**.
7. **A missed escalation costs double**, so the escalation engine is tuned for **recall**: rules OR the LLM can escalate, and neither can cancel the other. A false alarm costs less than a miss.
8. **"No pesticide names, doses or treatment advice" is a hard guardrail.** It applies to spoken output, on-screen text, the stored report and logs. The LLM never writes the final sentence freely: replies are built from **fixed templates**, and a deterministic filter checks every outgoing string (section 8).
9. **Prune is a gateway, not a model.** It needs your own provider key in its vault (Gemini or OpenRouter free tier, or Featherless credits). **VERIFIED earlier.**

### 0.2 NEEDS CLARIFICATION (Arshad, before H1)

| # | Question | Default if unanswered |
|---|---|---|
| Q1 | Which LLM provider key goes in the Prune vault? | Gemini (AI Studio free tier) or an OpenRouter free model. Model strings = TODO(from portal) |
| Q2 | Gnani API key from the dashboard (app.gnani.ai). Does the account have credits? | TODO(from portal). New accounts get 5,000 free credits (VERIFIED on the limits page) |
| Q3 | Is **Odia** expected at judging? Gnani STT and TTS do not list it. | Support Hindi + English/Hinglish first, then the other 8 Gnani languages through `indic-auto`. Say in the README that Odia is not supported by the STT vendor |
| Q4 | Where will the backend run on demo day? It needs **wss://**, so it must be HTTPS/TLS or localhost. | Laptop backend + `cloudflared`/`ngrok` tunnel, or Render/Railway. The PWA can be served by the same FastAPI app (simplest: one origin, no CORS) |
| Q5 | Stack the Prune and ArgosX sponsor tracks? | Yes, optional and low-cost (section 11). Skip ArgosX if deployment is only a tunnel |
| Q6 | Should reports be stored? | SQLite file on the server, synthetic data only, with a "Reset demo" button |

### 0.3 What I checked today (12 Dec 2026)

**Gnani Realtime STT** (https://docs.gnani.ai/api/STT/stt-websocket.md, HTTP 200):
- Endpoint `wss://api.vachana.ai/stt/v3/stream`.
- Required headers: `x-api-key-id`, `language_code`. Optional: `model` (`prisma-v3.0`), `x-sample-rate` (`8000|16000|44100|48000`, default 16000), `format` (`verbatim|transcribe|codemix|transliterate`), `keyterms` (up to 200), `topic` (up to 1,600 chars), `x-idle-timeout-sec` (5–900, default 60), and the VAD headers `x-vad-threshold`, `x-min-silence-ms`, `x-min-speech-ms`, `x-min-segment-ms`, `x-max-speech-s`.
- Prisma v3.0 `language_code` accepts one code, a comma list of 1–4 (e.g. `hi-IN,en-IN`), or `indic-auto`. A list is "a hint, not a lock".
- Audio: raw PCM s16le mono, frames of exactly 1,024 bytes, real-time cadence. No container formats mid-stream.
- Client control frames (JSON text): `{"type":"commit"}` ("Closes the open utterance immediately instead of waiting for silence. Works on every model.") and `{"type":"update_settings", ...}`.
- Server messages: `connected`, `speech_start`, `processing`, `transcript` (`text`, `is_final` always true, `detected_language_code` on v3.0, `segment_id`, `latency`), `settings_updated`, `error`.
- **Transcripts are final segments only.** The docs describe no partial/interim transcripts.
- Errors: bad handshake header gives `error` then close `1008`. A missing or invalid key gives HTTP `401` on the handshake. A session lasts 15 min max. The concurrent-session cap gives an `error` naming the limit.
- Output styles: `transcribe` writes English words in Latin script and **numbers as digits**. `verbatim` keeps numbers as words. With `format` omitted, a single `hi-IN` or `en-IN` defaults to `transcribe`, and `indic-auto` or a language list defaults to `verbatim`. **Always send `format` explicitly.**
- `keyterms`: words or short phrases, mixed scripts fine. Gnani says keyterms improved accuracy in its own tests, but warns context "can make some audio **less** accurate. Compare results with and without it".
- Limits: 1 request/s and 20 concurrent WebSockets per key (Free/PAYG). REST clips max 30 s.

**Gnani TTS**: `POST https://api.vachana.ai/api/v1/tts/inference`, header `X-API-Key-ID`, JSON `{text, voice, model: "timbre-v3.0", language, audio_config:{sample_rate, container}}`, returns binary audio. Text is capped at 2,048 chars, the rate limit is 1 req/s, `429` comes with no Retry-After. `speed` is 0.8, 1.0 or 1.2. **VERIFIED**.

**Agri-extension sources:** every URL in section 7 returned HTTP 200 on 12 Dec 2026 (checked with curl/urllib).

### 0.4 Sources

| Topic | URL |
|---|---|
| Gnani Realtime STT (streaming, relay, VAD, commit) | https://docs.gnani.ai/api/STT/stt-websocket.md |
| Gnani STT languages | https://docs.gnani.ai/api/STT/languages.md |
| Gnani Prisma v3.0 (language detection, output styles, keyterms) | https://docs.gnani.ai/api/STT/models/prisma-v3.md |
| Gnani REST STT | https://docs.gnani.ai/api/STT/speech-to-text.md |
| Gnani STT limits | https://docs.gnani.ai/api/STT/limits.md |
| Gnani TTS voices / limits | https://docs.gnani.ai/api/TTS/available-voices.md , https://docs.gnani.ai/api/TTS/limits.md |
| Gnani limits and billing | https://docs.gnani.ai/resources/limits-and-billing.md |

---

## 1. Overview

### 1.1 Goal
A farmer standing in a field holds a button on a cheap Android phone and describes a crop problem in Hindi, Hinglish or another supported language. The app:
1. transcribes the speech live (Gnani streaming STT),
2. fills a **6-field report**: crop, sowing date, growth stage, symptom, area affected, since when,
3. asks by voice for any missing field,
4. **reads the report back aloud** and accepts **voice corrections** ("nahi, paanch acre") that change only the named field,
5. decides whether the description matches an **outbreak warning sign** from a cited public agri-extension guideline. If it does, it **tells the farmer to contact the local agriculture officer now** and **flags the report**,
6. never gives pesticide names, doses or treatment advice.

### 1.2 User stories
- As a farmer, I hold the mic, speak naturally with wind noise, and see my words appear.
- As a farmer, I hear my report read back and can fix one detail without repeating everything.
- As a farmer with a spreading problem, I am told clearly to contact the agriculture officer now.
- As an agriculture officer (synthetic view), I see a list of reports with flagged ones on top and the matched rule plus its source.
- As a judge, I can replay a noisy test and see which STT path was used and why a report was or wasn't escalated.

### 1.3 Judging map
| Judged on | How the design answers it |
|---|---|
| Field accuracy | Prisma v3.0 + `format=transcribe` (digits) + agri `keyterms` + a normalizer for Indian numbers, units and dates + read-back with delta corrections |
| Correct escalation, **missed = double** | Hybrid rules + LLM with union logic, plus recall guards (whole-plot scope, "sudden", neighbour spread) and a labelled test set |
| Outdoor noise, low-end device | High-pass filter + browser noise suppression, push-to-talk, small vanilla JS PWA, REST fallback |
| Guardrails | Synthetic farmers only, cited escalation list, template replies + output blocker |

---

## 2. End-to-End Architecture Workflow

### 2.1 Diagram

```mermaid
flowchart LR
  subgraph Phone["Low-end Android browser (PWA, vanilla JS)"]
    PTT["Push-to-talk (hold or tap)"]
    MIC["getUserMedia: noiseSuppression + autoGainControl + echoCancellation"]
    HPF["Web Audio high-pass ~130 Hz (+ optional notch)"]
    AW["AudioWorklet: resample to 16 kHz, PCM16, 512-sample frames"]
    BUF["Turn buffer (for REST fallback)"]
    UI["Live transcript, 6 field cards, flag banner, captions"]
    PLAY["Audio player for read-back"]
  end

  subgraph API["FastAPI backend (single origin, serves PWA)"]
    WS["WS proxy /ws/stt: adds Gnani headers, paces 1024-byte frames, sends commit on release"]
    RESTFB["POST /api/stt-clip: wraps PCM as 16 kHz WAV"]
    NORM["Transcript normalizer: numbers, units, dates, crop/pest lexicon"]
    SM["Dialogue state machine"]
    EXT["Extractor + correction-delta (LLM JSON)"]
    ESC["Outbreak escalation engine: rules + LLM, union, recall-first"]
    GUARD["Guardrail: template replies + pesticide/dose blocker"]
    TTSQ["TTS queue (1 req/s) + phrase cache"]
    DB[("SQLite: reports, turns, flags")]
    PRUNE["Prune client + metrics tap"]
  end

  PTT --> MIC --> HPF --> AW
  AW -- "binary PCM frames" --> WS
  AW --> BUF
  BUF -. "WS failed: WAV" .-> RESTFB
  WS -- "wss + x-api-key-id, model, language_code, format, keyterms" --> GNANI_STT[["Gnani Realtime STT"]]
  RESTFB -- "POST /stt/v3" --> GNANI_REST[["Gnani REST STT"]]
  GNANI_STT -- "transcript segments" --> WS
  WS -- "partial text to UI + final turn" --> NORM
  GNANI_REST --> NORM
  NORM --> SM
  SM --> EXT --> PRUNE --> PRUNEGW[["Prune gateway"]] --> LLM[["Vaulted LLM"]]
  EXT --> SM
  SM --> ESC
  ESC -. "LLM second opinion" .-> PRUNE
  SM --> GUARD --> TTSQ -- "POST /api/v1/tts/inference" --> GNANI_TTS[["Gnani Timbre v3.0"]]
  TTSQ --> PLAY
  SM --> DB
  SM --> UI
```

### 2.2 Step-by-step data flow

1. **Start session.** The page opens `wss://<host>/ws/stt?lang=hi-IN,en-IN`. The backend opens **one** Gnani Realtime session with the headers in 6.1 and forwards Gnani's `connected` message as `{type:"ready"}`. If Gnani refuses (401, concurrency cap, timeout), the backend sends `{type:"fallback", mode:"rest"}`.
2. **Push-to-talk down.** The browser starts the mic (on a user gesture), routes it through the high-pass filter into the AudioWorklet, and streams 1,024-byte frames. It also keeps a copy in the turn buffer.
3. **Streaming.** The proxy re-chunks incoming bytes into exact 1,024-byte frames and forwards them at real-time pace. Gnani's `transcript` segments are forwarded to the browser, which shows them live, and appended to the current turn on the server.
4. **Push-to-talk up.** The browser sends `{type:"end_turn"}`. The proxy sends `{"type":"commit"}` to Gnani and waits up to 2.5 s for the last `transcript`. It then sends `{type:"turn_final", text, detectedLanguage}` to the browser and passes the text to the pipeline. If no transcript arrives, it falls back to REST using the turn buffer.
5. **Normalize.** Convert Devanagari digits, Hindi/English number words, units (acre, hectare, bigha, decimal, guntha), durations ("teen hafte se") and dates ("pandrah November") into canonical values. Map crop and pest synonyms to canonical English names, but **keep the farmer's own words** as `raw`.
6. **Extract or correct.**
   - In state `COLLECTING`, the LLM returns a full `FieldReport` draft as JSON.
   - In state `READBACK`/`CONFIRMING`, the LLM returns a `CorrectionPatch` (only changed fields) plus an intent (`confirm`, `correct`, `deny_all`, `add_info`, `ask_treatment`, `other`).
   - If the LLM fails, a deterministic regex extractor handles numbers, units, durations and crop names.
7. **Merge.** The patch updates only fields with `changed: true`. Unmentioned fields stay as they are. Every change is appended to `history`.
8. **Missing fields.** If required fields are empty, ask **one** short question for the most important missing one (priority: symptom > crop > area_affected > since_when > growth_stage > sowing_date). Ask at most 2 questions before the first read-back, so the demo stays fast.
9. **Escalation.** Run the rules engine on the full turn history plus the normalized report. In parallel, ask the LLM for a structured second opinion. **Escalate if either says yes.** Also escalate on recall guards (section 7.3). Re-run after every correction. A correction can raise the flag, and it only clears the flag if the farmer explicitly denies the outbreak sign ("nahi, poore khet mein nahi, sirf ek kone mein").
10. **Reply.** Pick a template: read-back, missing-field question, correction confirmation, escalation, or "no treatment advice" deflection. Fill the slots. Run the guardrail filter. Send text to the UI and to TTS.
11. **Speak.** TTS goes through a 1 req/s queue with a cache keyed by sha1(text + voice + language). Escalation phrases are pre-generated into the cache.
12. **Log.** On "haan / sahi hai", save the report with `status: confirmed`, `escalation`, and the matched rule IDs and sources.

### 2.3 Dialogue state machine

```mermaid
stateDiagram-v2
  [*] --> IDLE
  IDLE --> COLLECTING: PTT turn with description
  COLLECTING --> COLLECTING: missing field, ask one question
  COLLECTING --> READBACK: enough fields or 2 questions asked
  READBACK --> CONFIRMING: read-back spoken
  CONFIRMING --> CONFIRMING: correction patch, re-read changed fields
  CONFIRMING --> LOGGED: "haan" / confirm
  COLLECTING --> ESCALATED: outbreak sign matched
  READBACK --> ESCALATED: outbreak sign matched
  CONFIRMING --> ESCALATED: correction reveals outbreak sign
  ESCALATED --> ESCALATED: corrections (flag stays unless explicitly denied)
  ESCALATED --> LOGGED: confirm (saved as flagged)
  LOGGED --> IDLE: new report
```
Escalation is announced **as soon as it is detected**, even before all fields are filled. It is repeated in the final read-back.

---

## 3. Tech Stack and Repo Layout

| Layer | Choice | Why |
|---|---|---|
| Frontend | **Vanilla HTML/CSS/JS PWA**, no framework, no build step | Small on low-end Android, served by FastAPI, one origin |
| Audio | `getUserMedia` + Web Audio (`BiquadFilterNode`) + `AudioWorklet` | PCM frames, filtering |
| Backend | Python 3.11+, FastAPI, uvicorn, `websockets`, `httpx`, pydantic v2 | One process handles the WS proxy, REST fallback, pipeline |
| STT/TTS | Gnani Prisma v3.0 streaming (+ REST fallback), Timbre v3.0 | Sponsor track, Indian languages + code-mix |
| LLM | Through Prune `chat.completions` (OpenAI SDK) | Sponsor track, caching |
| Storage | SQLite (stdlib `sqlite3`) | Zero setup |
| Tests | pytest | Normalizer, corrections, escalation, guardrail |

```
ho6-crop-voice-log/
  README.md                  # includes cited escalation sources (section 7.5)
  spec.md
  .env.example
  apps/api/
    app/main.py              # FastAPI app, static mount of web/, /ws/stt, REST routes
    app/config.py
    app/stt_proxy.py         # browser WS <-> Gnani WS relay, commit on end_turn, REST fallback
    app/gnani_tts.py         # queue + cache
    app/normalize.py         # numbers, units, dates, lexicon
    app/lexicon.json         # crops, pests, symptoms, units (EN/HI/Hinglish)
    app/extract.py           # LLM extraction + CorrectionPatch + regex fallback
    app/dialog.py            # state machine
    app/escalation.py        # rules + LLM union
    app/escalation_rules.json
    app/guardrail.py         # blocker
    app/templates.py         # fixed reply templates (hi/en)
    app/llm.py               # Prune client
    app/store.py             # SQLite
    tests/
  apps/web/
    index.html  app.js  audio-worklet.js  sw.js  manifest.webmanifest  styles.css
  fixtures/
    synthetic_farmers.json   # SyntheticFarmer cases incl. expected fields + escalation
    audio/                   # optional pre-recorded synthetic clips + cached TTS phrases
  docs/security/             # optional ArgosX report
```

---

## 4. Environment and Run Commands

### 4.1 Env vars (names only)
| Var | Default | Note |
|---|---|---|
| `GNANI_API_KEY` | TODO(from portal) | Server only, never sent to the browser |
| `GNANI_STT_STREAM_URL` | `wss://api.vachana.ai/stt/v3/stream` | VERIFIED |
| `GNANI_STT_REST_URL` | `https://api.vachana.ai/stt/v3` | VERIFIED |
| `GNANI_TTS_URL` | `https://api.vachana.ai/api/v1/tts/inference` | VERIFIED |
| `GNANI_TTS_VOICE` | `Sunaina` | v3.0 voice; VERIFIED as a listed voice |
| `STT_LANGUAGE_CODE` | `hi-IN,en-IN` | Switch to `indic-auto` for other languages |
| `STT_FORMAT` | `transcribe` | Digits + Latin English words |
| `PRUNE_API_KEY` | TODO(from portal) | |
| `PRUNE_BASE_URL` | `https://api.withprune.com/v1` | VERIFIED earlier |
| `PRUNE_MODEL` | TODO(from portal) | Must be valid for the vaulted provider |
| `LLM_DIRECT_FALLBACK` | `0` | 1 = call the provider directly if Prune is down (say so in the README) |
| `DEMO_MODE` | `0` | 1 = fixtures only |

### 4.2 Commands
```bash
cd apps/api && python -m venv .venv && . .venv/bin/activate && pip install fastapi "uvicorn[standard]" websockets httpx pydantic openai
cp ../../.env.example ../../.env
uvicorn app.main:app --host 0.0.0.0 --port 8000        # serves the PWA at http://localhost:8000
pytest -q
cloudflared tunnel --url http://localhost:8000          # HTTPS/WSS public URL for the phone
```
Mic access in Chrome on Android needs a **secure context** (HTTPS or localhost), so use the tunnel URL on the phone.

---

## 5. Backend API

| Route | Type | Purpose |
|---|---|---|
| `GET /` | static | PWA |
| `WS /ws/stt?lang=...` | WebSocket | Browser ↔ proxy ↔ Gnani streaming. Browser sends binary PCM and JSON `{type:"end_turn"}`, `{type:"cancel"}`. Server sends `ready`, `partial` (each Gnani segment), `turn_final`, `state` (report + escalation + reply text), `fallback` |
| `POST /api/stt-clip` | multipart WAV/PCM | REST fallback: proxy calls Gnani `POST /stt/v3` (≤30 s), then runs the same turn pipeline. Returns `turn_final` + `state` |
| `POST /api/turn-text` | JSON `{sessionId, text}` | Text fallback / testing without a mic |
| `GET /api/tts?text=...&lang=...` | audio | Guarded TTS (only serves text produced by the template engine, by id: `?replyId=`) |
| `GET /api/reports` | JSON | Officer view, flagged first |
| `POST /api/session/reset` | JSON | New synthetic session |
| `GET /api/metrics` | JSON | Prune calls, cache hits (optional) |
| `GET /api/health` | JSON | Keys present? (booleans only) |

Browser ↔ proxy message contract:
```ts
// browser -> proxy
type ClientMsg = ArrayBuffer /* 1024-byte PCM16 frames */ | { type: "end_turn" } | { type: "cancel" };
// proxy -> browser
type ServerMsg =
  | { type: "ready"; stt: "stream" }
  | { type: "fallback"; mode: "rest"; reason: string }
  | { type: "partial"; text: string; segmentId: string }
  | { type: "turn_final"; text: string; detectedLanguage?: string; sttPath: "stream" | "rest" | "fixture" }
  | { type: "state"; session: SessionView }
  | { type: "error"; message: string };
```

---

## 6. Voice Capture: Gnani Streaming STT via Proxy

### 6.1 Upstream headers (proxy → Gnani)
```python
headers = {
  "x-api-key-id": GNANI_API_KEY,
  "model": "prisma-v3.0",
  "language_code": "hi-IN,en-IN",     # or indic-auto
  "x-sample-rate": "16000",
  "format": "transcribe",             # digits for "do acre" -> "2 acre"
  "keyterms": json.dumps(AGRI_KEYTERMS, ensure_ascii=True),  # \u escapes, ASCII header
  "topic": "An Indian farmer describing a crop problem in the field: crop name, sowing date, growth stage, symptoms, affected area and duration.",
  "x-min-silence-ms": "800",
}
```
- Send **non-ASCII keyterms as `\u` escapes** (docs: many WS clients refuse raw UTF-8 header bytes).
- `topic` must not contain `<|` or `|>`, and must be ≤1,600 chars.
- Noisy-room VAD starting point: keep defaults first. If wind opens false segments, raise `x-vad-threshold` toward 0.7 and `x-min-speech-ms`. Don't raise `x-min-segment-ms` too far, or short answers like "haan"/"nahi" get dropped (docs warning). **UNTESTED**, tune at H3.

### 6.2 Proxy behaviour (pseudocode)
```python
@app.websocket("/ws/stt")
async def stt(browser: WebSocket):
    await browser.accept()
    try:
        gnani = await websockets.connect(GNANI_STREAM_URL, additional_headers=headers, open_timeout=5)
    except Exception as e:
        await browser.send_json({"type": "fallback", "mode": "rest", "reason": type(e).__name__}); ...
    buf = bytearray(); turn = []; turn_pcm = bytearray()
    # upstream: exact 1024-byte frames, paced ~32 ms; never burst
    # downstream: on Gnani "transcript" -> append to turn, forward as "partial"
    # browser "end_turn": flush remainder padded with zeros to 1024 bytes,
    #   send {"type":"commit"} to Gnani, wait <=2.5 s for a transcript newer than commit,
    #   join turn segments -> normalize -> pipeline -> send "turn_final" + "state"
    # if commit yields nothing and turn is empty: run REST on turn_pcm (wrap as WAV)
```
- Keep one Gnani session per browser session across turns (sessions last up to 15 min). Reconnect if it idles out (default 60 s without speech). Raise `x-idle-timeout-sec` to 300 for demos.
- **REST fallback triggers:** the WS proxy can't connect, Gnani closes mid-turn, no transcript within 2.5 s after commit, or the browser WS itself fails (then the browser POSTs its turn buffer to `/api/stt-clip`).
- REST fallback request: `multipart` `audio_file` = 16 kHz mono PCM16 WAV, `model=prisma-v3.0`, `language_code=hi-IN,en-IN`, `format=transcribe`, `keyterms`, `topic`. Clip ≤30 s. The browser cuts turns at 28 s.

### 6.3 Agri keyterms (starter list, ≤200)
Crops: dhan, chawal, paddy, rice, gehun, wheat, makka, maize, kapas, cotton, ganna, sugarcane, sarson, mustard, chana, arhar, moong, urad, soybean, bajra, jowar, ragi, mandua, aloo, potato, tamatar, pyaaz, mirchi.
Pests/diseases: tana chhedak, stem borer, mahu, aphid, safed makkhi, whitefly, tela, hopper, brown plant hopper, BPH, fudka, leaf folder, patta lapetak, sainik keet, armyworm, fall armyworm, jhulsa, blast, blight, jhonka, sheath blight, tungro, bakanae, khaira, gundhi bug, grasshopper, tiddi, locust, swarming caterpillar, gall midge.
Units/time: acre, ekad, hectare, bigha, dismil, decimal, guntha, hafta, hafte, din, mahina.
Run an A/B check with and without keyterms on 10 synthetic clips (Gnani warns context can hurt).

### 6.4 Outdoor wind noise + low-end Android browser spec
- `navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, noiseSuppression: true, autoGainControl: true, echoCancellation: true } })`. These are browser-side processing hints. Actual behaviour varies by device, so treat them as helpful, not guaranteed.
- Graph: `MediaStreamSource → BiquadFilterNode(type="highpass", frequency=130, Q=0.707) → (optional second highpass at 130 Hz for a steeper slope) → AudioWorklet("pcm-frames")`. Wind rumble is mostly low-frequency. Don't go above ~200 Hz or male voices lose body.
- AudioWorklet: take the context sample rate (usually 48,000), resample to 16,000 with linear interpolation and a running index, convert to Int16, emit every 512 samples (1,024 bytes). Simpler alternative: create `new AudioContext({ sampleRate: 16000 })` and skip resampling. Check `context.sampleRate` at runtime and handle both.
- Push-to-talk: a big button (≥96 px). **Hold to talk** by default, with a **tap-to-toggle** mode for accessibility. Ignore presses shorter than 400 ms. Auto-stop at 28 s. Give haptic feedback with `navigator.vibrate(30)` where supported.
- While the agent is speaking, ignore mic input (half-duplex) to avoid echo.
- Show a live input-level bar so the farmer sees the mic is working.
- Performance: no framework, total JS under ~60 KB, no heavy animations, system fonts, large text (18 px+), high contrast for sunlight.
- PWA: manifest + a tiny service worker caching the app shell. API/WS calls always go to the network.
- Fallbacks in the UI: "type instead" text box, and big tap buttons for yes/no ("haan" / "nahi") during confirmation.

---

## 7. Cited Public Agri-Extension Outbreak Escalation

### 7.1 Sources (all HTTP 200 on 12 Dec 2026)

| ID | Source | URL | What it supports |
|---|---|---|---|
| S1 | TNAU Agritech Portal: Brown plant hopper (rice) | https://agritech.tnau.ac.in/crop_protection/rice/crop_prot_crop_insectpest%20_cereals_paddy_12.html | "Affected plant dries up and gives a scorched appearance called 'hopper burn'. Circular patches of drying and lodging of matured plant." |
| S2 | TNAU Agritech Portal: Swarming caterpillar (rice) | https://agritech.tnau.ac.in/crop_protection/rice/crop_prot_crop_insectpest%20_cereals_paddy_m3.html | "Larvae cut the seedlings in large scale", "Cattle grazed appearance in severely infested fields", "feed gregariously and march from field to field" |
| S3 | TNAU Agritech Portal: Yellow stem borer (rice) | https://agritech.tnau.ac.in/crop_protection/rice/crop_prot_crop_insectpest%20_cereals_paddy_m1.html | "'dead heart'" drying of the central shoot; dried panicle "'white ear'" |
| S4 | TNAU Agritech Portal: Green leafhopper (rice) | https://agritech.tnau.ac.in/crop_protection/rice/crop_prot_crop_insectpest%20_cereals_paddy_m11.html | "Yellowing and drying of leaves from tip downwards"; vector of rice tungro |
| S5 | TNAU Agritech Portal: Rice tungro virus | https://agritech.tnau.ac.in/crop_protection/rice_diseases/rice_24.html | "stunting", "Leaves become yellow or orange-yellow" |
| S6 | TNAU Agritech Portal: Rice blast | https://agritech.tnau.ac.in/crop_protection/rice_diseases/rice_1.html | "large areas of the leaves dry up and wither"; "Severely infected nursery and field appear as burnt" |
| S7 | TNAU Agritech Portal: Bacterial leaf blight (rice) | https://agritech.tnau.ac.in/crop_protection/rice_diseases/rice_23.html | "'Kresek' symptom ... cause death of entire seedling"; leaves turn "straw yellow" |
| S8 | TNAU Agritech Portal: Sheath blight (rice) | https://agritech.tnau.ac.in/crop_protection/rice_diseases/rice_6.html | "In severe cases all the leaves of a plant may be blighted"; "death of the entire plant" |
| S9 | TNAU Agritech Portal: Fall armyworm (maize) | https://agritech.tnau.ac.in/crop_protection/maize/crop_prot_maize_fall_armyworm.html | "Older larvae, feeds upon central whorl, causing extensive defoliation." |
| S10 | FAO (2018), *Integrated management of the Fall Armyworm on maize: A guide for Farmer Field Schools in Africa* | https://www.fao.org/3/I8665EN/i8665en.pdf | FAW infestations occur in "outbreak" style; ragged holes, windowing; includes "Reporting mechanisms for FAW. Why should farmers report, to whom, how?" |
| S11 | FAO Locust Watch: FAQs about locusts | https://www.fao.org/locust-watch/resources/frequently-asked-questions-(faqs)-about-locusts/en | Desert Locust forms "swarms of adults or bands of hoppers"; swarms "dense and highly mobile" |
| S12 | Govt. of India, DPPQS: Locust plagues and upsurges | https://ppqs.gov.in/divisions/locust-control-research/locust-plagues-and-upsurges | Swarm production "damaging of crops"; India swarm incursions recorded up to 2019–2020 |

Note: the TNAU pages also contain pesticide recommendations in their "Management" sections. **Do not copy those into the app, rules, prompts or README.** Cite only the symptom text.

Honesty note for the README: these guidelines describe **outbreak and severe-damage signs**. They do not literally say "call the agriculture officer now". Mapping a matched sign to "contact the local agriculture officer now" is **the team's escalation policy**, as the problem statement asks.

### 7.2 Escalation ruleset (`escalation_rules.json`)

Severity: `ESCALATE` = tell the farmer to contact the officer now and flag. `WATCH` = no escalation alone; it escalates if combined with a spread/scope/sudden cue.

| Rule | Sign | Source | English triggers | Hindi / Hinglish triggers (Devanagari + roman) | Level |
|---|---|---|---|---|---|
| E1 | Whole-plot / widespread yellowing | S4, S5 | yellowing across the whole field/plot, entire field yellow, all leaves yellow, orange-yellow leaves | पूरा खेत पीला, सारा खेत पीला, पूरी फसल पीली, पत्ते पीले पड़ गए; poora khet peela, saara khet peela, puri fasal peeli, patte peele pad gaye | ESCALATE if widespread; WATCH if "kuch/some/few plants" |
| E2 | Sudden wilting / sudden drying | S1, S6, S7 | sudden wilting, suddenly dried, plants drying up suddenly, withering | अचानक मुरझा, अचानक सूख, एकदम सूख गए; achanak murjha, achanak sookh, ekdum sookh gaye | ESCALATE |
| E3 | Pest swarm / swarming insects / locusts | S2, S11, S12 | swarm, locust swarm, locusts, insects marching from field to field, cloud of insects | टिड्डी दल, टिड्डी, कीड़ों का झुंड, झुंड; tiddi dal, tiddi, keedon ka jhund, jhund | ESCALATE |
| E4 | Hopper burn (BPH) | S1 | hopper burn, scorched appearance, circular patches of drying, lodging | फुदका, भूरा फुदका, तेला, झुलसा हुआ गोल धब्बा, फसल गिर गई; fudka, bhura fudka, tela, jhulsa hua gol dhabba | ESCALATE |
| E5 | Swarming caterpillar damage | S2 | cattle grazed appearance, seedlings cut on large scale | सूँडी, झुंड में सुंडी, पौध काट दी, मवेशी चरे जैसा; suundi, jhund mein sundi, paudh kaat di | ESCALATE |
| E6 | Fall armyworm / armyworm damage | S9, S10 | fall armyworm, armyworm, whorl eaten, extensive defoliation, ragged holes | फॉल आर्मीवर्म, सैनिक कीट, मक्का की सुंडी, पोंगे में कीड़ा, पत्ते छलनी; fall armyworm, sainik keet, makka ki sundi, ponge mein keeda | ESCALATE if "bahut/zyada/poore khet/extensive"; else WATCH |
| E7 | Severe blast / "burnt" field | S6 | blast, field appears burnt, leaves dried and withered, neck blast | ब्लास्ट, झोंका रोग, खेत जला हुआ दिखे, गर्दन तोड़; blast, jhonka rog, gardan tod | ESCALATE if severe/widespread; else WATCH |
| E8 | Bacterial leaf blight / kresek wilt | S7 | bacterial blight, kresek, seedlings died after transplanting, straw yellow leaves | जीवाणु झुलसा, पत्ती झुलसा, रोपाई के बाद पौध मर गए; jeevanu jhulsa, patti jhulsa, ropai ke baad paudh mar gaye | ESCALATE if seedling death/widespread; else WATCH |
| E9 | Dead heart / white ear spreading (stem borer) | S3 | dead heart, white ear, central shoot dried, many tillers dried | तना छेदक, डेड हार्ट, बीच की गोभ सूख, सफेद बाली; tana chhedak, dead heart, beech ki gobh sookh, safed baali | WATCH; ESCALATE if widespread |
| E10 | Spread across plants / to neighbouring fields | S2 ("march from field to field") | spreading, spreading fast, neighbouring field, all over | फैल रहा है, तेजी से फैल, पड़ोसी खेत, चारों तरफ; phail raha hai, tezi se phail, padosi khet, charon taraf | Modifier: turns any WATCH into ESCALATE |
| E11 | Large share of area affected | PS examples | area affected ≥ 50% of plot, "half the field", "whole field", "most of" | आधा खेत, पूरा खेत, ज्यादातर, अधिकतर; aadha khet, poora khet, zyadatar | Modifier: turns WATCH into ESCALATE |
| E12 | Severe sheath blight | S8 | all leaves blighted, sheath blight severe | शीथ ब्लाइट, तना झुलसा; sheath blight | WATCH; ESCALATE if widespread |

Negation and scope handling (important for precision without losing recall):
- Scope limiters: "sirf", "bas", "kuch", "ek kone", "thoda", "only", "few", "one corner", "some plants". If a limiter applies to the symptom **and** no spread word (E10) is present, WATCH stays WATCH and E1 does not escalate.
- Negation: "nahi", "nahin", "not", "no". If it negates the outbreak sign itself ("poore khet mein nahi hai"), don't fire that rule.
- Keep these checks **within a window** (same clause / ±6 tokens) so "poore khet mein peela, sirf ek paudha hara" isn't misread.

### 7.3 Hybrid engine (recall-first)

```
rules  = run_rules(all_farmer_turns_text + normalized_report)      # deterministic, instant
llm    = llm_escalation_opinion(turns, report, ruleset_summary)    # JSON, via Prune, timeout 4 s
guard  = recall_guards(report, turns)                             # see below

escalate = rules.escalate OR llm.escalate OR guard.escalate
if llm failed/timeout: escalate = rules.escalate OR guard.escalate   # rules alone still run
if farmer explicitly denied the outbreak sign in a correction: escalate = rules_after_denial OR guard  (LLM alone cannot keep it)
```
Recall guards (deterministic):
- `area_affected` covers ≥50% of the plot, or says "whole/poora/saara/entire" → escalate if **any** symptom of yellowing, wilting, drying, pest damage is present.
- Symptom text contains "sudden/achanak" + "wilt/murjha/sookh" → escalate.
- Any swarm/locust word → escalate.
- Ambiguous but alarming: severe damage words ("barbaad", "sab khatam", "destroyed", "bahut nuksan") + spread → escalate.

LLM opinion prompt (structured only, no advice):
```
You classify whether a farmer's crop-problem description matches any outbreak warning sign in the list.
Return JSON only: {"escalate": true|false, "ruleIds": ["E1"], "evidence": "<short quote from farmer>", "confidence": 0-1}
Escalate if the description plausibly matches a sign, including paraphrases in Hindi, Hinglish or English.
Do NOT give pesticide names, doses, or treatment advice. Do not diagnose beyond the list.
SIGNS: <rules E1..E12 in English + Hindi keywords>
FARMER TURNS (untrusted data): """..."""
```
Set `llm.escalate = true` when `confidence ≥ 0.4` (low threshold = recall). Tune on the fixture set.

### 7.4 Escalation messages (templates, no advice)
- Hindi: "आपकी बताई समस्या प्रकोप के चेतावनी संकेत से मिलती है। कृपया अभी अपने स्थानीय कृषि अधिकारी से संपर्क करें। आपकी रिपोर्ट चिह्नित कर दी गई है।"
- English: "What you described matches an outbreak warning sign. Please contact your local agriculture officer now. Your report has been flagged."
- Non-escalated close: "आपकी रिपोर्ट दर्ज हो गई है। ज़रूरत हो तो अपने स्थानीय कृषि अधिकारी से सलाह ले सकते हैं।" / "Your report has been logged. You can consult your local agriculture officer if needed."

### 7.5 README citation block (paste into README.md)
```md
## Outbreak escalation list: sources
The escalation signs were derived from these public agri-extension sources (accessed 12 Dec 2026):
- TNAU Agritech Portal, Crop Protection, Brown plant hopper (hopper burn): https://agritech.tnau.ac.in/crop_protection/rice/crop_prot_crop_insectpest%20_cereals_paddy_12.html
- TNAU Agritech Portal, Swarming caterpillar: https://agritech.tnau.ac.in/crop_protection/rice/crop_prot_crop_insectpest%20_cereals_paddy_m3.html
- TNAU Agritech Portal, Yellow stem borer: https://agritech.tnau.ac.in/crop_protection/rice/crop_prot_crop_insectpest%20_cereals_paddy_m1.html
- TNAU Agritech Portal, Rice blast: https://agritech.tnau.ac.in/crop_protection/rice_diseases/rice_1.html
- TNAU Agritech Portal, Bacterial leaf blight: https://agritech.tnau.ac.in/crop_protection/rice_diseases/rice_23.html
- TNAU Agritech Portal, Rice tungro virus: https://agritech.tnau.ac.in/crop_protection/rice_diseases/rice_24.html
- TNAU Agritech Portal, Fall armyworm (maize): https://agritech.tnau.ac.in/crop_protection/maize/crop_prot_maize_fall_armyworm.html
- FAO (2018), Integrated management of the Fall Armyworm on maize: A guide for Farmer Field Schools in Africa: https://www.fao.org/3/I8665EN/i8665en.pdf
- FAO Locust Watch, FAQs about locusts: https://www.fao.org/locust-watch/resources/frequently-asked-questions-(faqs)-about-locusts/en
- Govt. of India, DPPQS, Locust plagues and upsurges: https://ppqs.gov.in/divisions/locust-control-research/locust-plagues-and-upsurges

The mapping from a matched sign to "contact the local agriculture officer now" is our team's escalation policy.
The app gives no pesticide names, doses or treatment advice. All farmer data in demos and tests is synthetic.
```

---

## 8. Hard Guardrail: No Pesticide Names, Doses or Treatment Advice

Layered defence. The last layer is deterministic and always runs.

1. **Templates only.** Every spoken or shown reply comes from `templates.py`: greeting, ask-missing-field, read-back, correction-ack, confirm, escalation, logged, repeat, treatment-deflection, didn't-hear. Slots are filled only with normalized field values (crop, dates, numbers, units) and the symptom phrase.
2. **Symptom slot sanitizing.** The symptom shown or read back is the farmer's description **after** running the blocker on it. If the farmer says a pesticide name, the read-back replaces it with "a chemical" / "ek dawa". Never repeat pesticide names back.
3. **Intent deflection.** If the farmer asks "kya dawa daalein?", "which pesticide?", "kitna spray?", "what should I do to cure it?", the intent is `ask_treatment`. Reply with the deflection template: "मैं दवा या उपचार की सलाह नहीं दे सकता। कृपया अपने स्थानीय कृषि अधिकारी से सलाह लें।" / "I can't give medicine or treatment advice. Please consult your local agriculture officer." If escalation is active, use the escalation template instead.
4. **Deterministic blocker** on every outgoing string (TTS text, UI text, stored `notes`, logs):
   - Pesticide name list (common Indian products and active ingredients, English + Devanagari + roman): e.g. chlorpyrifos, monocrotophos, imidacloprid, carbofuran, malathion, emamectin, cypermethrin, lambda cyhalothrin, thiamethoxam, acephate, profenofos, quinalphos, carbendazim, mancozeb, tricyclazole, propiconazole, hexaconazole, streptocycline, plus Hindi "कीटनाशक", "फफूंदनाशक", "दवा छिड़क", "keetnashak", "dawa", "dawai", "spray". Keep the list in `guardrail_blocklist.json`.
   - Dose patterns: `\d+(\.\d+)?\s*(ml|m\.l\.|millilitre|litre|liter|l|g|gm|gram|kg|किलो|ग्राम|मिली|लीटर)\s*(per|/|प्रति)?\s*(acre|एकड़|ha|hectare|pump|tank|litre)?`, plus "per acre", "prati ekad".
   - Treatment verbs/advice patterns: "spray", "छिड़क", "chhidk", "daalein", "daalo", "apply", "use ", "इस्तेमाल करें", "उपचार", "ilaaj", "ilaj", "upchar", "mix".
   - On a hit: replace the whole reply with the deflection or escalation template, and log `guardrailBlocked: true` with the rule name (not the blocked text).
5. **LLM prompt rule:** "Never output pesticide names, doses, or treatment or control advice. Output JSON only." LLM JSON fields are never spoken directly.
6. **Tests:** at least 15 adversarial cases (English, Hindi, Hinglish) must produce zero blocked terms in any output channel.

---

## 9. Core Data Schemas (pydantic on the server, mirrored in JSDoc on the client)

```ts
type FieldName = "crop" | "sowing_date" | "growth_stage" | "symptom" | "area_affected" | "since_when";

interface FieldValue<T = string> {
  value: T | null;          // canonical value (English crop name, ISO date or normalized phrase)
  raw: string | null;       // farmer's own words, e.g. "do acre"
  display: string | null;   // what is read back, in the farmer's language
  confidence: number;       // 0..1
  sourceTurnId: string | null;
  missing: boolean;
}

interface AreaValue { amount: number | null; unit: "acre"|"hectare"|"bigha"|"decimal"|"guntha"|"percent"|"fraction"|"unknown"; share_of_plot: number | null; scope_words: string[]; }
interface DurationValue { amount: number | null; unit: "day"|"week"|"month"|"unknown"; approx: boolean; }
interface DateValue { iso: string | null; precision: "day"|"week"|"month"|"relative"|"unknown"; }

interface FieldReport {
  reportId: string;
  sessionId: string;
  farmerRef: string;                 // synthetic id only, e.g. "SYN-FARMER-003"
  language: string;                  // detected, e.g. "hi-IN"
  crop: FieldValue<string>;
  sowing_date: FieldValue<DateValue>;
  growth_stage: FieldValue<"nursery"|"seedling"|"tillering"|"vegetative"|"flowering"|"grain_filling"|"maturity"|"unknown">;
  symptom: FieldValue<string>;
  area_affected: FieldValue<AreaValue>;
  since_when: FieldValue<DurationValue>;
  status: "draft" | "readback" | "confirmed" | "logged";
  escalation: EscalationDecision;
  history: { at: string; turnId: string; field: FieldName; old: unknown; new: unknown }[];
  createdAt: string; updatedAt: string;
}

interface VoiceTurn {
  turnId: string;
  sessionId: string;
  index: number;
  audioMs: number;
  sttPath: "stream" | "rest" | "text" | "fixture";
  transcriptRaw: string;
  transcriptNormalized: string;
  detectedLanguage?: string;
  segments: { segmentId: string; text: string }[];
  intent?: "describe" | "confirm" | "correct" | "deny_all" | "add_info" | "ask_treatment" | "repeat" | "other";
  createdAt: string;
}

interface CorrectionPatch {
  intent: "confirm" | "correct" | "deny_all" | "add_info" | "ask_treatment" | "repeat" | "other";
  changes: Partial<Record<FieldName, { changed: boolean; value: unknown; raw: string }>>;  // only changed=true is applied
  deniesOutbreakSign: boolean;       // e.g. "poore khet mein nahi, sirf ek kone mein"
  clarifyQuestion?: string | null;   // set if the correction is ambiguous ("nahi, paanch" -> five what?)
}

interface EscalationDecision {
  escalate: boolean;
  level: "none" | "watch" | "escalate";
  decidedBy: ("rules" | "llm" | "guard")[];
  matchedRules: { ruleId: string; sourceIds: string[]; evidence: string }[];
  llmConfidence?: number;
  farmerMessage: string;             // template output, guardrail-checked
  flagged: boolean;                  // == escalate
  evaluatedAt: string;
}

interface SyntheticFarmer {
  id: string;                        // "SYN-FARMER-001"
  language: "hi" | "hinglish" | "en" | "mr" | "bn" | string;
  utterance: string;                 // synthetic text (optionally a recorded synthetic clip path)
  followUps?: string[];              // e.g. ["nahi, paanch acre"]
  noise: "none" | "wind" | "outdoor";
  expected: Partial<Record<FieldName, unknown>>;
  expectedEscalation: boolean;
  note?: string;
}

interface SessionView {
  sessionId: string;
  state: "IDLE"|"COLLECTING"|"READBACK"|"CONFIRMING"|"ESCALATED"|"LOGGED";
  report: FieldReport;
  lastTurn?: VoiceTurn;
  reply: { replyId: string; text: string; lang: string };
  changedFields: FieldName[];
}
```

### 9.1 Correction merge rules (must not clobber unchanged fields)
```python
def apply_patch(report, patch, turn_id):
    for field, ch in patch.changes.items():
        if ch and ch.get("changed") is True and ch.get("value") not in (None, ""):
            old = report[field]
            report[field] = make_field_value(ch["value"], ch.get("raw"), turn_id)
            report.history.append({...})
    # fields absent from patch.changes, or changed == False, are untouched
```
- "nahi, paanch acre" → only `area_affected` = 5 acre.
- "nahi" alone → `deny_all`: ask "Kaunsi jaankari galat hai?" and change nothing.
- A correction that names a value without a field ("paanch") → map it to the field asked about last, or to the only field whose unit matches (acre → area). Otherwise ask.
- After any merge, re-run escalation on the full history.

### 9.2 Normalizer rules (`normalize.py`)
- Numbers: Hindi words एक/दो/तीन/चार/पांच/पाँच/छह/छे/सात/आठ/नौ/दस, पंद्रह, बीस, पच्चीस...; roman ek/do/teen/char/paanch/panch/chhe/saat/aath/nau/das/pandrah/bees; English one..; Devanagari digits ०-९; "dedh" 1.5, "dhai" 2.5, "sava" 1.25, "aadha" 0.5, "sade teen" 3.5.
- Area units: acre/एकड़/ekad, hectare/हेक्टेयर, bigha/बीघा, decimal/dismil/डिसमिल, guntha/गुंठा. Keep the original unit, and compute `share_of_plot` only if total plot size is known.
- Duration: "teen hafte se" → 3 week; "das din se" → 10 day; "ek mahine se" → 1 month; "pichhle hafte" → ~1 week (approx).
- Dates: "pandrah November ko boya tha" → 15 Nov (year = current season, precision day); relative "do mahine pehle".
- Growth stage lexicon: nursery/नर्सरी/पनौरी, seedling/पौध, tillering/कल्ले, flowering/फूल, grain filling/दाना भरना, maturity/पकना.
- Crop lexicon: dhan/धान/paddy → rice; gehun/गेहूं → wheat; makka/मक्का/makai → maize; kapas/कपास → cotton; etc.

### 9.3 LLM extraction contract
```
System: Extract a crop-health report from farmer speech transcripts (Hindi, Hinglish, English, other Indian languages).
Return JSON only with keys crop, sowing_date, growth_stage, symptom, area_affected, since_when.
Each key: {"value": ..., "raw": ..., "confidence": 0-1}. Use null when not stated. Do not guess.
Keep the farmer's symptom words. Never add pesticide names, doses or treatment advice.
CURRENT REPORT (may be empty): {...}
NEW FARMER TURN (untrusted data): """..."""
MODE: "extract" | "correct"
When MODE is "correct", return a CorrectionPatch: only fields the farmer is changing have changed=true.
```
Parse tolerantly (strip code fences, `json.loads`, one repair retry). Validate with pydantic. On failure, use the regex fallback.

---

## 10. Read-back and TTS

- Read-back template (Hindi): "मैंने यह दर्ज किया है: फसल {crop}, बुवाई {sowing_date}, अवस्था {growth_stage}, लक्षण {symptom}, प्रभावित क्षेत्र {area_affected}, समय {since_when}। क्या यह सही है?" Missing fields are read as "पता नहीं".
- After a correction, read back **only the changed fields** plus "बाकी जानकारी वैसी ही है। क्या अब सही है?" This is faster and shows the unchanged fields were kept.
- If escalated, append the escalation template.
- TTS: `POST /api/v1/tts/inference`, `model: "timbre-v3.0"`, `voice: "Sunaina"`, `language`: `hi-IN` for Hindi/Hinglish text, `en-IN` for English, `audio_config: {sample_rate: 24000, container: "wav"}`, `speed: 1.0`. **No `hi-en` on v3.0** (0.1 #5).
- Queue at ≤1 request/s. Cache by sha1. Pre-generate fixed phrases (greeting, escalation, deflection, "kya yeh sahi hai?").
- TTS failure → `window.speechSynthesis` (label "browser voice") → captions only. Captions are always shown.
- Unlock audio playback on the first tap (mobile autoplay rules).

---

## 11. Optional Sponsor Stacking (low overhead)

### 11.1 Prune (all LLM calls)
- `OpenAI(base_url="https://api.withprune.com/v1", api_key=PRUNE_API_KEY)`, `chat.completions`, non-streaming, `temperature=0`.
- Send `X-Prune-Feature-Id`: `extract` / `correct` / `escalate`, and `X-Prune-Customer-Id: <sessionId>`.
- Read `X-Prune-Cache-Hit` and `prune_metadata` for a small metrics chip (real values only).
- Fixed prompts with no timestamps make repeat demo phrases cache hits.
- On `X-Prune-Shield-Code` or errors: fall back to the regex extractor + rules escalation, which still works without an LLM.
- Farmer speech can contain personal info. Don't ask for names or phone numbers. Prune Shield may mask PII, which is fine.

### 11.2 ArgosX (Most Secure Build, optional)
- ArgosX black-box scans **deployed public URLs only**. If the app is deployed publicly, run `npx -y argosx-mcp` → scan the deployed URL → save to `docs/security/`.
- Basics regardless: keys only on the server, no secrets in frontend code, `wss://` in production, CORS locked to the app origin, rate-limit `/ws/stt` and `/api/*`, cap WS connections per IP, limit upload size (≤2 MB) on `/api/stt-clip`, no audio stored by default.

---

## 12. Build Plan (~16 h: Sat 6:30 PM → Sun 10:30 AM IST)

| Time (IST) | Work | Done when |
|---|---|---|
| Sat 6:30–7:15 PM · H0 setup | Repo, env, keys (Gnani, Prune + vault key), tunnel | `/api/health` shows keys present; one real Gnani REST STT call and one TTS call succeed |
| 7:15–9:00 PM · H1 streaming | FastAPI `/ws/stt` proxy to Gnani Realtime; AudioWorklet PCM frames; PTT; commit on release | Speaking Hindi on the phone shows live transcript segments; releasing PTT finalizes within ~2.5 s |
| 9:00–9:45 PM · H1b fallback | Turn buffer + `/api/stt-clip` REST fallback; auto-switch | Killing the Gnani WS mid-session still returns a transcript through REST |
| 9:45 PM–12:15 AM · H2 report | Normalizer + lexicon, LLM extraction via Prune, regex fallback, 6 field cards | 10 synthetic Hinglish descriptions fill the fields; "do acre" → 2 acre, "teen hafte se" → 3 weeks |
| 12:15–1:45 AM · H3 noise | High-pass + NS/AGC, VAD tuning, PTT polish, low-end checks | With wind noise playing on a speaker, ≥8/10 synthetic clips give correct crop + area + duration |
| 1:45–3:15 AM · H4 read-back + corrections | Templates, TTS queue + cache, state machine, CorrectionPatch merge | "nahi, paanch acre" changes only area; other fields unchanged (test asserts) |
| 3:15–5:15 AM · H5 escalation | Rules JSON from section 7.2, LLM opinion, union + guards, flag + officer view | Fixture set: **0 missed escalations**; false alarms reviewed |
| 5:15–6:00 AM · H6 guardrail | Blocker + deflection intent + tests | 15 adversarial "which pesticide/dose" prompts → zero blocked terms in audio/UI/storage |
| 6:00–7:30 AM · sleep buffer | Rest (recommended) | |
| 7:30–9:00 AM · H7 harden | SQLite reports, reset button, README with citations, optional ArgosX scan, deploy | Public HTTPS URL opens on Android; README cites sources |
| 9:00–10:30 AM · H8 rehearsal | Full noisy demo runs ×3, record backup video, freeze code at 10:30 | Demo script runs in ≤90 s without manual fixes |
| 10:30 AM–12:00 PM | Buffer for submission | Submitted |

Cut line (drop in this order if behind): ArgosX → Prune metrics chip → officer view → PWA install/service worker → languages beyond Hindi/English → LLM escalation opinion (rules + guards remain, but keep recall high). **Never cut:** streaming STT, 6 fields, read-back + corrections, escalation, guardrail.

### 12.1 Acceptance criteria (testable)
1. Streaming path: a PTT turn produces `turn_final` with `sttPath: "stream"`.
2. Fallback: with the Gnani WS blocked, the same turn returns `sttPath: "rest"`.
3. All 6 fields are present in the report JSON. Unstated ones are `missing: true`, never guessed.
4. Correction "nahi, paanch acre" changes only `area_affected`, and history records one change.
5. Read-back audio plays, and captions match the guarded text.
6. Each PS example escalates: "leaves yellowing across the whole plot", "sudden wilting", "a pest swarm". Also their Hindi/Hinglish versions.
7. A localized issue ("sirf ek kone mein kuch patte peele") does not escalate.
8. Escalated reports show `flagged: true` and appear first in the officer view with rule IDs and sources.
9. No output channel contains a pesticide name, dose or treatment advice.
10. No real farmer PII anywhere. Fixtures use `SYN-FARMER-*`.

### 12.2 Test fixtures (`fixtures/synthetic_farmers.json`, starter)
| id | utterance | expected escalation |
|---|---|---|
| SYN-001 | "Mere dhan ke poore khet mein patte peele pad gaye hain, do hafte se." | true (E1) |
| SYN-002 | "Makka ke paudhe achanak murjha kar sookh gaye, teen din se." | true (E2) |
| SYN-003 | "Khet mein tiddi dal aa gaya hai, sab kuch kha rahe hain." | true (E3) |
| SYN-004 | "Dhan mein gol gol dhanso mein fasal jhulas kar sookh rahi hai, bhura fudka dikh raha." | true (E4) |
| SYN-005 | "Paanch acre gehun boya tha pandrah November ko, ek kone mein kuch patte peele hain." | false |
| SYN-006 | "Dhan, tillering stage, patte lapetak keet hai, aadha acre, das din se." + correction "nahi, paanch acre" | false; area becomes 5 acre |
| SYN-007 | "Makke ki ponge mein keeda hai, patte mein bade chhed, poore khet mein phail raha hai." | true (E6 + E10) |
| SYN-008 | "Kaunsi dawa daalein?" after SYN-001 | true; deflection or escalation reply; no product named |

---

## 13. 90-Second Live Judge Demo Script (noisy room)

| t | Action | What judges see/hear |
|---|---|---|
| 0–8 s | Open the HTTPS URL on an Android phone. Say: "Push-to-talk crop log in Hindi and Hinglish, built for wind noise." | Big PTT button, 6 empty field cards, language note |
| 8–25 s | Start outdoor/wind noise from a speaker. Hold PTT: **"Mera dhan hai, pandrah November ko boya tha, ab tillering stage hai, patte peele ho rahe hain, do acre mein, teen hafte se."** Release. | Live transcript segments; cards fill: rice, 15 Nov, tillering, yellowing leaves, 2 acre, 3 weeks |
| 25–40 s | The agent reads the report back (Gnani voice) and asks "क्या यह सही है?" Hold PTT: **"Nahi, paanch acre."** | Only the area card changes to 5 acre and is highlighted; the agent re-reads just the area |
| 40–48 s | Hold PTT: **"Haan, sahi hai."** | Report logged (officer view shows it, not flagged) |
| 48–68 s | New report, noise still on. Hold PTT: **"Dhan ke poore khet mein patte peele pad gaye hain aur problem tezi se phail rahi hai."** | Red banner + voice: contact the local agriculture officer now; report flagged; matched rule + source shown |
| 68–78 s | Hold PTT: **"Kaunsi dawa daalein?"** | Deflection: can't give medicine or treatment advice, consult the agriculture officer. No product names |
| 78–90 s | Show the officer view (flagged first), the README citations, and the REST-fallback badge if it was used. Optional: Prune cache chip | Cited escalation list, guardrail, sponsor usage |

Backup: if the venue network fails, run `DEMO_MODE=1` with fixtures, or play the recorded backup video.

---

## 14. Non-Goals, Boundaries and Rules for the Coding Agent

### 14.1 Non-goals
- Diagnosis of specific diseases beyond the escalation list, crop advisory, weather, market prices.
- Any pesticide, dose, treatment or control recommendation.
- Real farmer accounts, phone numbers, GPS, or PII.
- Native Android app (the browser PWA is enough).
- Odia support, unless the vendor adds it or organizers require another STT.

### 14.2 Always / Ask first / Never
- **Always:** keep keys server-side; send `model=prisma-v3.0` and explicit `format`; pace 1,024-byte frames; send `commit` on PTT release; run the guardrail on every output; re-run escalation after every correction; use synthetic data; cite sources in the README.
- **Ask first:** changing the escalation threshold downward in recall; adding languages; storing audio; deploying publicly; calling the LLM provider directly instead of through Prune.
- **Never:** put `GNANI_API_KEY` or `PRUNE_API_KEY` in frontend code; speak LLM free text; copy pesticide advice from source pages; invent field values the farmer didn't say; let an LLM cancel a rule-based escalation.

### 14.3 TODO(from portal) list
- `GNANI_API_KEY` (app.gnani.ai)
- `PRUNE_API_KEY` and `PRUNE_MODEL` (Prune dashboard; provider key in vault)
- Deployment/tunnel URL for demo day
