"""Mood-matched music from the YouTube Audio Library (no-attribution tracks only).

assets/music/library.json lists every track with its vibe tags and measured
features (tempo, energy, brightness, intro length). `pick(vibe, seconds)` returns
the best track for a script section, plus a start offset that skips quiet intros,
so the bed lands with energy right away. `bed_for_sections()` stitches one bed for
a whole script: one track per section with short crossfades, ducked later under VO.

Vibes used by scripts:
  theme     - show open, character intros, upbeat cartoon energy
  sneaky    - explaining how the scam works
  tense     - red flags, the "wait, what?" moment
  verdict   - the SCAM or NAH reveal
  comedy    - brainrot bits, roasts, banter
  calm      - tips, how to stay safe, outro
  mob       - Tonno's segments
"""
from __future__ import annotations

import json
import random
import subprocess
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
LIB_DIR = ROOT / "assets" / "music" / "yt"
CATALOG = ROOT / "assets" / "music" / "library.json"
SR = 48000

# Hand-tagged from the library's own genre/mood plus a listen-through of features.
# First vibe is the primary one; extra vibes are fallbacks.
TAGS = {
    "Demented 90s Cartoon Theme": ["theme", "comedy"],
    "Jumpy Pants": ["theme", "comedy"],
    "uWu Victory": ["theme", "verdict"],
    "Hot Drop Bus": ["theme"],
    "Suave Sleuth": ["sneaky", "calm"],
    "Shadowstep": ["sneaky"],
    "Y2K Heist": ["sneaky"],
    "Misdirection": ["sneaky", "calm"],
    "Stake Out": ["sneaky", "tense"],
    "Conspiracy Theory": ["tense", "sneaky"],
    "Final Boss Battle": ["tense", "verdict"],
    "Duty Calls": ["tense"],
    "Radar": ["tense"],
    "In it to Win it": ["verdict", "tense"],
    "Test Your Fight": ["verdict", "tense"],
    "Dismantled Toys": ["comedy", "sneaky"],
    "Bodega Cat": ["comedy", "calm"],
    "Disco Snowball": ["comedy", "theme"],
    "Oats with Sugar": ["comedy", "theme"],
    "Planet zoid": ["comedy"],
    "Toys Are Us": ["comedy", "theme"],
    "True Crime Documentary and Chill": ["calm", "sneaky"],
    "Lark in the Dark": ["calm", "sneaky"],
    "Cocktail Lounge": ["calm", "mob"],
    "Royal Flush": ["mob"],
    "Hellcat": ["mob", "comedy"],
}


def _decode(path: Path, sr=22050) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(sr),
                          "-f", "f32le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32)


def analyze(path: Path) -> dict:
    import librosa
    y = _decode(path)
    sr = 22050
    tempo, beats = librosa.beat.beat_track(y=y, sr=sr)
    rms = librosa.feature.rms(y=y, hop_length=2048)[0]
    t = librosa.frames_to_time(np.arange(len(rms)), sr=sr, hop_length=2048)
    cen = librosa.feature.spectral_centroid(y=y, sr=sr, hop_length=2048)[0]
    loud = rms > 0.6 * np.median(rms)
    intro = float(t[np.argmax(loud)]) if loud.any() else 0.0
    # 1-second energy curve, normalized, for picking offsets
    per_s = [float(np.sqrt(np.mean(y[i * sr:(i + 1) * sr] ** 2))) for i in range(len(y) // sr)]
    peak = max(per_s) or 1.0
    return {
        "seconds": round(len(y) / sr, 2),
        "bpm": round(float(np.atleast_1d(tempo)[0]), 1),
        "energy": round(float(np.median(rms)), 4),
        "brightness": round(float(np.median(cen)), 0),
        "intro_s": round(intro, 2),
        "curve": [round(v / peak, 2) for v in per_s],
        "beat_times": [round(float(b), 3) for b in librosa.frames_to_time(beats, sr=sr)[:400]],
    }


def build_catalog() -> list[dict]:
    out = []
    for f in sorted(LIB_DIR.glob("*.mp3")):
        title, _, artist = f.stem.partition(" - ")
        tags = TAGS.get(title)
        if not tags:
            continue
        feat = analyze(f)
        out.append({"title": title, "artist": artist, "file": f"yt/{f.name}", "vibes": tags,
                    "source": "YouTube Audio Library", "license": "No attribution required", **feat})
    CATALOG.write_text(json.dumps(out, indent=1))
    return out


def catalog() -> list[dict]:
    return json.loads(CATALOG.read_text())


def pick(vibe: str, seconds: float, *, seed: int = 0, avoid: set[str] = frozenset()) -> tuple[dict, float]:
    """Best track for a vibe and a start offset (s) that skips the quiet intro and fits the length."""
    cat = catalog()
    rng = random.Random(seed)
    primary = [c for c in cat if c["vibes"][0] == vibe and c["title"] not in avoid]
    backup = [c for c in cat if vibe in c["vibes"][1:] and c["title"] not in avoid]
    pool = primary or backup or [c for c in cat if c["title"] not in avoid] or cat
    track = rng.choice(pool)
    curve = track["curve"]
    need = int(seconds) + 1
    start = int(track["intro_s"])
    if start + need > len(curve):
        start = max(0, len(curve) - need)
    # snap to the nearest beat so the cut lands on the groove
    beats = track.get("beat_times") or [start]
    start = min(beats, key=lambda b: abs(b - start))
    return track, float(start)


def load(track: dict, start: float, seconds: float) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{seconds + 0.5:.3f}",
                          "-i", str(LIB_DIR.parent / track["file"]), "-ac", "1", "-ar", str(SR),
                          "-f", "f32le", "-"], capture_output=True, check=True).stdout
    y = np.frombuffer(raw, dtype=np.float32).astype("float64")
    n = int(seconds * SR)
    if len(y) < n:
        y = np.pad(y, (0, n - len(y)))
    return y[:n]


def bed_for_sections(sections: list[tuple[str, float]], *, seed: int = 0, xfade: float = 0.8) -> tuple[np.ndarray, list[dict]]:
    """sections = [(vibe, seconds), ...]. Same vibe in a row keeps the same track."""
    out = np.zeros(0)
    used, plan = set(), []
    prev_vibe, cur = None, None
    for i, (vibe, secs) in enumerate(sections):
        if vibe != prev_vibe:
            track, start = pick(vibe, secs, seed=seed + i, avoid=used)
            used.add(track["title"])
            cur = [track, start]
        else:
            cur[1] += sections[i - 1][1]
        track, start = cur
        seg = load(track, start, secs + xfade)
        seg /= (np.sqrt(np.mean(seg ** 2)) + 1e-9) / 0.12        # level-match tracks
        plan.append({"vibe": vibe, "title": track["title"], "artist": track["artist"], "start": round(start, 2),
                     "seconds": secs})
        if len(out) and vibe != prev_vibe:
            k = int(xfade * SR)
            ramp = np.linspace(0, 1, k)
            out[-k:] = out[-k:] * (1 - ramp) + seg[:k] * ramp
            out = np.concatenate([out, seg[k:int((secs + xfade) * SR)]])
        else:
            out = np.concatenate([out, seg[:int(secs * SR)]])
        prev_vibe = vibe
    fade = int(1.5 * SR)
    out[-fade:] *= np.linspace(1, 0, fade)
    return out, plan


if __name__ == "__main__":
    for c in build_catalog():
        print(f'{c["title"]:<35} {c["vibes"][0]:<8} {c["bpm"]:>6} bpm  energy {c["energy"]:.3f}  intro {c["intro_s"]}s')
