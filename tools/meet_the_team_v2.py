"""Scam or Nah: "Meet the team" v2 (the final 13, AI cartoon models in the v2 newsroom).

    python tools/meet_the_team_v2.py --fmt long  --out out/meet_v2
    python tools/meet_the_team_v2.py --fmt short --out out/meet_v2

Needs assets/3d/v2 from `python -m ddl.render3d.glbcast` (plates, per-character layers with face
landmarks, group shot) and voices/v2/cast/<key>_{intro,short}.mp3 from tools/cast_voices.py (CAST_V2=1).
Faces are animated as overlays: a dark mouth opening sized by the voice level, skin-coloured blinks,
and a squash-and-bounce on the voice. Music comes from the mood-matched YouTube Audio Library picker.
"""
from __future__ import annotations

import argparse
import json
import random
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from ddl import align, music, music_library  # noqa: E402
from ddl.render import brand  # noqa: E402
from ddl.render.compose import write_captions  # noqa: E402
from ddl.render.studio_fx import StudioFX, StudioState  # noqa: E402
from ddl.render.style import FPS, SIZES, font  # noqa: E402
from meet_the_team import LowerThird, ease, ken_burns, load_audio, spotlight, whip  # noqa: E402

CAST = {k: v for k, v in json.loads((ROOT / "voices" / "cast_v2.json").read_text()).items() if not k.startswith("_")}
ORDER = ["velvetto", "gavelini", "tonno", "perla", "flamingotti", "phishino", "vaultazzo", "firewallo",
         "bitcoino", "bananino", "unicornio", "patatino", "kettlebello"]
VIBE = {"tonno": "mob", "phishino": "sneaky", "patatino": "sneaky"}
# how sus the studio thinks each host is (the meter climbs and the alert fires for the ex-scammer)
SUS = {"phishino": 0.97, "bitcoino": 0.78, "patatino": 0.62, "unicornio": 0.45, "bananino": 0.38, "tonno": 0.5,
       "velvetto": 0.25, "gavelini": 0.05, "vaultazzo": 0.08, "firewallo": 0.06, "perla": 0.3, "flamingotti": 0.12,
       "kettlebello": 0.1}
ART = ROOT / "assets" / "3d" / "v2"
SR = music.SR
GAP = 0.4
WHIP = 0.26


def spoken(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"\[[^\]]+\]", "", text)).strip()


def levels(a: np.ndarray) -> np.ndarray:
    """Per-frame voice level 0..1 (attack fast, release a little slower)."""
    hop = SR // FPS
    n = len(a) // hop + 1
    rms = np.array([np.sqrt(np.mean(a[i * hop:(i + 1) * hop] ** 2)) if i * hop < len(a) else 0 for i in range(n)])
    ref = np.percentile(rms[rms > 1e-4], 90) if (rms > 1e-4).any() else 1
    lv = np.clip(rms / (ref + 1e-9), 0, 1.2)
    lv[lv < 0.12] = 0
    out = np.zeros_like(lv)
    for i in range(n):
        prev = out[i - 1] if i else 0
        out[i] = lv[i] if lv[i] > prev else prev * 0.55 + lv[i] * 0.45
    return out


class Actor:
    def __init__(self, cam: str, key: str, seed: int):
        info = json.loads((ART / cam / f"{key}.json").read_text())
        self.img = Image.open(ART / cam / f"{key}.webp").convert("RGBA")
        self.x0, self.y0 = info["box"][0], info["box"][1]
        self.eyes = [(x - self.x0, y - self.y0, r) for x, y, r in info["eyes"]] if info["eyes"] else []
        m = info["mouth"]
        self.mouth = (m[0] - self.x0, m[1] - self.y0, m[2]) if m else None
        self.skin = [self._ring_colour(x, y, r) for x, y, r in self.eyes]
        rng = random.Random(seed)
        self.blinks, t = [], rng.uniform(0.8, 2.0)
        while t < 60:
            self.blinks.append(t)
            t += rng.uniform(2.2, 4.8)

    def _ring_colour(self, x, y, r):
        px = self.img.load()
        cols = []
        for k in range(24):
            a = 2 * np.pi * k / 24
            for f in (1.35, 1.6):
                u, v = int(x + np.cos(a) * r * f), int(y + np.sin(a) * r * f)
                if 0 <= u < self.img.width and 0 <= v < self.img.height and px[u, v][3] > 200:
                    cols.append(px[u, v][:3])
        return tuple(int(c) for c in np.median(np.array(cols), axis=0)) if cols else (200, 170, 150)

    def frame(self, t: float, level: float):
        im = self.img.copy()
        d = ImageDraw.Draw(im)
        blink = next((1 - abs(t - b) / 0.09 for b in self.blinks if abs(t - b) < 0.09), 0)
        for (x, y, r), skin in zip(self.eyes, self.skin):
            if blink > 0.05:
                rr = r * 1.18
                top = y - rr
                bot = y - rr + 2 * rr * min(1, blink * 1.4)
                mask = Image.new("L", im.size, 0)
                md = ImageDraw.Draw(mask)
                md.ellipse([x - rr, y - rr, x + rr, y + rr], fill=255)
                md.rectangle([0, bot, im.width, im.height], fill=0)
                im.paste(Image.new("RGBA", im.size, skin + (255,)), (0, 0), mask)
                d = ImageDraw.Draw(im)
                d.arc([x - rr, bot - rr * 0.35, x + rr, bot + rr * 0.35], 0, 180, fill=(40, 25, 25), width=max(2, int(r * 0.18)))
        if self.mouth and level > 0.05:
            x, y, w = self.mouth
            y += w * 0.08
            ow, oh = w * (0.55 + 0.25 * level), w * 0.62 * min(level, 1.0)
            d.ellipse([x - ow / 2, y - oh * 0.35, x + ow / 2, y + oh * 0.65], fill=(58, 14, 22))
            if oh > w * 0.2:
                d.chord([x - ow * 0.32, y + oh * 0.15, x + ow * 0.32, y + oh * 0.62], 180, 360, fill=(214, 92, 104))
                d.chord([x - ow * 0.4, y - oh * 0.35, x + ow * 0.4, y - oh * 0.05], 0, 180, fill=(246, 244, 238))
        # squash and bounce, anchored at the bottom of the layer
        sy, sx = 1 + 0.045 * level, 1 - 0.02 * level
        if level > 0.01:
            im = im.resize((int(im.width * sx), int(im.height * sy)), Image.BILINEAR)
        dx = (self.img.width - im.width) // 2
        dy = self.img.height - im.height - int(10 * level)
        return im, (self.x0 + dx, self.y0 + dy)


def build(fmt: str, out: Path, limit: int | None = None):
    size = SIZES[fmt]
    portrait = fmt == "short"
    cam = "p_solo" if portrait else "solo"
    part = "short" if portrait else "intro"
    keys = ORDER[:limit] if limit else ORDER
    plate = Image.open(ART / cam / "plate.jpg").convert("RGB").resize(size)
    gdir = ART / ("p_group" if portrait else "group")
    group = Image.open(gdir / "group.jpg").convert("RGB").resize(size)
    fx_solo = StudioFX(ART / cam, size)
    fx_group = StudioFX(gdir, size, cast_mask=Image.open(gdir / "cast.webp"), seed=1)

    intro_len, outro_len = (2.6, 3.0) if portrait else (4.6, 5.5)
    segs, narr, words, t = [], [], [], intro_len
    for i, k in enumerate(keys):
        a = load_audio(ROOT / "voices" / "v2" / "cast" / f"{k}_{part}.mp3")
        dur = len(a) / SR
        w = align.estimate(spoken(CAST[k][part]), dur)
        segs.append({"key": k, "start": t, "end": t + dur + GAP, "lv": levels(a), "actor": Actor(cam, k, i)})
        narr.append((t, a))
        words += [{**x, "start": x["start"] + t, "end": x["end"] + t, "scene": i} for x in w]
        t += dur + GAP
    total = t + outro_len
    n = int(total * FPS)

    work = Path(tempfile.mkdtemp(prefix="meet2_"))
    vo = np.zeros(int((total + 1) * SR), dtype="float32")
    for at, a in narr:
        vo[int(at * SR): int(at * SR) + len(a)] += a
    music.write_wav(work / "vo.wav", vo[: int(total * SR)])
    sections = [("theme", intro_len)] + [(VIBE.get(s["key"], "comedy"), s["end"] - s["start"]) for s in segs] + [("theme", outro_len)]
    bed, plan = music_library.bed_for_sections(sections, seed=5)
    bed = bed[: int(total * SR)] / (np.abs(bed).max() + 1e-9) * 0.9
    music.write_wav(work / "bed.wav", bed)
    fx = np.zeros(int((total + 2) * SR))
    comp = music.Composer(3)
    for s in segs:
        wsh = comp.whoosh()
        i = max(0, int((s["start"] - 0.12) * SR))
        fx[i:i + len(wsh)] += 0.35 * wsh
    g = music.gavel(2, seed=1)
    fx[int(0.3 * SR): int(0.3 * SR) + len(g)] += 0.8 * g
    g3 = music.gavel(3, seed=2)
    i0 = int((total - outro_len + 0.6) * SR)
    fx[i0: i0 + len(g3)] += 0.8 * g3
    music.write_wav(work / "fx.wav", fx[: int(total * SR)])
    ass = work / "captions.ass"
    write_captions(words, ass, fmt, brand.YELLOW)
    if not portrait:      # lift captions above the ticker
        ass.write_text(ass.read_text().replace(",330,330,64,1", ",330,330,96,1"))
    else:                 # Shorts: sit on the desk top, under the host's face, above the name card
        ass.write_text(ass.read_text().replace(f"\\pos({size[0] // 2},{size[1] // 2})", f"\\pos({size[0] // 2},1265)"))

    logo = brand.logo(int(size[0] * (0.8 if portrait else 0.48)))
    title_f = font(int(size[0] * (0.11 if portrait else 0.072)), "black")
    thirds = {s["key"]: LowerThird(size[0], CAST[s["key"]]["name"], CAST[s["key"]]["role"], i + 1, len(segs), portrait)
              for i, s in enumerate(segs)}
    silent = work / "video.mp4"
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{size[0]}x{size[1]}",
                            "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
                            "-pix_fmt", "yuv420p", str(silent)], stdin=subprocess.PIPE)
    starts = [intro_len] + [s["end"] for s in segs]
    prev = whip_src = None

    def solo(seg, tt):
        local = tt - seg["start"]
        fi = int(local * FPS)
        lv = float(seg["lv"][fi]) if fi < len(seg["lv"]) else 0.0
        sus = SUS.get(seg["key"], 0.2) if local > 0.8 else 0.15
        st = StudioState(sus=sus, alert=sus > 0.9, mode="breaking" if sus > 0.9 and local > 1.2 else "name",
                         name=CAST[seg["key"]]["name"], role=CAST[seg["key"]]["role"])
        frame = fx_solo.draw(plate.copy(), tt, st)
        layer, pos = seg["actor"].frame(local, lv)
        frame.alpha_composite(layer, pos)
        frame = spotlight(frame, pos[0] + layer.width / 2, 0.35)
        if portrait:
            thirds[seg["key"]].draw(frame, (40, int(size[1] * 0.70)), local)
        else:
            thirds[seg["key"]].draw(frame, (70, size[1] - 300), local)
        return frame

    def title(frame, lines, y):
        d = ImageDraw.Draw(frame)
        for ln in lines:
            tw = d.textlength(ln, font=title_f)
            d.text(((size[0] - tw) / 2 + 5, y + 5), ln, font=title_f, fill=(0, 0, 0))
            d.text(((size[0] - tw) / 2, y), ln, font=title_f, fill=brand.YELLOW)
            y += title_f.size * 1.15
        return y

    for f in range(n):
        tt = f / FPS
        seg = next((s for s in segs if s["start"] <= tt < s["end"]), None)
        if tt < intro_len:
            frame = ken_burns(fx_group.draw(group.copy(), tt, StudioState(sus=0.15), ticker=False).convert("RGB"),
                              size, tt / intro_len, 1.12, 1.0)
            p = ease((tt - 0.3) / 0.5)
            if p > 0:
                frame.paste(logo, ((size[0] - logo.width) // 2, int(size[1] * 0.08 - (1 - p) * 60)), logo)
                title(frame, ["MEET THE TEAM"], size[1] * 0.08 + logo.height + 16)
        elif seg is not None:
            frame = solo(seg, tt)
        else:
            local = tt - segs[-1]["end"]
            g = fx_group.draw(group.copy(), tt, StudioState(sus=min(1, local / outro_len * 1.3), alert=local > 2.5,
                                                             mode="breaking" if local > 2.5 else "logo"), ticker=False)
            frame = ken_burns(g.convert("RGB"), size, local / outro_len, 1.0, 1.06, (0.03, -0.03))
            if ease((local - 0.4) / 0.6) > 0:
                y = title(frame, [f"{len(segs)} HOSTS.", "ONE QUESTION:"], size[1] * (0.12 if portrait else 0.08))
                frame.paste(logo, ((size[0] - logo.width) // 2, int(y + 16)), logo)
        if any(st <= tt < st + WHIP for st in starts):
            if whip_src is None:
                whip_src = prev
            if whip_src is not None:
                st = max(x for x in starts if x <= tt)
                frame = whip(whip_src, frame.convert("RGB"), (tt - st) / WHIP)
        else:
            whip_src = None
        frame = frame.convert("RGB")
        enc.stdin.write(frame.tobytes())
        prev = frame
    enc.stdin.close()
    enc.wait()

    out.mkdir(parents=True, exist_ok=True)
    final = out / f"meet-the-team-v2_{fmt}.mp4"
    af = ("[2:a]aformat=sample_rates=48000:channel_layouts=stereo,volume=0.32[m];"
          "[1:a]aformat=sample_rates=48000:channel_layouts=stereo,asplit=2[vo][sc];"
          "[m][sc]sidechaincompress=threshold=0.03:ratio=8:attack=15:release=350[duck];"
          "[3:a]aformat=sample_rates=48000:channel_layouts=stereo,volume=0.9[fx];"
          "[vo][duck][fx]amix=inputs=3:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[a]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(silent), "-i", str(work / "vo.wav"), "-i", str(work / "bed.wav"),
                    "-i", str(work / "fx.wav"), "-filter_complex", f"[0:v]ass={ass}[v];{af}",
                    "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(final)], check=True)
    chapters = ["0:00 Meet the team"] + [f"{int(s['start'] // 60)}:{int(s['start'] % 60):02d} {CAST[s['key']]['name']}" for s in segs]
    (out / f"meet-the-team-v2_{fmt}_chapters.txt").write_text("\n".join(chapters) + "\n")
    credits = sorted({f"{p['title']} by {p['artist'].replace('_', '/')}" for p in plan})
    (out / f"meet-the-team-v2_{fmt}_music.txt").write_text(
        "Music from the YouTube Audio Library (no attribution required):\n" + "\n".join(credits) + "\n")
    print(final, f"{total:.1f}s", flush=True)
    return final


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--fmt", choices=["long", "short"], default="long")
    ap.add_argument("--out", default="out/meet_v2")
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args()
    build(a.fmt, Path(a.out), a.limit)
