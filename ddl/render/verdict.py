"""The Scam or Nah verdict moment: a gavel slam, then a stamp with its own effect and sound.

SCAM: the gavel drops, the screen shakes, there's a red flash and a hazard vignette, the red
      stamp slams in, and an alarm sounds.
SUS:  for in-between cases (legit but be careful): a slow dramatic push-in, an amber vignette,
      floating question marks, the amber stamp and a "dun dun DUN" sting. Hosts squint.
NAH:  the gavel drops softer, there's a green flash, the green stamp lands, confetti bursts and
      a bright chime plays.
apply(frame, t) works on any finished frame, so it can sit on the desk shot or a graphic.
"""
from __future__ import annotations

import math
import random

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from . import brand

DURATION = 2.8
SLAM_AT = 0.42      # gavel hits
STAMP_AT = 0.55     # stamp lands


def _ease_out(x):
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


class Verdict:
    def __init__(self, verdict: str, size: tuple, seed: int = 0):
        self.kind = "scam" if verdict.lower().startswith("scam") else "sus" if verdict.lower().startswith("sus") else "nah"
        self.scam = self.kind == "scam"
        self.sus = self.kind == "sus"
        self.size = size
        w, h = size
        self.gavel = brand._asset("gavel.png")
        rnd = random.Random(seed)
        cols = [brand.GREEN, brand.YELLOW, (255, 255, 255), (90, 170, 255), (255, 120, 200)]
        self.confetti = [(rnd.uniform(0.3, 0.7) * w, h * rnd.uniform(0.35, 0.5), rnd.uniform(-1, 1) * w * 0.9,
                          -rnd.uniform(0.5, 1.3) * h, rnd.choice(cols), rnd.uniform(0, 6.28), rnd.uniform(8, 18) * w / 1080)
                         for _ in range(140)]
        vig = Image.new("L", size, 0)
        ImageDraw.Draw(vig).ellipse([-w * 0.2, -h * 0.25, w * 1.2, h * 1.25], fill=255)
        self.vignette = Image.eval(vig.filter(ImageFilter.GaussianBlur(min(w, h) * 0.12)), lambda v: 255 - v)

    def apply(self, frame: Image.Image, t: float) -> Image.Image:
        w, h = self.size
        img = frame.convert("RGBA")
        if self.scam and SLAM_AT <= t < SLAM_AT + 0.45:      # screen shake after the slam
            k = 1 - (t - SLAM_AT) / 0.45
            dx = int(math.sin(t * 90) * 0.022 * w * k)
            dy = int(math.cos(t * 73) * 0.018 * h * k)
            shaken = Image.new("RGBA", img.size, (0, 0, 0, 255))
            shaken.alpha_composite(img.resize((int(w * 1.06), int(h * 1.06))), (dx - int(w * 0.03), dy - int(h * 0.03)))
            img = shaken
        if self.sus:                                        # dramatic slow push-in
            z = 1 + 0.12 * _ease_out(t / DURATION)
            cw, ch = w / z, h / z
            img = img.resize(img.size, Image.BICUBIC, box=((w - cw) / 2, (h - ch) * 0.4, (w + cw) / 2, (h - ch) * 0.4 + ch))
        if t >= SLAM_AT:                                    # flash, then a tinted vignette
            col = brand.RED if self.scam else brand.AMBER if self.sus else brand.GREEN
            fa = max(0.0, 1 - (t - SLAM_AT) / 0.25)
            if fa > 0:
                img.alpha_composite(Image.new("RGBA", img.size, (255, 255, 255, int(150 * fa))))
            pulse = 0.55 + 0.45 * abs(math.sin((t - SLAM_AT) * (9 if self.scam else 2 if self.sus else 3)))
            tint = Image.new("RGBA", img.size, col + (0,))
            tint.putalpha(self.vignette.point(lambda v: int(v * 0.75 * pulse)))
            img.alpha_composite(tint)
        if self.gavel is not None and t < SLAM_AT + 0.5:   # the gavel swings down from top-right
            p = _ease_out(t / SLAM_AT) if t < SLAM_AT else 1.0
            ang = 70 * (1 - p) - (8 * math.sin((t - SLAM_AT) * 30) * max(0, 1 - (t - SLAM_AT) / 0.3) if t >= SLAM_AT else 0)
            gw = int(min(w, h) * 0.55)
            g = self.gavel.resize((gw, round(gw * self.gavel.height / self.gavel.width)), Image.LANCZOS).rotate(ang, expand=True, resample=Image.BICUBIC)
            fade = 1.0 if t < SLAM_AT + 0.25 else max(0.0, 1 - (t - SLAM_AT - 0.25) / 0.25)
            if fade < 1:
                g.putalpha(g.getchannel("A").point(lambda v: int(v * fade)))
            img.alpha_composite(g, (int(w * 0.62 - g.width / 2), int(h * 0.42 - g.height * 0.75)))
        if t >= STAMP_AT:                                   # stamp slams in with overshoot
            p = min(1.0, (t - STAMP_AT) / 0.18)
            st = brand.stamp(self.kind, int(min(w, h * 1.4) * 0.62), p)
            if p >= 1:
                wob = 1 + 0.03 * math.sin((t - STAMP_AT) * 14) * math.exp(-(t - STAMP_AT) * 4)
                st = st.resize((int(st.width * wob), int(st.height * wob)), Image.LANCZOS)
            img.alpha_composite(st, (int(w / 2 - st.width / 2), int(h * 0.48 - st.height / 2)))
        if self.sus and t >= STAMP_AT:                      # question marks drifting up
            from .style import font
            d = ImageDraw.Draw(img)
            f = font(int(h * 0.09), "black")
            for i in range(7):
                ph = (t - STAMP_AT) * 0.5 + i / 7
                x = w * (0.1 + 0.8 * ((i * 0.37) % 1))
                y = h * (1.05 - (ph % 1) * 1.1)
                a = int(255 * min(1, (t - STAMP_AT) * 3) * (1 - (ph % 1)))
                d.text((x, y), "?", font=f, fill=brand.AMBER + (a,), stroke_width=4, stroke_fill=(11, 11, 12, a))
        if self.kind == "nah" and t >= STAMP_AT:            # confetti burst
            d = ImageDraw.Draw(img)
            tt = t - STAMP_AT
            for x0, y0, vx, vy, c, rot, s in self.confetti:
                x = x0 + vx * tt * 0.6
                y = y0 + vy * tt + 0.5 * h * 2.2 * tt * tt
                if -20 < y < h + 20:
                    a = rot + tt * 8
                    dx, dy = math.cos(a) * s, math.sin(a) * s * 0.5
                    d.polygon([(x - dx, y - dy), (x + dy, y - dx), (x + dx, y + dy), (x - dy, y + dx)], fill=c + (255,))
        return img


def sounds(verdict: str):
    """(audio, offsets) for the mixer: gavel at the slam, then the alarm or the chime at the stamp."""
    from .. import music
    scam = verdict.lower().startswith("scam")
    sus = verdict.lower().startswith("sus")
    sr = music.SR
    n = int(DURATION * sr)
    out = np.zeros(n)

    def put(sig, at, g=1.0):
        i = int(at * sr)
        j = min(n, i + len(sig))
        out[i:j] += sig[: j - i] * g

    put(music.gavel(2 if scam else 1), SLAM_AT - 0.24 if scam else SLAM_AT)
    if sus:
        put(dun_dun_dun(), STAMP_AT - 0.1, 0.8)
    elif scam:
        put(alarm(1.6), STAMP_AT, 0.7)
        put(music.verdict_scam(), STAMP_AT, 0.6)
    else:
        put(music.verdict_nah(), STAMP_AT, 0.9)
        put(pop_burst(), STAMP_AT, 0.5)
    return np.clip(out, -1, 1)


def alarm(seconds: float) -> np.ndarray:
    """Two-tone alarm (synthesised)."""
    from ..music import SR
    t = np.arange(int(seconds * SR)) / SR
    f = np.where((t * 4).astype(int) % 2 == 0, 880.0, 660.0)
    ph = 2 * np.pi * np.cumsum(f) / SR
    sig = np.sign(np.sin(ph)) * 0.3 + np.sin(ph) * 0.5
    return sig * np.minimum(1, t * 30) * np.exp(-t * 0.9)


def pop_burst() -> np.ndarray:
    """Little party-popper crackle under the chime (synthesised)."""
    from ..music import SR
    rng = np.random.default_rng(4)
    n = int(0.7 * SR)
    out = np.zeros(n)
    for _ in range(18):
        i = int(rng.uniform(0, 0.5) * SR)
        k = int(0.02 * SR)
        out[i:i + k] += rng.normal(0, 1, min(k, n - i)) * np.exp(-np.arange(min(k, n - i)) / (0.004 * SR)) * rng.uniform(0.3, 1)
    return out / (np.abs(out).max() + 1e-9)


def dun_dun_dun() -> np.ndarray:
    """Suspicious three-hit brass sting, last note held (synthesised)."""
    from ..music import SR
    notes = [(293.66, 0.0, 0.22), (277.18, 0.28, 0.22), (233.08, 0.56, 1.3)]
    n = int(2.0 * SR)
    out = np.zeros(n)
    for f, at, dur in notes:
        k = int(dur * SR)
        t = np.arange(k) / SR
        vib = 1 + 0.004 * np.sin(2 * np.pi * 5.5 * t) * (t > 0.3)
        ph = 2 * np.pi * np.cumsum(f * vib) / SR
        tone = sum(np.sin(h * ph) * (0.8 ** h) for h in range(1, 10)) + 0.5 * sum(np.sin(h * ph * 0.5) * (0.7 ** h) for h in range(1, 6))
        env = np.minimum(1, t * 40) * np.exp(-t * (1.2 if dur > 1 else 4))
        i = int(at * SR)
        out[i:i + k] += tone * env
    return out / (np.abs(out).max() + 1e-9) * 0.8
