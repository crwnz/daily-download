"""Original background music and sound effects, synthesized in code.

Nothing here is sampled or downloaded, so there is no licence to track and no
Content ID claim possible. Each story gets its own variation (key, chords, tempo,
groove) from a seed, in a calm "news lo-fi" style that sits under a voice:

  pads (soft detuned chords) + sub bass + gentle drums + a plucked arpeggio,
  rendered as seamless loops with a light reverb, then sequenced:
  intro (no drums) -> main loop -> breakdown every 4th loop -> fade out.

Also: the intro sting (riser + impact + chord stab), whooshes for scene cuts and
the outro button. If assets/music/ has tracks (e.g. from the YouTube Audio
Library), those are used for the bed instead; the SFX are still ours.
"""
from __future__ import annotations

import random
import wave
from pathlib import Path

import numpy as np

SR = 48000

PROGRESSIONS = [        # semitone offsets from the key root (minor-ish, calm, forward-moving)
    [(0, 3, 7, 10), (-4, 0, 3, 7), (-7, -3, 0, 3), (-2, 2, 5, 9)],   # i7 - VI - iv... - VII
    [(0, 3, 7, 14), (5, 8, 12, 15), (-4, 0, 3, 7), (-2, 2, 5, 10)],
    [(0, 4, 7, 11), (-3, 0, 4, 7), (5, 9, 12, 16), (7, 11, 14, 17)],  # major 7 flavour
    [(0, 3, 7, 10), (3, 7, 10, 14), (-2, 2, 5, 9), (5, 8, 12, 15)],
]
MOODS = {"ai_tech": (88, 57), "internet": (100, 60), "business": (84, 55), None: (90, 57)}   # bpm, root midi


def _hz(midi):
    return 440.0 * 2 ** ((np.asarray(midi, dtype="float64") - 69) / 12)


def _env(n, a, r):
    e = np.ones(n)
    a, r = min(int(a * SR), n), min(int(r * SR), n)
    if a:
        e[:a] = np.linspace(0, 1, a)
    if r:
        e[-r:] *= np.linspace(1, 0, r)
    return e


def _saw_soft(f, t, harmonics=7):
    out = np.zeros_like(t)
    for k in range(1, harmonics + 1):
        out += np.sin(2 * np.pi * f * k * t) / (k ** 1.6)     # steep roll-off = warm, filtered sound
    return out


def _onepole(x, a):
    """Cheap low-pass. a in (0,1): smaller = darker."""
    y = np.empty_like(x)
    acc = 0.0
    for i in range(len(x)):          # only used on short noise bursts
        acc += a * (x[i] - acc)
        y[i] = acc
    return y


def _reverb_loop(x, seconds=1.6, mix=0.22, seed=0):
    """Circular convolution with a decaying-noise impulse, so the loop's tail wraps seamlessly."""
    rng = np.random.default_rng(seed)
    n = len(x)
    ir_len = min(int(seconds * SR), n)
    ir = rng.standard_normal(ir_len) * np.exp(-np.linspace(0, 6, ir_len))
    ir /= np.abs(ir).sum() / 6
    irp = np.zeros(n)
    irp[:ir_len] = ir
    wet = np.real(np.fft.ifft(np.fft.fft(x) * np.fft.fft(irp)))
    return x * (1 - mix) + wet * mix


class Composer:
    def __init__(self, seed: int, pillar=None):
        self.rng = random.Random(seed)
        bpm, root = MOODS.get(pillar, MOODS[None])
        self.bpm = bpm + self.rng.choice([-4, -2, 0, 2, 4])
        self.root = root + self.rng.choice([-2, 0, 2, 3, 5])
        self.prog = self.rng.choice(PROGRESSIONS)
        self.beat = 60 / self.bpm
        self.bar = 4 * self.beat
        self.seed = seed

    def _loop(self, drums: bool, arp: bool) -> np.ndarray:
        bars = 8
        n = int(bars * self.bar * SR)
        t_all = np.arange(n) / SR
        mix = np.zeros(n)
        nrng = np.random.default_rng(self.seed + (1 if drums else 0))
        for b in range(bars):
            chord = self.prog[b % 4]
            s0, s1 = int(b * self.bar * SR), int((b + 1) * self.bar * SR)
            t = t_all[: s1 - s0]
            seg = np.zeros(s1 - s0)
            for note in chord:                         # pad: two detuned voices per note
                f = _hz(self.root + 12 + note)
                seg += 0.11 * (_saw_soft(f * 1.003, t) + _saw_soft(f * 0.997, t + 0.01))
            seg *= _env(len(seg), 0.35, 0.3) * (0.85 + 0.15 * np.sin(2 * np.pi * 0.5 * t))
            fb = _hz(self.root - 12 + chord[0])        # sub bass on 1 and the "and" of 2
            for pos in (0, 1.5, 2.5 if b % 2 else 3):
                a = int(pos * self.beat * SR)
                ln = min(int(self.beat * 0.9 * SR), len(seg) - a)
                if ln > 0:
                    tb = t[:ln]
                    seg[a:a + ln] += 0.32 * (np.sin(2 * np.pi * fb * tb) + 0.25 * np.sin(4 * np.pi * fb * tb)) * np.exp(-tb * 3.2)
            if arp:                                    # plucked 8th-note arpeggio
                tones = [self.root + 24 + chord[i % len(chord)] for i in (0, 1, 2, 3, 2, 1, 2, 3)]
                for k, m in enumerate(tones):
                    a = int(k * self.beat / 2 * SR)
                    ln = min(int(0.5 * SR), len(seg) - a)
                    tp = t[:ln]
                    f = _hz(m)
                    seg[a:a + ln] += 0.06 * (np.sin(2 * np.pi * f * tp) + 0.3 * np.sin(4 * np.pi * f * tp)) * np.exp(-tp * 7)
            if drums:
                for beat in range(4):
                    a = int(beat * self.beat * SR)
                    if beat in (0, 2):                 # kick: pitch-dropping sine
                        ln = int(0.28 * SR)
                        tk = t[:ln]
                        freq = 45 + 75 * np.exp(-tk * 28)
                        seg[a:a + ln] += 0.55 * np.sin(2 * np.pi * np.cumsum(freq) / SR) * np.exp(-tk * 9)
                    else:                              # soft snare/clap: filtered noise
                        ln = int(0.18 * SR)
                        nz = nrng.standard_normal(ln) * np.exp(-np.linspace(0, 9, ln))
                        seg[a:a + ln] += 0.12 * (nz - np.convolve(nz, np.ones(6) / 6, "same"))
                    for half in (0, 1):                # swung closed hats
                        h = a + int((half * 0.56) * self.beat * SR)
                        ln = int(0.04 * SR)
                        if h + ln <= len(seg):
                            nz = nrng.standard_normal(ln)
                            seg[h:h + ln] += 0.035 * (nz - np.convolve(nz, np.ones(3) / 3, "same")) * np.exp(-np.linspace(0, 8, ln))
            mix[s0:s1] += seg[: s1 - s0]
        mix = _reverb_loop(mix, seed=self.seed)
        return mix / (np.abs(mix).max() + 1e-9) * 0.6

    def bed(self, seconds: float) -> np.ndarray:
        main, calm = self._loop(True, True), self._loop(False, True)
        intro = self._loop(False, False)
        parts, total, k = [intro[: len(intro) // 2]], len(intro) // 2, 0
        need = int(seconds * SR) + SR
        while total < need:
            part = calm if k % 4 == 3 else main
            parts.append(part)
            total += len(part)
            k += 1
        out = np.concatenate(parts)[:need]
        fade = min(len(out), int(3 * SR))
        out[-fade:] *= np.linspace(1, 0, fade)
        return out

    # ---- sound effects ----
    def whoosh(self, length=0.55) -> np.ndarray:
        n = int(length * SR)
        nz = np.random.default_rng(self.seed + 7).standard_normal(n)
        sweep = np.linspace(0.02, 0.35, n) ** 1.5           # filter opens = rising whoosh
        y = np.empty(n)
        acc = 0.0
        for i in range(n):
            acc += sweep[i] * (nz[i] - acc)
            y[i] = acc
        env = np.sin(np.linspace(0, np.pi, n)) ** 2
        return y * env / (np.abs(y).max() + 1e-9) * 0.5

    def sting(self, length=3.5) -> np.ndarray:
        """Intro: riser -> impact with a big chord stab -> ring out."""
        n = int(length * SR)
        out = np.zeros(n)
        t = np.arange(n) / SR
        rise = int(0.55 * SR)
        nz = np.random.default_rng(self.seed + 3).standard_normal(rise)
        out[:rise] += 0.4 * nz * np.linspace(0, 1, rise) ** 2 * 0.5
        out[:rise] += 0.25 * np.sin(2 * np.pi * np.cumsum(np.linspace(200, 900, rise)) / SR) * np.linspace(0, 1, rise)
        hit = rise
        th = t[: n - hit]
        boom = np.sin(2 * np.pi * np.cumsum(40 + 80 * np.exp(-th * 20)) / SR) * np.exp(-th * 3.5)
        chord = sum(_saw_soft(_hz(self.root + 12 + o), th, 9) for o in self.prog[0]) * np.exp(-th * 1.1) * 0.22
        bell = sum(np.sin(2 * np.pi * _hz(self.root + 36 + o) * th) for o in self.prog[0][:3]) * np.exp(-th * 2) * 0.08
        out[hit:] += 0.9 * boom + chord + bell
        out = _reverb_loop(np.concatenate([out, np.zeros(SR)]), seconds=2.0, mix=0.3, seed=self.seed)[:n]
        out *= _env(n, 0.0, 0.6)
        return out / (np.abs(out).max() + 1e-9) * 0.9

    def button(self) -> np.ndarray:
        """Outro: a short two-note resolve."""
        n = int(1.6 * SR)
        t = np.arange(n) / SR
        a = sum(np.sin(2 * np.pi * _hz(self.root + 24 + o) * t) for o in self.prog[-1][:3]) * np.exp(-t * 6)
        b = np.zeros(n)
        k = int(0.18 * SR)
        b[k:] = sum(np.sin(2 * np.pi * _hz(self.root + 24 + o) * t[: n - k]) for o in self.prog[0][:3]) * np.exp(-t[: n - k] * 2.5)
        out = 0.5 * a + 0.6 * b
        return out / (np.abs(out).max() + 1e-9) * 0.6


def write_wav(path: Path, mono: np.ndarray) -> Path:
    st = np.clip(np.stack([mono, mono], axis=1), -1, 1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((st * 32767).astype("<i2").tobytes())
    return path


def build_tracks(work: Path, seconds: float, *, seed: int, pillar=None, sting_at: float | None = None,
                 cuts: list[float] = (), button_at: float | None = None, user_music: Path | None = None) -> tuple[Path | None, Path]:
    """Return (music bed or None if a user track is used, sfx track). Both span the whole video."""
    c = Composer(seed, pillar)
    bed = None if user_music else write_wav(work / "music_bed.wav", c.bed(seconds))
    sfx = np.zeros(int((seconds + 2) * SR))

    def put(sig, at, gain=1.0):
        a = max(0, int(at * SR))
        b = min(len(sfx), a + len(sig))
        if b > a:
            sfx[a:b] += gain * sig[: b - a]

    if sting_at is not None:
        put(c.sting(), sting_at)
    wh = c.whoosh()
    for k, at in enumerate(cuts):
        put(wh if k % 2 == 0 else wh[::-1] * 0.8, at - len(wh) / SR * 0.6, 0.35)
    if button_at is not None:
        put(c.button(), button_at, 0.7)
    return bed, write_wav(work / "sfx.wav", sfx[: int(seconds * SR)])


# ---------------------------------------------------------------- Scam or Nah verdict sounds (synthesised)

def gavel(knocks: int = 2, seed: int = 0) -> np.ndarray:
    """A wooden gavel: a sharp transient plus a few decaying wood modes, with a small room."""
    rng = np.random.default_rng(seed)
    hit_len = int(0.45 * SR)
    t = np.arange(hit_len) / SR
    modes = [(155, 22, 1.0), (388, 35, 0.7), (812, 55, 0.45), (1460, 80, 0.25), (2630, 120, 0.12)]
    hit = sum(a * np.sin(2 * np.pi * f * t + rng.uniform(0, 6)) * np.exp(-d * t) for f, d, a in modes)
    click = rng.normal(0, 1, hit_len) * np.exp(-t * 260)
    hit = hit + 0.8 * _onepole(click, 0.35)
    hit /= np.abs(hit).max() + 1e-9
    gap = int(0.24 * SR)
    out = np.zeros(gap * (knocks - 1) + hit_len)
    for k in range(knocks):
        g = 1.0 if k == knocks - 1 else 0.75
        out[k * gap:k * gap + hit_len] += hit * g
    out = _reverb_loop(out, seconds=0.5, mix=0.18, seed=seed)
    return out / (np.abs(out).max() + 1e-9) * 0.9


def verdict_scam() -> np.ndarray:
    """Low, buzzy 'wrong answer' honk that drops in pitch."""
    n = int(0.9 * SR)
    t = np.arange(n) / SR
    f = 150 * np.exp(-t * 0.6)
    ph = 2 * np.pi * np.cumsum(f) / SR
    sig = sum(np.sin(k * ph) / k for k in range(1, 9)) + 0.6 * sum(np.sin(k * ph * 1.01) / k for k in range(1, 9))
    sig *= _env(n, 0.01, 0.25)
    return sig / (np.abs(sig).max() + 1e-9) * 0.55


def verdict_nah() -> np.ndarray:
    """Bright two-note 'all good' chime."""
    n = int(1.0 * SR)
    t = np.arange(n) / SR
    a = (np.sin(2 * np.pi * 1046.5 * t) + 0.4 * np.sin(2 * np.pi * 2093 * t)) * np.exp(-t * 7)
    b = np.zeros(n)
    k = int(0.12 * SR)
    b[k:] = (np.sin(2 * np.pi * 1568 * t[:n - k]) + 0.3 * np.sin(2 * np.pi * 3136 * t[:n - k])) * np.exp(-t[:n - k] * 4)
    out = 0.5 * a + 0.6 * b
    return out / (np.abs(out).max() + 1e-9) * 0.5


def boing(seed: int = 0) -> np.ndarray:
    """Cartoon spring for the padlock's shackle popping open."""
    n = int(0.5 * SR)
    t = np.arange(n) / SR
    f = 220 + 180 * np.sin(2 * np.pi * 9 * t) * np.exp(-t * 4) + 160 * t
    sig = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 5)
    return sig * 0.5
