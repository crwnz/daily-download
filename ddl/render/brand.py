"""Scam or Nah brand marks: the logo and the verdict stamps, drawn in code."""
from __future__ import annotations

import math

from PIL import Image, ImageDraw, ImageFilter

from .style import font

NAME = "SCAM OR NAH"
YELLOW = (255, 214, 10)
BLACK = (11, 11, 12)
RED = (255, 64, 84)
AMBER = (255, 159, 28)
GREEN = (92, 236, 150)
GOLD = (255, 204, 80)
WHITE = (248, 248, 244)


def _text_img(text, size, fill, weight="black", stroke=0, stroke_fill=(0, 0, 0)):
    f = font(size, weight)
    d = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    x0, y0, x1, y1 = d.textbbox((0, 0), text, font=f, stroke_width=stroke)
    img = Image.new("RGBA", (x1 - x0 + 4, y1 - y0 + 4), (0, 0, 0, 0))
    ImageDraw.Draw(img).text((-x0 + 2, -y0 + 2), text, font=f, fill=fill + (255,), stroke_width=stroke, stroke_fill=stroke_fill + (255,))
    return img


def gavel_icon(size: int) -> Image.Image:
    s = 4
    img = Image.new("RGBA", (size * s, size * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    W = size * s
    head = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    hd = ImageDraw.Draw(head)
    hd.rounded_rectangle([W * 0.22, W * 0.12, W * 0.78, W * 0.42], radius=W * 0.08, fill=GOLD + (255,))
    hd.rectangle([W * 0.3, W * 0.12, W * 0.36, W * 0.42], fill=(200, 150, 50, 255))
    hd.rectangle([W * 0.64, W * 0.12, W * 0.70, W * 0.42], fill=(200, 150, 50, 255))
    hd.rounded_rectangle([W * 0.46, W * 0.40, W * 0.54, W * 0.92], radius=W * 0.03, fill=GOLD + (255,))
    head = head.rotate(-35, resample=Image.BICUBIC, center=(W * 0.5, W * 0.5))
    img.alpha_composite(head)
    return img.resize((size, size), Image.LANCZOS)


def _asset(name):
    from .. import ROOT
    p = ROOT / "assets" / "brand" / name
    return Image.open(p).convert("RGBA") if p.exists() else None


def logo(width: int) -> Image.Image:
    """The channel lockup (assets/brand/logo-lockup.png); falls back to a drawn wordmark."""
    img = _asset("logo-lockup.png")
    if img is not None:
        return img.resize((width, round(width * img.height / img.width)), Image.LANCZOS)
    return _drawn_logo(width)


def _drawn_logo(width: int) -> Image.Image:
    base = 400
    scam = _text_img("SCAM", base, RED, stroke=18, stroke_fill=(20, 8, 12))
    nah = _text_img("NAH", base, GREEN, stroke=18, stroke_fill=(8, 20, 12))
    orr = _text_img("or", int(base * 0.5), WHITE, weight="black", stroke=12, stroke_fill=(10, 10, 16))
    gv = gavel_icon(int(base * 0.95))
    w = max(scam.width, nah.width + orr.width + 20) + gv.width // 2
    h = scam.height + nah.height - 40
    img = Image.new("RGBA", (w + 40, h + 40), (0, 0, 0, 0))
    img.alpha_composite(scam, (20, 20))
    img.alpha_composite(orr, (20, 20 + scam.height - 70))
    img.alpha_composite(nah, (40 + orr.width, 20 + scam.height - 60))
    img.alpha_composite(gv, (w + 40 - gv.width, 0))
    glow = img.filter(ImageFilter.GaussianBlur(26))
    out = Image.new("RGBA", img.size, (0, 0, 0, 0))
    out.alpha_composite(glow)
    out.alpha_composite(img)
    return out.resize((width, round(width * out.height / out.width)), Image.LANCZOS)


def stamp(verdict: str, width: int, progress: float = 1.0) -> Image.Image:
    """Rubber-stamp verdict: 'SCAM!' in red or 'NAH, SAFE' in green, slammed in with overshoot."""
    v = verdict.lower()
    scam = v.startswith("scam")
    art = _asset("stamp-scam.png" if scam else "stamp-sus.png" if v.startswith("sus") else "stamp-nah.png")
    p = max(0.0, min(1.0, progress))
    if art is not None:
        bb = art.getbbox()
        img = art.crop(bb) if bb else art
        scale = 2.2 - 1.2 * (1 - (1 - p) ** 3)
        w = max(8, int(width * scale))
        out = img.resize((w, round(w * img.height / img.width)), Image.LANCZOS)
        if p < 1:
            out.putalpha(out.getchannel("A").point(lambda v: int(v * min(1.0, p * 3))))
        return out
    col = RED if scam else GREEN
    word = "SCAM!" if scam else "NAH, IT'S SAFE"
    t = _text_img(word, 260 if scam else 170, col, stroke=0)
    pad = 60
    img = Image.new("RGBA", (t.width + pad * 2, t.height + pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([12, 12, img.width - 12, img.height - 12], radius=40, outline=col + (255,), width=22)
    img.alpha_composite(t, (pad, pad))
    img = img.rotate(-8 if scam else 6, resample=Image.BICUBIC, expand=True)
    p = max(0.0, min(1.0, progress))
    scale = 2.2 - 1.2 * (1 - (1 - p) ** 3) + 0.08 * math.sin(p * math.pi) * (p > 0.6)
    w = max(8, int(width * scale))
    out = img.resize((w, round(w * img.height / img.width)), Image.LANCZOS)
    if p < 1:
        out.putalpha(out.getchannel("A").point(lambda v: int(v * min(1.0, p * 3))))
    return out
