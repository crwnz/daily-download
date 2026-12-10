"""Composites the pre-rendered 3D studio (assets/3d, made by ddl.render3d.bake) per frame.

Every camera has a plate (set + desk) and, per character and seat, a body layer plus a head
layer for every eye/mouth pose. Per frame we stack plate -> bodies -> heads (tilted and nodded
about the neck in 2D) and add a slow camera push-in, so the hosts talk, blink and move with the
narration at the cost of a few image pastes.

Any two characters can share the desk: the left host sits in seat L, the co-host in seat R.
Solo shots use seat C. Shots are 'two' or a character key (that character's solo close-up).
"""
from __future__ import annotations

import functools
import json
import math
import random
from pathlib import Path

from PIL import Image

from .hosts import Host

LANDSCAPE = {"two": "wide", "solo": "solo"}
PORTRAIT = {"two": "p_wide", "solo": "p_solo"}
EYES = ("open", "half", "closed")


def root() -> Path:
    from .. import ROOT
    return ROOT / "assets" / "3d"


def has(key: str, portrait: bool = False) -> bool:
    """True when this character's layers are baked for every camera of that orientation."""
    cams = PORTRAIT if portrait else LANDSCAPE
    r = root()
    need = [(cams["two"], s) for s in ("L", "R")] + [(cams["solo"], "C")]
    return all((r / c / "plate.jpg").exists() and (r / c / f"{key}@{s}.json").exists() for c, s in need)


def available(pair=("lockarella", "gavelini")) -> bool:
    return all(has(k, p) for k in pair for p in (False, True))


class _Anim:
    """Blink timing and mouth choice, shared with the 2D hosts."""
    mouth_for = Host.mouth_for
    _blink = Host._blink

    def __init__(self, key: str, seed: int):
        self.key = key
        self.rng = random.Random(f"{key}-{seed}")
        self._blinks: list[float] = []
        self.phase = (sum(map(ord, key)) % 17) / 17 * 2 * math.pi


class Camera:
    def __init__(self, name: str):
        self.name = name
        self.dir = root() / name
        self.plate = Image.open(self.dir / "plate.jpg").convert("RGBA")
        self.size = self.plate.size

    @functools.lru_cache(maxsize=64)
    def layout(self, key: str, seat: str) -> dict:
        return json.loads((self.dir / f"{key}@{seat}.json").read_text())

    @functools.lru_cache(maxsize=64)
    def body(self, key: str, seat: str) -> Image.Image:
        return Image.open(self.dir / f"{key}@{seat}_body.webp").convert("RGBA")

    @functools.lru_cache(maxsize=512)
    def head(self, key: str, seat: str, eyes: str, mouth: str) -> Image.Image:
        for e, m in ((eyes, mouth), ("open", mouth), (eyes, "rest"), ("open", "rest")):
            p = self.dir / f"{key}@{seat}_head_{e}_{m}.webp"
            if p.exists():
                return Image.open(p).convert("RGBA")
        raise FileNotFoundError(f"no head layers for {key}@{seat} in {self.dir}")

    @functools.lru_cache(maxsize=1024)
    def posed_head(self, key, seat, eyes, mouth, angle):
        img = self.head(key, seat, eyes, mouth)
        if not angle:
            return img
        lay = self.layout(key, seat)
        px, py = lay["pivot"][0] - lay["head"][0], lay["pivot"][1] - lay["head"][1]
        return img.rotate(angle, resample=Image.BICUBIC, center=(px, py))


class Set3D:
    def __init__(self, size: tuple, seed: int = 0, pair: tuple = ("lockarella", "gavelini")):
        """pair: (host in seat L, co-host in seat R). Solo shots can use any baked character."""
        self.size = tuple(size)
        self.portrait_ish = size[1] >= size[0] * 0.85
        self.cams = PORTRAIT if self.portrait_ish else LANDSCAPE
        self.pair = tuple(pair)
        self.seed = seed
        self._loaded: dict = {}
        self.anim: dict[str, _Anim] = {}

    def _a(self, key: str) -> _Anim:
        if key not in self.anim:
            self.anim[key] = _Anim(key, self.seed)
        return self.anim[key]

    def cam(self, shot: str) -> Camera:
        name = self.cams["two" if shot == "two" else "solo"]
        if name not in self._loaded:
            self._loaded[name] = Camera(name)
        return self._loaded[name]

    def seats(self, shot: str) -> list[tuple[str, str]]:
        if shot == "two":
            return [(self.pair[0], "L"), (self.pair[1], "R")]
        return [(shot, "C")]

    def frame(self, t: float, shot: str, speaker, lip, t_scene: float = 0.0, push: bool = True,
              mood: dict | None = None) -> Image.Image:
        """shot: 'two' or a character key. speaker: a character key, 'both' or None.
        mood: optional {key: 'half'} to hold someone's eyes in a squint (the SUS look)."""
        cam = self.cam(shot)
        img = cam.plate.copy()
        level, letter, _brow = lip.at(t) if lip else (0.0, "", 0)
        for key, seat in self.seats(shot):
            a = self._a(key)
            lay = cam.layout(key, seat)
            talking = speaker in (key, "both")
            lvl = level if talking else 0.0
            eyes = a._blink(t)
            if mood and mood.get(key) and eyes == "open":
                eyes = mood[key]
            mouth = a.mouth_for(lvl, letter) if talking else "rest"
            sway = 1.2 * math.sin(t * 0.8 + a.phase)
            angle = round((sway + (1.6 * lvl * math.sin(t * 6.5) if talking else 0)) * 2) / 2
            bob = round(1.5 * math.sin(t * 1.1 + a.phase))
            nod = round(-0.012 * cam.size[1] * lvl) if talking else 0
            img.alpha_composite(cam.body(key, seat), (lay["body"][0], lay["body"][1] + bob))
            head = cam.posed_head(key, seat, eyes, mouth, angle)
            img.alpha_composite(head, (lay["head"][0], lay["head"][1] + bob + nod))
        if push:  # slow push-in over the shot, like a robotic studio camera
            z = 1 + 0.035 * min(1.0, t_scene / 12.0)
            w, hh = img.size
            cw, ch = w / z, hh / z
            cx, cy = w / 2, min(max(hh * 0.45, ch / 2), hh - ch / 2)
            img = img.resize(img.size, Image.BICUBIC, box=(cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2))
        if img.size != self.size:
            img = img.resize(self.size, Image.LANCZOS)
        return img

    def head_box(self, shot: str, key: str):
        """Where a character's head sits in this shot (frame pixels at self.size)."""
        cam = self.cam(shot)
        seat = dict(self.seats(shot)).get(key, "C")
        x0, y0, x1, y1 = cam.layout(key, seat)["head"]
        sx, sy = self.size[0] / cam.size[0], self.size[1] / cam.size[1]
        return int(x0 * sx), int(y0 * sy), int(x1 * sx), int(y1 * sy)
