"""The Daily Download studio: news desk set, network-style intro sting, outro, host picture-in-picture.

Everything is drawn in code from the brand colors and the DD glasses logo, so the
look is ours and costs nothing. Static layers (backdrop, desk) are drawn once per
size and reused; only the hosts and a few lights move.
"""
from __future__ import annotations

import functools
import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .hosts import MINT, WHITE, Host, draw_glasses
from .style import INK, MUTED, ease, fit_text, font

NAVY = (10, 16, 30)
NAVY2 = (18, 34, 58)


def logo(width: int) -> Image.Image:
    """The DD glasses logo at a pixel width."""
    g = draw_glasses(200, 14, ss=4)
    return g.resize((width, round(width * g.height / g.width)), Image.LANCZOS)


def _gradient(size, top, bottom) -> Image.Image:
    w, h = size
    t = np.linspace(0, 1, h)[:, None, None]
    arr = (np.array(top)[None, None, :] * (1 - t) + np.array(bottom)[None, None, :] * t).repeat(w, axis=1)
    return Image.fromarray(arr.astype("uint8"), "RGB").convert("RGBA")


@functools.lru_cache(maxsize=8)
def backdrop(size: tuple) -> Image.Image:
    """Studio back wall: deep gradient, LED panel grid, glowing logo, soft bokeh."""
    w, h = size
    img = _gradient(size, NAVY2, NAVY)
    d = ImageDraw.Draw(img)
    # LED wall panels
    panel = Image.new("RGBA", size, (0, 0, 0, 0))
    pd = ImageDraw.Draw(panel)
    cols, rows = 8, 4
    pw, ph = w / cols, h * 0.62 / rows
    for i in range(cols):
        for j in range(rows):
            x0, y0 = i * pw + 4, h * 0.04 + j * ph + 4
            pd.rectangle([x0, y0, x0 + pw - 8, y0 + ph - 8], fill=(40, 90, 120, 34), outline=(90, 200, 200, 40), width=2)
    img.alpha_composite(panel)
    # big soft logo glow on the wall
    lg = logo(int(w * 0.34))
    glow = Image.new("RGBA", size, (0, 0, 0, 0))
    glow.alpha_composite(lg, ((w - lg.width) // 2, int(h * 0.12)))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(w * 0.02)))
    faint = glow.copy()
    faint.putalpha(glow.getchannel("A").point(lambda a: a * 60 // 255))
    img.alpha_composite(faint)
    # bokeh
    bk = Image.new("RGBA", size, (0, 0, 0, 0))
    bd = ImageDraw.Draw(bk)
    rng = np.random.default_rng(7)
    for _ in range(26):
        x, y, r = rng.uniform(0, w), rng.uniform(0, h * 0.7), rng.uniform(w * 0.01, w * 0.035)
        col = MINT if rng.random() < 0.5 else (120, 170, 255)
        bd.ellipse([x - r, y - r, x + r, y + r], fill=col + (int(rng.uniform(14, 40)),))
    img.alpha_composite(bk.filter(ImageFilter.GaussianBlur(w * 0.006)))
    d.rectangle([0, int(h * 0.66), w, h], fill=(8, 12, 22, 255))      # floor behind desk
    return img


@functools.lru_cache(maxsize=8)
def desk(size: tuple) -> Image.Image:
    """Desk in the foreground: top surface, front panel with logo and name strip."""
    w, h = size
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    top = int(h * 0.74)
    d.polygon([(w * 0.06, top), (w * 0.94, top), (w * 0.99, top + h * 0.05), (w * 0.01, top + h * 0.05)], fill=(226, 232, 238, 255))
    d.rectangle([w * 0.01, top + h * 0.05, w * 0.99, h], fill=(22, 30, 48, 255))
    d.rectangle([w * 0.01, top + h * 0.05, w * 0.99, top + h * 0.06], fill=MINT + (255,))
    lg = logo(int(w * 0.10))
    img.alpha_composite(lg, ((w - lg.width) // 2, int(top + h * 0.09)))
    f = font(max(14, int(h * 0.032)), "black")
    txt = "THE DAILY DOWNLOAD"
    tw = d.textlength(txt, font=f)
    d.text(((w - tw) / 2, top + h * 0.09 + lg.height + h * 0.015), txt, font=f, fill=INK + (255,))
    return img


@functools.lru_cache(maxsize=16)
def name_strip(size: tuple, name: str, role: str) -> Image.Image:
    w, h = size
    f1, f2 = font(int(h * 0.034), "black"), font(int(h * 0.022), "semibold")
    img = Image.new("RGBA", (int(w * 0.15), int(h * 0.085)), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, img.width, img.height], fill=(10, 14, 24, 225))
    d.rectangle([0, 0, int(h * 0.008), img.height], fill=MINT + (255,))
    d.text((int(h * 0.025), int(h * 0.008)), name.upper(), font=f1, fill=INK + (255,))
    d.text((int(h * 0.025), int(h * 0.05)), role, font=f2, fill=MUTED + (255,))
    return img


class Studio:
    """Draws desk shots. One per video size; hosts are cached per shot scale."""

    def __init__(self, size: tuple, seed: int = 0):
        self.size = size
        self.w, self.h = size
        self.seed = seed
        self._hosts: dict = {}

    def host(self, key: str, scale: float) -> Host:
        k = (key, round(scale, 3))
        if k not in self._hosts:
            self._hosts[k] = Host(key, scale, seed=self.seed + len(self._hosts))
        return self._hosts[k]

    def _sweep(self, img: Image.Image, t: float):
        # slow light sweep across the wall: cheap, gives the set life
        x = (t * 0.08 % 1.4 - 0.2) * self.w
        beam = Image.new("RGBA", (int(self.w * 0.12), self.h), (255, 255, 255, 10))
        img.alpha_composite(beam, (int(x), 0))

    def shot(self, t: float, speaker: str, lip, shot: str = "two", screen: str | None = None,
             names: bool = False, accent=MINT) -> Image.Image:
        """speaker: 'ava', 'max' or 'both'. lip: Lipsync-like with .at(t) -> (level, letter, brow)."""
        img = backdrop(self.size).copy()
        self._sweep(img, t)
        level, letter, brow = lip.at(t) if lip else (0.0, "", 0)
        portraitish = self.h >= self.w * 0.85
        if shot == "two":
            scale = (self.h * 0.80) / 640 if not portraitish else (self.w * 0.48) / 560
            for key, cx in (("ava", 0.29), ("max", 0.71)):
                hst = self.host(key, scale)
                talking = speaker in (key, "both")
                bust = hst.pose(t, level, letter, brow, talking)
                img.alpha_composite(bust, (int(self.w * cx - bust.width / 2), int(self.h * 0.76 - bust.height * 0.80)))
        else:
            key = speaker if speaker in ("ava", "max") else "ava"
            scale = (self.h * 0.95) / 640 if not portraitish else (self.w * 0.62) / 560
            hst = self.host(key, scale)
            bust = hst.pose(t, level, letter, brow, True)
            cx = 0.30 if screen and not portraitish else 0.5
            img.alpha_composite(bust, (int(self.w * cx - bust.width / 2), int(self.h * 0.76 - bust.height * 0.80)))
            if screen and not portraitish:
                self._screen(img, screen, accent)
        img.alpha_composite(desk(self.size))
        if names and t < 4.5:
            a = ease(min(t, 4.5 - t) / 0.4)
            for key, cx in (("ava", 0.06), ("max", 0.79)):
                strip = name_strip(self.size, key.title(), "Co-host")
                strip = strip.copy()
                strip.putalpha(strip.getchannel("A").point(lambda v: int(v * a)))
                img.alpha_composite(strip, (int(self.w * cx), int(self.h * 0.58)))
        return img

    def _screen(self, img, text, accent):
        w, h = self.w, self.h
        box = [int(w * 0.55), int(h * 0.14), int(w * 0.94), int(h * 0.58)]
        d = ImageDraw.Draw(img)
        d.rounded_rectangle(box, radius=int(h * 0.015), fill=(8, 12, 22, 235), outline=accent + (255,), width=4)
        f, lines, lh = fit_text(d, text, box[2] - box[0] - int(w * 0.04), box[3] - box[1] - int(h * 0.06),
                                int(h * 0.07), "black", min_size=28)
        y = box[1] + (box[3] - box[1] - lh * len(lines)) // 2
        for line in lines:
            d.text((box[0] + int(w * 0.02), y), line, font=f, fill=INK + (255,))
            y += lh

    def pip(self, t: float, speaker: str, lip, diameter: int) -> Image.Image:
        """Round picture-in-picture of the speaking host, ringed in mint."""
        key = speaker if speaker in ("ava", "max") else "ava"
        scale = diameter * 1.25 / 560
        level, letter, brow = lip.at(t) if lip else (0.0, "", 0)
        bust = self.host(key, scale).pose(t, level, letter, brow, True)
        disc = _gradient((diameter, diameter), NAVY2, NAVY)
        disc.alpha_composite(bust, ((diameter - bust.width) // 2, int(diameter * 0.06)))
        mask = Image.new("L", (diameter * 2, diameter * 2), 0)
        ImageDraw.Draw(mask).ellipse([0, 0, diameter * 2 - 1, diameter * 2 - 1], fill=255)
        mask = mask.resize((diameter, diameter), Image.LANCZOS)
        out = Image.new("RGBA", (diameter, diameter), (0, 0, 0, 0))
        out.paste(disc, (0, 0), mask)
        ring = Image.new("RGBA", (diameter * 2, diameter * 2), (0, 0, 0, 0))
        ImageDraw.Draw(ring).ellipse([4, 4, diameter * 2 - 5, diameter * 2 - 5], outline=MINT + (255,), width=10)
        out.alpha_composite(ring.resize((diameter, diameter), Image.LANCZOS))
        return out


def sting(size: tuple, t: float, dur: float) -> Image.Image:
    """Network-style open: light streaks, the glasses snap in, title slams, tagline wipes."""
    w, h = size
    img = _gradient(size, (6, 10, 20), (14, 26, 46))
    d = ImageDraw.Draw(img)
    # streaks
    streak = Image.new("RGBA", size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(streak)
    for i in range(14):
        y = h * (0.08 + i * 0.065)
        x = ((t * (1.4 + i % 4 * 0.35) + i * 0.17) % 1.6 - 0.3) * w
        sd.rectangle([x, y, x + w * 0.35, y + max(2, h * 0.004)], fill=(MINT if i % 3 else (120, 170, 255)) + (90,))
    img.alpha_composite(streak.filter(ImageFilter.GaussianBlur(3)))
    # logo: scales in with an overshoot
    p = ease(min(1, t / 0.6))
    over = 1 + 0.12 * math.sin(min(1, t / 0.6) * math.pi)
    lw = int(w * (0.42 if w > h else 0.7) * max(0.05, p) * over)
    lg = logo(max(8, lw))
    ly = int(h * (0.24 if w > h else 0.30))
    img.alpha_composite(lg, ((w - lg.width) // 2, ly + (int(w * 0.42 * 0.4) - lg.height) // 2 if w > h else ly))
    # title slam
    if t > 0.55:
        q = ease(min(1, (t - 0.55) / 0.35))
        f = font(int(min(w, h) * (0.11 if w > h else 0.1)), "black")
        txt = "THE DAILY DOWNLOAD"
        tw = d.textlength(txt, font=f)
        y = int(h * (0.62 if w > h else 0.52))
        x = (w - tw) / 2 + (1 - q) * w * 0.25
        d.text((x, y), txt, font=f, fill=INK + (int(255 * q),))
        if t > 0.9:
            r = ease(min(1, (t - 0.9) / 0.45))
            bar_w = int(tw * r)
            d.rectangle([(w - tw) / 2, y + f.size * 1.2, (w - tw) / 2 + bar_w, y + f.size * 1.2 + max(4, h * 0.008)], fill=MINT + (255,))
            f2 = font(int(f.size * 0.36), "semibold")
            tag = "TECH  ·  AI  ·  INTERNET CULTURE"
            tw2 = d.textlength(tag, font=f2)
            d.text(((w - tw2) / 2, y + f.size * 1.45), tag, font=f2, fill=MUTED + (int(255 * r),))
    # fade to white flash at the end, which the cut to the desk lands on
    if t > dur - 0.25:
        a = int(200 * (t - (dur - 0.25)) / 0.25)
        img.alpha_composite(Image.new("RGBA", size, (255, 255, 255, a)))
    return img
