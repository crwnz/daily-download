"""Overlay graphics for each visual type, timed to the narration's words.

Each Overlay draws an RGBA layer for time t (seconds into the scene). Elements
appear when the narration reaches the words that introduce them, so pictures
and text land on what is being said.
"""
from __future__ import annotations

import io
import re

from PIL import Image, ImageDraw

from .style import INK, MUTED, blank, ease, fit_text, font, wrap


def _norm(w: str) -> str:
    return re.sub(r"[^a-z0-9]", "", w.lower())


def cue_time(words: list[dict], phrase: str, default: float) -> float:
    """Time at which the narration says the first meaningful word of phrase."""
    keys = [_norm(w) for w in phrase.split() if len(_norm(w)) > 3] or [_norm(w) for w in phrase.split()]
    for key in keys[:3]:
        for w in words:
            if key and _norm(w["word"]) == key:
                return w["start"]
    return default


class Overlay:
    dim = 0.55          # how much to darken the background under this overlay
    blur = False

    def __init__(self, scene: dict, size, accent, words: list[dict], duration: float, fmt: str):
        self.v, self.sc = scene["visual"], scene
        self.w, self.h = size
        self.accent, self.words, self.dur, self.fmt = accent, words, duration, fmt
        self.portrait = self.h > self.w
        self.pad = int(self.w * (0.08 if self.portrait else 0.07))
        self._cache: dict = {}
        # Shorts keep graphics in the upper part of the frame so captions below never collide.
        self.cy = int(self.h * (0.38 if self.portrait else 0.5))

    def top(self, total: int) -> int:
        return max(int(self.h * 0.08), self.cy - total // 2)

    def state(self, t: float):
        return round(min(t, self.dur) * 10) / 10 if t < 1.2 else self._steady_state(t)

    def _steady_state(self, t: float):
        return round(t * 10) / 10

    def draw(self, t: float) -> Image.Image | None:
        key = self.state(t)
        if key not in self._cache:
            if len(self._cache) > 64:
                self._cache.clear()
            self._cache[key] = self.paint(key)
        return self._cache[key]

    def paint(self, t: float) -> Image.Image | None:
        raise NotImplementedError

    def kicker(self, d: ImageDraw.ImageDraw, text: str, y: int, alpha: int = 255):
        f = font(int(self.h * (0.022 if self.portrait else 0.03)), "semibold")
        d.rectangle([self.pad, y + 6, self.pad + 10, y + f.size + 2], fill=self.accent + (alpha,))
        d.text((self.pad + 26, y), text.upper() if len(text) < 30 else text, font=f, fill=MUTED + (alpha,))


class TitleOverlay(Overlay):
    """Headline that builds word by word in time with the narration."""
    dim = 0.5

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.hw = self.v["headline"].split()
        self.times = []
        last = 0.0
        for i, w in enumerate(self.hw):
            # A headline must be fully on screen early (it's the hook), even if the words come later in the voice.
            last = max(last, min(cue_time(self.words, w, 0.2 + 0.16 * i), 0.2 + 0.16 * i))
            self.times.append(last)

    def state(self, t):
        return sum(1 for x in self.times if x <= t), min(1.0, round(t * 6) / 6)

    def paint(self, st):
        shown, _ = st
        img = blank((self.w, self.h))
        d = ImageDraw.Draw(img)
        box_w = self.w - 2 * self.pad
        f, lines, lh = fit_text(d, self.v["headline"], box_w, int(self.h * 0.45), int(self.h * (0.075 if self.portrait else 0.11)), "black")
        y = self.top(lh * len(lines))
        if self.v.get("caption"):
            self.kicker(d, self.v["caption"], y - int(lh * 0.9))
        n = 0
        for line in lines:
            x = self.pad
            for word in line.split():
                if n < shown:
                    col = self.accent if n == shown - 1 and shown < len(self.hw) else INK
                    d.text((x, y), word, font=f, fill=col + (255,))
                x += d.textlength(word + " ", font=f)
                n += 1
            y += lh
        return img


class StatOverlay(Overlay):
    """A big number that counts up, with its label and source line."""
    dim = 0.62

    def state(self, t):
        return round(min(1.0, t / 1.1) * 20) / 20

    def paint(self, p):
        img = blank((self.w, self.h))
        d = ImageDraw.Draw(img)
        raw = self.v["value"]
        m = re.match(r"^([^\d]*)([\d,]+(?:\.\d+)?)(.*)$", raw)
        if m:
            pre, num, post = m.groups()
            val = float(num.replace(",", "")) * ease(p)
            decimals = len(num.split(".")[1]) if "." in num else 0
            txt = f"{pre}{val:,.{decimals}f}{post}" if "," in num else f"{pre}{val:.{decimals}f}{post}"
        else:
            txt = raw
        f, lines, lh = fit_text(d, raw, self.w - 2 * self.pad, int(self.h * 0.3), int(self.h * (0.12 if self.portrait else 0.22)), "black")
        y = int(self.h * (0.22 if self.portrait else 0.28))
        d.text((self.pad, y), txt, font=f, fill=self.accent + (255,))
        y += lh * len(lines) + int(self.h * 0.02)
        if self.v.get("label"):
            lf, ll, llh = fit_text(d, self.v["label"], self.w - 2 * self.pad, int(self.h * 0.2), int(self.h * 0.05), "semibold")
            a = int(255 * ease((p - 0.4) / 0.6)) if p < 1 else 255
            for line in ll:
                d.text((self.pad, y), line, font=lf, fill=INK + (a,))
                y += llh
        return img


class QuoteOverlay(Overlay):
    dim = 0.7
    blur = True

    def state(self, t):
        return round(min(1.0, t / 0.8) * 10) / 10

    def paint(self, p):
        img = blank((self.w, self.h))
        d = ImageDraw.Draw(img)
        a = int(255 * ease(p))
        box_w = self.w - 2 * self.pad - int(self.w * 0.04)
        f, lines, lh = fit_text(d, f"“{self.v['quote']}”", box_w, int(self.h * 0.5), int(self.h * (0.045 if self.portrait else 0.065)), "semibold", spacing=1.25)
        total = lh * len(lines) + int(self.h * 0.08)
        y = self.top(total) + int((1 - ease(p)) * 30)
        d.rectangle([self.pad, y, self.pad + 8, y + lh * len(lines)], fill=self.accent + (a,))
        for line in lines:
            d.text((self.pad + int(self.w * 0.04), y), line, font=f, fill=INK + (a,))
            y += lh
        af = font(int(self.h * (0.022 if self.portrait else 0.03)), "regular")
        d.text((self.pad + int(self.w * 0.04), y + int(self.h * 0.03)), "— " + self.v["attribution"], font=af, fill=MUTED + (a,))
        return img


class ListOverlay(Overlay):
    """Points appear one by one as the narration reaches each of them."""
    dim = 0.62

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        items = self.v["items"]
        even = [self.dur * (0.08 + 0.8 * i / max(1, len(items))) for i in range(len(items))]
        self.times, last = [], 0.0
        for i, it in enumerate(items):
            last = max(last, cue_time(self.words, it, even[i]))
            self.times.append(last)

    def state(self, t):
        return tuple(round(min(1.0, max(0.0, (t - x) / 0.45)) * 8) / 8 for x in self.times)

    def paint(self, prog):
        img = blank((self.w, self.h))
        d = ImageDraw.Draw(img)
        items = self.v["items"]
        size = int(self.h * (0.04 if self.portrait else 0.058))
        f = font(size, "bold")
        rows = [wrap(d, it, f, self.w - 2 * self.pad - size * 2) for it in items]
        gap = int(size * 0.7)
        total = sum(len(r) * int(size * 1.15) for r in rows) + gap * (len(rows) - 1)
        y = self.top(total)
        if self.v.get("headline"):
            self.kicker(d, self.v["headline"], y - int(size * 1.6))
        for i, (lines, p) in enumerate(zip(rows, prog)):
            a = int(255 * ease(p))
            dx = int((1 - ease(p)) * 40)
            if a:
                d.text((self.pad + dx, y), f"{i + 1}", font=f, fill=self.accent + (a,))
                yy = y
                for line in lines:
                    d.text((self.pad + size * 2 + dx, yy), line, font=f, fill=INK + (a,))
                    yy += int(size * 1.15)
            y += len(lines) * int(size * 1.15) + gap
        return img


class ChartOverlay(Overlay):
    """Bar or line chart drawn with matplotlib, revealed left to right."""
    dim = 0.75
    blur = True

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.chart_img = self._render_chart()

    def _render_chart(self) -> Image.Image:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib import font_manager
        from .style import font_path
        c = self.v["chart"]
        cw, ch = self.w - 2 * self.pad, int(self.h * (0.5 if self.portrait else 0.62))
        fig = plt.figure(figsize=(cw / 100, ch / 100), dpi=100)
        fig.patch.set_alpha(0)
        ax = fig.add_axes([0.08, 0.14, 0.9, 0.8])
        ax.set_facecolor((0, 0, 0, 0))
        fp = font_manager.FontProperties(fname=font_path("semibold"), size=max(14, int(self.h * 0.018)))
        labels, values = c.get("labels", []), c.get("values", [])
        col = tuple(x / 255 for x in self.accent)
        if c.get("kind", "bar") == "line":
            ax.plot(labels, values, color=col, linewidth=5)
            ax.scatter(labels[-1:], values[-1:], color=col, s=160, zorder=3)
        else:
            bars = ax.bar(labels, values, color=[col if i == len(values) - 1 else (0.55, 0.57, 0.6) for i in range(len(values))], width=0.62)
            for b, v in zip(bars, values):
                ax.text(b.get_x() + b.get_width() / 2, b.get_height(), f"{v:,}{c.get('unit', '')}", ha="center", va="bottom",
                        color="white", fontproperties=fp)
        for s in ("top", "right", "left"):
            ax.spines[s].set_visible(False)
        ax.spines["bottom"].set_color((1, 1, 1, 0.4))
        ax.tick_params(colors="white", length=0)
        ax.set_yticks([])
        for lab in ax.get_xticklabels():
            lab.set_fontproperties(fp)
        buf = io.BytesIO()
        fig.savefig(buf, format="png", transparent=True)
        plt.close(fig)
        return Image.open(io.BytesIO(buf.getvalue())).convert("RGBA")

    def state(self, t):
        return round(min(1.0, t / 1.6) * 24) / 24

    def paint(self, p):
        img = blank((self.w, self.h))
        d = ImageDraw.Draw(img)
        y0 = int(self.h * (0.12 if not self.portrait else 0.2))
        tf, tl, tlh = fit_text(d, self.v["chart"].get("title", ""), self.w - 2 * self.pad, int(self.h * 0.14), int(self.h * 0.055), "black")
        for line in tl:
            d.text((self.pad, y0), line, font=tf, fill=INK + (255,))
            y0 += tlh
        reveal = int(self.chart_img.width * ease(p))
        if reveal > 0:
            img.alpha_composite(self.chart_img.crop((0, 0, reveal, self.chart_img.height)), (self.pad, y0 + int(self.h * 0.03)))
        if self.v["chart"].get("source"):
            sf = font(int(self.h * 0.02), "regular")
            d.text((self.pad, self.h - self.pad - sf.size), "Source: " + self.v["chart"]["source"], font=sf, fill=MUTED + (255,))
        return img


class TimelineOverlay(Overlay):
    dim = 0.65

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        ev = self.v["events"]
        even = [self.dur * (0.05 + 0.85 * i / max(1, len(ev))) for i in range(len(ev))]
        self.times, last = [], 0.0
        for i, e in enumerate(ev):
            last = max(last, cue_time(self.words, str(e.get("date", "")) + " " + str(e.get("text", "")), even[i]))
            self.times.append(last)

    def state(self, t):
        return tuple(round(min(1.0, max(0.0, (t - x) / 0.4)) * 8) / 8 for x in self.times)

    def paint(self, prog):
        img = blank((self.w, self.h))
        d = ImageDraw.Draw(img)
        ev = self.v["events"]
        n = len(ev)
        df = font(int(self.h * (0.03 if self.portrait else 0.04)), "black")
        tf = font(int(self.h * (0.024 if self.portrait else 0.03)), "semibold")
        if self.portrait:
            x = self.pad + 20
            top, bot = int(self.h * 0.12), int(self.h * 0.6)
            d.line([x, top, x, bot], fill=MUTED + (120,), width=4)
            for i, (e, p) in enumerate(zip(ev, prog)):
                y = top + (bot - top) * i // max(1, n - 1) if n > 1 else top
                a = int(255 * ease(p))
                d.ellipse([x - 14, y - 14, x + 14, y + 14], fill=(self.accent if p > 0 else MUTED) + (255 if p > 0 else 120,))
                if a:
                    d.text((x + 40, y - df.size // 2 - 8), str(e.get("date", "")), font=df, fill=self.accent + (a,))
                    for j, line in enumerate(wrap(d, str(e.get("text", "")), tf, self.w - x - 60 - self.pad)[:2]):
                        d.text((x + 40, y + df.size // 2 + j * int(tf.size * 1.2)), line, font=tf, fill=INK + (a,))
        else:
            y = int(self.h * 0.5)
            left, right = self.pad, self.w - self.pad
            d.line([left, y, right, y], fill=MUTED + (120,), width=4)
            col_w = (right - left) // max(1, n)
            for i, (e, p) in enumerate(zip(ev, prog)):
                x = left + col_w * i + col_w // 2
                a = int(255 * ease(p))
                d.ellipse([x - 14, y - 14, x + 14, y + 14], fill=(self.accent if p > 0 else MUTED) + (255 if p > 0 else 120,))
                if a:
                    dt = str(e.get("date", ""))
                    d.text((x - d.textlength(dt, font=df) / 2, y - 40 - df.size), dt, font=df, fill=self.accent + (a,))
                    for j, line in enumerate(wrap(d, str(e.get("text", "")), tf, col_w - 30)[:3]):
                        d.text((x - d.textlength(line, font=tf) / 2, y + 40 + j * int(tf.size * 1.25)), line, font=tf, fill=INK + (a,))
        return img


class CompareOverlay(Overlay):
    dim = 0.7

    def state(self, t):
        return round(min(1.0, t / 1.0) * 10) / 10, t > cue_time(self.words, str(self.v["right"].get("title", "")), self.dur * 0.45)

    def paint(self, st):
        p, right_on = st
        img = blank((self.w, self.h))
        d = ImageDraw.Draw(img)
        sides = [self.v["left"], self.v["right"]]
        hf = font(int(self.h * (0.035 if self.portrait else 0.05)), "black")
        bf = font(int(self.h * (0.028 if self.portrait else 0.04)), "semibold")
        for i, s in enumerate(sides):
            on = p if i == 0 else (1.0 if right_on else 0.0)
            a = int(255 * ease(on))
            if not a:
                continue
            if self.portrait:
                x0, y0, w = self.pad, int(self.h * (0.18 + 0.36 * i)), self.w - 2 * self.pad
            else:
                x0, y0, w = self.pad + i * (self.w - 2 * self.pad) // 2 + (30 if i else 0), int(self.h * 0.22), (self.w - 2 * self.pad) // 2 - 30
            d.rectangle([x0, y0, x0 + w, y0 + 6], fill=(self.accent if i else INK) + (a,))
            d.text((x0, y0 + 30), str(s.get("title", "")), font=hf, fill=INK + (a,))
            y = y0 + 40 + hf.size + 20
            for pt in s.get("points", [])[:4]:
                for line in wrap(d, "• " + pt, bf, w):
                    d.text((x0, y), line, font=bf, fill=INK + (a,))
                    y += int(bf.size * 1.3)
                y += 8
        return img


class StockOverlay(Overlay):
    """Footage carries the scene; an optional lower-third names what we're looking at."""
    dim = 0.18

    def state(self, t):
        return round(min(1.0, t / 0.6) * 6) / 6

    def paint(self, p):
        cap = self.v.get("caption") or self.sc.get("on_screen_text")
        if not cap:
            return None
        img = blank((self.w, self.h))
        d = ImageDraw.Draw(img)
        f = font(int(self.h * (0.026 if self.portrait else 0.036)), "bold")
        lines = wrap(d, cap, f, int(self.w * 0.7))[:2]
        lh = int(f.size * 1.2)
        y = int(self.h * (0.16 if self.portrait else 0.1))
        a = int(255 * ease(p))
        bw = max(d.textlength(l, font=f) for l in lines) + 48
        d.rectangle([self.pad, y - 16, self.pad + bw, y + lh * len(lines) + 12], fill=(10, 10, 12, int(a * 0.75)))
        d.rectangle([self.pad, y - 16, self.pad + 8, y + lh * len(lines) + 12], fill=self.accent + (a,))
        for i, l in enumerate(lines):
            d.text((self.pad + 28, y + i * lh), l, font=f, fill=INK + (a,))
        return img


class ImageOverlay(StockOverlay):
    dim = 0.15

    def paint(self, p):
        img = super().paint(p) or blank((self.w, self.h))
        if self.v.get("image_author") or self.v.get("image_license"):
            d = ImageDraw.Draw(img)
            f = font(max(16, int(self.h * 0.016)), "regular")
            credit = f"{self.v.get('image_author', '')} · {self.v.get('image_license', '')}".strip(" ·")
            d.text((self.w - self.pad - d.textlength(credit, font=f), self.h - self.pad // 2 - f.size), credit, font=f, fill=(230, 230, 230, 200))
        return img


OVERLAYS = {"title": TitleOverlay, "stat": StatOverlay, "quote": QuoteOverlay, "list": ListOverlay, "chart": ChartOverlay,
            "timeline": TimelineOverlay, "compare": CompareOverlay, "stock": StockOverlay, "image": ImageOverlay}
