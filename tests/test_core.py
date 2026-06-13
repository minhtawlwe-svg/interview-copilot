"""Unit tests for Interview Copilot's pure logic.

These avoid audio hardware and the network: they exercise WAV encoding, key
loading/dedup, quota-backoff parsing, and audio mixing. If a heavy dependency
(numpy / soundcard / google-genai / customtkinter) is missing, the whole module
is skipped cleanly rather than failing.
"""
import io
import os
import sys
import wave

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

np = pytest.importorskip("numpy")
ic = pytest.importorskip("interview_copilot")

floats_to_wav_bytes = ic.floats_to_wav_bytes
Capturer = ic.Capturer
Brain = ic.Brain


# --------------------------------------------------------------------------- #
#  WAV encoding
# --------------------------------------------------------------------------- #
def test_wav_roundtrip_header_and_length():
    samples = (np.sin(np.linspace(0, 6.28, 1600)) * 0.5).astype(np.float32)
    data = floats_to_wav_bytes(samples, rate=16000)
    with wave.open(io.BytesIO(data), "rb") as w:
        assert w.getnchannels() == 1
        assert w.getsampwidth() == 2          # 16-bit
        assert w.getframerate() == 16000
        assert w.getnframes() == len(samples)


def test_wav_clips_out_of_range():
    samples = np.array([2.0, -2.0, 0.0], dtype=np.float32)  # beyond [-1, 1]
    data = floats_to_wav_bytes(samples)
    with wave.open(io.BytesIO(data), "rb") as w:
        pcm = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    assert pcm[0] == 32767                      # +2.0 clipped to full-scale
    assert pcm[1] == -32767                      # -2.0 clipped
    assert pcm[2] == 0


# --------------------------------------------------------------------------- #
#  Audio mixing
# --------------------------------------------------------------------------- #
def test_mix_single_frame_passthrough():
    f = np.array([0.1, -0.2, 0.3], dtype=np.float32)
    assert np.allclose(Capturer._mix([f]), f)


def test_mix_sums_and_clips():
    a = np.array([0.6, -0.6, 0.1])
    b = np.array([0.6, -0.6, 0.1])
    out = Capturer._mix([a, b])
    assert out[0] == pytest.approx(1.0)          # 1.2 clipped to 1.0
    assert out[1] == pytest.approx(-1.0)         # -1.2 clipped to -1.0
    assert out[2] == pytest.approx(0.2)


def test_mix_takes_first_channel_of_stereo():
    stereo = np.array([[0.5, 0.9], [-0.5, 0.2]])  # col 0 = [0.5, -0.5]
    assert np.allclose(Capturer._mix([stereo]), [0.5, -0.5])


# --------------------------------------------------------------------------- #
#  Quota-backoff parsing
# --------------------------------------------------------------------------- #
def test_retry_secs_per_day_is_long():
    assert Brain._retry_secs("violated PerDay limit") == 6 * 3600.0


def test_retry_secs_parses_retry_in():
    assert Brain._retry_secs("please retry in 12.5s") == pytest.approx(13.5)


def test_retry_secs_parses_retry_delay_field():
    assert Brain._retry_secs("retryDelay': '7s'") == pytest.approx(8.0)


def test_retry_secs_default_when_unparseable():
    assert Brain._retry_secs("some other 429") == 60.0


# --------------------------------------------------------------------------- #
#  Key loading
# --------------------------------------------------------------------------- #
def test_load_keys_dedups_and_preserves_order(monkeypatch):
    for v in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("GEMINI_API_KEYS", "kA, kB kA,kC")
    keys = ic.load_keys()
    assert "kA" in keys and "kB" in keys and "kC" in keys
    assert keys.count("kA") == 1                  # de-duplicated
    assert keys.index("kA") < keys.index("kB") < keys.index("kC")  # order kept


def test_load_keys_skips_placeholder(monkeypatch):
    for v in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GEMINI_API_KEYS"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "PASTE_YOUR_KEY_HERE")
    assert "PASTE_YOUR_KEY_HERE" not in ic.load_keys()
