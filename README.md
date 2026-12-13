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
