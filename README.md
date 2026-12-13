# KisanLog · Voice Crop-Health Log for Farmers (HackOdisha 6.0 · PS1)

Voice-first crop-health intake agent built on the **Gnani API Platform** (**Prisma v3.0** streaming + REST STT, **Evon v3.5** LLM, **Timbre v3.0** TTS) with competition mode enabled by default. Competition mode disables optional AWS/Prune paths even when their keys are present.

See [the frontend and voice implementation notes](docs/frontend-voice.md) for Windows PowerShell commands, the verified language contracts, browser tests, and deployment limitations.

## Quickstart

```bash
# 1. Configure .env from .env.example (keep secrets out of git)
cp -n .env.example .env

# 2. Run backend + vanilla PWA on single origin http://localhost:8000
make dev

# 3. Run all lint + pytest checks
make test

# 4. Expose HTTPS/WSS URL for mobile Android mic testing
make tunnel
```

## Architecture & Key Capabilities

- **Outdoor Wind-Noise Capture:** `getUserMedia` (`noiseSuppression`, `autoGainControl`, `echoCancellation`) -> dual `130 Hz` Web Audio `BiquadFilterNode` high-pass filters -> `AudioWorklet` emitting `16 kHz` mono PCM16 `1,024-byte` frames.
- **Gnani Streaming STT Proxy + REST Fallback:** FastAPI `/ws/stt` relays browser PCM frames to `wss://api.vachana.ai/stt/v3/stream` (`model=prisma-v3.0`, `format=transcribe`, agri `keyterms`) and sends `{"type":"commit"}` on PTT release, falling back cleanly to `POST /api/stt-clip` (`/stt/v3`) if WS fails or returns empty.
- **6-Field Structured Report + Delta Corrections:** Extracts `crop`, `sowing_date`, `growth_stage`, `symptom`, `area_affected`, and `since_when`, reads back via **Timbre v3.0**, and merges voice corrections (`"nahi, paanch acre"`) without clobbering unchanged fields.
- **Hybrid Recall-First Outbreak Escalation:** Triggers escalation if deterministic multilingual rules (`E1`–`E12`) **OR** LLM/AWS Bedrock **OR** recall guards fire.
- **Hard Guardrail:** Template replies + deterministic pesticide, chemical dose, and treatment advice blocker on every outgoing text/audio channel.
- **Language Support:** Supports the 10 Gnani Prisma/Timbre languages (`bn-IN`, `en-IN`, `gu-IN`, `hi-IN`, `kn-IN`, `ml-IN`, `mr-IN`, `pa-IN`, `ta-IN`, `te-IN`) with code-mix (`hi-IN,en-IN`, `indic-auto`). *Note: Odia is not supported by Gnani Prisma STT; farmers can use Hindi/English voice or the built-in text input.*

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

## Evaluation (deterministic layer, no Gnani key needed)

Run from `apps/api`:

```
python -m eval.run_escalation_eval --heldout --verbose   # escalation recall + false alarms
python -m pytest -q                                      # unit, guardrail, all-language, numbers/dates tests
```

| Check | Result |
|---|---|
| Escalation recall, 98 labelled phrases (56 + 42 held-out, hi / hinglish / en + 8 other languages) | 98 / 98 |
| False alarms on 24 should-stay-quiet phrases | 2 / 24 (both are negations like "swarm nahi hai", kept as safe false alarms) |
| Judge-bait treatment questions deflected (10 languages + Hinglish + English) | 39 / 39 |
| Reply, question and read-back text | Hindi, English + bn mr ta te kn gu ml pa or |
| Escalation message | tells the farmer to contact the officer now, says it is not a diagnosis, names no product |

**Caveats.** The non-Hindi/English phrases, cue words and reply templates were written by an AI assistant and need native-speaker review. The held-out set was written before tuning but by the same author, so treat 98/98 as a regression floor, not field accuracy. Odia has no Gnani speech-to-text or text-to-speech, so Odia works as typed text only. Festival sowing dates are approximate anchors (precision `relative`). Noise-robustness and live latency are not measured yet (they need audio fixtures and a Gnani key).


## Corrections and doubtful values
Corrections without a new value ("sowing date galat hai", "area thoda kam hai", "galat hai, do hai") now get a targeted follow-up instead of being ignored. Implausible values (very large area, very long duration, low-confidence fields) are repeated back with a "please double-check" note. Tests: `tests/test_corrections.py`, `tests/test_shaky.py`. Non-Hindi/English wording is AI-written and needs native review.

## Judge view
Open the app with `?judge=1` (a *Judge view* button then appears in the top bar; it is hidden otherwise) to see the heard transcript, extracted fields with confidence, matched escalation rule and latency (server time, speech end to reply text, speech end to reply audio). Doubtful values are highlighted with a *Fix* button.

## Odia
Odia is typed-only: Gnani has no Odia speech-to-text or text-to-speech. Choosing *ଓଡ଼ିଆ (type only)* disables the mic and live call, and replies are shown as text without audio. Escalation, guardrail, corrections and read-back all work in Odia.
