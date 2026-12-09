"""Word timings for a scene's narration, used to time captions and visual reveals.

Production uses faster-whisper on the generated audio (free, CPU). If it isn't
installed, timings are estimated from word length, which is close enough for tests.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

log = logging.getLogger(__name__)
_model = None


def estimate(text: str, total: float) -> list[dict]:
    words = text.split()
    if not words:
        return []
    weights = [len(re.sub(r"\W", "", w)) + 2 + (4 if re.search(r"[.,;:!?]$", w) else 0) for w in words]
    scale = total / sum(weights)
    out, t = [], 0.0
    for w, wt in zip(words, weights):
        d = wt * scale
        out.append({"word": w, "start": round(t, 3), "end": round(t + d * 0.9, 3)})
        t += d
    return out


def whisper_words(audio: Path, text: str) -> list[dict] | None:
    global _model
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return None
    if _model is None:
        _model = WhisperModel("base.en", device="cpu", compute_type="int8")
    # Decode the WAV ourselves (16 kHz mono float32) so we don't depend on PyAV's API, which changes between versions.
    import wave
    import numpy as np
    with wave.open(str(audio)) as w:
        sr = w.getframerate()
        a = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype("float32") / 32768
    if sr != 16000:
        n = int(len(a) * 16000 / sr)
        a = np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a).astype("float32")
    segs, _ = _model.transcribe(a, word_timestamps=True, initial_prompt=text[:200], language="en")
    heard = [{"word": w.word.strip(), "start": w.start, "end": w.end} for s in segs for w in (s.words or [])]
    return heard or None


def word_timings(audio: Path, text: str, total: float) -> list[dict]:
    """Map the script's own words onto heard timings, so captions keep the script's spelling."""
    words = text.split()
    heard = None
    try:
        heard = whisper_words(audio, text)
    except Exception as exc:  # noqa: BLE001
        log.warning("whisper failed on %s: %s; estimating", audio.name, exc)
    if not heard:
        return estimate(text, total)
    if abs(len(heard) - len(words)) > max(3, 0.15 * len(words)):
        log.warning("whisper heard %d words, script has %d; estimating", len(heard), len(words))
        return estimate(text, total)
    out = []
    for i, w in enumerate(words):
        h = heard[min(int(i * len(heard) / len(words)), len(heard) - 1)]
        out.append({"word": w, "start": round(h["start"], 3), "end": round(h["end"], 3)})
    return out
