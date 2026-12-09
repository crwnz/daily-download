"""Narration: one audio file per scene, cached by content hash.

Per-scene files are what make single-line re-takes cheap: edit one scene's
narration (or delete its cache file) and only that scene is regenerated.

Backends:
  kokoro  - production. Kokoro-82M (Apache-2.0), runs on CPU in GitHub Actions.
  espeak  - robotic but real speech, for local tests only (never for published videos).
  test    - silent audio with a realistic duration, for unit tests.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
import wave
from pathlib import Path

log = logging.getLogger(__name__)
SR = 24000
DEFAULT_VOICE = os.environ.get("DDL_VOICE", "am_michael")   # a Kokoro American English male voice
WORDS_PER_SEC = 2.6                                          # ~156 wpm, used by the test backend


def apply_pronunciations(text: str, pron: dict[str, str]) -> str:
    for word, say in sorted(pron.items(), key=lambda kv: -len(kv[0])):
        text = re.sub(rf"\b{re.escape(word)}\b", say, text)
    return text


def cache_key(text: str, voice: str, backend: str) -> str:
    return hashlib.sha256(json.dumps([text, voice, backend]).encode()).hexdigest()[:16]


def _write_wav(path: Path, samples) -> None:
    import numpy as np
    a = np.clip(np.asarray(samples, dtype="float32"), -1, 1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((a * 32767).astype("<i2").tobytes())


def _test_backend(text: str, out: Path) -> None:
    import numpy as np
    secs = max(1.0, len(text.split()) / WORDS_PER_SEC)
    _write_wav(out, np.zeros(int(secs * SR), dtype="float32"))


def _espeak_backend(text: str, out: Path) -> None:
    raw = out.with_suffix(".raw.wav")
    subprocess.run(["espeak-ng", "-s", "165", "-w", str(raw), text], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-ar", str(SR), "-ac", "1", str(out)], check=True)
    raw.unlink()


_kokoro = None


def _kokoro_backend(text: str, out: Path, voice: str) -> None:
    global _kokoro
    import numpy as np
    if _kokoro is None:
        from kokoro import KPipeline  # imported lazily: heavy, production only
        _kokoro = KPipeline(lang_code="a")
    chunks = [audio for _, _, audio in _kokoro(text, voice=voice, speed=1.0)]
    if not chunks:
        raise RuntimeError(f"kokoro returned no audio for: {text[:60]}")
    pad = np.zeros(int(0.12 * SR), dtype="float32")
    _write_wav(out, np.concatenate([np.concatenate([np.asarray(c, dtype="float32"), pad]) for c in chunks]))


def synthesize(text: str, out_dir: Path, *, voice: str = DEFAULT_VOICE, backend: str | None = None,
               pronunciations: dict | None = None) -> Path:
    """Return a WAV for this exact text+voice, generating it only if not cached."""
    backend = backend or os.environ.get("DDL_TTS", "kokoro")
    spoken = apply_pronunciations(text, pronunciations or {})
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{cache_key(spoken, voice, backend)}.wav"
    if out.exists() and out.stat().st_size > 1000:
        return out
    tmp = out.with_suffix(".tmp.wav")
    if backend == "test":
        _test_backend(spoken, tmp)
    elif backend == "espeak":
        _espeak_backend(spoken, tmp)
    elif backend == "kokoro":
        _kokoro_backend(spoken, tmp, voice)
    else:
        raise ValueError(f"unknown TTS backend {backend}")
    tmp.rename(out)
    return out


def duration(path: Path) -> float:
    with wave.open(str(path)) as w:
        return w.getnframes() / w.getframerate()


def concat(wavs: list[Path], out: Path, gap: float = 0.25) -> list[tuple[float, float]]:
    """Join scene audio with a short gap. Returns (start, end) seconds of each scene."""
    import numpy as np
    parts, spans, t = [], [], 0.0
    silence = np.zeros(int(gap * SR), dtype="float32")
    for p in wavs:
        with wave.open(str(p)) as w:
            if w.getframerate() != SR:
                raise ValueError(f"{p} is {w.getframerate()} Hz, expected {SR}")
            a = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype("float32") / 32767
        spans.append((t, t + len(a) / SR))
        parts += [a, silence]
        t += (len(a) + len(silence)) / SR
    _write_wav(out, np.concatenate(parts) if parts else np.zeros(SR))
    return spans
