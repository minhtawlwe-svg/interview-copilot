# Architecture

Interview Copilot is a small but real-time, multi-threaded desktop app with an
optional serverless relay. This document is the "how it works" reference for a
presentation or a code reviewer.

## High-level flow

```
                         ┌─────────────────────────────────────────┐
                         │              Desktop app (Tk)            │
                         │                                          │
  mic / speaker  ─audio─▶│  Capturer thread                        │
                         │   • opens recorder(s) via soundcard      │
                         │   • VAD: RMS gate + auto-calibration      │
                         │   • segments speech on trailing silence   │
                         │   • single-flight (pauses while answering) │
                         │            │ WAV bytes                    │
                         │            ▼  seg_q (Queue)                │
                         │  Brain thread                             │
                         │   • picks system prompt by mode+language  │
                         │   • rotates (key × model) quota lanes     │
                         │   • streams Gemini tokens                 │
                         │            │ tokens                       │
                         │            ▼  ui_q (Queue)                 │
                         │  Tk main loop  ── always-on-top overlay   │
                         └───────────────┬──────────────────────────┘
                                         │ HTTPS
                  ┌──────────────────────┴───────────────────────┐
                  │                                               │
        DIRECT route                                     RELAY route (no VPN)
   Privoxy:8118 → Shadowsocks                       Vercel Edge Fn (US/iad1)
   SOCKS5:1080 → Gemini (US)                        holds keys → Gemini (US)
```

Google geo-blocks Gemini in Myanmar, so traffic must exit from an allowed IP.
The app supports **both** exits and chooses based on whether `RELAY_URL` is set.

## Threads (why three)

A GUI must never block. Audio capture and a network LLM call are both blocking,
so each gets its own thread and they hand off through thread-safe `queue.Queue`s:

| Thread | File / class | Responsibility |
|--------|--------------|----------------|
| Tk main | `App` | UI, hotkeys, drains `ui_q` every 60 ms via `after()` |
| Capture | `Capturer(threading.Thread)` | records, runs VAD, emits WAV segments to `seg_q` |
| Brain | `Brain(threading.Thread)` | consumes `seg_q`, calls Gemini, streams tokens to `ui_q` |

A shared `threading.Event` (`busy`) implements **single-flight**: while the Brain
is answering it's set, and the Capturer discards incoming audio — so the app
never spends a request transcribing its own spoken answer or room noise.

## Voice-activity detection (VAD)

No external STT service. Capture is gated by signal energy:

1. **Calibrate** samples ~2 s of ambient sound and sets `silence_rms` to ≈3× the
   median ambient RMS.
2. Frames (100 ms) above threshold start/extend a speech buffer.
3. After `SILENCE_HANG_MS` of trailing silence the segment is flushed — if it
   cleared `MIN_SPEECH_MS` (drops coughs/clicks).
4. `MAX_SEGMENT_MS` caps a single question, bounding input-token cost.

## Quota lane rotation

Each Gemini API key from a different Google project has its **own free daily
quota**, and there are several models. The Brain treats every *(key, model)* pair
as a **lane**:

- Lanes are tried cheapest/highest-RPM model first
  (`flash-lite → 2.0-flash → 2.5-flash`).
- A `429` / `RESOURCE_EXHAUSTED` puts that lane on a **cooldown** (a per-*day*
  limit gets a multi-hour backoff so we don't hammer it) and rotates to the next.
- A `MIN_REQUEST_GAP_S` throttle bounds requests-per-minute, and a backlog of
  buffered segments collapses to just the newest one.

This is what lets a free-tier app stay responsive across a whole interview.

## The relay (`/relay`)

A Vercel **Edge Function** (`api/ask.js`, region `iad1`) that:

- accepts `POST /api/ask` with `{ system, type, payload, models, ... }`,
- re-emits Gemini's SSE stream as a bare `text/plain` token stream,
- runs the same lane rotation server-side,
- supports **bring-your-own-key** (public web app sends `X-Gemini-Key`, spends
  the visitor's quota) **or owner mode** (uses Vercel env keys, guarded by
  `X-Relay-Secret`).

Keys live only in Vercel env vars — the laptop in Myanmar holds no keys and needs
no VPN.

## Files

```
interview-copilot/
├─ interview_copilot.py     # the whole desktop app (Capturer, Brain, App)
├─ run.bat / run-relay.bat  # launchers (read secrets from config.local.bat)
├─ config.local.bat.example # secret template (real file is git-ignored)
├─ keys.txt.example         # multi-key template (real file is git-ignored)
├─ docs/                    # architecture, demo script, presentation outline
└─ tests/                   # unit tests for the pure logic
relay/  (separate repo, deployed to Vercel)
└─ api/ask.js               # Edge Function relay + BYO-key web app
```
