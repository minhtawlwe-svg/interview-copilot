# Live demo script (≈5 minutes)

A tight runbook so the demo can't go wrong in the room. Rehearse it once end to
end before presenting.

## Before you walk in (setup, do NOT do live)

- [ ] `pip install -r requirements.txt` done on the demo laptop.
- [ ] `config.local.bat` filled in. **Use the relay route** (`run-relay.bat`) —
      it needs no VPN, so it can't fail on conference Wi-Fi.
- [ ] Relay is up: open `RELAY_URL` minus `/api/ask` in a browser, or run one
      typed question and confirm an answer streams back.
- [ ] Edit `CANDIDATE_PROFILE` so it's genuinely yours.
- [ ] Pick **2 questions** you'll ask out loud (1 technical, 1 behavioral) and
      have a backup typed question ready.
- [ ] Close noisy apps; set system audio output to the speaker you'll capture.
- [ ] Window positioned, font readable from the back of the room.

## The 5-minute flow

**1. Frame it (30s).** "This is an AI interview-prep coach. I rehearse out loud,
it scores me and shows a stronger answer grounded in my real background. Here's
how it's built." — set the *prep tool* framing immediately.

**2. Practice mode — the money shot (90s).**
- Launch `run-relay.bat`. Click **Calibrate** (say "calibrating, learning the
  room noise"). Press **Start**.
- Speak a deliberately mediocre technical answer (e.g. "What's the difference
  between IDS and IPS?").
- Show the live result: **Heard / Score / Better answer / Tip**. Read the score
  and the improved answer aloud. *This is the value.*

**3. Mock + Live (45s).** Switch mode with `Ctrl+Alt+M`. Explain Mock = practice
with a partner on a call; Live = listens to a heard question. One quick typed
question to show the language toggle (`Ctrl+Alt+G`) flipping Burmese ↔ English.

**4. Under the hood (90s).** Open `docs/ARCHITECTURE.md` or a slide and walk the
diagram: three threads + queues, VAD with calibration, single-flight, and the
**quota-lane rotation** + **no-VPN relay** — the two things to brag about.

**5. Close (30s).** "Secrets are git-ignored, there's a relay so no key ever
touches the client, and it's MIT-licensed on GitHub." Invite questions.

## If something breaks

| Symptom | Fix on the spot |
|---------|-----------------|
| No answer / hangs | Type the backup question in the box — same engine, no audio. |
| "Quota reached" | You added several keys to the relay, right? Switch to a typed Q; mention lane rotation handled it. |
| Mic picks up nothing | Re-**Calibrate**, or lower `SILENCE_RMS`; check Windows input device. |
| Picks up room noise | Re-**Calibrate** (raises threshold), or turn on **Push-to-ask**. |
| Wi-Fi flaky | Relay route already avoids VPN; tether to phone hotspot as backup. |

## Don'ts

- Don't demo against a *real* interview recording and imply you'd use it live.
- Don't show secrets on screen (`config.local.bat`, Vercel env vars).
- Don't rely on the direct/VPN route in the room — relay only.
