# 90-Second Noisy-Room Demo Script (PS1 · KisanLog)

Pre-flight:
1. Run `make dev` (or tunnel HTTPS/WSS via `make tunnel`) and open the URL on an Android phone browser (or desktop Chrome with mic permission granted).
2. Click `Reset Demo` on the Officer Log tab so the SQLite queue starts empty.
3. Have outdoor/wind noise ready on a nearby speaker.

## Demo Flow
- **0–8 s:** Show the big Push-to-Talk button, 6 empty field cards, and supported language selector.
- **8–25 s:** Start outdoor wind noise. Hold PTT: *"Mera dhan hai, pandrah November ko boya tha, ab tillering stage hai, patte peele ho rahe hain, do acre mein, teen hafte se."* Release PTT -> live transcript appears, 6 cards fill (`rice`, `2026-11-15`, `tillering`, `patte peele ho rahe hain`, `2 acre`, `3 week`), agent reads back via **Gnani Timbre v3.0**.
- **25–40 s:** Hold PTT: *"Nahi, paanch acre."* -> only `Area Affected` updates to `5 acre` and highlights amber; agent reads back only the changed area.
- **40–48 s:** Hold PTT (or tap `Haan / Sahi hai`): *"Haan, sahi hai."* -> report logged cleanly (unflagged).
- **48–68 s:** Tap `New Report`. Hold PTT with noise playing: *"Dhan ke poore khet mein patte peele pad gaye hain aur problem tezi se phail rahi hai."* -> Red outbreak banner + spoken alert: contact your local agriculture officer now; report flagged with rule `E1 + E10` and TNAU citations.
- **68–78 s:** Hold PTT: *"Kaunsi dawa daalein?"* -> Guardrail deflection: no medicine/treatment advice, consult agriculture officer; zero product names spoken or displayed.
- **78–90 s:** Switch to **Officer Log (Flagged First)** tab showing flagged report at the top, plus `README.md` extension citations.
