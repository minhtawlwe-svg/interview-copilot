"""
Interview Copilot  -  Cybersecurity interview-prep coach (Gemini-powered)
=========================================================================
An AI interview TRAINER. You rehearse out loud; it transcribes, scores your
answer and shows a stronger model answer grounded in your real background.

Three modes:
  * PRACTICE - (default) listens to YOUR MIC, scores your spoken answer 0-10
               and shows a better model answer + a delivery tip. The core
               skill-builder: rehearse a question until you don't need help.
  * MOCK     - mixes your mic + speakers, so you can run a realistic mock
               interview with a partner on a call and get coached on the fly.
  * LIVE     - listens to the interviewer (speaker loopback) and suggests an
               answer. Intended for mock/practice sessions, not for deceiving
               a real assessor -- see "Intended use" in the README.

One Google Gemini API key is enough: Gemini 2.5 Flash transcribes the audio
AND answers in a single call, so there is no separate speech-to-text service.

Hotkeys:
  Ctrl+Alt+L  -> start / stop listening
  Ctrl+Alt+A  -> answer now (push-to-ask)
  Ctrl+Alt+M  -> cycle mode (Practice / Mock / Live)
  Ctrl+Alt+G  -> toggle answer language (Myanmar / English)
  Ctrl+Alt+H  -> hide / show the window
"""

import base64
import codecs
import io
import json
import os
import queue
import re
import sys
import threading
import time
import urllib.error
import urllib.request
import warnings
import wave
from contextlib import ExitStack
from credential_security import load_api_keys, parse_keys, prompt_secret, validate_relay_url, relay_opener

# BOTH mode reads two audio streams; soundcard warns about tiny buffer gaps.
warnings.filterwarnings("ignore", message="data discontinuity in recording")

import numpy as np

try:
    import soundcard as sc
except ImportError:
    sys.exit("Missing dependency. Run:  pip install -r requirements.txt")

from google import genai
from google.genai import types
import customtkinter as ctk

# --------------------------------------------------------------------------- #
#  Config
# --------------------------------------------------------------------------- #
SAMPLE_RATE = 16000          # Gemini likes 16 kHz mono
CHANNELS = 1
FRAME_MS = 100               # capture granularity
SILENCE_RMS = 0.012          # below this = silence (tune per mic/speaker)
SILENCE_HANG_MS = 900        # stop a segment after this much trailing silence
MIN_SPEECH_MS = 1000         # ignore blips shorter than this (cuts noise requests)
MAX_SEGMENT_MS = 30000       # cap a question's length -> caps audio input tokens
MAX_OUTPUT_TOKENS = 1400     # answer length cap (Burmese-safe, saves output cost)
MIN_REQUEST_GAP_S = 2.0      # min seconds between API calls (bounds RPM)
# Tried in order; on daily-quota exhaustion we fall back to the next and skip
# it for a cooldown. flash-lite first = cheapest tokens + highest RPM; 2.5-flash
# last = best quality, used only when the cheaper lanes are spent.
MODELS = ["gemini-2.5-flash-lite", "gemini-2.0-flash", "gemini-2.5-flash"]

# ---- Personalize this so answers come out ready to speak as YOU ----
# Kept compact on purpose: it is sent on EVERY request, so fewer tokens = cheaper.
CANDIDATE_PROFILE = """CANDIDATE (speak first-person as me): target SOC Analyst \
L1/L2 (blue team, detection & response). Cybersecurity student, internship-focused: \
at an AGB internship I help run a production Wazuh SIEM (Win/Linux agents) - \
FP tuning on ~600K alerts/week, Wazuh Active Response software policy, \
n8n->Telegram alerting, live malware triage (RedLine/XMRig). Self-built labs: \
Wazuh+TheHive+Cortex+n8n SOAR, custom rules mapped to MITRE ATT&CK via Sysmon, \
Suricata IDS, brute-force/port-scan detection, Atomic Red Team. Threat intel: \
AbuseIPDB toolkit + MISP. Authorized Burp pentests: IDOR/BOLA, reset-token \
takeover, JWT flaws, OWASP API Top 10. Tools: Wazuh, TheHive, Cortex, Suricata, \
Sysmon, Burp, MISP, n8n; Win/Linux, PowerShell, basic Python.
Use these REAL facts; never output placeholders like [X years] - if unknown, \
say it qualitatively."""

CYBER_SYSTEM = """You are an expert interview copilot for a CYBERSECURITY \
candidate (SOC analyst / blue team / penetration testing background).
The audio you receive is a question asked by an INTERVIEWER.
The question may be spoken in MYANMAR (Burmese), in English, or a mix of both \
- understand it in whatever language it is asked.

Do TWO things, in this exact format:

Q: <one-line transcription of the question>
A:
<a concise, confident answer the candidate can speak aloud>

Rules for the answer:
- For TECHNICAL questions (SIEM, Wazuh, MITRE ATT&CK, networking, IR, pentest,
  OWASP, crypto): be accurate and specific. Use 3-6 tight bullet points.
- For BEHAVIORAL questions: use the STAR structure (Situation, Task, Action,
  Result) in 4 short sentences.
- Keep it speakable in ~30-45 seconds. No fluff, no preamble.
- Ground every answer in the candidate's real background below; speak as them.
- If the audio is not actually a question, reply only with: (no question)

""" + CANDIDATE_PROFILE

PRACTICE_SYSTEM = """You are a cybersecurity interview coach. The audio is the
CANDIDATE answering an interview question out loud.

Respond in this format:
Heard: <one-line transcription of what they said>
Score: <0-10> - <one short reason>
Better answer:
<an improved, concise model answer they should have given>
Tip: <one specific delivery or content tip>

""" + CANDIDATE_PROFILE

# Language directives appended to the system prompt per selected language.
LANG_DIRECTIVE = {
    "en": "Answer in English.",
    "my": ("Answer in MYANMAR (Burmese) language so the candidate can speak it "
           "aloud naturally. Keep technical terms, tool names and acronyms in "
           "English where that is how Myanmar security professionals actually "
           "say them (e.g. SIEM, Wazuh, MITRE ATT&CK, IDOR, JWT, SOC, firewall, "
           "log). Keep the same answer format and labels (Q:/A:/Score:/Tip:). "
           "Write natural, professional spoken Burmese, not a stiff translation."),
}

def load_keys():
    """Use process environment credentials; legacy plaintext files require opt-in."""
    kf = os.path.join(os.path.dirname(os.path.abspath(__file__)), "keys.txt")
    return load_api_keys(keyfile=kf)


# RELAY MODE (no VPN): point at a Vercel/Cloudflare relay that forwards to Gemini
# from a non-blocked IP. When RELAY_URL is set the app talks ONLY to the relay -
# no local proxy, no local Gemini keys needed (keys live on the relay).
RELAY_URL = os.environ.get("RELAY_URL", "").strip()
RELAY_SECRET = os.environ.get("RELAY_SECRET", "").strip()
USE_RELAY = bool(RELAY_URL)
if USE_RELAY:
    validate_relay_url(RELAY_URL)
    if RELAY_SECRET == "PASTE_YOUR_RELAY_SECRET_HERE":
        RELAY_SECRET = ""
    if __name__ == "__main__" and not RELAY_SECRET:
        RELAY_SECRET = prompt_secret("Relay secret (session only): ")
        if not RELAY_SECRET:
            sys.exit("Relay secret is required. Use a masked prompt or process environment.")
    API_KEYS = []
else:
    API_KEYS = load_keys()
    if __name__ == "__main__" and not API_KEYS:
        API_KEYS = parse_keys([prompt_secret("Gemini API key(s), comma separated (session only): ")])
API_KEY = API_KEYS[0] if API_KEYS else None  # used only for the "has key?" check

# Direct-to-Google is geo-blocked in Myanmar -> route through Privoxy, which
# forwards to your Shadowsocks SOCKS5 (forward-socks5 / 127.0.0.1:1080). With a
# relay we go direct, so the proxy defaults OFF. Set PROXY to override.
PROXY = os.environ.get("PROXY", "" if USE_RELAY else "http://127.0.0.1:8118")
if PROXY and not USE_RELAY:
    # httpx (used by google-genai) honours these env vars.
    os.environ["HTTPS_PROXY"] = PROXY
    os.environ["HTTP_PROXY"] = PROXY

# True when we have *some* way to answer: a relay, or local Gemini keys.
HAS_BACKEND = USE_RELAY or bool(API_KEY)


# --------------------------------------------------------------------------- #
#  Audio helpers
# --------------------------------------------------------------------------- #
def floats_to_wav_bytes(samples: np.ndarray, rate: int = SAMPLE_RATE) -> bytes:
    """Mono float32 [-1,1] -> 16-bit PCM WAV bytes."""
    pcm = np.clip(samples, -1.0, 1.0)
    pcm = (pcm * 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


def get_loopback_mic():
    """Default speaker as a loopback 'microphone' (captures interviewer audio)."""
    spk = sc.default_speaker()
    return sc.get_microphone(spk.name, include_loopback=True)


def get_real_mic():
    return sc.default_microphone()


# --------------------------------------------------------------------------- #
#  Capture thread: records speech segments, pushes WAV bytes to a queue
# --------------------------------------------------------------------------- #
class Capturer(threading.Thread):
    def __init__(self, out_q: queue.Queue, status_cb, busy=None):
        super().__init__(daemon=True)
        self.out_q = out_q
        self.status_cb = status_cb
        self.busy = busy               # Event: set while Brain is answering
        self.running = False
        self.source = "loopback"       # "loopback" | "mic" | "both"
        self.manual = False            # push-to-ask: buffer, send only on demand
        self.last_segment = None       # latest buffered question (wav bytes)
        self.silence_rms = SILENCE_RMS
        self._stop = threading.Event()

    def stop(self):
        self._stop.set()

    def _mics_for(self, source):
        """Return the list of mic devices to open for a given source."""
        if source == "mic":
            return [get_real_mic()]
        if source == "both":
            return [get_real_mic(), get_loopback_mic()]
        return [get_loopback_mic()]

    @staticmethod
    def _mix(frames):
        """Mix one frame from each recorder into a single mono signal."""
        monos = [(f[:, 0] if f.ndim > 1 else f) for f in frames]
        if len(monos) == 1:
            return monos[0]
        return np.clip(np.sum(monos, axis=0), -1.0, 1.0)

    def calibrate(self):
        """Sample ~2s of ambient sound and set the silence threshold above it."""
        frame_len = int(SAMPLE_RATE * FRAME_MS / 1000)
        try:
            mics = self._mics_for(self.source)
            levels = []
            with ExitStack() as stack:
                recs = [stack.enter_context(
                    m.recorder(samplerate=SAMPLE_RATE, channels=CHANNELS,
                               blocksize=frame_len)) for m in mics]
                for _ in range(20):                       # ~2 seconds
                    mono = self._mix([r.record(numframes=frame_len) for r in recs])
                    levels.append(float(np.sqrt(np.mean(mono ** 2)) + 1e-9))
            ambient = float(np.median(levels))
            self.silence_rms = max(ambient * 3.0, 0.004)
            self.status_cb(f"Calibrated: threshold={self.silence_rms:.4f}")
        except Exception as e:
            self.status_cb(f"Calibrate failed: {e}")

    def run(self):
        frame_len = int(SAMPLE_RATE * FRAME_MS / 1000)
        hang_frames = int(SILENCE_HANG_MS / FRAME_MS)
        min_frames = int(MIN_SPEECH_MS / FRAME_MS)
        max_frames = int(MAX_SEGMENT_MS / FRAME_MS)
        self.silence_rms = SILENCE_RMS

        while not self._stop.is_set():
            if not self.running:
                time.sleep(0.1)
                continue
            try:
                mics = self._mics_for(self.source)
            except Exception as e:
                self.status_cb(f"Audio device error: {e}")
                time.sleep(1)
                continue

            using = self.source  # reopen recorders when the source changes
            with ExitStack() as stack:
                recs = [stack.enter_context(
                    m.recorder(samplerate=SAMPLE_RATE, channels=CHANNELS,
                               blocksize=frame_len)) for m in mics]
                self.status_cb("Listening...")
                buf = []
                silent = 0
                in_speech = False
                while (self.running and not self._stop.is_set()
                       and self.source == using):
                    mono = self._mix([r.record(numframes=frame_len) for r in recs])

                    # Single-flight: while the model is answering, don't record
                    # new audio -> no wasted requests on your own voice / noise.
                    if self.busy is not None and self.busy.is_set():
                        if in_speech:
                            buf, silent, in_speech = [], 0, False
                        continue

                    rms = float(np.sqrt(np.mean(mono ** 2)) + 1e-9)
                    if rms > self.silence_rms:
                        in_speech = True
                        silent = 0
                        buf.append(mono.copy())
                        if len(buf) >= max_frames:        # question too long -> flush
                            self._emit(buf)
                            buf, silent, in_speech = [], 0, False
                    elif in_speech:
                        silent += 1
                        buf.append(mono.copy())
                        if silent >= hang_frames:
                            if len(buf) >= min_frames:
                                self._emit(buf)
                            buf, silent, in_speech = [], 0, False

    def _emit(self, buf):
        wav = floats_to_wav_bytes(np.concatenate(buf))
        if self.manual:
            # Push-to-ask: keep only the latest question; user sends it manually.
            self.last_segment = wav
            self.status_cb("Ready — press Answer")
        else:
            self.out_q.put(("audio", wav))
            self.status_cb("Thinking...")


# --------------------------------------------------------------------------- #
#  Gemini worker: turns WAV bytes into an answer, streamed to the UI
# --------------------------------------------------------------------------- #
class Brain(threading.Thread):
    def __init__(self, in_q: queue.Queue, ui_q: queue.Queue, mode_getter,
                 lang_getter, status_cb, busy=None):
        super().__init__(daemon=True)
        self.in_q = in_q
        self.ui_q = ui_q
        self.mode_getter = mode_getter      # () -> "live" | "practice"
        self.lang_getter = lang_getter      # () -> "en" | "my"
        self.status_cb = status_cb
        self.busy = busy                    # Event: set while answering
        self._last_call = 0.0               # for MIN_REQUEST_GAP_S throttle
        self._stop = threading.Event()
        # Relay mode: the Vercel function holds the keys and does its own
        # key/model rotation, so we keep no local clients or lanes.
        if USE_RELAY:
            self.clients = []
            self.lanes = []
        else:
            # One client per API key. Each (key, model) pair is a "lane" with
            # its own free quota -> rotate through them automatically.
            self.clients = [genai.Client(api_key=k) for k in API_KEYS]
            self.lanes = [(ci, m) for ci in range(len(self.clients)) for m in MODELS]
        self.cooldown = {}   # (client_index, model) -> unix time until usable

    def stop(self):
        self._stop.set()

    def _available_lanes(self):
        now = time.time()
        return [ln for ln in self.lanes if self.cooldown.get(ln, 0) < now]

    def _drain_input(self):
        try:
            while True:
                self.in_q.get_nowait()
        except queue.Empty:
            pass

    def run(self):
        cfg_common = dict(temperature=0.4, max_output_tokens=MAX_OUTPUT_TOKENS,
                          thinking_config=types.ThinkingConfig(thinking_budget=0))
        while not self._stop.is_set():
            try:
                kind, payload = self.in_q.get(timeout=0.3)
            except queue.Empty:
                continue
            # Throttle: enforce a minimum gap between API calls (bounds RPM) and
            # collapse a backlog of audio segments to just the newest one.
            if kind == "audio":
                gap = MIN_REQUEST_GAP_S - (time.time() - self._last_call)
                if gap > 0:
                    time.sleep(gap)
                while True:
                    try:
                        kind, payload = self.in_q.get_nowait()
                    except queue.Empty:
                        break
            base = PRACTICE_SYSTEM if self.mode_getter() == "practice" else CYBER_SYSTEM
            sysprompt = base + "\n\n" + LANG_DIRECTIVE.get(self.lang_getter(), LANG_DIRECTIVE["en"])
            if kind == "text":
                text_for_model = (
                    "The candidate TYPED this question and wants an answer now. "
                    "Always answer it directly in the answer format. "
                    "Never reply '(no question)'. If it is a general/get-to-know "
                    "question (e.g. 'who are you', 'tell me about yourself'), "
                    "answer it as a cybersecurity candidate would in an interview.\n"
                    f"Question: {payload}"
                )
                contents = [text_for_model]
                rtype, rpayload = "text", text_for_model
            else:
                contents = [types.Part.from_bytes(data=payload, mime_type="audio/wav")]
                rtype, rpayload = "audio", base64.b64encode(payload).decode("ascii")

            if USE_RELAY:
                self._answer_via_relay(sysprompt, rtype, rpayload)
                continue

            lanes = self._available_lanes()
            if not lanes:
                self._drain_input()
                self.ui_q.put(("status", "Quota reached"))
                self.ui_q.put(("note",
                    "\n[!] Free quota reached on all keys/models "
                    f"({self._wait_str()}). Restart and enter an authorized key.\n"
                    "    Quota ကုန်သွားပါပြီ — keys.txt ထဲ key ထပ်ထည့်ပါ။\n"))
                continue

            if self.busy is not None:
                self.busy.set()             # pause capture while we answer
            self.ui_q.put(("new", ""))
            cfg = types.GenerateContentConfig(system_instruction=sysprompt, **cfg_common)
            done = False
            try:
                for ci, model in lanes:
                    try:
                        self._last_call = time.time()
                        stream = self.clients[ci].models.generate_content_stream(
                            model=model, contents=contents, config=cfg)
                        got = False
                        for chunk in stream:
                            if chunk.text:
                                got = True
                                self.ui_q.put(("token", chunk.text))
                        self.ui_q.put(("token", "" if got else "(no answer)"))
                        done = True
                        break
                    except Exception as e:
                        msg = str(e)
                        if "RESOURCE_EXHAUSTED" in msg or "429" in msg:
                            self.cooldown[(ci, model)] = time.time() + self._retry_secs(msg)
                            continue            # rotate to the next key/model lane
                        if "location is not supported" in msg or "FAILED_PRECONDITION" in msg:
                            self.ui_q.put(("token",
                                "\n[!] ExpressVPN OFF / location blocked. Reconnect "
                                "the VPN (US) and try again.\n    ExpressVPN ပြန်ချိတ်ပါ။\n"))
                            done = True
                            break
                        self.ui_q.put(("token", f"\n[Gemini error: {msg}]"))
                        done = True
                        break

                if not done:        # every lane 429'd
                    self._drain_input()
                    self.ui_q.put(("token",
                        f"\n[!] Free quota reached on all keys/models ({self._wait_str()}). "
                        "Restart and enter an authorized key.\n    Quota ကုန်သွားပါပြီ။\n"))
                self.ui_q.put(("done", ""))
                self.status_cb("Listening...")
            finally:
                if self.busy is not None:
                    self.busy.clear()       # resume capture
                self._drain_input()         # drop anything captured before pause

    def _relay_stream(self, system, rtype, rpayload):
        """POST to the Vercel relay and yield answer-text chunks as they arrive."""
        body = json.dumps({
            "system": system,
            "type": rtype,
            "payload": rpayload,
            "models": MODELS,
            "max_output_tokens": MAX_OUTPUT_TOKENS,
            "temperature": 0.4,
        }).encode("utf-8")
        if not RELAY_SECRET:
            raise RuntimeError("Relay secret is required")
        headers = {"Content-Type": "application/json", "X-Relay-Secret": RELAY_SECRET}
        req = urllib.request.Request(RELAY_URL, data=body, method="POST",
                                     headers=headers)
        dec = codecs.getincrementaldecoder("utf-8")()   # Burmese is multibyte
        with relay_opener().open(req, timeout=90) as resp:
            while True:
                chunk = resp.read(256)
                if not chunk:
                    break
                text = dec.decode(chunk)
                if text:
                    yield text
            tail = dec.decode(b"", final=True)
            if tail:
                yield tail

    def _answer_via_relay(self, system, rtype, rpayload):
        """Run one relay request end to end, streaming tokens into the UI."""
        if self.busy is not None:
            self.busy.set()                 # pause capture while we answer
        self.ui_q.put(("new", ""))
        try:
            self._last_call = time.time()
            got = False
            for piece in self._relay_stream(system, rtype, rpayload):
                got = True
                self.ui_q.put(("token", piece))
            if not got:
                self.ui_q.put(("token", "(no answer)"))
        except urllib.error.HTTPError as e:
            if e.code == 429:
                self._drain_input()
                self.ui_q.put(("token",
                    "\n[!] Free Gemini quota reached on the relay. Add more keys "
                    "in Vercel (GEMINI_API_KEYS).\n    Quota ကုန်သွားပါပြီ။\n"))
            elif e.code == 401:
                self.ui_q.put(("token",
                    "\n[!] Relay rejected the secret. RELAY_SECRET must match the "
                    "value set in Vercel.\n"))
            else:
                detail = ""
                try:
                    detail = e.read().decode("utf-8", "replace")[:200]
                except Exception:
                    pass
                self.ui_q.put(("token", f"\n[Relay error {e.code}: {detail}]\n"))
        except Exception as e:
            self.ui_q.put(("token",
                f"\n[Relay connection error: {e}]\n    Check internet / RELAY_URL.\n"))
        finally:
            self.ui_q.put(("done", ""))
            self.status_cb("Listening...")
            if self.busy is not None:
                self.busy.clear()           # resume capture
            self._drain_input()             # drop anything captured while paused

    def _wait_str(self):
        wait = int(max(self.cooldown.values(), default=0) - time.time())
        if wait <= 0:
            return "try again"
        if wait < 90:
            return f"~{wait}s"
        if wait < 3600:
            return f"~{wait // 60} min"
        return "resets tomorrow"

    @staticmethod
    def _retry_secs(msg):
        # A per-DAY limit won't reset for hours -> long cooldown, don't hammer it.
        if "PerDay" in msg or "per_day" in msg:
            return 6 * 3600.0
        m = re.search(r"retry in ([\d.]+)s", msg) or re.search(r"retryDelay'?: ?'?([\d.]+)s", msg)
        return float(m.group(1)) + 1 if m else 60.0


# --------------------------------------------------------------------------- #
#  UI
# --------------------------------------------------------------------------- #
class App:
    # mode -> (capture source, accent colour, description)
    MODES = {
        "practice": ("mic",      "#ffce54", "you answer — scored + coached"),
        "both":     ("both",     "#5aa9ff", "mock interview (mic + speakers)"),
        "live":     ("loopback", "#37d399", "listen to the interviewer"),
    }
    # Ordered: Practice first = the default, coaching-focused mode.
    MODE_LABELS = {"Practice": "practice", "Mock": "both", "Live": "live"}
    LANG_LABELS = {"မြန်မာ": "my", "English": "en"}

    def __init__(self, root):
        self.root = root
        self.mode = "practice"           # default to the coaching mode
        self.lang = "my"                 # "my" Myanmar / "en" English
        self.last_answer = ""
        self.seg_q = queue.Queue()
        self.ui_q = queue.Queue()

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")

        root.title("Interview Copilot")
        root.attributes("-topmost", True)
        root.geometry("560x740+40+40")
        root.minsize(480, 560)
        root.configure(fg_color="#0d1017")
        # Re-assert size after layout settles (CTk can over-expand on first draw).
        root.after(80, lambda: root.geometry("560x740"))

        my = ctk.CTkFont(family="Myanmar Text", size=15)
        my_bold = ctk.CTkFont(family="Myanmar Text", size=15, weight="bold")
        ui = ctk.CTkFont(family="Segoe UI", size=13)
        ui_bold = ctk.CTkFont(family="Segoe UI", size=13, weight="bold")
        self._fonts = (my, my_bold, ui, ui_bold)

        # ---- header: title + status pill ----
        header = ctk.CTkFrame(root, fg_color="transparent")
        header.pack(fill="x", padx=16, pady=(14, 6))
        ctk.CTkLabel(header, text="\U0001f3a4  Interview Copilot",
                     font=ctk.CTkFont(family="Segoe UI", size=18, weight="bold"),
                     text_color="#eaf0f7").pack(side="left")
        self.status_pill = ctk.CTkLabel(
            header, text="●  Idle", font=ui, corner_radius=12, width=110,
            height=28, fg_color="#1b2230", text_color="#9aa4b2")
        self.status_pill.pack(side="right")

        # ---- controls card ----
        card = ctk.CTkFrame(root, fg_color="#141a24", corner_radius=14)
        card.pack(fill="x", padx=16, pady=6)
        card.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(card, text="Mode", font=ui, text_color="#9aa4b2",
                     width=58, anchor="w").grid(row=0, column=0, padx=(14, 6),
                                                 pady=(14, 6), sticky="w")
        self.mode_seg = ctk.CTkSegmentedButton(
            card, values=list(self.MODE_LABELS.keys()), font=ui,
            command=self._on_mode_seg, selected_color="#2563eb",
            selected_hover_color="#1d4ed8")
        self.mode_seg.set("Practice")
        self.mode_seg.grid(row=0, column=1, padx=(0, 14), pady=(14, 6), sticky="ew")

        ctk.CTkLabel(card, text="Language", font=ui, text_color="#9aa4b2",
                     width=58, anchor="w").grid(row=1, column=0, padx=(14, 6),
                                                pady=(0, 14), sticky="w")
        self.lang_seg = ctk.CTkSegmentedButton(
            card, values=list(self.LANG_LABELS.keys()), font=my,
            command=self._on_lang_seg, selected_color="#d97706",
            selected_hover_color="#b45309")
        self.lang_seg.set("မြန်မာ")
        self.lang_seg.grid(row=1, column=1, padx=(0, 14), pady=(0, 14), sticky="ew")

        # ---- primary start/stop ----
        self.start_btn = ctk.CTkButton(
            root, text="▶   Start Listening", font=ui_bold, height=46,
            corner_radius=12, fg_color="#16a34a", hover_color="#15803d",
            command=self.toggle_listen)
        self.start_btn.pack(fill="x", padx=16, pady=(8, 6))

        # ---- push-to-ask row: switch + "Answer now" ----
        ptarow = ctk.CTkFrame(root, fg_color="transparent")
        ptarow.pack(fill="x", padx=16, pady=(0, 6))
        self.pta_switch = ctk.CTkSwitch(
            ptarow, text="Push-to-ask  (saves cost)", font=ui,
            command=self.toggle_capture, progress_color="#d97706")
        self.pta_switch.pack(side="left")
        self.answer_btn = ctk.CTkButton(
            ptarow, text="⚡ Answer now  (Ctrl+Alt+A)", font=ui_bold, height=34,
            corner_radius=10, fg_color="#2563eb", hover_color="#1d4ed8",
            command=self.send_now, state="disabled")
        self.answer_btn.pack(side="right")

        # ---- answer area ----
        self.txt = ctk.CTkTextbox(
            root, font=my, wrap="word", corner_radius=12,
            fg_color="#0b0e14", text_color="#e8edf4", border_width=0)
        self.txt.pack(fill="both", expand=True, padx=16, pady=6)

        # ---- typed question ----
        ask = ctk.CTkFrame(root, fg_color="transparent")
        ask.pack(fill="x", padx=16, pady=(0, 6))
        self.entry = ctk.CTkEntry(
            ask, font=my, height=40, corner_radius=10,
            placeholder_text="Type a question and press Enter…",
            fg_color="#0b0e14", border_color="#243044")
        self.entry.pack(side="left", fill="x", expand=True)
        self.entry.bind("<Return>", lambda e: self.ask_typed())
        ctk.CTkButton(ask, text="Ask", width=70, height=40, corner_radius=10,
                      font=ui_bold, command=self.ask_typed).pack(side="left",
                                                                 padx=(8, 0))

        # ---- secondary actions ----
        row = ctk.CTkFrame(root, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=(0, 6))
        for txt, cmd in (("\U0001f399  Calibrate", self.calibrate),
                         ("⧉  Copy", self.copy_answer),
                         ("\U0001f5d1  Clear", self.clear)):
            ctk.CTkButton(row, text=txt, command=cmd, font=ui, height=34,
                          corner_radius=10, fg_color="#1b2230",
                          hover_color="#27344a", text_color="#cdd6e3"
                          ).pack(side="left", expand=True, fill="x", padx=3)

        ctk.CTkLabel(
            root, text="Ctrl+Alt+L start  •  +A answer  •  +M mode  "
                       "•  +G language  •  +H hide",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color="#5b6675").pack(pady=(0, 10))

        if not HAS_BACKEND:
            self._print("[!] No backend configured. Set RELAY_URL (relay mode) "
                        "or GEMINI_API_KEY, then restart.\n")
        elif USE_RELAY:
            self._print(f"[i] Relay mode — no VPN needed. {RELAY_URL}\n")

        self.busy = threading.Event()       # set while answering -> pause capture
        self.cap = Capturer(self.seg_q, self.set_status, busy=self.busy)
        self.cap.start()
        self.brain = None
        if HAS_BACKEND:
            self.brain = Brain(self.seg_q, self.ui_q, lambda: self.mode,
                               lambda: self.lang, self.set_status, busy=self.busy)
            self.brain.start()

        self._bind_hotkeys()
        self.root.after(60, self._drain_ui)

    def _bind_hotkeys(self):
        for key, fn in (("l", self.toggle_listen),
                        ("m", self.toggle_mode),
                        ("g", self.toggle_lang),
                        ("a", self.send_now),
                        ("h", self.toggle_hide)):
            self.root.bind_all(f"<Control-Alt-{key}>", lambda e, f=fn: f())
            self.root.bind_all(f"<Control-Alt-{key.upper()}>", lambda e, f=fn: f())

    # ---- actions ----
    def toggle_listen(self):
        self.cap.running = not self.cap.running
        if self.cap.running:
            self.start_btn.configure(text="⏸   Stop Listening",
                                     fg_color="#dc2626", hover_color="#b91c1c")
            self.set_status("Listening...")
        else:
            self.start_btn.configure(text="▶   Start Listening",
                                     fg_color="#16a34a", hover_color="#15803d")
            self.set_status("stopped")

    def _set_mode(self, mode):
        self.mode = mode
        source, _, desc = self.MODES[mode]
        self.cap.source = source
        try:
            while True:
                self.seg_q.get_nowait()
        except queue.Empty:
            pass
        self._print(f"\n── mode: {mode.upper()} ({desc}) ──\n")

    def _on_mode_seg(self, value):
        self._set_mode(self.MODE_LABELS[value])

    def toggle_mode(self):
        order = list(self.MODE_LABELS.values())
        nxt = order[(order.index(self.mode) + 1) % len(order)]
        self._set_mode(nxt)
        label = [k for k, v in self.MODE_LABELS.items() if v == nxt][0]
        self.mode_seg.set(label)

    def _set_lang(self, lang):
        self.lang = lang
        name = "Myanmar (Burmese)" if lang == "my" else "English"
        self._print(f"\n── language: {name} ──\n")

    def _on_lang_seg(self, value):
        self._set_lang(self.LANG_LABELS[value])

    def toggle_lang(self):
        self._set_lang("en" if self.lang == "my" else "my")
        label = [k for k, v in self.LANG_LABELS.items() if v == self.lang][0]
        self.lang_seg.set(label)

    def toggle_capture(self):
        self.cap.manual = bool(self.pta_switch.get())
        self.answer_btn.configure(
            state="normal" if self.cap.manual else "disabled")
        mode = "Push-to-ask (tap Answer to send)" if self.cap.manual else "Auto-answer"
        self._print(f"\n── capture: {mode} ──\n")

    def send_now(self):
        if not self.cap.manual:
            return                      # auto mode sends on its own
        if not self.brain:
            return
        seg = self.cap.last_segment
        if seg:
            self.cap.last_segment = None
            self.seg_q.put(("audio", seg))
            self.set_status("Thinking...")
        else:
            self.set_status("No question captured yet")

    def toggle_hide(self):
        if self.root.state() == "withdrawn":
            self.root.deiconify()
        else:
            self.root.withdraw()

    def clear(self):
        self.txt.delete("1.0", "end")

    def calibrate(self):
        self.set_status("Calibrating (stay quiet ~2s)...")
        threading.Thread(target=self.cap.calibrate, daemon=True).start()

    def copy_answer(self):
        if self.last_answer.strip():
            self.root.clipboard_clear()
            self.root.clipboard_append(self.last_answer.strip())
            self.set_status("Answer copied")

    def ask_typed(self):
        q = self.entry.get().strip()
        if not q:
            return
        if not self.brain:
            self._print("[!] No API key - cannot ask.\n")
            return
        self.entry.delete(0, "end")
        self._print(f"\n\U0001f5e8  {q}\n")
        self.set_status("Thinking...")
        self.seg_q.put(("text", q))

    # ---- ui plumbing ----
    def set_status(self, s):
        self.ui_q.put(("status", s))

    # status text -> (display, dot/text colour, pill background)
    def _status_style(self, s):
        low = s.lower()
        if "listening" in low:
            return "●  Listening", "#37d399", "#10241c"
        if "think" in low:
            return "●  Thinking…", "#5aa9ff", "#102036"
        if "calibrat" in low:
            return "●  Calibrating", "#5aa9ff", "#102036"
        if "copied" in low:
            return "✔  Copied", "#37d399", "#10241c"
        if "stopped" in low:
            return "●  Stopped", "#9aa4b2", "#1b2230"
        if "error" in low or "fail" in low:
            return "●  Error", "#ff6b6b", "#2a1414"
        return "●  " + s, "#9aa4b2", "#1b2230"

    def _print(self, s):
        self.txt.insert("end", s)
        self.txt.see("end")

    def _drain_ui(self):
        try:
            while True:
                kind, payload = self.ui_q.get_nowait()
                if kind == "status":
                    text, fg, bg = self._status_style(payload)
                    self.status_pill.configure(text=text, text_color=fg,
                                               fg_color=bg)
                elif kind == "new":
                    self.last_answer = ""
                    self._print("\n" + "─" * 38 + "\n")
                elif kind == "token":
                    self.last_answer += payload
                    self._print(payload)
                elif kind == "note":
                    self._print(payload)
                elif kind == "done":
                    self._print("\n")
        except queue.Empty:
            pass
        self.root.after(60, self._drain_ui)


def main():
    root = ctk.CTk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
