"""Flat textures for the 3D set (LED wall, desk front), drawn with Pillow from the brand."""
from __future__ import annotations

import random

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from ..render.brand import GREEN, RED, YELLOW, logo
from ..render.style import font

MINT = (124, 240, 190)
NAVY = (6, 12, 26)


def wall(path, w=4096, h=1152, seed=3):
    rnd = random.Random(seed)
    img = Image.new("RGB", (w, h), NAVY)
    d = ImageDraw.Draw(img)
    for y in range(h):  # vertical gradient
        t = y / h
        d.line([(0, y), (w, y)], fill=(int(12 + 22 * (1 - t)), int(12 + 18 * (1 - t)), int(16 + 22 * (1 - t))))
    glow = Image.new("RGB", (w, h), (0, 0, 0))
    g = ImageDraw.Draw(glow)
    # skyline silhouette with lit windows along the bottom third
    x = 0
    while x < w:
        bw = rnd.randint(60, 180)
        bh = rnd.randint(int(h * 0.18), int(h * 0.48))
        top = h - bh
        d.rectangle([x, top, x + bw, h], fill=(16, 16, 20))
        for wy in range(top + 14, h - 10, 22):
            for wx in range(x + 10, x + bw - 10, 18):
                if rnd.random() < 0.35:
                    c = rnd.choice([(255, 214, 150), YELLOW, (255, 240, 200)])
                    g.rectangle([wx, wy, wx + 7, wy + 10], fill=tuple(int(v * 0.8) for v in c))
        x += bw + rnd.randint(4, 20)
    # data streaks
    for _ in range(34):
        y = rnd.randint(20, int(h * 0.62))
        x0 = rnd.randint(-200, w)
        g.line([(x0, y), (x0 + rnd.randint(120, 700), y)], fill=rnd.choice([YELLOW, YELLOW, RED, GREEN]), width=rnd.choice([2, 3, 4]))
    # big glowing logo and the name in the middle
    lg = logo(int(w * 0.22))
    lx, ly = (w - lg.width) // 2, int(h * 0.1)
    glow_rgb = Image.new("RGB", lg.size, (0, 0, 0))
    glow_rgb.paste(lg.convert("RGB"), (0, 0), lg.getchannel("A"))
    glow.paste(glow_rgb, (lx, ly), lg.getchannel("A"))
    out = img
    bloom = glow.filter(ImageFilter.GaussianBlur(18))
    out = ImageChops.add(out, glow)
    out = ImageChops.add(out, bloom)
    # hazard stripes along the top edge
    hz = Image.new("RGBA", (w, 60), (0, 0, 0, 0))
    hd = ImageDraw.Draw(hz)
    for x0 in range(-60, w, 80):
        hd.polygon([(x0, 60), (x0 + 40, 60), (x0 + 100, 0), (x0 + 60, 0)], fill=YELLOW + (255,))
    out.paste(Image.new("RGB", (w, 60), (11, 11, 12)), (0, 0))
    out.paste(hz.convert("RGB"), (0, 0), hz)
    # LED panel seams
    d = ImageDraw.Draw(out)
    for px in range(0, w, 256):
        d.line([(px, 0), (px, h)], fill=(4, 8, 16), width=3)
    for py in range(0, h, 256):
        d.line([(0, py), (w, py)], fill=(4, 8, 16), width=3)
    out.save(path)
    return path


def desk_front(path, w=2400, h=400):
    """Logo + name for the desk front (transparent background)."""
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    lg = logo(int(w * 0.8))
    img.alpha_composite(lg, (int(w * 0.5 - lg.width / 2), int((h - lg.height) / 2)))
    return _save(img, path)


def name_text(path, text, w=1600, h=220, color=(240, 248, 252)):
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = font(int(h * 0.62), "black")
    tw = d.textlength(text, font=f)
    d.text(((w - tw) / 2, h * 0.12), text, font=f, fill=color + (255,))
    return _save(img, path)


def _save(img, path):
    img.save(path)
    return path
