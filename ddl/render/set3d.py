"""Composites the pre-rendered 3D studio (assets/3d, made by ddl.render3d.bake) per frame.

Each camera has a plate (set + desk), a body layer per host and a head layer for every
eye/brow/mouth pose. Per frame we stack plate -> body -> head (tilted and nodded about the
neck in 2D) and add a slow camera push-in, so the hosts talk, blink and move with the
narration at the cost of a few image pastes.
"""
from __future__ import annotations

import functools
import json
import math
import random
from pathlib import Path

from PIL import Image

from .hosts import Host

LANDSCAPE = {"two": "wide", "ava": "ava", "max": "max"}
PORTRAIT = {"two": "p_wide", "ava": "p_ava", "max": "p_max"}


def root() -> Path:
    from .. import ROOT
    return ROOT / "assets" / "3d"


def available() -> bool:
    r = root()
    return all((r / c / "manifest.json").exists() for c in (*LANDSCAPE.values(), *PORTRAIT.values()))


class _Anim:
    """Blink timing and mouth choice, shared with the 2D hosts."""
    mouth_for = Host.mouth_for
    _blink = Host._blink

    def __init__(self, key: str, seed: int):
        self.key = key
        self.rng = random.Random(f"{key}-{seed}")
        self._blinks: list[float] = []


class Camera:
    def __init__(self, name: str):
        self.dir = root() / name
        self.man = json.loads((self.dir / "manifest.json").read_text())
        self.size = tuple(self.man["size"])
        self.plate = Image.open(self.dir / "plate.jpg").convert("RGBA")
        self.bodies = {k: Image.open(self.dir / f"{k}_body.webp").convert("RGBA") for k in self.man["hosts"]}

    @functools.lru_cache(maxsize=256)
    def head(self, key: str, eyes: str, brow: int, mouth: str) -> Image.Image:
        for e, b in ((eyes, brow), (eyes, 0), ("open", brow), ("open", 0)):
            p = self.dir / f"{key}_head_{e}_{b}_{mouth}.webp"
            if p.exists():
                return Image.open(p).convert("RGBA")
        return Image.open(self.dir / f"{key}_head_open_0_rest.webp").convert("RGBA")

    @functools.lru_cache(maxsize=512)
    def posed_head(self, key, eyes, brow, mouth, angle):
        img = self.head(key, eyes, brow, mouth)
        if not angle:
            return img
        h = self.man["hosts"][key]
        px, py = h["pivot"][0] - h["head"][0], h["pivot"][1] - h["head"][1]
        return img.rotate(angle, resample=Image.BICUBIC, center=(px, py))


class Set3D:
    def __init__(self, size: tuple, seed: int = 0):
        self.size = size
        self.portrait_ish = size[1] >= size[0] * 0.85
        self.cams = PORTRAIT if self.portrait_ish else LANDSCAPE
        self._loaded: dict = {}
        self.anim = {k: _Anim(k, seed) for k in ("ava", "max")}

    def cam(self, shot: str) -> Camera:
        name = self.cams[shot]
        if name not in self._loaded:
            self._loaded[name] = Camera(name)
        return self._loaded[name]

    def frame(self, t: float, shot: str, speaker: str, lip, t_scene: float = 0.0, push: bool = True) -> Image.Image:
        """shot: 'two', 'ava' or 'max'. speaker: who is talking ('ava', 'max', 'both' or None)."""
        cam = self.cam(shot)
        img = cam.plate.copy()
        level, letter, brow = lip.at(t) if lip else (0.0, "", 0)
        for key, h in cam.man["hosts"].items():
            a = self.anim[key]
            talking = speaker in (key, "both")
            lvl = level if talking else 0.0
            eyes = a._blink(t)
            mouth = a.mouth_for(lvl, letter) if talking else "rest"
            sway = 1.2 * math.sin(t * 0.8 + (0 if key == "ava" else 2.1))
            angle = round((sway + (1.6 * lvl * math.sin(t * 6.5) if talking else 0)) * 2) / 2
            bob = round(1.5 * math.sin(t * 1.1 + (0.5 if key == "ava" else 1.7)))
            nod = round(-0.012 * cam.size[1] * lvl) if talking else 0
            img.alpha_composite(cam.bodies[key], (h["body"][0], h["body"][1] + bob))
            head = cam.posed_head(key, eyes, brow if talking else 0, mouth, angle)
            img.alpha_composite(head, (h["head"][0], h["head"][1] + bob + nod))
        if push:  # slow push-in over the shot, like a robotic studio camera
            z = 1 + 0.035 * min(1.0, t_scene / 12.0)
            w, hh = img.size
            cw, ch = w / z, hh / z
            cx, cy = w / 2, hh * 0.45
            img = img.resize(img.size, Image.BICUBIC, box=(cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2))
        if img.size != tuple(self.size):
            img = img.resize(self.size, Image.LANCZOS)
        return img

    def head_box(self, shot: str, key: str):
        """Where a host's head sits in this shot (frame pixels at self.size)."""
        cam = self.cam(shot)
        x0, y0, x1, y1 = cam.man["hosts"][key]["head"]
        sx, sy = self.size[0] / cam.size[0], self.size[1] / cam.size[1]
        return int(x0 * sx), int(y0 * sy), int(x1 * sx), int(y1 * sy)
