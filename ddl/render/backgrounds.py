"""Moving backgrounds: stock video, Ken Burns on stills, or an original animated field."""
from __future__ import annotations

import math
import random
import subprocess

import numpy as np
from PIL import Image, ImageFilter

from .style import BG, FPS


class VideoBG:
    """Streams a stock clip scaled and cropped to the frame, looping if it is short."""

    def __init__(self, path: str, size: tuple[int, int], start: float = 0.0):
        self.w, self.h = size
        vf = f"scale={self.w}:{self.h}:force_original_aspect_ratio=increase,crop={self.w}:{self.h},fps={FPS}"
        self.proc = subprocess.Popen(
            ["ffmpeg", "-v", "error", "-stream_loop", "-1", "-ss", f"{start:.2f}", "-i", path, "-an", "-vf", vf,
             "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
        self.frame_bytes = self.w * self.h * 3
        self.last = None

    def frame(self, i: int, n: int) -> np.ndarray:
        buf = self.proc.stdout.read(self.frame_bytes)
        if len(buf) == self.frame_bytes:
            self.last = np.frombuffer(buf, dtype=np.uint8).reshape(self.h, self.w, 3)
        if self.last is None:
            raise RuntimeError("stock clip produced no frames")
        return self.last

    def close(self):
        self.proc.kill()
        self.proc.wait()


class StillBG:
    """Slow push-in and drift on a still image (the 'Ken Burns' move)."""

    def __init__(self, path: str, size: tuple[int, int], seed: int = 0):
        self.w, self.h = size
        img = Image.open(path).convert("RGB")
        scale = max(self.w / img.width, self.h / img.height) * 1.18
        self.img = img.resize((int(img.width * scale) + 2, int(img.height * scale) + 2), Image.LANCZOS)
        rnd = random.Random(seed)
        self.dx, self.dy = rnd.choice([-1, 1]), rnd.choice([-1, 1])
        self.zoom_in = rnd.random() < 0.6

    def frame(self, i: int, n: int) -> np.ndarray:
        p = i / max(1, n - 1)
        z = 1.0 + (0.12 * p if self.zoom_in else 0.12 * (1 - p))
        cw, ch = int(self.w * 1.18 / z), int(self.h * 1.18 / z)
        cw, ch = min(cw, self.img.width), min(ch, self.img.height)
        mx, my = self.img.width - cw, self.img.height - ch
        x = int(mx / 2 + self.dx * (p - 0.5) * mx * 0.6)
        y = int(my / 2 + self.dy * (p - 0.5) * my * 0.6)
        crop = self.img.crop((x, y, x + cw, y + ch)).resize((self.w, self.h), Image.BILINEAR)
        return np.asarray(crop)

    def close(self):
        pass


class FieldBG:
    """Original animated background: soft light blobs drifting over the brand dark, plus a fine grid."""

    def __init__(self, size: tuple[int, int], accent: tuple[int, int, int], seed: int = 0):
        self.w, self.h = size
        rnd = random.Random(seed)
        sw, sh = self.w // 8, self.h // 8
        yy, xx = np.mgrid[0:sh, 0:sw].astype("float32")
        self.xx, self.yy, self.sw, self.sh = xx, yy, sw, sh
        self.blobs = [(rnd.random(), rnd.random(), rnd.uniform(0.25, 0.5), rnd.uniform(0, 6.28), rnd.uniform(0.05, 0.12))
                      for _ in range(3)]
        self.accent = np.array(accent, dtype="float32")
        self.base = np.array(BG, dtype="float32")
        step = 96 if self.w > self.h else 90
        grid = np.zeros((self.h, self.w), dtype="float32")
        grid[:, ::step] = 14
        grid[::step, :] = 14
        self.grid = grid[..., None]

    _last: tuple | None = None

    def frame(self, i: int, n: int) -> np.ndarray:
        if self._last is not None and i // 3 == self._last[0]:
            return self._last[1]        # the field drifts slowly; redrawing every 3rd frame is invisible
        t = i / FPS
        field = np.zeros((self.sh, self.sw), dtype="float32")
        for bx, by, r, ph, sp in self.blobs:
            cx = (bx + 0.15 * math.sin(t * sp + ph)) * self.sw
            cy = (by + 0.15 * math.cos(t * sp * 0.8 + ph)) * self.sh
            rad = r * max(self.sw, self.sh)
            field += np.exp(-(((self.xx - cx) ** 2 + (self.yy - cy) ** 2) / (2 * rad * rad)))
        field = np.clip(field * 0.3, 0, 0.45)[..., None]
        small = self.base * (1 - field) + self.accent * field * 0.55 + self.base * field * 0.45
        img = Image.fromarray(small.astype("uint8")).resize((self.w, self.h), Image.BILINEAR)
        out = np.clip(np.asarray(img, dtype="float32") + self.grid, 0, 255).astype("uint8")
        self._last = (i // 3, out)
        return out

    def close(self):
        pass


def darken(frame: np.ndarray, amount: float, blur: bool = False) -> np.ndarray:
    if blur:
        frame = np.asarray(Image.fromarray(frame).filter(ImageFilter.GaussianBlur(6)))
    k = int(round((1 - amount) * 256))
    return ((frame.astype(np.uint16) * k) >> 8).astype(np.uint8)
