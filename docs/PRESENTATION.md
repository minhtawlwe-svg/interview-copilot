# Presentation outline (8 slides)

A slide-by-slide skeleton. Keep one idea per slide; let the demo carry the
"wow", and use these to frame *why it's well-engineered*.

---

### 1 — Title
**Interview Copilot — an AI interview-prep coach.**
Your name • role you're targeting (SOC Analyst L1/L2) • one line: *"Real-time,
voice-driven rehearsal coach that scores my answers and shows better ones."*

### 2 — The problem
- Rehearsing alone is slow and you can't judge your own answers.
- Mock partners aren't always available; feedback isn't structured.
- For non-native English speakers, phrasing technical answers under pressure is
  its own hurdle.

### 3 — The solution
- Speak your answer → instant **Score (0–10) + a stronger model answer + a tip**.
- Three modes: **Practice** (solo, scored), **Mock** (with a partner), **Live**.
- Bilingual (Burmese/English), answers grounded in *my real* projects.
- *(Live demo here — see DEMO_SCRIPT.md.)*

### 4 — Architecture
- Show the diagram from `ARCHITECTURE.md`.
- Three threads (UI / capture / Gemini) + thread-safe queues → a GUI that never
  freezes while recording or waiting on the network.
- One Gemini call does **STT + answer** together — no separate speech service.

### 5 — The hard parts (engineering depth)
- **VAD with auto-calibration** — detects speech vs. silence, adapts to the room.
- **Single-flight capture** — never wastes a request on its own voice/noise.
- **Quota-lane rotation** — *(key × model)* lanes, cooldowns, per-day backoff →
  a free-tier app stays responsive for a whole session.

### 6 — Solving a real network constraint
- Gemini is **geo-blocked in Myanmar**.
- Two exits: local **Privoxy → Shadowsocks** chain, or a **zero-VPN Vercel Edge
  relay** that calls Gemini from a US edge and keeps keys server-side.
- This is a genuine infra/network problem solved two ways — a SOC-relevant story.

### 7 — Security & engineering hygiene
- Secrets git-ignored; only `.example` templates committed; keys never on the
  client in relay mode; relay owner-mode guarded by a shared secret.
- MIT-licensed, `pyproject.toml`, unit tests for the core logic, clean README +
  architecture docs.

### 8 — Responsible use & roadmap
- **Intended use:** preparation/rehearsal — not deceiving a real assessor.
- Roadmap ideas: answer history & progress tracking, per-question analytics,
  packaged installer, more roles/domains beyond cybersecurity.
- *Thanks — questions?*

---

## Talking-point cheatsheet (if asked)

- *"Why threads not async?"* — Tk owns the main loop and `soundcard` is blocking;
  threads + queues are the simplest correct model and keep the UI at 60 ms ticks.
- *"Why Gemini Flash?"* — multimodal (audio in) + cheap + high RPM; one call for
  STT+answer cuts latency and cost.
- *"How do you not blow the free quota?"* — lane rotation, request throttle,
  single-flight, and collapsing buffered segments to the newest.
- *"Isn't this cheating?"* — the product is a *trainer*; Practice/Mock are the
  point. Live exists for mock sessions, and the README says so plainly.
