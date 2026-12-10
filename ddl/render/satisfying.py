"""Bottom-half "satisfying" footage for split-screen Shorts.

Two sources, both free and safe to monetize:
  * original simulations drawn in code (bouncing balls in a ring, pendulum wave,
    spiral of dots): ours, so no licence or Content ID risk
  * Pixabay clips (Pixabay Content License: free for commercial use, no attribution
    required) found with "satisfying" searches: kinetic sand, slime, paint mixing...

Never ripped gameplay or other creators' clips. Each object here has
frame(i, n) -> RGB numpy array, like the other backgrounds.
"""
from __future__ import annotations

import colorsys
import math
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .style import FPS

PIXABAY_QUERIES = ["kinetic sand cutting", "slime satisfying", "paint mixing", "soap cutting", "marble run",
                   "colorful ink water", "pouring paint", "domino falling", "satisfying loop", "fluid art"]


def _hue(h: float, s=0.75, v=1.0):
    r, g, b = colorsys.hsv_to_rgb(h % 1, s, v)
    return int(r * 255), int(g * 255), int(b * 255)


class BounceRing:
    """Balls bounce inside a slowly spinning ring with a gap, leaving glowing trails."""

    def __init__(self, size, seed=0):
        self.w, self.h = size
        rng = random.Random(seed)
        self.cx, self.cy, self.R = self.w / 2, self.h / 2, min(self.w, self.h) * 0.42
        self.balls = [{"x": self.cx + rng.uniform(-60, 60), "y": self.cy - rng.uniform(40, 120),
                       "vx": rng.uniform(-6, 6), "vy": rng.uniform(-2, 2), "r": 16 + 6 * k, "h": rng.random()}
                      for k in range(3)]
        self.trail = np.zeros((self.h, self.w, 3), dtype="float32")
        self.g = 0.55

    def frame(self, i, n):
        self.trail *= 0.9
        img = Image.fromarray(self.trail.astype("uint8"))
        d = ImageDraw.Draw(img)
        for b in self.balls:
            for _ in range(2):                       # two physics sub-steps per frame
                b["vy"] += self.g / 2
                b["x"] += b["vx"] / 2
                b["y"] += b["vy"] / 2
                dx, dy = b["x"] - self.cx, b["y"] - self.cy
                dist = math.hypot(dx, dy)
                if dist + b["r"] > self.R:
                    nx, ny = dx / dist, dy / dist
                    dot = b["vx"] * nx + b["vy"] * ny
                    b["vx"] -= 2 * dot * nx
                    b["vy"] -= 2 * dot * ny
                    speed = math.hypot(b["vx"], b["vy"])
                    if speed < 14:                   # a little energy each bounce keeps it lively
                        b["vx"] *= 1.03
                        b["vy"] *= 1.03
                    b["x"], b["y"] = self.cx + nx * (self.R - b["r"]), self.cy + ny * (self.R - b["r"])
                    b["h"] += 0.07
            col = _hue(b["h"])
            d.ellipse([b["x"] - b["r"], b["y"] - b["r"], b["x"] + b["r"], b["y"] + b["r"]], fill=col)
        self.trail = np.asarray(img).astype("float32")
        out = img.copy()
        od = ImageDraw.Draw(out)
        rot = i / FPS * 0.8
        od.arc([self.cx - self.R - 6, self.cy - self.R - 6, self.cx + self.R + 6, self.cy + self.R + 6],
               start=math.degrees(rot) + 20, end=math.degrees(rot) + 340, fill=_hue(i / 400, 0.4, 1.0), width=8)
        return np.asarray(out)

    def close(self):
        pass


class PendulumWave:
    """Fifteen pendulums with slightly different periods drift in and out of patterns."""

    def __init__(self, size, seed=0):
        self.w, self.h = size
        self.n = 15
        self.base = random.Random(seed).uniform(0, 3)

    def frame(self, i, n):
        t = i / FPS + self.base
        img = Image.new("RGB", (self.w, self.h), (8, 10, 18))
        d = ImageDraw.Draw(img)
        top = self.h * 0.08
        for k in range(self.n):
            L = self.h * (0.35 + 0.035 * k)
            omega = 2 * math.pi * (51 + k) / 60
            ang = 0.55 * math.cos(omega * t / 1.0)
            x = self.w / 2 + L * math.sin(ang)
            y = top + L * math.cos(ang) * 0.95
            d.line([self.w / 2, top, x, y], fill=(60, 66, 80), width=2)
            r = 18
            d.ellipse([x - r, y - r, x + r, y + r], fill=_hue(k / self.n + t * 0.02))
        return np.asarray(img)

    def close(self):
        pass


class DotSpiral:
    """A rotating golden-angle spiral of dots that breathes in and out."""

    def __init__(self, size, seed=0):
        self.w, self.h = size
        self.phase = random.Random(seed).uniform(0, 6)

    def frame(self, i, n):
        t = i / FPS + self.phase
        img = Image.new("RGB", (self.w, self.h), (6, 8, 16))
        d = ImageDraw.Draw(img)
        cx, cy = self.w / 2, self.h / 2
        golden = math.pi * (3 - math.sqrt(5))
        scale = min(self.w, self.h) * (0.030 + 0.004 * math.sin(t * 0.8))
        for k in range(420):
            a = k * golden + t * 0.35
            r = scale * math.sqrt(k)
            x, y = cx + r * math.cos(a), cy + r * math.sin(a)
            s = 4 + 7 * (0.5 + 0.5 * math.sin(k * 0.05 - t * 2.2))
            d.ellipse([x - s, y - s, x + s, y + s], fill=_hue(k / 420 + t * 0.05))
        return np.asarray(img)

    def close(self):
        pass


SIMS = [BounceRing, PendulumWave, DotSpiral]


def pick(size, seed: int, dest: Path, used: set[str]):
    """Return a satisfying background: a Pixabay clip half the time (if one is found), else an original sim."""
    from .. import assets
    from .backgrounds import VideoBG
    rng = random.Random(seed)
    from .. import ROOT
    ours = sorted((ROOT / "assets" / "satisfying3d").glob("*.mp4"))
    if ours and rng.random() < 0.7:            # our own Blender loops (ddl.render3d.satisfy3d), 3D and Content-ID safe
        clip = ours[rng.randrange(len(ours))]
        return VideoBG(clip, size), assets.generated(f"satisfying3d-{clip.stem}")
    if rng.random() < 0.5:
        for q in rng.sample(PIXABAY_QUERIES, 3):
            try:
                a = assets.pixabay_video(q, "portrait", dest, used)
            except Exception:  # network trouble: fall back to an original sim
                a = None
            if a:
                used.add(a.provider_id)
                return VideoBG(a.local_path, size), a
    sim = SIMS[rng.randrange(len(SIMS))]
    return sim(size, seed), assets.generated(f"satisfying-{sim.__name__}-{seed}")
