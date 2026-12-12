"""Live newsroom: animated graphics on the v2 studio's screens and desk, plus an ESPN-style ticker.

The 3D set is pre-rendered once per camera (assets/3d/v2/<cam>/plate.jpg), and glbcast exports each
screen's and desk panel's 4 corners in that camera (surfaces.json). Every frame we draw fresh content
for those surfaces and perspective-warp it into place, so the studio reacts to the story:

  main screen   logo pulse / "NOW ON DESK" name card / red BREAKING flash, hazard stripes always moving
  left screen   SCAM ALERT: red header strobes when alert is on, red flags scroll up
  right screen  SUS METER: 12 segments fill smoothly to `sus`, needle + percent, "SUS!!" past 80%
  desk panels   light chase that sweeps across the 9 panels, two of them show parody sponsor ads
  ticker        yellow SCAM WATCH tab + crawling headlines + LIVE bug (screen-space overlay)

State per frame: StudioState(sus=0..1, alert=bool, mode="logo"|"name"|"breaking", name, role, topic).
Sponsors are invented parody brands only.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from . import brand
from .style import font

Y, R, W, K = brand.YELLOW, brand.RED, brand.WHITE, brand.BLACK
NAVY = (14, 20, 48)
GREEN = (60, 220, 120)

SPONSORS = [  # invented parody brands
    ("TRUST ME BRO", "INSURANCE", "Coverage? Trust me, bro."),
    ("PONZI PIZZA", "EVERY SLICE", "pays for the last slice"),
    ("CLICKBAIT", "COLA", "You won't BELIEVE the taste"),
    ("GULLIBLE GYM", "NO REFUNDS", "Lift your expectations"),
    ("TOTALLY REAL", "BANK", "We'll never ask for your PIN*"),
    ("FREE CRUISE CO", "YOU WON!", "*you did not win"),
]
RED_FLAGS = ["ACT NOW!", "GIFT CARDS ONLY", "\"YOUR ACCOUNT IS LOCKED\"", "CRYPTO \"INVESTMENT\"",
             "TOO GOOD TO BE TRUE", "WEIRD LINK", "\"DON'T TELL ANYONE\"", "PAY A FEE TO GET PAID",
             "SECRET CODE BY TEXT", "\"HI MOM, NEW PHONE\""]
HEADLINES = ["Fake package texts up again this week: real couriers don't ask for fees by text",
             "Nobody legit asks for payment in gift cards. Nobody.",
             "If an 'investment' guarantees returns, the only thing guaranteed is the scam",
             "Turn on two-factor login today. Kettlebello says it's one rep.",
             "Your bank will never ask for your PIN. Vaultazzo confirms.",
             "Unknown number? Let it ring. Bananino approves."]


@dataclass
class StudioState:
    sus: float = 0.15
    alert: bool = False
    mode: str = "logo"
    name: str = ""
    role: str = ""


def _coeffs(dst, w, h):
    """PIL PERSPECTIVE coefficients mapping output (dst quad) back to the source rectangle."""
    src = [(0, 0), (w, 0), (w, h), (0, h)]
    A, B = [], []
    for (x, y), (u, v) in zip(dst, src):
        A.append([x, y, 1, 0, 0, 0, -u * x, -u * y]); B.append(u)
        A.append([0, 0, 0, x, y, 1, -v * x, -v * y]); B.append(v)
    return np.linalg.solve(np.array(A, float), np.array(B, float)).tolist()


class _Surface:
    def __init__(self, quad, scale):
        q = [(x * scale[0], y * scale[1]) for x, y in quad]
        xs, ys = [p[0] for p in q], [p[1] for p in q]
        self.box = (int(min(xs)), int(min(ys)), int(math.ceil(max(xs))), int(math.ceil(max(ys))))
        self.local = [(x - self.box[0], y - self.box[1]) for x, y in q]
        self.size = (max(1, self.box[2] - self.box[0]), max(1, self.box[3] - self.box[1]))
        self._c = {}
        top = math.dist(q[0], q[1])
        side = math.dist(q[0], q[3])
        self.aspect = top / max(side, 1e-3)

    def paste(self, frame: Image.Image, content: Image.Image, mask: Image.Image | None = None, alpha=1.0):
        key = content.size
        if key not in self._c:
            self._c[key] = _coeffs(self.local, *content.size)
        warped = content.convert("RGBA").transform(self.size, Image.PERSPECTIVE, self._c[key], Image.BILINEAR)
        a = warped.getchannel("A")
        if alpha < 1:
            a = a.point(lambda v: int(v * alpha))
        if mask is not None:
            a = Image.composite(Image.new("L", a.size, 0), a, mask.crop(self.box))
        frame.paste(warped, self.box[:2], a)


class StudioFX:
    def __init__(self, cam_dir: Path, size, cast_mask: Image.Image | None = None, ticker=True, seed=0):
        info = json.loads((cam_dir / "surfaces.json").read_text())
        plate = Image.open(cam_dir / ("plate.jpg" if (cam_dir / "plate.jpg").exists() else "group.jpg"))
        sc = (size[0] / plate.width, size[1] / plate.height)
        self.s = {k: _Surface(v, sc) for k, v in info.items()}
        self.size = size
        self.mask = cast_mask.getchannel("A").resize(size) if cast_mask is not None else None
        self.ticker = ticker
        self.sus = 0.1
        self.f = {n: font(n, "black") for n in (22, 28, 36, 44, 56, 72, 96, 120)}
        self.fb = {n: font(n, "bold") for n in (18, 22, 26, 30, 34)}
        self.logo = brand.logo(620)
        self.ticker_text = "     ●     ".join(HEADLINES)
        self._tick_img = None

    # ---------- content ----------
    def _hazard(self, w, h, t, speed=60):
        im = Image.new("RGBA", (w, h), K + (255,))
        d = ImageDraw.Draw(im)
        off = (t * speed) % (2 * h)
        for x in range(-2 * h, w + 2 * h, 2 * h):
            x0 = x + off
            d.polygon([(x0, h), (x0 + h, 0), (x0 + 2 * h, 0), (x0 + h, h)], fill=Y)
        return im

    def main(self, t, st: StudioState):
        w, h = 960, 540
        im = Image.new("RGBA", (w, h), NAVY + (255,))
        d = ImageDraw.Draw(im)
        for i in range(0, w, 48):                       # moving grid
            x = (i + t * 20) % w
            d.line([(x, 0), (x, h)], fill=(24, 34, 74), width=2)
        if st.mode == "breaking":
            on = int(t * 4) % 2 == 0
            d.rectangle([0, 150, w, 330], fill=(R if on else (150, 20, 40)) + (255,))
            tx = "BREAKING: SCAM ALERT"
            tw = d.textlength(tx, font=self.f[72])
            d.text(((w - tw) / 2, 195), tx, font=self.f[72], fill=W)
        elif st.mode == "name" and st.name:
            d.text((48, 120), "NOW ON DESK", font=self.f[36], fill=Y)
            nm = st.name.upper()
            fs = 96 if d.textlength(nm, font=self.f[96]) < w - 96 else 72 if d.textlength(nm, font=self.f[72]) < w - 96 else 56
            d.text((48, 170), nm, font=self.f[fs], fill=W)
            d.text((50, 190 + fs * 1.1), st.role, font=self.fb[34], fill=(170, 186, 230))
            d.rectangle([48, 160, 48 + 120 + 40 * math.sin(t * 3), 166], fill=Y)
        else:
            pul = 1 + 0.03 * math.sin(t * 2.4)
            lg = self.logo.resize((int(self.logo.width * pul), int(self.logo.height * pul)))
            glow = lg.filter(ImageFilter.GaussianBlur(14))
            im.alpha_composite(glow, ((w - lg.width) // 2, 140 - (lg.height - self.logo.height) // 2))
            im.alpha_composite(lg, ((w - lg.width) // 2, 140 - (lg.height - self.logo.height) // 2))
            tx = "IS IT A SCAM... OR NAH?"
            tw = d.textlength(tx, font=self.f[44])
            d.text(((w - tw) / 2, 350), tx, font=self.f[44], fill=W)
        im.alpha_composite(self._hazard(w, 44, t), (0, h - 44))
        return im

    def left(self, t, st: StudioState):
        w, h = 360, 640
        im = Image.new("RGBA", (w, h), (16, 10, 18, 255))
        d = ImageDraw.Draw(im)
        strobe = st.alert and int(t * 5) % 2 == 0
        d.rectangle([0, 0, w, 150], fill=(R if strobe or not st.alert else (120, 16, 30)) + (255,))
        for i, ln in enumerate(("SCAM", "ALERT")):
            tw = d.textlength(ln, font=self.f[56])
            d.text(((w - tw) / 2, 14 + i * 64), ln, font=self.f[56], fill=W)
        d.text((24, 168), "RED FLAGS", font=self.f[28], fill=R)
        y0 = 214 - (t * 26) % 60
        for i in range(12):
            flag = RED_FLAGS[(i + int(t * 26 // 60)) % len(RED_FLAGS)]
            y = y0 + i * 60
            if 205 < y < h - 30:
                d.polygon([(24, y + 30), (38, y + 4), (52, y + 30)], fill=Y)
                d.text((32 + 0, y + 8), "!", font=self.fb[18], fill=K)
                d.text((64, y + 4), flag, font=self.fb[22], fill=W)
        return im

    def right(self, t, st: StudioState):
        w, h = 360, 640
        self.sus += (st.sus - self.sus) * 0.08
        v = max(0.0, min(1.0, self.sus + 0.015 * math.sin(t * 9)))
        im = Image.new("RGBA", (w, h), (10, 12, 22, 255))
        d = ImageDraw.Draw(im)
        for i, ln in enumerate(("SUS", "METER")):
            tw = d.textlength(ln, font=self.f[56])
            d.text(((w - tw) / 2, 14 + i * 62), ln, font=self.f[56], fill=Y)
        n, top, bot = 12, 160, 560
        seg = (bot - top) / n
        lit = v * n
        for i in range(n):
            y1 = bot - i * seg
            c = GREEN if i < 4 else Y if i < 8 else R
            f = max(0.0, min(1.0, lit - i))
            col = tuple(int(30 + (cc - 30) * f) for cc in c)
            d.rounded_rectangle([60, y1 - seg + 6, 250, y1 - 4], radius=6, fill=col + (255,))
        ny = bot - v * (bot - top)
        d.polygon([(262, ny), (292, ny - 14), (292, ny + 14)], fill=W)
        pct = f"{int(round(v * 100))}%"
        tw = d.textlength(pct, font=self.f[56])
        d.text(((w - tw) / 2, 572), pct, font=self.f[56], fill=W)
        if v > 0.8 and int(t * 4) % 2 == 0:
            d.rectangle([0, 300, w, 400], fill=R + (235,))
            tw = d.textlength("SUS!!", font=self.f[72])
            d.text(((w - tw) / 2, 308), "SUS!!", font=self.f[72], fill=W)
        return im

    def panel(self, i, t, st: StudioState):
        w, h = 200, 480
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        if i in (3, 5):                                      # sponsor slots (either side of the logo)
            k = (int(t / 4.5) + (0 if i == 3 else 3)) % len(SPONSORS)
            ph = (t % 4.5) / 4.5
            flip = min(1.0, ph * 10, (1 - ph) * 10)
            a, b, tag = SPONSORS[k]
            card = Image.new("RGBA", (w, h), (250, 214, 10, 255) if k % 2 == 0 else (240, 240, 236, 255))
            cd = ImageDraw.Draw(card)
            cd.rectangle([0, 0, w, 34], fill=K)
            cd.text((12, 6), "SPONSORED", font=self.fb[18], fill=Y)
            y = 70
            for word in a.split() + [b]:
                f = self.f[36] if cd.textlength(word, font=self.f[36]) < w - 20 else self.f[28]
                cd.text((12, y), word, font=f, fill=K if word != b else R)
                y += f.size * 1.08
            for j, ln in enumerate(_wrap(cd, tag, self.fb[18], w - 24)[:4]):
                cd.text((12, h - 130 + j * 26), ln, font=self.fb[18], fill=(40, 40, 44))
            cw = max(1, int(w * flip))
            im.alpha_composite(card.resize((cw, h)), ((w - cw) // 2, 0))
            return im
        # light chase: a bright bar sweeps left->right across the desk every 3 s, panels glow behind it
        ph = (t / 3.0) % 1.0
        pos = ph * 11 - 1
        g = max(0.0, 1 - abs(i - pos) / 1.3)
        base = 0.18 + 0.1 * math.sin(t * 2 + i)
        for yy in range(0, h, 8):
            ripple = 0.5 + 0.5 * math.sin(yy / 30 - t * 4 + i)
            a = int(255 * min(1, (base + g * 0.8) * (0.55 + 0.45 * ripple)))
            col = R if (st.alert and int(t * 4) % 2 == 0) else Y
            d.rectangle([10, yy, w - 10, yy + 4], fill=col + (int(a * 0.6),))
        d.rectangle([0, 0, w, h], outline=Y + (int(120 + 135 * g),), width=6)
        return im

    def center(self, t):
        """Centre desk panel: the logo, with a shine that sweeps across it."""
        w, h = 200, 480
        im = Image.new("RGBA", (w, h), NAVY + (255,))
        lg = self.logo.resize((w - 20, int(self.logo.height * (w - 20) / self.logo.width)))
        im.alpha_composite(lg, (10, (h - lg.height) // 2))
        x = int(((t / 2.5) % 1.0) * (w + 160)) - 80
        shine = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(shine).polygon([(x, 0), (x + 40, 0), (x - 40, h), (x - 80, h)], fill=(255, 255, 255, 70))
        im.alpha_composite(shine)
        ImageDraw.Draw(im).rectangle([0, 0, w - 1, h - 1], outline=Y, width=5)
        return im

    def _ticker(self, frame, t):
        w, h = self.size
        bh = 58 if w > h else 72
        y = h - bh
        if self._tick_img is None:
            f = self.fb[30]
            d0 = ImageDraw.Draw(Image.new("RGB", (1, 1)))
            tw = int(d0.textlength(self.ticker_text + "     ●     ", font=f))
            self._tick_img = Image.new("RGBA", (tw, bh), (10, 10, 14, 240))
            ImageDraw.Draw(self._tick_img).text((0, (bh - 34) // 2), self.ticker_text + "     ●     ", font=f, fill=W)
        bar = Image.new("RGBA", (w, bh), (10, 10, 14, 235))
        off = int(t * 150) % self._tick_img.width
        bar.alpha_composite(self._tick_img, (-off, 0))
        bar.alpha_composite(self._tick_img, (self._tick_img.width - off, 0))
        frame.alpha_composite(bar, (0, y))
        d = ImageDraw.Draw(frame)
        tab = "SCAM WATCH"
        tw = d.textlength(tab, font=self.f[28])
        d.polygon([(0, y), (tw + 50, y), (tw + 30, h), (0, h)], fill=Y)
        d.text((18, y + (bh - 34) // 2), tab, font=self.f[28], fill=K)
        live = "LIVE"
        lw = d.textlength(live, font=self.f[22])
        x0 = w - lw - 60
        d.rounded_rectangle([x0, y - 40, w - 20, y - 8], radius=6, fill=R)
        if int(t * 2) % 2 == 0:
            d.ellipse([x0 + 8, y - 30, x0 + 20, y - 18], fill=W)
        d.text((x0 + 26, y - 37), live, font=self.f[22], fill=W)

    def draw(self, frame: Image.Image, t: float, st: StudioState, ticker=None) -> Image.Image:
        frame = frame.convert("RGBA")
        m = self.mask
        if "screen_main" in self.s:
            self.s["screen_main"].paste(frame, self.main(t, st), m)
        if "screen_l" in self.s:
            self.s["screen_l"].paste(frame, self.left(t, st), m)
        if "screen_r" in self.s:
            self.s["screen_r"].paste(frame, self.right(t, st), m)
        for i in range(9):
            s = self.s.get(f"desk_panel{i}")
            if s:
                content = self.center(t) if i == 4 else self.panel(i, t, st)
                s.paste(frame, content, m, alpha=1.0 if i in (3, 4, 5) else 0.85)
        if self.ticker if ticker is None else ticker:
            self._ticker(frame, t)
        return frame


def _wrap(d, text, f, maxw):
    out, cur = [], ""
    for w in text.split():
        trial = (cur + " " + w).strip()
        if d.textlength(trial, font=f) <= maxw or not cur:
            cur = trial
        else:
            out.append(cur)
            cur = w
    return out + ([cur] if cur else [])
