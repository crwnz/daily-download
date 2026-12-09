"""Brand look: fonts, colors, text helpers. One place to change the channel's identity."""
from __future__ import annotations

import functools
import subprocess

from PIL import Image, ImageDraw, ImageFont

FPS = 30
SIZES = {"long": (1920, 1080), "short": (1080, 1920)}

INK = (244, 244, 240)
MUTED = (170, 174, 180)
BG = (12, 14, 18)
ACCENTS = {                      # one accent per pillar keeps series recognizable without sameness
    "ai_tech": (124, 240, 190),
    "internet": (255, 196, 84),
    "business": (120, 190, 255),
    "science": (196, 150, 255),
    None: (124, 240, 190),
}


@functools.lru_cache(maxsize=None)
def font_path(weight: str = "bold") -> str:
    pattern = {"bold": "Inter:style=Bold", "black": "Inter:style=Black", "regular": "Inter:style=Regular",
               "semibold": "Inter:style=SemiBold"}[weight]
    for pat in (pattern, "DejaVu Sans:style=Bold" if weight != "regular" else "DejaVu Sans"):
        try:
            p = subprocess.run(["fc-match", "-f", "%{file}", pat], capture_output=True, text=True, timeout=5).stdout
            if p:
                return p
        except (OSError, subprocess.TimeoutExpired):
            pass
    return "DejaVuSans-Bold.ttf"


@functools.lru_cache(maxsize=256)
def font(size: int, weight: str = "bold") -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(font_path(weight), size)


def wrap(draw: ImageDraw.ImageDraw, text: str, fnt, max_w: int) -> list[str]:
    lines, cur = [], ""
    for w in text.split():
        trial = (cur + " " + w).strip()
        if draw.textlength(trial, font=fnt) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def fit_text(draw, text: str, max_w: int, max_h: int, start: int, weight="bold", min_size=28, spacing=1.12):
    """Largest font size at which text wraps inside the box. Returns (font, lines, line_height)."""
    size = start
    while size >= min_size:
        f = font(size, weight)
        lines = wrap(draw, text, f, max_w)
        lh = int(size * spacing)
        if lh * len(lines) <= max_h and all(draw.textlength(l, font=f) <= max_w for l in lines):
            return f, lines, lh
        size -= 4
    f = font(min_size, weight)
    return f, wrap(draw, text, f, max_w), int(min_size * spacing)


def ease(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def blank(size, color=(0, 0, 0, 0)) -> Image.Image:
    return Image.new("RGBA", size, color)
