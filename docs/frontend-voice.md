# Landing page and voice session delivery

The frontend remains vanilla HTML/CSS/JavaScript in `apps/web`. The existing Live call implementation from `pranjal/frontend` is reused on `frontend/pranjal-ui`. The existing Vercel entry files were restored from commit `2e826d5`; no deployment is performed.

## What changed

- Original local sprout/voice SVG mark, padded 192/512 PNG installation icons, ivory/forest identity, responsive landing sections, keyboard skip link and reduced motion.
- Hero example and interactive six-field example run locally. They never request microphone permission, call an API or save officer records. The interface stays English; the selector is explicitly speech language.
- Existing hands-free call now has an explicit preflight/start action, truthful capture states, mute, stop audio, duration, labelled transcript, six-field review, confirmation and deliberate New report.
- Turn-taking prevents agent audio from being captured. Silence pauses the microphone. Permission, service, network and TTS errors keep text available. Browser speech synthesis is removed from the competition flow.
- Ending, hiding or navigating away stops tracks, connections, playback and timers. Stale async results are ignored. Unconfirmed data stays a draft; a failed request never reports success.
- Client busy guards and server per-session request IDs/locks prevent duplicate corrections when WebSocket recovery retries through REST. Saved reports cannot be silently edited.
- Reports show missing details and text-labelled corrections. A flag means officer review, not diagnosis or notification delivery. Deterministic escalation rules and guardrails are preserved.
- Competition mode defaults to enabled in `get_settings()` and `.env.example`. It overrides AWS and Prune settings. Direct `Settings()` construction retains opt-in optional-provider compatibility for existing unit tests.
- The service worker uses a new network-first shell cache and deletes only old KisanLog shell caches. API data is never cached by it.

## Language bug and verified contracts

Checked 13 December 2026 against [Gnani's official SDK source](https://github.com/Gnani-AI-Mintlify/gnani-vachana/blob/main/gnani/stt/client.py) and [streaming documentation](https://docs.gnani.ai/api/STT/stt-websocket).

The documentation accepts comma-separated language hints in places, but the SDK validates a single locale and matches the reported production rejection. This implementation follows that explicit SDK contract:

| Selection | REST form | Streaming headers |
| --- | --- | --- |
| Hindi | `language_code=hi-IN` | `lang_code=hi-IN` |
| Hindi + Hinglish | `language_code=indic-auto`, `multi_lang_codes=hi-IN,en-IN` | `lang_code=indic-auto`, `x-language-candidates=hi-IN,en-IN` |
| Auto | `language_code=indic-auto`, no candidates | `lang_code=indic-auto`, no candidates |

Streaming separately uses SDK headers `x-model`, `x-format`, `x-keywords`; it never receives `multi_lang_codes`. REST keeps `model`, `format`, `keyterms`. Detected speech locale is used for replies; `indic-auto` never reaches TTS as a locale. Evon explicitly requests `stream: false` for JSON parsing.

## Windows PowerShell

Run from the repository root. This avoids the Unix-only Makefile paths and does not overwrite an existing `.env`.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".\apps\api[dev]"
if (!(Test-Path .env)) { Copy-Item .env.example .env }
# Edit .env privately: GNANI_API_KEY=<your key>; COMPETITION_MODE=1; DEMO_MODE=0
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir apps/api --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000`. Remote devices require HTTPS and a WebSocket-capable backend. For a credential-free synthetic text demonstration, set `$env:DEMO_MODE='1'` before starting the server. The UI intentionally disables real voice in synthetic server mode.

```powershell
.\.venv\Scripts\python.exe -m ruff check --no-cache apps/api
Push-Location apps/api
..\..\.venv\Scripts\python.exe -m pytest -q
Pop-Location
node --check apps/web/app.js
node --check apps/web/audio-worklet.js
node --check apps/web/sw.js
```

The browser suite uses isolated contexts and mocked microphone/audio/service failures. Start a **separate synthetic server** with an isolated database before running it (never run it against real farmer data):

```powershell
$env:DEMO_MODE='1'
$env:COMPETITION_MODE='1'
$env:SQLITE_PATH="$PWD/work/browser-check.db"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir apps/api --host 127.0.0.1 --port 8000
# In a second PowerShell at the repository root:
npm.cmd install --prefix work/browser-tools --no-audit --no-fund playwright
node apps/web/tests/browser.cjs
```

The test defaults to installed Chrome at `C:/Program Files/Google/Chrome/Application/chrome.exe`; set `CHROME_PATH` for another installation. Screenshots and results go to ignored `work/browser-results`.

## Validation and limitations

Existing 92 API tests pass. 18 new backend cases cover REST/WS language mapping, invalid locales, competition defaults, correction preservation, concurrent duplicate correction, confirmation, saved-report immutability, empty speech and truthful hosting capabilities. The browser suite covers desktop/390/360 layouts, keyboard entry, reduced motion, local-example isolation, text correction/save, permission denied/no mic, pending permission cancellation, mute/unmute, duplicate sends, STT/TTS/network failures.

No real microphone recording or paid Gnani STT/TTS call was made. Validate speech quality, auto-language detection and credentials with a real device before presenting live voice. Browser tests use simulated capture and audio; they do not prove live service performance.

## How the parts connect

The landing example is isolated browser code. A real typed turn goes to FastAPI `/api/turn-text`. AudioWorklet converts microphone audio to mono PCM; `/ws/stt` relays it to Prisma when available, otherwise `/api/stt-clip` sends a recorded turn to Prisma REST. Both paths feed the same dialogue manager. Evon assists extraction, deterministic logic merges corrections and evaluates review flags, and guarded replies go to Timbre. SQLite stores transcripts and draft/confirmed reports; the officer view reads that same store.

Vercel Functions cannot host this WebSocket relay. `/api/health` advertises this and the UI labels recorded turns honestly. The existing Vercel adapter stores SQLite in `/tmp`, and active dialogue state is process-local. Cold starts or separate instances can lose a session; expired sessions now fail explicitly instead of treating a correction as a new report. **For a reliable hackathon voice demo, run one persistent FastAPI worker with writable persistent storage behind HTTPS/WSS.** Scaling requires shared session storage and durable database infrastructure; this change does not pretend that temporary Vercel storage is durable.

The officer view has no authentication and is intended for synthetic hackathon data. Transcripts/drafts are stored before confirmation, and generated reply audio may be cached. There is no officer notification integration. Existing `.env`, `.vscode/` and the local bundle are not included in the change.
