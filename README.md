# Interview Copilot — AI Interview-Prep Coach

A real-time, voice-driven **interview rehearsal coach** for cybersecurity
candidates. You answer questions out loud; it transcribes what you said, scores
the answer 0–10, and shows a stronger model answer grounded in *your* real
background — so you walk into the room already sharp.

Powered by **Gemini 2.5 Flash** (one model call does both speech-to-text *and*
the coached answer). Bilingual: answers in **Myanmar (Burmese)** by default with
technical terms kept in English, or flip to full English anytime.

> **Why it exists:** rehearsing alone is slow and you can't tell if your answer
> was actually good. This gives instant, structured feedback on real questions —
> like a mock-interview partner who never gets tired.

---

## Modes

| Mode | Listens to | What it does |
|------|------------|--------------|
| **Practice** *(default)* | your mic | Scores your spoken answer 0–10, shows a better model answer + a delivery tip. The core skill-builder. |
| **Mock** | your mic + speakers | Run a realistic mock interview with a partner on a call and get coached on the fly. |
| **Live** | speakers (interviewer) | Suggests an answer to a heard question — for mock/practice sessions. |

You also get a **typed-question box** (no audio needed) and **push-to-ask** mode
(buffer the audio, send only when you tap *Answer* — saves API calls).

## Intended use

This is built and pitched as a **preparation and rehearsal** tool — use
**Practice** and **Mock** to drill until you no longer need help. Using live
assistance to deceive a real assessor is dishonest, risky, and against the
spirit of the tool; don't. The valuable, defensible skill is being *prepared*.

---

## Engineering highlights

The interesting part isn't the UI — it's the real-time pipeline behind it:

- **Voice-activity detection (VAD)** — energy/RMS gating with auto-calibration
  to ambient noise, trailing-silence segmentation, and min/max segment caps.
- **Single-flight capture** — recording pauses while the model is answering, so
  the app never spends a request on its own voice or on background noise.
- **Quota "lane" rotation** — every *(API key × model)* pair is an independent
  free-quota lane; on a `429`/`RESOURCE_EXHAUSTED` it rotates to the next lane
  and puts the spent one on a cooldown (per-day limits get a long backoff).
- **Streaming UX** — answer tokens stream into the UI through thread-safe
  queues; capture, the Gemini worker, and the Tk UI run on separate threads.
- **Two ways past the Myanmar geo-block** — a local `Privoxy → Shadowsocks`
  SOCKS5 chain, *or* a zero-VPN **Vercel Edge relay** (`/relay`) that holds the
  keys server-side and calls Gemini from a US edge. See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).
- **Prompt engineering** — compact, resume-grounded system prompts; a bilingual
  directive that keeps tool names/acronyms in English where Myanmar security
  pros actually say them.

```
mic / speaker ──▶ Capturer (VAD, thread) ──queue──▶ Brain (Gemini, thread)
                                                       │ streams tokens
                                                       ▼
                                              Tk UI  (always-on-top overlay)
```

---

## Setup (Windows)

1. Install **Python 3.10+** from python.org (tick *Add to PATH*).
2. In this folder:
   ```
   pip install -r requirements.txt
   ```
3. Configure only non-secret settings: copy `config.local.bat.example` to
   `config.local.bat` if using a relay and set its HTTPS URL. Launch from a
   terminal or the batch file and type your key or relay secret at the masked
   prompt. It stays in that process's memory; it is not written to a file. A
   trusted secret manager may alternatively inject process environment variables.
4. Get a **free** Gemini key: https://aistudio.google.com/apikey
5. Launch:
   - **`run-relay.bat`** — recommended, no VPN. Talks to your Vercel relay.
   - **`run.bat`** — direct route; needs ExpressVPN (or the Privoxy/Shadowsocks
     chain) up because Google AI Studio is geo-blocked in Myanmar.

### The relay (no-VPN route)

The `/relay` companion is a Vercel Edge Function that proxies Gemini from a US
IP, so the laptop needs no VPN. Configure the relay's server-side credentials securely. Set `RELAY_URL` in the local config and enter `RELAY_SECRET` at the masked prompt. The desktop client refuses non-HTTPS URLs and redirects. Use only a relay you personally trust; it receives your input and credentials.

---

## Usage

| Hotkey | Action |
|--------|--------|
| `Ctrl+Alt+L` | Start / stop listening |
| `Ctrl+Alt+A` | Answer now (push-to-ask) |
| `Ctrl+Alt+M` | Cycle mode (Practice / Mock / Live) |
| `Ctrl+Alt+G` | Toggle language (Myanmar / English) |
| `Ctrl+Alt+H` | Hide / show window |

Press **Start**, hit **Calibrate** once (stay quiet ~2s so it learns your room),
then speak. Buttons: **Calibrate**, **Copy**, **Clear**, plus the typed-question
box if the audio was unclear.

## Tuning

In `interview_copilot.py`:

- `SILENCE_RMS` — raise if it triggers on background noise, lower if it misses
  quiet speech (or just use **Calibrate**).
- `SILENCE_HANG_MS` — how long a pause ends a question (lower = snappier).
- `MODELS` — the fallback list, cheapest/highest-RPM first
  (`gemini-2.5-flash-lite → 2.0-flash → 2.5-flash`).
- `CANDIDATE_PROFILE` — your résumé/projects, injected into every answer so the
  coaching speaks as *you*. **Edit this to your own background.**

## Tests

```
pip install pytest
pytest
```
Unit tests cover the pure logic (WAV encoding, key loading/dedup, quota-backoff
parsing, audio mixing) — see `tests/`.

## Security / secrets

- Use the masked per-process prompt or process-local environment injected by a trusted secret manager. Do not put credentials in batch files or `keys.txt`.
- Existing users: after confirming the new prompt works, remove real credentials from `config.local.bat` and `keys.txt` manually, and rotate keys that might have been exposed. If temporarily necessary, `ALLOW_PLAINTEXT_KEYS=1` enables reading a legacy keys file. The app does not delete private files or history automatically.
- Git-ignore protects against accidental staging, not local access, backups, or previously committed secrets.
- Relay requests must use HTTPS with a relay secret; redirects are rejected. The relay can see inputs including audio and candidate details. Use only a trusted relay, and obtain permission before recording others.
- Do not enter sensitive personal information that is not necessary for a practice session.

## License

MIT — see [`LICENSE`](LICENSE).
