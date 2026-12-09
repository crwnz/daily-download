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
    segs, _ = _model.transcribe(a, word_timestamps=True, language="en", vad_filter=False)
    heard = [{"word": w.word.strip(), "start": w.start, "end": w.end} for s in segs for w in (s.words or [])]
    return heard or None


def _match(words: list[str], heard: list[dict]) -> list[dict] | None:
    """Align script words to heard words; unmatched script words are interpolated between neighbours."""
    import difflib
    a = [re.sub(r"[^a-z0-9]", "", w.lower()) for w in words]
    b = [re.sub(r"[^a-z0-9]", "", h["word"].lower()) for h in heard]
    times: list[tuple[float, float] | None] = [None] * len(words)
    sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
    for blk in sm.get_matching_blocks():
        for k in range(blk.size):
            h = heard[blk.b + k]
            times[blk.a + k] = (h["start"], h["end"])
    matched = sum(t is not None for t in times)
    if matched < 0.5 * len(words):
        return None
    out = []
    for i, w in enumerate(words):
        if times[i] is None:
            prev = next((times[j] for j in range(i - 1, -1, -1) if times[j]), (0.0, 0.0))
            nxt_i = next((j for j in range(i + 1, len(words)) if times[j]), None)
            nxt = times[nxt_i] if nxt_i is not None else (prev[1] + 0.3 * (len(words) - i), 0)
            gap = (nxt_i - i + 1) if nxt_i is not None else (len(words) - i + 1)
            st = prev[1] + (nxt[0] - prev[1]) / gap
            times[i] = (st, st + max(0.08, (nxt[0] - prev[1]) / gap * 0.9))
        out.append({"word": w, "start": round(times[i][0], 3), "end": round(times[i][1], 3)})
    return out


def word_timings(audio: Path, text: str, total: float) -> list[dict]:
    """Map the script's own words onto heard timings, so captions keep the script's spelling."""
    words = text.split()
    heard = None
    try:
        heard = whisper_words(audio, text)
    except Exception as exc:  # noqa: BLE001
        log.warning("whisper failed on %s: %s; estimating", audio.name, exc)
    out = _match(words, heard) if heard else None
    if out is None:
        if heard:
            log.warning("whisper matched under half of %d script words in %s; estimating", len(words), audio.name)
        return estimate(text, total)
    return out
