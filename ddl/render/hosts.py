"""The two Daily Download co-hosts: original 2D characters drawn in code.

Ava and Max are drawn from simple shapes (no outside art), each wearing the
channel's "DD" glasses: the left lens a white D, the right lens a mint D, like
the logo. Every frame they are posed from the narration itself:

  * mouth shape  - from the loudness of the voice at that frame plus the vowel
                   being spoken (word timings), so lips move with the words
  * head motion  - a slow idle sway plus small nods on loud syllables
  * eyes         - natural random blinks; brows lift on long, stressed words

Sprites are drawn once at 2x and downscaled (smooth edges), then reused, so a
host costs a few image pastes per frame.
"""
from __future__ import annotations

import functools
import math
import random
from dataclasses import dataclass

from PIL import Image, ImageChops, ImageDraw, ImageFilter

MINT = (124, 240, 190)
WHITE = (246, 246, 242)
SS = 2  # supersampling factor for sprite drawing

# Bust canvas in design units (1 unit = 1 px at scale 1). Head canvas is separate so it can tilt.
BUST_W, BUST_H = 560, 640
HEAD_W, HEAD_H = 380, 470
HEAD_AT = (90, 20)          # where the head canvas sits on the bust
PIVOT = (190, 420)          # neck pivot inside the head canvas
FACE = (190, 220)           # face centre inside the head canvas


@dataclass(frozen=True)
class Look:
    name: str
    voice: str
    skin: tuple
    skin_shade: tuple
    hair: tuple
    blazer: tuple
    blazer_shade: tuple
    shirt: tuple
    tie: tuple | None
    lips: tuple
    iris: tuple
    style: str  # "bob" or "short"


HOSTS = {
    "ava": Look("Ava", "af_heart", skin=(232, 184, 150), skin_shade=(206, 152, 120), hair=(58, 36, 30),
                blazer=(34, 120, 104), blazer_shade=(24, 92, 80), shirt=(246, 244, 238), tie=None,
                lips=(186, 92, 96), iris=(92, 60, 40), style="bob"),
    "max": Look("Max", "am_michael", skin=(168, 112, 82), skin_shade=(140, 90, 64), hair=(28, 24, 24),
                blazer=(36, 48, 84), blazer_shade=(26, 34, 62), shirt=(214, 230, 246), tie=MINT,
                lips=(132, 72, 62), iris=(48, 34, 26), style="short"),
}

MOUTHS = ["rest", "closed", "e", "a_small", "a_big", "o"]


def _canvas(w, h):
    return Image.new("RGBA", (w * SS, h * SS), (0, 0, 0, 0))


def _down(img: Image.Image, scale: float) -> Image.Image:
    w, h = img.size
    return img.resize((max(1, round(w / SS * scale)), max(1, round(h / SS * scale))), Image.LANCZOS)


def _p(*v):
    return [int(x * SS) for x in v]


def _mask(size, fn):
    m = Image.new("L", size, 0)
    d = ImageDraw.Draw(m)
    d.ink, d.fill = d.draw.draw_ink(255), True   # shapes drawn without a fill colour are filled white
    fn(d)
    return m


def _paint(img, mask, color):
    layer = Image.new("RGBA", img.size, color + (255,))
    img.alpha_composite(Image.composite(layer, Image.new("RGBA", img.size, (0, 0, 0, 0)), mask))


def draw_glasses(width_units: float = 200, stroke: float = 9, ss: int = SS) -> Image.Image:
    """The DD glasses: two D-shaped lenses (white left, mint right) joined by a bridge."""
    lw, lh, gap = width_units * 0.42, width_units * 0.36, width_units * 0.16
    w, h = int((2 * lw + gap + 2 * stroke) * ss), int((lh + 2 * stroke) * ss)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    s = stroke * ss
    for i, col in enumerate((WHITE, MINT)):
        x0 = s + i * (lw + gap) * ss
        box = [x0, s, x0 + lw * ss, s + lh * ss]
        d.rounded_rectangle(box, radius=max(1, int(lh * ss / 2) - 2), corners=(False, True, True, False), fill=(255, 255, 255, 26),
                            outline=col + (255,), width=int(s))
    # bridge: a short arc between the lenses
    bx0, bx1 = s + lw * ss, s + (lw + gap) * ss
    d.arc([bx0 - s, s * 1.2, bx1 + s, s * 1.2 + gap * ss * 1.1], start=200, end=340, fill=WHITE + (255,), width=int(s * 0.8))
    return img


class Host:
    """One co-host at a given scale. pose() returns the bust as an RGBA image."""

    def __init__(self, key: str, scale: float = 1.0, seed: int = 0):
        self.key, self.look, self.scale = key, HOSTS[key], scale
        self.rng = random.Random(seed or hash(key) % 1000)
        self._body = _down(self._draw_body(), scale)
        self._head = _down(self._draw_head_base(), scale)
        self._upper = {(e, b): _down(self._draw_upper(e, b), scale) for e in ("open", "half", "closed") for b in (0, 1, 2)}
        self._mouth = {m: _down(self._draw_mouth(m), scale) for m in MOUTHS}
        self.size = self._body.size
        self._blinks: list[float] = []

    # ---------- drawing (design units, at SS) ----------
    def _draw_body(self) -> Image.Image:
        L = self.look
        img = _canvas(BUST_W, BUST_H)
        d = ImageDraw.Draw(img)
        cx = BUST_W / 2
        # neck
        d.rounded_rectangle(_p(cx - 42, 380, cx + 42, 500), radius=30 * SS, fill=L.skin_shade + (255,))
        # shoulders / blazer
        d.rounded_rectangle(_p(cx - 250, 470, cx + 250, BUST_H + 80), radius=110 * SS, fill=L.blazer + (255,))
        # shirt V
        d.polygon(_p(cx - 70, 468, cx + 70, 468, cx, 600), fill=L.shirt + (255,))
        if L.tie:
            d.polygon(_p(cx - 16, 478, cx + 16, 478, cx + 10, 500, cx - 10, 500), fill=L.tie + (255,))
            d.polygon(_p(cx - 12, 500, cx + 12, 500, cx + 22, 600, cx, 625, cx - 22, 600), fill=L.tie + (255,))
        else:
            d.ellipse(_p(cx - 9, 520, cx + 9, 538), fill=MINT + (255,))   # mint pendant
        # lapels
        d.polygon(_p(cx - 78, 462, cx - 8, 600, cx - 60, 640, cx - 120, 520), fill=L.blazer_shade + (255,))
        d.polygon(_p(cx + 78, 462, cx + 8, 600, cx + 60, 640, cx + 120, 520), fill=L.blazer_shade + (255,))
        # DD pin on the lapel
        pin = draw_glasses(46, 4)
        img.alpha_composite(pin, (int((cx + 120) * SS), int(530 * SS)))
        out = _canvas(BUST_W, BUST_H)          # lift the shoulders up under the chin
        out.alpha_composite(img, (0, -55 * SS))
        return out

    def _draw_head_base(self) -> Image.Image:
        L = self.look
        img = _canvas(HEAD_W, HEAD_H)
        size = img.size
        fx, fy = FACE
        face_box = (fx - 98, fy - 128, fx + 98, fy + 128)
        if L.style == "bob":
            back = _mask(size, lambda d: (d.ellipse(_p(fx - 140, fy - 160, fx + 140, fy + 120)),
                                          d.rounded_rectangle(_p(fx - 140, fy - 40, fx + 140, fy + 175), radius=60 * SS)))
            _paint(img, back, L.hair)
        d = ImageDraw.Draw(img)
        # ears
        for sx in (-1, 1):
            d.ellipse(_p(fx + sx * 100 - 18, fy - 10, fx + sx * 100 + 18, fy + 46), fill=L.skin_shade + (255,))
        # face
        d.ellipse(_p(*face_box), fill=L.skin + (255,))
        # jaw shading
        shade = _mask(size, lambda m: m.ellipse(_p(fx - 98, fy + 40, fx + 98, fy + 140)))
        shade = ImageChops.multiply(shade, _mask(size, lambda m: m.ellipse(_p(*face_box))))
        sh = Image.new("RGBA", size, L.skin_shade + (0,))
        sh.putalpha(shade.point(lambda v: v * 70 // 255))
        img.alpha_composite(sh)
        # nose
        d.line(_p(fx + 4, fy + 6, fx - 6, fy + 44, fx + 8, fy + 48), fill=L.skin_shade + (255,), width=5 * SS, joint="curve")
        # cheeks
        blush = Image.new("RGBA", size, (0, 0, 0, 0))
        bd = ImageDraw.Draw(blush)
        for sx in (-1, 1):
            bd.ellipse(_p(fx + sx * 58 - 22, fy + 40, fx + sx * 58 + 22, fy + 62), fill=(236, 120, 120, 60))
        img.alpha_composite(blush.filter(ImageFilter.GaussianBlur(6 * SS)))
        # hair cap over the forehead
        if L.style == "bob":
            cap = _mask(size, lambda m: m.ellipse(_p(fx - 118, fy - 150, fx + 118, fy + 30)))
            cut = _mask(size, lambda m: (m.ellipse(_p(fx - 70, fy - 70, fx + 170, fy + 200)),
                                         m.ellipse(_p(fx - 150, fy - 40, fx + 10, fy + 220))))
            _paint(img, ImageChops.subtract(cap, cut), L.hair)
            # side curtains framing the face
            side = _mask(size, lambda m: (m.rounded_rectangle(_p(fx - 122, fy - 60, fx - 84, fy + 150), radius=18 * SS),
                                          m.rounded_rectangle(_p(fx + 84, fy - 60, fx + 122, fy + 150), radius=18 * SS)))
            _paint(img, side, L.hair)
        else:
            cap = _mask(size, lambda m: (m.ellipse(_p(fx - 106, fy - 148, fx + 106, fy + 10)),
                                         m.ellipse(_p(fx - 60, fy - 170, fx + 90, fy - 90))))
            cut = _mask(size, lambda m: m.ellipse(_p(fx - 104, fy - 84, fx + 104, fy + 230)))
            _paint(img, ImageChops.subtract(cap, cut), L.hair)
            sides = _mask(size, lambda m: (m.rectangle(_p(fx - 104, fy - 70, fx - 94, fy - 44)),
                                           m.rectangle(_p(fx + 94, fy - 70, fx + 104, fy - 44))))
            _paint(img, sides, L.hair)
        return img

    def _draw_upper(self, eyes: str, brow: int) -> Image.Image:
        L = self.look
        img = _canvas(HEAD_W, HEAD_H)
        d = ImageDraw.Draw(img)
        fx, fy = FACE
        ey = fy - 14
        for sx in (-1, 1):
            ex = fx + sx * 44
            if eyes == "open":
                d.ellipse(_p(ex - 17, ey - 13, ex + 17, ey + 13), fill=(252, 252, 250, 255))
                d.ellipse(_p(ex - 10, ey - 10, ex + 10, ey + 10), fill=L.iris + (255,))
                d.ellipse(_p(ex - 5, ey - 5, ex + 5, ey + 5), fill=(14, 12, 12, 255))
                d.ellipse(_p(ex + 2, ey - 7, ex + 7, ey - 2), fill=(255, 255, 255, 255))
            elif eyes == "half":
                d.chord(_p(ex - 17, ey - 13, ex + 17, ey + 13), start=0, end=180, fill=(252, 252, 250, 255))
                d.chord(_p(ex - 10, ey - 10, ex + 10, ey + 10), start=0, end=180, fill=L.iris + (255,))
                d.line(_p(ex - 18, ey, ex + 18, ey), fill=L.skin_shade + (255,), width=5 * SS)
            else:
                d.arc(_p(ex - 16, ey - 8, ex + 16, ey + 10), start=10, end=170, fill=(40, 30, 30, 255), width=4 * SS)
            # brows
            by = ey - 46 - brow * 6
            d.line(_p(ex - 22, by + 6 * (1 if sx < 0 else 0), ex, by - 2, ex + 22, by + 6 * (0 if sx < 0 else 1)),
                   fill=L.hair + (255,), width=8 * SS, joint="curve")
        g = draw_glasses(200, 9)
        img.alpha_composite(g, (int((fx - 100 - 9) * SS), int((ey - 36 - 9) * SS)))
        return img

    def _draw_mouth(self, kind: str) -> Image.Image:
        L = self.look
        img = _canvas(110, 70)
        d = ImageDraw.Draw(img)
        cx, cy = 55, 30
        inner, teeth, tongue = (70, 22, 30, 255), (250, 250, 246, 255), (200, 96, 104, 255)
        if kind == "rest":
            d.arc(_p(cx - 26, cy - 16, cx + 26, cy + 8), start=20, end=160, fill=L.lips + (255,), width=5 * SS)
        elif kind == "closed":
            d.line(_p(cx - 22, cy, cx + 22, cy), fill=L.lips + (255,), width=6 * SS)
        else:
            w, h = {"e": (30, 8), "a_small": (24, 13), "a_big": (27, 21), "o": (15, 17)}[kind]
            d.ellipse(_p(cx - w, cy - h, cx + w, cy + h), fill=inner, outline=L.lips + (255,), width=4 * SS)
            if kind in ("a_small", "a_big", "e"):
                d.chord(_p(cx - w + 4, cy - h + 3, cx + w - 4, cy + h * 0.2), start=180, end=360, fill=teeth)
            if kind in ("a_big", "o"):
                d.chord(_p(cx - w * 0.6, cy, cx + w * 0.6, cy + h - 3), start=0, end=180, fill=tongue)
        return img

    # ---------- animation ----------
    def mouth_for(self, level: float, letter: str) -> str:
        if level < 0.12:
            return "rest" if level < 0.05 else "closed"
        if letter in "mbp":
            return "closed"
        if letter in "ouw":
            return "o"
        if letter in "eiy":
            return "e"
        return "a_big" if level > 0.6 else "a_small"

    def _blink(self, t: float) -> str:
        while not self._blinks or self._blinks[-1] < t + 6:
            last = self._blinks[-1] if self._blinks else -self.rng.uniform(0, 3)
            self._blinks.append(last + self.rng.uniform(2.2, 5.0))
        for b in self._blinks:
            dt = t - b
            if 0 <= dt < 0.05 or 0.15 <= dt < 0.2:
                return "half"
            if 0.05 <= dt < 0.15:
                return "closed"
        return "open"

    def pose(self, t: float, level: float = 0.0, letter: str = "", brow: int = 0, talking: bool = True) -> Image.Image:
        lvl = level if talking else 0.0
        eyes = self._blink(t)
        mouth = self.mouth_for(lvl, letter) if talking else "rest"
        angle = 1.6 * math.sin(t * 0.9 + hash(self.key) % 7) + (2.2 * lvl * math.sin(t * 7.0) if talking else 0)
        nod = -4 * lvl if talking else 0
        return self._compose(eyes, brow if talking else 0, mouth, round(angle * 2) / 2, round(nod * self.scale))

    @functools.lru_cache(maxsize=512)
    def _compose(self, eyes, brow, mouth, angle, nod) -> Image.Image:
        s = self.scale
        head = self._head.copy()
        head.alpha_composite(self._mouth[mouth], (round((FACE[0] - 55) * s), round((FACE[1] + 52) * s)))
        head.alpha_composite(self._upper[(eyes, brow)])
        if angle:
            head = head.rotate(angle, resample=Image.BICUBIC, center=(PIVOT[0] * s, PIVOT[1] * s))
        bust = self._body.copy()
        bust.alpha_composite(head, (round(HEAD_AT[0] * s), round(HEAD_AT[1] * s) + nod))
        return bust


class Lipsync:
    """Loudness per video frame plus the letter being spoken, from the narration and word timings."""

    def __init__(self, samples, sr: int, words: list[dict], fps: int):
        import numpy as np
        hop = sr // fps
        n = len(samples) // hop + 1
        pad = np.zeros(n * hop, dtype="float32")
        pad[:len(samples)] = samples
        rms = np.sqrt((pad.reshape(n, hop) ** 2).mean(axis=1))
        ref = float(np.percentile(rms[rms > 1e-4], 90)) if (rms > 1e-4).any() else 1.0
        lvl = np.clip(rms / max(ref, 1e-6), 0, 1.2)
        self.level = np.convolve(lvl, [0.25, 0.5, 0.25], mode="same")   # gentle smoothing, no lag
        self.words, self.fps = words, fps

    def at(self, t: float) -> tuple[float, str, int]:
        i = int(t * self.fps)
        lvl = float(self.level[i]) if 0 <= i < len(self.level) else 0.0
        for w in self.words:
            if w["start"] <= t < w["end"]:
                txt = "".join(c for c in w["word"].lower() if c.isalpha()) or "a"
                frac = (t - w["start"]) / max(1e-3, w["end"] - w["start"])
                brow = 1 if len(txt) >= 8 and frac < 0.5 else 0
                return lvl, txt[min(len(txt) - 1, int(frac * len(txt)))], brow
        return lvl * 0.5, "", 0
