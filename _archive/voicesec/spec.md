# VoiceSec War Room: spec.md

> Agent-ready build spec for **HackOdisha 6.0** (Devfolio). Owner: Arshad Ali (Aral-549). Written Sat 12 Dec 2026, ~14:00 IST. Submission deadline: **Sun 13 Dec 2026, ~12:00 IST** (about 22 h away; plan below budgets 20 h and keeps a buffer).
> Everything marked **VERIFIED** was read from the vendor's own docs/pages on 12 Dec 2026 or run on this box. Everything marked **TODO(from portal)** sits behind a login and must be copied from the vendor dashboard by Arshad. **Do not invent endpoints, flags, header names or SDK methods that are not in this file.**

---

## 0. Read First (caveats that change the design)

### 0.1 Five facts that override the original pitch

1. **ArgosX does not scan a pasted GitHub repo.** It is a black-box tester of a *deployed, publicly reachable URL*. Its own pages say "No source code", "We test the running, deployed app, not a static read of your code", and the MCP says the URL "must be publicly reachable; localhost / private URLs are rejected". So "paste a repo, ArgosX flags its vulns" is **not possible as written**.
   **Design response:** source-level findings come from VoiceSec's own **static scanner** (section 6.3). ArgosX is used in two honest roles: (a) **Most Secure Build**: scan VoiceSec War Room's *own* deployed URL and ship the report; (b) **optional live-URL enrichment**: if the pasted repo has a deployed URL, run ArgosX on it and merge those findings (badge "ArgosX live scan"). The UI must never label static findings as ArgosX.
2. **Graphify's hosted MCP uses OAuth only ("no API key")**, so a backend cannot call it unattended. **Design response:** the backend uses the official open-source CLI (**PyPI package `graphifyy`, command `graphify`, Apache 2.0**), which parses locally and writes `graphify-out/graph.json`. Tested on this box (section 0.3). Optionally also connect the hosted MCP in Arshad's *own* coding agent during the build and mention it in the README.
3. **Gnani speech REST does not accept WebM.** Browsers' `MediaRecorder` produces WebM/Opus (Chrome) or Ogg (Firefox). Accepted: WAV, MP3, OGG, FLAC, AAC, M4A. **Design response:** encode 16 kHz mono PCM16 **WAV in the browser** (AudioWorklet), 30 s max per clip.
4. **Gnani rate limit is 1 request/second per key** (Free and Pay-as-you-go), 20 concurrent WebSockets. TTS must be a **sequential, sentence-by-sentence queue**, not parallel.
5. **Prune needs a provider key in its vault.** Prune routes and caches; it does not supply a free model. You still need one provider key with free quota or credits (TODO(from portal)). Also, Prune's **Shield blocks secrets, PII and prompt-injection-looking text before the provider**, and this app feeds it other people's code. Redact first, and handle `X-Prune-Shield-Code` (section 7.4).

### 0.2 NEEDS CLARIFICATION (Arshad, before H1)

| # | Question | Default if unanswered |
|---|---|---|
| Q1 | Which provider key will sit in the Prune vault (free tier / event credits)? | OpenRouter or Gemini key; model strings set in env, see section 7.4 |
| Q2 | Is the hackathon track "Graphify" satisfied by the open-source CLI, or does the judge expect the hosted product? | CLI in backend + hosted MCP shown in README; ask organizers on Discord/Devfolio at H0 |
| Q3 | What is the exact ArgosX event code / coupon (**`HACKODISHA-6`** was given in the brief but is NOT on any public page I could read)? Is it an `event_code` for the leaderboard, a Pro coupon, or both? | Treat as unknown: TODO(from https://getargosx.com/events/hackodisha-6 after sign-in) |
| Q4 | Gnani "5,000 hackathon credits": where are they redeemed? | TODO(from Gnani API dashboard) |
| Q5 | Where does the FastAPI backend run on demo day (needs a public URL for ArgosX only if you scan the API too)? | Web on Vercel (public URL for ArgosX). API on Arshad's PC behind a tunnel (cloudflared/ngrok), `API_BASE_URL` env |
| Q6 | Demo language: English only or Hindi + English? | en-IN primary, hi-IN as a 10-second flourish |

### 0.3 What I ran on this box today (so it is TESTED, not guessed)

- `uv tool install graphifyy` then `graphify --version` gives **0.9.129**.
- `graphify extract . --code-only` on a 5-file Python+TS sample: **1.5 s**, wrote `graphify-out/graph.json` (13 nodes, 19 edges, 3 communities), **no API key needed**.
- `graph.json` top-level keys: `directed, multigraph, graph, nodes, links, hyperedges` (NetworkX node-link; edges are under **`links`**).
  - Node sample: `{"id":"api_auth_verify","label":"verify()","_callable":true,"_origin":"ast","community":0,"file_type":"code","norm_label":"verify()","source_file":"api/auth.py","source_location":"L4"}`
  - Edge sample: `{"source":"api_auth_login","target":"api_auth_verify","relation":"calls","_origin":"ast","confidence":"EXTRACTED","confidence_score":1.0,"context":"call","source_file":"api/auth.py","source_location":"L7","weight":1.0}`
  - Graph also contains **file nodes** (e.g. `auth.py`, relation `contains`/`imports`) and **external nodes** (e.g. `sqlite3`). Docs warn fields vary by release: **the adapter must read defensively**.
- `graphify affected "verify" --depth 3` printed text (not JSON): `login() [calls] api/auth.py:L7`, `handler() [calls] api/main.py:L3`, `main.py [imports] api/main.py:L1`. Edges point caller -> callee, so **blast radius = reverse BFS** on `links`.
- `graphify explain` and `graphify god-nodes --top 3 --json` work. Exit codes for `query/path/explain`: `0` ok, `3` ambiguous name, `4` no match.
- `npx -y argosx-mcp` (v0.1.0) speaks MCP over stdio. **Newline-delimited JSON-RPC worked** (`initialize`, `tools/list`). Its **real tool schemas** are in section 7.2. I did NOT start a scan (needs a deployed URL).
- Current package versions (npm/PyPI, 12 Dec 2026): next 16.5.1, react 19.3.1, @xyflow/react 13.1.0, openai (npm) 7.74.0, fastapi 0.168.0, openai (PyPI) 3.68.0, httpx 0.29.0, pydantic 2.14.4, uvicorn 0.56.0, websockets 17.4, networkx 3.7, mcp (PyPI) 2.3.0. Pin what you install; run `npm view` / `pip index versions` again if H0 slips.

### 0.4 Sources (all fetched 12 Dec 2026)

| Tool | Page | Used for |
|---|---|---|
| Graphify | https://graphify.com/ , https://graphify.com/llms.txt , https://docs.graphify.com/llms.txt | positioning, hosted MCP = OAuth |
| Graphify | https://docs.graphify.com/open-source/configuration/cli.md | CLI commands/flags |
| Graphify | https://docs.graphify.com/concepts/outputs.md | graph.json layout (`links` vs `edges`) |
| Graphify | https://docs.graphify.com/open-source/features/mcp-tools.md | local MCP tools (`query_graph`, `get_node`, `get_neighbors`, `get_community` ...) |
| ArgosX | https://getargosx.com/ , /pricing , /faq , /methodology , /mcp , /hackathons-argosx , https://getargosx.com/events/hackodisha-6 , /llms.txt | scan model, MCP, leaderboard |
| ArgosX | npm `argosx-mcp@0.1.0` `tools/list` (run locally) | exact tool schemas |
| Gnani | https://docs.gnani.ai/llms.txt and the `.md` pages for introduction, STT REST, STT realtime, TTS REST, TTS realtime, limits | endpoints, auth, limits |
| Prune | https://www.withprune.com/ , /docs , /docs/hackathon , /docs/errors , /llms-full.txt | gateway URL, headers, receipts, Shield |

---

## 1. Overview

**One line:** paste a GitHub repo, see its code graph, hear a voice co-pilot walk through the blast radius of each security finding while the affected nodes light up, ask follow-ups by voice, and get a safe patch plus an **Intent Receipt**, with every LLM call routed through Prune and a live cost/cache meter.

**Goal (done = this works on stage):** `analyze(repo) -> graph + findings -> spoken blast-radius tour -> voice question -> patch + receipt -> Prune dashboard`, in under 90 seconds, with a cached fallback so the demo cannot fail.

**User stories**

1. As a judge, I paste a GitHub URL and within ~20 s see an interactive code graph with security findings pinned on nodes.
2. As a judge, I click (or say) "walk me through the worst one" and hear a plain-speech blast-radius explanation while exactly the affected nodes pulse in sync with the sentences.
3. As a developer, I ask "what breaks if I fix this?" by voice and get an answer that cites graph nodes.
4. As a developer, I say "patch it" and get a unified diff that passes `git apply --check` plus an **Intent Receipt** (what I asked, what changed, what it can affect, which model, signed Prune receipt).
5. As a judge, I see a live panel: calls, cache hits, routed-to-cheaper count, USD saved, last receipt signature.
6. As a security judge, I see VoiceSec's own ArgosX report and a hardening checklist.

### 1.1 Hackathon track alignment

| Track | How VoiceSec earns it | Evidence to show |
|---|---|---|
| **Open Track** | Whole product | 90 s demo + README |
| **Graphify** | Backend builds every graph with the official `graphify` CLI; blast radius = reverse traversal of its `links`; graph is the *UI* and the *LLM context* (small subgraph, not whole repo) | Graph view, "tokens: subgraph vs whole repo" counter |
| **ArgosX: Most Secure Build** | (a) ArgosX scans VoiceSec's own deployed URL, fixes applied, re-scanned, score on the board; (b) hardened clone/exec path; (c) secrets redacted before any LLM call | ArgosX report link/screenshot in `docs/security/`, hardening checklist in section 9 |
| **Gnani.ai: Voice AI** | Voice is the primary interface: STT (Prisma) in, TTS (Timbre) out, sentence-synced to graph highlights; en-IN + hi-IN | Live voice Q&A, Gnani dashboard usage |
| **Prune: Best Use of Prune** | 100% of LLM traffic through `https://api.withprune.com/v1`; per-feature headers; live telemetry from real `prune_metadata`; cached replay; Shield block handled gracefully | Metrics panel, signed receipt screenshot |

---

## 2. End-to-End Architecture Workflow

### 2.1 Diagram

```mermaid
flowchart LR
  subgraph Browser["Browser: Next.js + React Flow"]
    UI["Repo input / Graph canvas / Findings / Transcript"]
    MIC["Mic: AudioWorklet to 16k WAV"]
    PLAY["Audio queue + highlight scheduler"]
    MET["Prune metrics panel"]
  end
  subgraph API["FastAPI backend"]
    CLONE["RepoFetcher: safe shallow clone"]
    GFY["GraphifyAdapter: graphify extract, parse graph.json"]
    SCAN["StaticScanner: secrets + vuln rules"]
    BR["BlastRadius: reverse BFS on links"]
    ARGO["ArgosAdapter: MCP stdio, or JSON import"]
    ORCH["Orchestrator: narrate, answer, patch, receipt"]
    VOICE["GnaniAdapter: STT, TTS"]
    PRUNEC["PruneClient: OpenAI-compatible + metrics tap"]
    STORE[("In-memory + JSON files per analysisId")]
  end
  GH[("github.com public repo")]
  GFYCLI[["graphify CLI (graphifyy)"]]
  ARGOX[["ArgosX cloud scan of a deployed URL"]]
  GNANI[["Gnani api.vachana.ai"]]
  PRUNE[["Prune api.withprune.com/v1"]]
  LLM[["Provider key in Prune vault"]]

  UI -->|POST /api/analyze| CLONE --> GH
  CLONE --> GFYCLI --> GFY
  CLONE --> SCAN
  GFY --> BR
  SCAN --> BR
  ARGO <-->|start_audit / get_audit_result / get_finding_poc| ARGOX
  ARGO --> STORE
  BR --> STORE
  UI -->|SSE events + REST| STORE
  MIC -->|WAV| VOICE <--> GNANI
  VOICE --> ORCH
  ORCH --> PRUNEC --> PRUNE --> LLM
  PRUNEC --> MET
  ORCH -->|segments: text + nodeIds| PLAY
  PLAY -->|sentence text| VOICE
  VOICE -->|audio/wav| PLAY
```

```mermaid
sequenceDiagram
  participant U as Judge
  participant W as Web (Next.js)
  participant A as FastAPI
  participant G as graphify CLI
  participant P as Prune
  participant N as Gnani
  U->>W: paste https://github.com/org/repo
  W->>A: POST /api/analyze
  A->>A: shallow clone, size and path checks
  A->>G: graphify extract . --code-only
  G-->>A: graphify-out/graph.json
  A->>A: StaticScanner then pin findings to nodes then BlastRadius
  A-->>W: SSE: graph_ready, findings_ready
  U->>W: "Walk me through the worst one"
  W->>A: POST /api/voice/stt (WAV)
  A->>N: POST /stt/v3 (prisma-v3.0)
  N-->>A: transcript
  A->>P: chat.completions (redacted subgraph + finding)
  P-->>A: segments JSON + prune_metadata
  A-->>W: VoiceTurn(segments[{text,nodeIds}]) + metrics
  loop each segment, one TTS call per second at most
    W->>A: POST /api/voice/tts {text}
    A->>N: POST /api/v1/tts/inference
    N-->>W: audio/wav
    W->>W: play + pulse nodeIds
  end
  U->>W: "Patch it"
  W->>A: POST /api/analyze/{id}/patch
  A->>P: diff request
  A->>A: git apply --check in sandbox clone
  A-->>W: PatchProposal + IntentReceipt
```

### 2.2 Step-by-step data flow

1. **Input.** User pastes `https://github.com/{owner}/{repo}` (public only) and optionally a **live URL** of the deployed app. Backend validates with the allow-list regex in section 9.
2. **Fetch.** `git clone --depth 1 --no-tags` into `work/{analysisId}/repo` with hooks disabled, size and time caps. Nothing from the repo is ever executed.
3. **Graph.** `graphify extract . --code-only` (cwd = repo; env `GRAPHIFY_OUT` optional) then parse `graphify-out/graph.json` into `RepoGraph` (section 6.1). Collapse to a displayable subset (file nodes + top callables, cap 400 nodes).
4. **Scan.** StaticScanner walks tracked text files (skips binaries, `node_modules`, lockfiles, >512 KB), emits `SecurityFinding` with a **redacted** evidence snippet. Optional ArgosX live scan runs in parallel if a live URL was given.
5. **Pin + blast radius.** Each finding is mapped to the nearest enclosing graph node (same `source_file`, greatest `source_location` line <= finding line, else the file node). `BlastRadius` = reverse BFS over `links` (relations `calls, imports, imports_from, references, inherits, uses` etc.), depth <= 4, node cap 60, ranked by distance and degree.
6. **Narrate.** For the selected finding, build a **small prompt**: redacted finding + <= 40 subgraph nodes/edges. Call Prune (`X-Prune-Feature-Id: narrate`). Model returns JSON `segments[]`, each `{text, nodeIds[]}` (<= 220 chars each, so TTS stays well under the 2,048 char limit).
7. **Speak + light up.** Browser queues segments; for each: `POST /api/voice/tts` (Gnani Timbre) then play, and at playback start pulse that segment's `nodeIds` in React Flow. Gap >= 1 s between TTS calls (rate limit). If TTS fails: show captions and use `window.speechSynthesis` as the fallback voice (browser built-in).
8. **Voice follow-up.** Push-to-talk to WAV to `/api/voice/stt` (Gnani) to transcript to **intent router** (keyword rules first: "patch|fix|apply" => patch; "what breaks|affected|impact" => blast; else Q&A; LLM classify only if rules fail) to answer/patch.
9. **Patch + Intent Receipt.** LLM returns a unified diff for **only the files in the blast radius's top-3**. Backend runs `git apply --check` in the throwaway clone (and optionally re-runs the scanner on the patched file to prove the finding disappeared). Backend assembles `IntentReceipt` (hash of diff, spoken intent, nodes touched, model, Prune `receipt_signature`).
10. **Telemetry.** Every Prune response (body `prune_metadata` + `X-Prune-*` headers) is tapped by `PruneClient` into `PruneMetrics`; the web panel polls `GET /api/metrics` every 2 s (or listens on SSE).
11. **Safety net.** Any stage that fails flips the UI to the **cached fixture** for the demo repo (section 8.5), clearly labelled "replay", so the judge never sees a stack trace.

---

## 3. Tech Stack and Monorepo

**Frontend:** Next.js (App Router) + React 19 + TypeScript, **React Flow (`@xyflow/react`)**, optional `@dagrejs/dagre` for layout, Tailwind (or plain CSS modules; keep it simple). **Backend:** Python 3.11+ (box has 3.13.5), FastAPI + uvicorn, `httpx`, `pydantic`, `openai` (PyPI) for the Prune client, `uv` for env. **CLIs:** `graphify` (via `uv tool install graphifyy`), `git`, optional `npx -y argosx-mcp`. No database: JSON files and in-memory dict.

```text
voicesec-war-room/
  spec.md                       # this file
  README.md                     # run commands, track mapping, screenshots (H19)
  .env.example                  # names only, never values
  .gitignore                    # .env*, work/, graphify-out/, node_modules/
  Makefile                      # make dev | make test | make fixtures | make scan-self
  apps/
    web/                        # Next.js
      next.config.ts            # security headers (section 9)
      app/
        page.tsx                # repo input + layout
        api/health/route.ts     # { ok: true } for ArgosX / uptime
      components/
        GraphCanvas.tsx         # React Flow, pulse/highlight API
        FindingsPanel.tsx
        VoiceDock.tsx           # PTT button, waveform, captions
        PruneMeter.tsx
        IntentReceiptCard.tsx
        DiffView.tsx
      lib/
        types.ts                # section 6 contracts (hand-written, mirror of pydantic)
        api.ts                  # typed fetch wrappers + SSE
        wav.ts                  # AudioWorklet to 16k mono PCM16 WAV
        audioQueue.ts           # sequential TTS playback + highlight scheduler
      public/worklets/pcm-recorder.js
    api/                        # FastAPI
      pyproject.toml
      app/
        main.py                 # app factory, CORS, routers, /api/health
        settings.py             # env parsing, fails fast on missing keys unless DEMO_MODE=1
        schemas.py              # pydantic mirror of section 6
        routers/{analyze,voice,metrics,argosx}.py
        services/
          repo_fetcher.py
          graphify_adapter.py   # run CLI, parse graph.json defensively
          static_scanner.py     # rules in section 6.3
          blast_radius.py
          argos_adapter.py      # MCP stdio JSON-RPC + import fallback
          gnani_adapter.py
          prune_client.py       # OpenAI-compatible + metrics tap
          orchestrator.py       # narrate / answer / patch / receipt
          redact.py
        tests/                  # pytest, see section 8 checks
  fixtures/
    demo-target/                # seeded vulnerable repo contents (FAKE secrets only)
    demo-target.graph.json
    demo-target.findings.json
    demo-target.narration.json
    audio/*.wav                 # pre-generated TTS for the demo script
    argosx.sample.json          # shape of an imported ArgosX result
  docs/
    security/argosx-report.md   # link + screenshot + findings fixed
    security/hardening.md       # section 9 checklist, ticked
    demo-script.md
```

---

## 4. Environment and Run Commands

### 4.1 Env vars (names only; real values live in `.env`, never committed)

| Var | Side | Example / default | Source |
|---|---|---|---|
| `PRUNE_API_KEY` | api | `prune_...` | Prune dashboard, Connect > API Keys (TODO(from portal): https://app.withprune.com) |
| `PRUNE_BASE_URL` | api | `https://api.withprune.com/v1` | VERIFIED |
| `PRUNE_MODEL_FAST` / `PRUNE_MODEL_STRONG` | api | TODO(from portal): model strings valid for the provider you vaulted. Docs only show `gpt-4o`, `gpt-4o-mini` as examples | Prune dashboard |
| `GNANI_API_KEY` | api | key string | Gnani API dashboard (TODO(from portal): URL) |
| `GNANI_STT_URL` | api | `https://api.vachana.ai/stt/v3` | VERIFIED |
| `GNANI_TTS_URL` | api | `https://api.vachana.ai/api/v1/tts/inference` | VERIFIED |
| `GNANI_VOICE` | api | `Shivani` (appears in Gnani's own Timbre v3.0 examples; full list: docs.gnani.ai "Available Voices") | VERIFIED example |
| `ARGOSX_CAMPAIGN` | api | `voicesec-war-room` | MCP page says to set it |
| `ARGOSX_API_KEY` | api, optional | `axk_live_...` (Pro only) | getargosx.com profile page after Pro/coupon |
| `ARGOSX_EVENT_CODE` | api, optional | TODO(from https://getargosx.com/events/hackodisha-6) | Q3 |
| `GRAPHIFY_BIN` | api | `graphify` (path to CLI) | tested |
| `WORK_DIR` | api | `./work` (git-ignored) | |
| `ALLOWED_ORIGINS` | api | `http://localhost:3000,https://<your-vercel-app>` | |
| `DEMO_MODE` | api | `0` or `1` (1 = serve fixtures only, no network) | |
| `NEXT_PUBLIC_API_BASE_URL` | web | `http://localhost:8000` | **never put a secret in any NEXT_PUBLIC_ var** (ArgosX scans bundles for leaked keys) |

### 4.2 Commands (exact)

```bash
# one-time
uv tool install graphifyy && export PATH="$HOME/.local/bin:$PATH" && graphify --version   # expect 0.9.x
cd apps/api && uv venv && uv pip install -e . && cd ../..
cd apps/web && npm install && cd ../..
cp .env.example .env   # fill values by hand

# dev
make dev          # runs: uvicorn app.main:app --reload --port 8000  and  next dev  (two processes)
make test         # pytest apps/api  and  tsc --noEmit + next build in apps/web
make fixtures     # regenerates fixtures/* from fixtures/demo-target (needs keys unless DEMO_MODE=1)
make scan-self    # runs hygiene + deep ArgosX scan on $WEB_PUBLIC_URL via argosx-mcp, saves docs/security/argosx-latest.json
```

---

## 5. Backend API (FastAPI, base `/api`)

All bodies JSON unless stated. All IDs are opaque strings. Errors: `{ "error": { "code": string, "message": string } }` with proper HTTP status. Every route is rate-limited per IP (simple in-memory token bucket).

| Method + path | Request | Response | Notes |
|---|---|---|---|
| `GET /api/health` | | `{ ok, demoMode, sponsors: { graphify, argosx, gnani, prune: "ok"/"degraded"/"off" } }` | Used by the UI badge row and by uptime checks |
| `POST /api/analyze` | `{ repoUrl, liveUrl? }` | `{ analysisId }` (202) | Starts pipeline; 400 if URL fails allow-list |
| `GET /api/analyze/{id}` | | `{ status: "queued"/"cloning"/"graphing"/"scanning"/"ready"/"failed", progress: 0-1, error? }` | |
| `GET /api/analyze/{id}/events` | | **SSE** events: `status`, `graph_ready`, `findings_ready`, `argosx_ready` | one stream per client |
| `GET /api/analyze/{id}/graph` | | `RepoGraph` | |
| `GET /api/analyze/{id}/findings` | | `SecurityFinding[]` sorted worst-first | |
| `GET /api/analyze/{id}/blast/{findingId}` | | `BlastRadius` | pure compute, no LLM |
| `POST /api/analyze/{id}/narrate` | `{ findingId, lang: "en-IN"/"hi-IN" }` | `VoiceTurn` (assistant turn with segments) | Prune call, feature `narrate` |
| `POST /api/voice/stt` | multipart: `audio_file` (WAV, <= 30 s), `lang?` | `{ transcript, detectedLanguage? }` | proxies Gnani `/stt/v3` |
| `POST /api/voice/tts` | `{ text (<= 600 chars), lang, voice? }` | `audio/wav` binary | proxies Gnani TTS; **serialize calls, >= 1 s apart** |
| `POST /api/analyze/{id}/turn` | `{ transcript, focusFindingId?, lang }` | `VoiceTurn` | intent router, then answer or patch |
| `POST /api/analyze/{id}/patch` | `{ findingId, instruction? }` | `{ patch: PatchProposal, receipt: IntentReceipt }` | feature `patch` |
| `GET /api/analyze/{id}/receipt/{patchId}` | | `IntentReceipt` | downloadable JSON |
| `GET /api/metrics?analysisId=` | | `PruneMetrics` | omit id for global |
| `POST /api/argosx/import` | ArgosX result JSON (any shape, see 7.2) | `{ imported: n }` | fallback path |
| `POST /api/argosx/scan` | `{ url, mode: "deep"/"hygiene" }` | `{ cycleId }` then results arrive by SSE `argosx_ready` | only for URLs on an allow-list (own app + user-supplied liveUrl) |
| `GET /api/demo/fixture` | | `{ analysisId }` | loads cached analysis (section 8.5) |

---

## 6. Core Data Contracts

TypeScript is the source of truth for the web; `apps/api/app/schemas.py` mirrors it in pydantic. A pytest (`test_contracts.py`) must load every fixture JSON through the pydantic models; a `tsc` check must load them through the TS types.

### 6.1 TypeScript contracts (`apps/web/lib/types.ts`)

```ts
export type Severity = "critical" | "high" | "medium" | "low" | "info";
export type FindingSource = "static" | "argosx";
export type Lang = "en-IN" | "hi-IN";

// ---- RepoGraph (normalized from graphify-out/graph.json; fields in raw file vary by release) ----
export interface GraphNode {
  id: string;                    // raw Graphify node id, e.g. "api_auth_verify"
  label: string;                 // e.g. "verify()" or "auth.py"
  kind: "file" | "function" | "class" | "external" | "other";
  file?: string;                 // raw source_file
  line?: number;                 // parsed from source_location "L4" -> 4
  community?: number;
  degree: number;                // computed
  findingIds: string[];          // findings pinned here
}
export interface GraphEdge {
  id: string;                    // "source|relation|target|n"
  source: string;
  target: string;
  relation: string;              // raw: calls, imports, contains, references, ...
  confidence?: "EXTRACTED" | "INFERRED" | "AMBIGUOUS";
  confidenceScore?: number;
}
export interface RepoGraph {
  analysisId: string;
  repo: { url: string; owner: string; name: string; commit?: string };
  generatedWith: { tool: "graphify"; version?: string };
  stats: { rawNodes: number; rawEdges: number; shownNodes: number; shownEdges: number; truncated: boolean };
  nodes: GraphNode[];
  edges: GraphEdge[];
}

// ---- SecurityFinding ----
export interface SecurityFinding {
  id: string;                    // stable: sha1(ruleId|file|line|evidenceHash).slice(0,12)
  source: FindingSource;         // "static" = VoiceSec scanner, "argosx" = ArgosX live scan
  ruleId: string;                // e.g. "SEC-002" or ArgosX finding id
  title: string;
  severity: Severity;
  category: "secret" | "injection" | "crypto" | "config" | "access-control" | "exposure" | "other";
  file?: string;
  line?: number;
  evidence: string;              // REDACTED snippet, max 240 chars; never raw secrets
  nodeId?: string;               // pinned graph node
  recommendation?: string;
  externalUrl?: string;          // e.g. ArgosX report link
  raw?: unknown;                 // untouched vendor payload for imports (not sent to LLM)
}

// ---- BlastRadius ----
export interface BlastRadius {
  findingId: string;
  originNodeId: string;
  depthLimit: number;            // default 4
  truncated: boolean;
  impacted: Array<{ nodeId: string; distance: number; viaRelation: string; path: string[] }>; // path = node ids origin..node
  edgesOnPaths: string[];        // GraphEdge.id values to animate
  files: string[];               // distinct files impacted
  summary: { nodes: number; files: number; maxDistance: number };
}

// ---- VoiceTurn ----
export interface VoiceSegment { text: string; nodeIds: string[]; edgeIds?: string[] }
export interface VoiceTurn {
  id: string;
  role: "user" | "assistant";
  lang: Lang;
  transcript?: string;           // user turn: STT result
  intent?: "walkthrough" | "explain" | "blast" | "patch" | "other";
  segments?: VoiceSegment[];     // assistant turn: each <= 220 chars
  findingId?: string;
  fallbackUsed?: "cached" | "browser-tts" | "rules-intent";
  prune?: PruneCallReceipt;      // receipt for the call that produced this turn
  createdAt: string;             // ISO
}

// ---- PatchProposal + IntentReceipt ----
export interface PatchProposal {
  id: string;
  findingId: string;
  unifiedDiff: string;
  files: string[];
  appliesCleanly: boolean;       // result of git apply --check in the sandbox clone
  findingResolved?: boolean;     // scanner re-run on patched files found no match for the rule
  explanation: string;
  risk: "low" | "medium" | "high";
  prune?: PruneCallReceipt;
}
export interface IntentReceipt {
  id: string;
  version: 1;
  createdAt: string;
  repo: { url: string; commit?: string };
  spokenIntent: string;          // STT transcript or typed instruction
  findingId: string;
  blastRadius: { nodes: number; files: string[] };
  patch: { sha256: string; files: string[]; appliesCleanly: boolean; findingResolved?: boolean };
  model: { requested?: string; routed?: string };
  prune: { receiptSignature?: string; receiptSigningKeyId?: string; cacheHit?: boolean };
  verifyHint: "Verify the Prune signature at https://www.withprune.com/verify";
}

// ---- PruneMetrics ----
export interface PruneCallReceipt {
  feature: "narrate" | "qa" | "patch" | "intent";
  cacheHit: boolean;
  cacheType?: string;            // from X-Prune-Cache-Type
  originalModel?: string;
  routedModel?: string;
  routeApplied?: boolean;
  tokensSaved?: number;
  costWithPruneUsd?: number;     // read defensively, see 7.4
  costWithoutPruneUsd?: number;
  shieldCode?: string;           // set if blocked
  receiptSignature?: string;
  receiptSigningKeyId?: string;
  at: string;
}
export interface PruneMetrics {
  analysisId?: string;
  calls: number;
  cacheHits: number;
  routedCalls: number;
  shieldBlocks: number;
  tokensSaved: number;
  costWithPruneUsd: number;
  costWithoutPruneUsd: number;
  savedUsd: number;              // max(0, without - with)
  byFeature: Record<string, { calls: number; cacheHits: number }>;
  last: PruneCallReceipt[];      // newest first, max 10
}
```

### 6.2 Normalization rules (GraphifyAdapter)

- Read edges from `links`, and fall back to `edges` if `links` is absent (docs say both exist in the wild).
- `kind`: `file` when `label` ends with a known source extension and no `_callable`; `function`/`class` when `_callable` or label ends with `()` / capitalized class heuristics; `external` when `source_file` is missing.
- `line`: `parseInt(source_location.replace(/^L/, ""))`, else undefined.
- Display subset: keep file nodes + callables with `degree >= 1`; always keep nodes pinned by findings and every node in the *selected* blast radius; cap total at 400 (set `stats.truncated`).
- Never trust field presence; unknown fields are ignored. Unit test with the sample JSON in section 0.3 and with a graph that uses `edges`.

### 6.3 StaticScanner rules (VoiceSec's own; not a vendor feature)

| ID | Detects | Pattern idea | Severity |
|---|---|---|---|
| SEC-001 | AWS access key id | `AKIA[0-9A-Z]{16}` | critical |
| SEC-002 | Stripe live secret | `sk_live_[0-9a-zA-Z]{16,}` | critical |
| SEC-003 | GitHub token | `gh[pousr]_[A-Za-z0-9]{36,}` | critical |
| SEC-004 | Private key block | `-----BEGIN (RSA \|EC \|OPENSSH \|)PRIVATE KEY-----` | critical |
| SEC-005 | Generic hard-coded secret | name matches `(secret\|token\|passw(or)?d\|api[_-]?key)` assigned a quoted literal >= 16 chars, Shannon entropy > 3.5, not a placeholder | high |
| SEC-006 | Committed env file | tracked file named `.env` / `.env.local` with `KEY=value` lines | high |
| VUL-001 | SQL injection | `execute(` / `query(` with f-string, `%`-format or `+` concatenation of a variable | high |
| VUL-002 | Code eval | `eval(` / `exec(` / `new Function(` on non-literal | high |
| VUL-003 | Shell injection | `subprocess` with `shell=True` + variable, `os.system(var)`, `child_process.exec(var)` | high |
| VUL-004 | DOM XSS sink | `dangerouslySetInnerHTML`, `.innerHTML =` with non-literal | medium |
| VUL-005 | Unsafe deserialization | `pickle.loads`, `yaml.load(` without SafeLoader | high |
| VUL-006 | Permissive CORS | `allow_origins=["*"]` together with `allow_credentials=True` | medium |
| VUL-007 | TLS verification off | `verify=False`, `rejectUnauthorized: false` | medium |
| VUL-008 | Service-role key in client bundle | `NEXT_PUBLIC_` / `VITE_` var whose name contains `SERVICE_ROLE` or `SECRET` | high |

Rules: regex + light context only. Each rule has a positive and a negative fixture test. If gitleaks/semgrep/bandit happen to be on PATH, the scanner **may** also parse their JSON, but they are **not required** (none were installed on this box). Evidence is redacted by `redact.py` (keep first 4 chars, then `••••`). Be honest in the UI: "VoiceSec static scan, pattern-based, not a full SAST".

---

## 7. Sponsor Integration Specs

### 7.1 Graphify (open-source CLI in the backend)

- **Install (VERIFIED + tested):** `uv tool install graphifyy` (command `graphify`; also installs `graphify-mcp`). Python 3.11.5 to 3.14. Docs warn the official sources are PyPI `graphifyy` and github.com/Graphify-Labs/graphify; `graphify.net` is not affiliated.
- **Build graph (VERIFIED + tested):** `graphify extract . --code-only` run with `cwd = repo clone`. No model or API key. Output `graphify-out/graph.json`. Useful flags: `--exclude PATTERN` (repeatable, root-anchored), `--out DIR`, `--max-workers N`, `--force`, `--no-cluster`. Run with a **60 s timeout**, `subprocess` list args (no shell).
- **Do NOT use** in the hot path: `graphify extract` without `--code-only` (needs a model/provider), `graphify hook install` (edits git hooks in the clone), `graphify install` (edits agent config).
- **Blast radius:** computed in Python by reverse BFS on `links` (deterministic, JSON in/out). Cross-check in tests against `graphify affected "<label>" --depth N` (text output, tested) so the claim "Graphify-derived" holds. Local MCP tools exist (`query_graph`, `get_node`, `get_neighbors`, `get_community`, import-cycle tool) but are **not needed**.
- **Extras worth one line each in the UI:** `graphify cycles --json` (import cycles) and `graphify god-nodes --top 5 --json` (most-connected nodes) as "risk hubs". Both tested to run; optional.
- **Edge confidence:** show `EXTRACTED` edges solid and `INFERRED` dashed in React Flow (VERIFIED semantics: EXTRACTED = read from syntax tree, INFERRED = judgment with a score).
- **Adapter interface (Python):**
```python
class GraphProvider(Protocol):
    async def build(self, repo_dir: Path, out_dir: Path) -> RepoGraph: ...
# impls: GraphifyCliProvider (default), FixtureGraphProvider (DEMO_MODE / failure fallback)
```
- **Hosted MCP (optional, dev-side only):** https://api.graphify.com/mcp (Streamable HTTP, OAuth scope `graphify:query`). Arshad can connect it to his own coding agent to explore this repo while building. The "free up to 3 repos" figure from the brief was **not found on the pages I read**; do not quote it.
- **Fallback:** CLI missing or fails => `FixtureGraphProvider` loads `fixtures/demo-target.graph.json` and the UI shows "replay".

### 7.2 ArgosX (black-box scanner of deployed URLs)

**VERIFIED mechanics**
- Scans a **deployed, public URL**; free **Quick** (instant) and **Deep** (<2 min, up to 15 logged-out pages) never sign in; **Pro** ($49/mo or $29/scan) signs in with test accounts (~15 min; reviewed report within 24 h); **Human-Reviewed** $249. Free scans are rate limited and read-only. ArgosX cannot scan `localhost` or private addresses.
- **Event page** https://getargosx.com/events/hackodisha-6: "Scores come from checks that pass or fail: exposed databases and keys, security headers, and privacy signals on the public surface." Scores are provisional until judging. Awards: Most Secure Build (Human-Reviewed scan), two runner-ups (5 Pro AI scans each), revealed at Demo Day. Leaderboard is **opt-in** and shows app name and score only (hackathons page).
- **MCP server:** `npx -y argosx-mcp` (v0.1.0), stdio. Config: env `ARGOSX_CAMPAIGN` (and optional `ARGOSX_API_KEY` for Pro). **Exact tools (from `tools/list`, run today):**

| Tool | Input | Notes |
|---|---|---|
| `start_audit` | `url` (string, required), `mode` (`"deep"` default, or `"hygiene"`), `event_code` (optional), `api_key` (optional, `axk_live_...`) | `deep` returns a `cycle_id` at once and runs 30-90 s; `hygiene` is synchronous (<20 s), HTTP-only, returns a **letter grade** with no cycle id. An `event_code` on a **hygiene** scan enters that event's leaderboard ("Hygiene Snapshots tier") for a passing app on a PaaS/staging URL |
| `get_audit_result` | `cycle_id` (required), `api_key` (optional) | poll; when done returns VibeScore, red/yellow/green verdict, severity counts, top findings |
| `get_finding_poc` | `cycle_id`, `finding_id` (required), `api_key` | evidence + fix prompt for one finding |

- **Output shapes are NOT documented**: `TODO(from first real scan)`. The adapter therefore stores the raw tool result (`content[].text`), tries `json.loads`, and falls back to keeping text. Map severities defensively (`critical|high|medium|low|info|red|yellow|green`).
- **GitHub Action** exists ("Add the ArgosX GitHub Action to your CI") but its name and inputs are **TODO(from portal)**; do not rely on it.
- **No documented scan REST API and no documented JSON/PDF export.** So: use MCP (automatable) **and** a manual **import** path.

**Adapter interface**
```python
class ArgosProvider(Protocol):
    async def scan(self, url: str, mode: Literal["deep", "hygiene"], event_code: str | None) -> ArgosResult: ...
    async def poc(self, cycle_id: str, finding_id: str) -> str: ...
# impls: ArgosMcpStdioProvider (spawns "npx -y argosx-mcp", newline-delimited JSON-RPC, tested for initialize + tools/list),
#        ArgosImportProvider (POST /api/argosx/import: accepts whatever the portal/MCP produced, stores raw, extracts best-effort title/severity),
#        NullProvider (returns an "ArgosX unavailable" status; static scanner still works)
```
- Protocol sequence to implement (as tested): spawn process => send `initialize` (`protocolVersion "2024-11-05"`) => send notification `notifications/initialized` => `tools/list` => `tools/call` with `{ name, arguments }`. One process per scan, 150 s overall timeout, kill on timeout. Do not log the API key.
- **Most Secure Build plan (this is where the track is won):**
  1. H0.5: sign in on the event page, apply the code/coupon from Q3 (TODO(from portal)).
  2. H15-16: deploy the web app, run **hygiene** (with `event_code` if confirmed) and **deep** on the public URL. Save raw output to `docs/security/argosx-latest.json`.
  3. Fix every finding it reports; re-scan; commit before/after to `docs/security/argosx-report.md` with the score.
  4. Optional: one Pro scan on the app (needs a test login; VoiceSec has no login, so Pro adds little: say so honestly).
- **Fallback:** MCP/network failure => paste or upload the result from the web UI via `/api/argosx/import`; the demo then shows the saved report and the live board.

### 7.3 Gnani.ai (STT + TTS; no Gnani LLM in this app)

**VERIFIED**
- Base URL `https://api.vachana.ai`. Auth header on **every** request: `X-API-Key-ID: <key>`. Missing/invalid => `401`.
- **STT REST:** `POST /stt/v3`, `multipart/form-data` fields `audio_file`, `model` (`prisma-v3.0` or `prisma-v2.5`, default v2.5), `language_code` (`indic-auto`, one code, or up to 4 comma-separated like `hi-IN,en-IN` on v3.0). Clip <= **30 s**, formats WAV/MP3/OGG/FLAC/AAC/M4A, auto-converted to 16 kHz mono. Response: `{ success, request_id, transcript, model, detected_language_code, processing_time, end_to_end_latency }` (`truncated: true` possible). Empty transcript is not an error. Under ~1 s utterances are least reliable.
- **STT Realtime (optional):** `wss://api.vachana.ai/stt/v3/stream`; settings are **HTTP headers on the upgrade request** (`x-api-key-id`, `model`, `language_code`, `x-sample-rate`); audio = raw 16-bit mono PCM in **1,024-byte frames**; send `{"type":"commit"}` to flush; server sends `connected`, `speech_start`, `processing`, `transcript` (`text`, `is_final`). **Browsers cannot set custom WebSocket headers**, so a realtime path needs a backend proxy. **Out of scope for MVP** (push-to-talk + REST is enough).
- **TTS REST:** `POST /api/v1/tts/inference` JSON `{ text, voice, model: "timbre-v3.0", language, audio_config: { sample_rate, container } }`, returns **binary audio** (not JSON), content type follows `container` (`wav`, `mp3`, `ogg`, `raw`, `mulaw`, `alaw`). `text` <= **2,048 chars**; `language` in `hi-IN, en-IN, ta-IN, te-IN, kn-IN, ml-IN, mr-IN, pa-IN, bn-IN, gu-IN, auto`; Timbre v3.0 `speed` in 0.8, 1.0, 1.2. Voices are per model (a v2.5 voice on v3.0 returns `400`). Use `sample_rate: 24000`, `container: "wav"` (any listed rate is allowed; 24000 keeps payloads small).
- **TTS Realtime (optional):** `wss://api.vachana.ai/api/v1/tts` with `X-API-Key-ID` header; messages `audio` (base64 in `data.audio`), `complete`, `error`. Also needs a backend proxy. **Out of scope.**
- **Limits:** 1 request/second and 20 concurrent WebSockets per key (Free and PAYG); `429 RATE_LIMITED` with **no Retry-After header**: back off 1.2 s, 2 retries. Billing (for awareness, if credits run out): STT Rs 20 per hour of audio, TTS Rs 18 per 10,000 characters (excl. GST). "5,000 hackathon credits" is unverified: Q4.
- **Python SDK** `gnani-vachana` exists (`from gnani.stt import GnaniSTTClient`, `from gnani.tts import GnaniTTSClient`), but this spec uses plain `httpx` calls above so nothing depends on SDK behavior. There is also an official `gnani-mcp` (`uvx gnani-mcp`) for Arshad's own agent; not part of the app.

**Adapter interface**
```python
class SpeechProvider(Protocol):
    async def transcribe(self, wav: bytes, lang_hint: str | None) -> Transcript: ...      # POST /stt/v3
    async def synthesize(self, text: str, lang: str, voice: str | None) -> bytes: ...     # POST /api/v1/tts/inference
# impls: GnaniSpeechProvider (httpx, global asyncio.Semaphore(1) + >=1.0 s spacing between calls),
#        FixtureSpeechProvider (pre-generated WAVs from fixtures/audio, keyed by sha1 of text; transcripts keyed by demo phrase)
```
- **Browser audio:** AudioWorklet captures mic at the context rate, downsample to 16 kHz, mono, PCM16, wrap in a 44-byte WAV header (`lib/wav.ts`). Hard stop at 25 s. Reject clips under 0.5 s in the UI.
- **TTS sync contract:** the web app plays segment *i* and calls `GraphCanvas.pulse(nodeIds_i)` on the audio `play` event; it requests TTS for *i+1* while *i* plays, never closer than 1 s to the previous request.
- **Fallbacks, in order:** retry => cached WAV in `fixtures/audio` (demo repo only) => `window.speechSynthesis` (label "browser voice") => captions only. STT failure => text box "type instead" (same `/turn` endpoint).

### 7.4 Prune (every LLM call)

**VERIFIED**
- OpenAI-compatible gateway: base URL `https://api.withprune.com/v1`; auth `Authorization: Bearer prune_...` (the OpenAI SDK sets it from `api_key`). The provider key is saved once in the dashboard vault (Connect > Providers), the Prune key under Connect > API Keys. Signup via **https://www.withprune.com/hackodisha** so traffic is attributed; coupons redeem at Dashboard > Billing > Redeem coupon.
- Python: `OpenAI(base_url="https://api.withprune.com/v1", api_key=os.environ["PRUNE_API_KEY"])`. TypeScript uses `baseURL`. The body of each non-streaming response has a `prune_metadata` object: `cache_hit, original_model, route_applied, routed_model, original_tokens, optimized_tokens, tokens_saved, optimizations_applied[], pii_shield{active, fields_masked}, receipt_signature, receipt_signing_key_id`. Homepage also says live receipts carry `cost_without_prune_usd` and `cost_with_prune_usd` (exact nesting not shown: read from the top level of `prune_metadata` **and** one level down, default 0; confirm at H0.5 with a real call).
- **Response headers:** `X-Prune-Provider`, `X-Prune-Cache-Hit`, `X-Prune-Cache-Type`, `X-Prune-Cost-Saved`, `X-Prune-Route-Applied`, and when routed `X-Prune-Original-Model`, `X-Prune-Routed-Model`, `X-Prune-Route-Reason`. Blocked calls: `X-Prune-Shield-Code`, `X-Prune-Shield-Action`, `X-Prune-Docs-Url` and JSON body `{ code, error, message, docs_url }`.
- **Request headers (optional, VERIFIED):** `X-Prune-Feature-Id` (we send `narrate` / `qa` / `patch` / `intent`), `X-Prune-Customer-Id` (we send the `analysisId`), `X-Prune-Run-Id` + `X-Prune-Run-Budget-Usd` + `X-Prune-Max-Steps` (agent budgets; use for the patch flow: budget 0.25 USD, 4 steps), `X-Prune-Cache: off | exact | normalized | semantic`.
- **Not supported:** OpenAI **Responses API** (`client.responses.create`); Bedrock with `stream=true` (501). Use **`chat.completions`, non-streaming**.
- **Plan:** Free = 15,000 proxied requests/month or 14 days from first Optimize receipt, no card. Default rate limit **60 req/min per key**. Errors: `401` bad Prune key, `402` plan limit, `429` rate limit or Shield cap, `502` bad provider key or model name.
- Verify any signed receipt at https://www.withprune.com/verify.

**Implementation rules**
```python
raw = client.chat.completions.with_raw_response.create(
    model=settings.PRUNE_MODEL_FAST,
    messages=messages, temperature=0, max_tokens=600,
    extra_headers={"X-Prune-Feature-Id": "narrate", "X-Prune-Customer-Id": analysis_id},
)
headers = raw.headers          # for X-Prune-* values
resp = raw.parse()             # pydantic ChatCompletion
meta = resp.model_dump().get("prune_metadata") or {}
metrics.record(feature="narrate", headers=headers, meta=meta)
```
- **Cache-friendly prompts:** `temperature=0`, fixed system prompt, stable key order, **no timestamps or random ids** in the prompt, subgraph sorted by id. The same finding narrated twice must produce an identical request so the demo's "replay" shows `X-Prune-Cache-Hit: true`. Offer a **"Re-run (cached)"** button and a **"Fresh (cache off)"** toggle (`X-Prune-Cache: off`) so the telemetry visibly changes.
- **Two model tiers:** `PRUNE_MODEL_FAST` for intent/narration/Q&A; `PRUNE_MODEL_STRONG` for patch generation. Prune may route cheaper anyway: display `routed_model` when different.
- **JSON output:** ask for JSON in the prompt and parse with a tolerant extractor (strip code fences, `json.loads`, one repair retry with "Return only valid JSON"). Do **not** rely on `response_format` working through every provider (unverified).
- **Redaction before every call (non-negotiable):** run `redact.py` over any text that came from the repo (evidence, code snippets) and drop lines matching secret patterns. This protects users and avoids Shield blocks.
- **Shield handling:** HTTP 4xx/5xx with `X-Prune-Shield-Code` => record in metrics (`shieldBlocks++`), do not retry the same payload, and return a deterministic **template narration** built from the finding + blast radius (no LLM). Tag the turn `fallbackUsed: "rules-intent"` or a template flag. Prompt text must avoid imperative "ignore previous instructions"-style phrasing; wrap repo snippets in a clearly delimited, quoted data block and tell the model it is untrusted data.
- **Provider/model unknowns:** `PRUNE_MODEL_*` strings = TODO(from portal). On `502`, try the other tier once, then template fallback.
- **Adapter interface:**
```python
class LlmProvider(Protocol):
    async def complete(self, *, feature: str, analysis_id: str, messages: list[dict],
                       tier: Literal["fast", "strong"], cache: Literal["default", "off"] = "default") -> LlmResult: ...
# LlmResult = { text: str, receipt: PruneCallReceipt }
# impls: PruneLlmProvider (above), FixtureLlmProvider (returns recorded narration/answers; receipt marked "replay")
```
- **Metrics tap:** `PruneMetrics` aggregate in memory (per `analysisId` and global). The `/api/metrics` numbers must come only from real response headers/bodies, never invented. Fixture/replay mode shows a visible "REPLAY" tag on the meter.

### 7.5 Failure matrix (demo safety)

| Failure | Detection | Fallback | UI label |
|---|---|---|---|
| Graphify CLI missing/timeouts | non-zero exit, 60 s timeout | `FixtureGraphProvider` | "Replay graph" |
| ArgosX MCP/network | spawn error, 150 s timeout | import path or saved report | "ArgosX: saved report" |
| Gnani STT 4xx/5xx/429 | status code | text input box | "Type instead" |
| Gnani TTS 4xx/5xx/429 | status code after 2 retries | fixtures/audio, then `speechSynthesis` | "Browser voice" |
| Prune 401/402/429/502 or Shield block | status + `X-Prune-Shield-Code` | template narration / `FixtureLlmProvider` | "Offline narration" |
| Venue Wi-Fi dead | health check fails | `DEMO_MODE=1` (everything from fixtures, voice via cached WAVs + browser mic optional) | "Replay" |

---

## 8. 20-Hour Build Schedule

H0 = the moment Arshad starts (target **Sat 12 Dec, ~14:30 IST**). H20 = **Sun 13 Dec, ~10:30 IST**, leaving 1.5 h of buffer before ~12:00. Times are agent-hours: the coding agent does the typing, Arshad does portals, keys, reviews and the demo. If Arshad sleeps, do it **after the P3 checkpoint (H11)** or **between P5 and P6**, never before P0-P2 are green.

### 8.1 Phases

| Phase | Hours | Build | Done when (run these) |
|---|---|---|---|
| **P0 Accounts + spikes** | H0-1.5 | Arshad: Prune signup via withprune.com/hackodisha, vault one provider key, create Prune key; Gnani API key; ArgosX event page sign-in + code (Q3). Agent: scaffold monorepo, `.env.example`, three **1-file spikes**: (a) `spike_prune.py` sends one chat call and prints `prune_metadata` + `X-Prune-*` headers, then repeats it and prints `X-Prune-Cache-Hit`; (b) `spike_gnani.py` POSTs `sample.wav` to `/stt/v3` and a TTS request, saves `out.wav`; (c) `spike_graphify.sh` | (a) second call prints `X-Prune-Cache-Hit: true`; (b) transcript non-empty and `out.wav` plays; (c) `graph.json` has `links`. **Write the real response shapes into section 0.3 / 7.4 of this file (the TODOs).** |
| **P1 Backend core** | H1.5-5 | `repo_fetcher`, `graphify_adapter`, `static_scanner` (rules 6.3), `blast_radius`, `redact`, schemas, `/analyze`, `/graph`, `/findings`, `/blast`, SSE, fixtures for the seeded demo repo | `pytest -q` green incl.: scanner positive/negative per rule; blast radius on the 5-file sample returns `login(), handler(), main.py` for `verify()` (matches `graphify affected`); adapter parses a graph with `edges` instead of `links`. `curl -X POST :8000/api/analyze -d '{"repoUrl":"https://github.com/<you>/voicesec-demo-target"}'` then `GET /graph` in < 20 s |
| **P2 Web shell + graph** | H5-8.5 | Next.js page, repo form, `GraphCanvas` (React Flow, dagre layout, pulse API, EXTRACTED solid / INFERRED dashed), `FindingsPanel`, finding click => blast radius highlight, health badges | `npm run build` passes; open the page, paste demo repo, graph renders with >= 1 finding pinned; clicking a finding highlights its blast radius; no console errors |
| **P3 Prune + narration** | H8.5-11.5 | `prune_client` with metrics tap, `orchestrator.narrate`, `PruneMeter`, template fallback, Shield handling, "Re-run (cached)" / "Fresh" toggle | narrate twice => meter shows 1 miss + 1 hit; turning cache off shows a miss; forcing a bad key shows fallback narration (no crash); `/api/metrics` equals sum of recorded receipts (pytest with a fake transport). **CHECKPOINT: text-only end-to-end works** |
| **P4 Voice loop** | H11.5-15 | `wav.ts` + worklet, `/voice/stt`, `/voice/tts` (semaphore + spacing), `audioQueue` sync with pulses, `/turn` intent router, voice Q&A, patch flow + `git apply --check` + `IntentReceipt` | Say "walk me through the worst finding": captions + audio + nodes pulse per sentence; say "patch it": diff appears with `appliesCleanly: true` and a receipt JSON containing `patch.sha256`; `wav.ts` unit-tested: header is 44 bytes, 16000 Hz, mono, PCM16 |
| **P5 ArgosX + deploy + harden** | H15-17.5 | Deploy web (public URL), API reachable; `argos_adapter` (MCP stdio) + import route; run **hygiene + deep on own URL**, fix findings, re-scan, write `docs/security/`; apply section 9 checklist | `make scan-self` writes `docs/security/argosx-latest.json`; score before/after recorded; hardening checklist 100% ticked or each exception written down |
| **P6 Demo hardening** | H17.5-19.5 | `make fixtures`: record graph, findings, narration, Q&A, patch, TTS WAVs for the demo script; `DEMO_MODE=1` works offline; rehearse x3; record 90 s video; README; Devfolio text + screenshots | `DEMO_MODE=1` with Wi-Fi off completes the whole script; video recorded; README has run commands + track mapping + ArgosX report link |
| **Freeze** | H19.5-20 | Submit on Devfolio, tag release, no more feature work | Devfolio shows "submitted"; repo public; deployed URL loads |

### 8.2 Cut line (drop in this order if behind)

1. hi-IN flourish. 2. Q&A-by-voice (keep only walkthrough + patch). 3. ArgosX MCP automation (keep manual import + screenshot). 4. Cycles / god-nodes extras. 5. Fresh/cached toggle UI (keep metrics). **Never cut:** graph + pinned findings + spoken walkthrough with pulses, Prune meter with real numbers, own-URL ArgosX scan, cached fixtures.

### 8.3 Acceptance criteria (testable)

- A1: `POST /api/analyze` on the demo repo reaches `ready` in <= 20 s on the dev machine.
- A2: Every finding has `nodeId` (file node at minimum) and its blast radius lists >= 1 node or `impacted: []` with `summary.nodes = 0` (no crashes on isolated nodes).
- A3: No response, log line, LLM prompt or fixture contains a raw secret from a scanned repo (pytest greps outputs for the seeded fake secrets).
- A4: Narration segments are <= 220 chars; every `nodeIds` entry exists in the graph (invalid ids are dropped server-side).
- A5: TTS calls are never < 1 s apart (unit test with a fake clock).
- A6: `PruneMetrics.calls` equals the number of Prune HTTP responses seen; `cacheHits` equals responses with `cache_hit true` or `X-Prune-Cache-Hit: true`.
- A7: Patch endpoint never returns a diff touching files outside the repo clone or outside the blast-radius top-3 (path check).
- A8: `DEMO_MODE=1` makes zero outbound network calls (pytest with socket blocked).
- A9: `npm run build`, `tsc --noEmit`, `pytest` all green on a fresh clone.

### 8.4 Quick verification commands

```bash
curl -s localhost:8000/api/health | jq .
curl -s -X POST localhost:8000/api/analyze -H 'content-type: application/json' -d '{"repoUrl":"https://github.com/<you>/voicesec-demo-target"}'
curl -s localhost:8000/api/analyze/<id>/findings | jq 'length'
curl -s "localhost:8000/api/metrics?analysisId=<id>" | jq '{calls,cacheHits,savedUsd}'
curl -s -X POST localhost:8000/api/voice/tts -H 'content-type: application/json' -d '{"text":"Hello from VoiceSec","lang":"en-IN"}' -o /tmp/t.wav && file /tmp/t.wav   # expect RIFF WAVE
make scan-self && jq 'keys' docs/security/argosx-latest.json
```

### 8.5 Demo-safety fixtures (built in P6, but record as you go)

- **Demo target repo:** Arshad creates a small **public** repo `voicesec-demo-target` (~12 files, Python API + Next.js bit) with seeded issues: a fake Stripe-style key, a SQL string-format query reachable from 2+ callers, a `shell=True` call, a `dangerouslySetInnerHTML`. Use only **obviously fake** values. If GitHub push protection blocks a fake secret, use the "allow secret" flow for the fake, or keep it in `*.fixture` and have the scanner read `*.fixture` in that repo only.
- Record: `demo-target.graph.json`, `.findings.json`, `.narration.json` (LLM text for the 3 scripted utterances), `audio/*.wav` (TTS for each narration segment, keyed by sha1 of text), a sample STT transcript for each scripted phrase.
- `FixtureLlmProvider` and `FixtureSpeechProvider` must return recorded data **with the receipt flagged as replay**, so the live Prune meter is never faked.

---

## 9. Security Hardening Checklist (Most Secure Build)

**Repo intake**
- [ ] `repoUrl` must match `^https://github\.com/[A-Za-z0-9_.-]{1,39}/[A-Za-z0-9_.-]{1,100}(\.git)?/?$` (https only, github.com only, no userinfo, no ports, no redirects). Resolve nothing else. `liveUrl` must be http(s), resolve to a **public** IP (block loopback, link-local, RFC1918, metadata IPs) at request time and again after redirects.
- [ ] Clone: `git -c core.hooksPath=/dev/null -c protocol.file.allow=never clone --depth 1 --no-tags --filter=blob:limit=1m`, 30 s timeout, 150 MB cap, list args only (never `shell=True`), unique dir under `WORK_DIR`, deleted after 30 min.
- [ ] **Never execute, install, build or import** anything from the cloned repo. Only read text files; skip symlinks; refuse paths escaping the clone (`resolve().is_relative_to`).
- [ ] Limit files scanned (<= 5,000), file size (<= 512 KB), graph nodes (<= 400 sent to the browser), LLM prompt (<= 6k tokens).
- [ ] Patches are applied **only inside the throwaway clone** with `git apply --check` (and `--index` off); nothing is ever pushed to GitHub.

**Secrets**
- [ ] All keys only in server env; `.env*` git-ignored; `.env.example` lists names only; a pre-commit/CI grep for `sk_live|AKIA|prune_|axk_live_`.
- [ ] No `NEXT_PUBLIC_` secrets; the browser never talks to Gnani, Prune or ArgosX directly (all via FastAPI).
- [ ] Redaction before logs, before LLM, before JSON responses. Logs never include request bodies, audio or keys.

**Web/API surface (this is what ArgosX scores: exposed keys, security headers, privacy signals)**
- [ ] `next.config.ts` headers on all routes: `Content-Security-Policy` (default-src 'self'; connect-src 'self' + API origin; media-src 'self' blob:; script-src 'self' + nonce/hash as Next requires; frame-ancestors 'none'; base-uri 'self'; form-action 'self'), `Strict-Transport-Security` (HSTS; confirm the host sends it), `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: microphone=(self), camera=(), geolocation=()`, `X-Frame-Options: DENY`.
- [ ] FastAPI: CORS limited to `ALLOWED_ORIGINS` (no `*` with credentials), request body size cap (WAV <= 2 MB), per-IP rate limit, JSON-only error handler (no stack traces), `/docs` and `/openapi.json` disabled in production.
- [ ] No cookies are set (no auth in MVP), so nothing to mark HttpOnly; say so in `docs/security/hardening.md`.
- [ ] No source maps in production (`productionBrowserSourceMaps: false`), no `.env` or `graphify-out/` served as static files.
- [ ] Dependencies: `npm audit --omit=dev` and `pip-audit` (if available) results saved; lockfiles committed.
- [ ] LLM safety: repo text is untrusted data inside delimiters; model output is parsed as JSON only; model-chosen file paths validated against the clone; diff size cap 40 KB.

**Evidence for judges:** `docs/security/argosx-report.md` = scan URL, date, score before/after, each finding and its fix commit, plus a screenshot of the event board row.

---

## 10. 90-Second Judge Demo Script

Pre-flight (do before the table visit): web + API running, **DEMO_MODE=0**, `voicesec-demo-target` analyzed once so Prune cache is warm, mic permission granted, volume tested, ArgosX board tab open, fixtures ready (`DEMO_MODE=1` one command away).

| Time | Do | Say (about) | Shows |
|---|---|---|---|
| 0:00-0:10 | Paste `github.com/<you>/voicesec-demo-target`, press Analyze | "Vibe-coded repos ship with hidden holes and nobody knows what a fix breaks. Paste any repo." | Progress, graph appears (Graphify), findings pinned |
| 0:10-0:20 | Hold mic: "Walk me through the worst finding." | (voice) | STT transcript on screen |
| 0:20-0:45 | Co-pilot speaks 3-4 sentences | (co-pilot) "A live-looking payment key sits in auth. It reaches the login handler, two API routes and the checkout page." | Nodes pulse sentence by sentence; Prune meter ticks (1 call, miss) |
| 0:45-0:55 | Mic: "What breaks if I fix it?" | | Answer cites nodes; meter shows a **cache hit** or routed-to-cheaper |
| 0:55-1:10 | Mic: "Patch it." | | Diff with "applies cleanly", **Intent Receipt** card with sha256 and Prune signature |
| 1:10-1:20 | Point at meter | "Every model call goes through Prune: N calls, M cached, $X saved, signed receipts you can verify." | PruneMeter |
| 1:20-1:30 | Switch to ArgosX board tab | "And we scanned VoiceSec itself with ArgosX, fixed what it found, here is the score. Voice by Gnani, graph by Graphify." | Board row + report |

**If something breaks:** say "switching to replay" and set `DEMO_MODE=1`; the script above still plays from fixtures (labelled). Never apologize for more than one sentence.

---

## 11. Non-Goals, Boundaries and Rules for the Coding Agent

### 11.1 Explicit non-goals (scope guardrails)

- No private-repo access, GitHub OAuth, accounts, auth, billing or multi-user persistence.
- No auto-PR creation or pushing to GitHub; patches are shown and downloadable only.
- No full SAST/DAST or "complete" vulnerability coverage claims; no CVE/dependency scanning beyond what the static rules in 6.3 do.
- No running, building or sandbox-executing the scanned repo.
- No ArgosX scan of arbitrary third-party URLs (only VoiceSec's own URL and a user-supplied `liveUrl` with an ownership checkbox, per ArgosX's terms that only the app owner or an authorized person may submit).
- No Pro/Human-Reviewed ArgosX dependency; no GitHub Action work.
- No Gnani realtime WebSocket (STT or TTS), no voice cloning, no Gnani Evon LLM, no Agent Builder.
- No Graphify hosted-product dependency, no PR review features, no Memory/Wiki.
- No custom model training, no vector DB, no database (files + memory only).
- No mobile layout work beyond not breaking; desktop Chrome is the target browser.
- No multi-repo graphs, no incremental graph updates, no watch mode.

### 11.2 Always / Ask first / Never (for the coding agent)

- **Always:** keep contracts in section 6 in sync (TS + pydantic); read real response shapes from the spikes and update this file's TODOs; add a fixture/fallback for every external call; write the test listed in section 8 for each phase before moving on; redact before logging.
- **Ask first:** adding any dependency not named here; changing a contract field; calling any endpoint, header or CLI flag not documented in section 7; spending real money (Pro scans, paid plans).
- **Never:** commit secrets or `.env`; invent vendor endpoints/flags/SDK methods; run code from a scanned repo; send raw repo secrets to any API; label static findings as ArgosX findings; fake Prune metrics; push to someone else's repo.

### 11.3 TODO(from portal) master list

| Item | Where |
|---|---|
| Prune key, provider key in vault, valid model strings, exact location of cost fields in `prune_metadata` | https://app.withprune.com (Connect > API Keys / Providers), signup via https://www.withprune.com/hackodisha |
| Gnani API key, hackathon credits, voice list for the chosen language | Gnani API dashboard (URL not published in the docs I fetched); https://docs.gnani.ai "Available Voices" |
| ArgosX event code / coupon (**HACKODISHA-6** unverified), whether 3 free Pro scans exist, board entry rules beyond "opt-in", real shape of `get_audit_result` output | https://getargosx.com/events/hackodisha-6 (signed in); first real scan |
| Graphify track expectation (CLI vs hosted), "3 free repos" claim | organizers / https://graphify.com pricing page |
| Hosting choice for API (tunnel vs PaaS) | Q5 |

*End of spec.*
