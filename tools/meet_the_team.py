"""Scam or Nah episode 1: "Meet the team".

    python tools/meet_the_team.py --fmt long  --out out/meet   # 16:9, every character's intro line
    python tools/meet_the_team.py --fmt short --out out/meet   # 9:16, quick-fire one-liners

Needs the baked studio (assets/3d, incl. assets/3d/round/) and the cast voices
(voices/cast/<key>_intro.mp3 / _short.mp3, falling back to voices/design/<key>.mp3).

Long: round-desk establishing shot -> for each character a whip-pan to their solo close-up
(spotlight, lower-third name and vibe, lip-synced intro) -> the whole table again for the button.
Short: top half the speaker, bottom half their name card over the round table, captions on the seam.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ddl import align, music  # noqa: E402
from ddl.render import brand  # noqa: E402
from ddl.render.compose import write_captions  # noqa: E402
from ddl.render.hosts import Lipsync  # noqa: E402
from ddl.render.set3d import Set3D, root as studio_root  # noqa: E402
from ddl.render.style import FPS, SIZES, font  # noqa: E402

CAST = {k: v for k, v in json.loads((ROOT / "voices" / "cast.json").read_text()).items() if not k.startswith("_")}
ORDER = ["gavelini", "lockarella"] + [k for k in CAST if k not in ("gavelini", "lockarella", "phishino")] + ["phishino"]
SR = music.SR
GAP = 0.45          # breath after each line
WHIP = 0.28         # whip-pan length


def load_audio(path: Path) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    a = np.frombuffer(raw, dtype="<f4").copy()
    nz = np.nonzero(np.abs(a) > 0.01)[0]       # trim leading/trailing silence
    return a[max(0, nz[0] - 800): nz[-1] + 2400] if len(nz) else a


def voice_file(key: str, part: str) -> Path | None:
    for d, name in (("cast", f"{key}_{part}"), ("design", key)):
        for ext in ("mp3", "wav"):
            p = ROOT / "voices" / d / f"{name}.{ext}"
            if p.exists():
                return p
    return None


def spoken(text: str) -> str:
    """The words as performed (tags become cues in tools/cast_voices.py), so captions match the audio."""
    text = re.sub(r"\[laugh\]", "Heh heh.", text, flags=re.I)
    text = re.sub(r"\[gasp\]", "Oh!", text, flags=re.I)
    return re.sub(r"\s+", " ", re.sub(r"\[[^\]]+\]", "", text)).strip()


def ease(x):
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


def ken_burns(img: Image.Image, size, p: float, z0=1.0, z1=1.1, pan=(-0.04, 0.04)) -> Image.Image:
    z = z0 + (z1 - z0) * p
    w, h = img.size
    cw, ch = w / z, h / z
    cx = w / 2 + (pan[0] + (pan[1] - pan[0]) * p) * w
    cx = min(max(cx, cw / 2), w - cw / 2)
    x0, y0 = max(0.0, cx - cw / 2), max(0.0, h / 2 - ch / 2)
    box = (x0, y0, min(w, x0 + cw), min(h, y0 + ch))
    # crop to the target aspect so nothing is squashed
    bw, bh = box[2] - box[0], box[3] - box[1]
    ta = size[0] / size[1]
    if bw / bh > ta:
        nw = bh * ta
        box = (box[0] + (bw - nw) / 2, box[1], box[0] + (bw + nw) / 2, box[3])
    else:
        nh = bw / ta
        box = (box[0], box[1] + (bh - nh) / 2, box[2], box[1] + (bh + nh) / 2)
    return img.resize(size, Image.BICUBIC, box=box)


def spotlight(img: Image.Image, cx: float, strength=0.55) -> Image.Image:
    """Darken everything but a soft pool of light on the speaker."""
    w, h = img.size
    m = Image.new("L", (w // 8, h // 8), 0)
    d = ImageDraw.Draw(m)
    rx, ry = w // 8 * 0.26, h // 8 * 0.62
    c = (cx / 8, h / 8 * 0.42)
    d.ellipse((c[0] - rx, c[1] - ry, c[0] + rx, c[1] + ry), fill=255)
    m = m.filter(ImageFilter.GaussianBlur(w / 8 * 0.08)).resize((w, h), Image.BICUBIC)
    dark = Image.eval(img.convert("RGB"), lambda v: int(v * (1 - strength)))
    return Image.composite(img.convert("RGB"), dark, m)


def whip(prev: Image.Image, cur: Image.Image, p: float) -> Image.Image:
    """Fast horizontal whip-pan: both frames slide left with a motion streak."""
    w, h = cur.size
    off = int(w * ease(p))
    canvas = Image.new("RGB", (w, h))
    canvas.paste(prev, (-off, 0))
    canvas.paste(cur, (w - off, 0))
    k = 1 - abs(p - 0.5) * 2                      # streak strongest mid-whip
    if k > 0.05:
        small = canvas.resize((max(8, int(w / (1 + 30 * k))), h), Image.BILINEAR)
        canvas = small.resize((w, h), Image.BILINEAR)
    return canvas


class LowerThird:
    def __init__(self, width: int, name: str, vibe: str, idx: int, n: int, portrait: bool):
        s = 1.25 if portrait else 1.0
        fn, fv, fi = font(int(62 * s), "black"), font(int(30 * s), "semibold"), font(int(26 * s), "bold")
        pad = int(28 * s)
        d = ImageDraw.Draw(Image.new("RGB", (1, 1)))
        vibe = vibe[0].upper() + vibe[1:]
        maxw = int(width * (0.86 if portrait else 0.55))
        while d.textlength(vibe, font=fv) > maxw and len(vibe) > 10:
            vibe = vibe[: vibe.rfind(" ")] + "..."
        tag = "" if portrait else f"HOST {idx}/{n}"
        tw = int(max(d.textlength(name.upper(), font=fn) + d.textlength(tag, font=fi) + 2 * pad,
                     d.textlength(vibe, font=fv)) + 2 * pad)
        hh = int(150 * s)
        self.img = Image.new("RGBA", (tw + int(14 * s), hh), (0, 0, 0, 0))
        dd = ImageDraw.Draw(self.img)
        dd.rectangle((0, 0, int(14 * s), hh), fill=brand.YELLOW + (255,))
        dd.rectangle((int(14 * s), 0, tw + int(14 * s), hh), fill=(14, 14, 18, 235))
        dd.text((int(14 * s) + pad, int(16 * s)), name.upper(), font=fn, fill=brand.YELLOW)
        dd.text((int(14 * s) + pad, int(92 * s)), vibe, font=fv, fill=brand.WHITE)
        dd.text((tw + int(14 * s) - pad - d.textlength(tag, font=fi), int(20 * s)), tag, font=fi, fill=(150, 150, 160))

    def draw(self, frame: Image.Image, at, p: float):
        x = int(at[0] - (1 - ease(p * 3)) * (self.img.width + at[0]))
        frame.paste(self.img, (x, at[1]), self.img)


def build(fmt: str, out: Path, limit: int | None = None):
    size = SIZES[fmt]
    portrait = fmt == "short"
    part = "short" if portrait else "intro"
    keys = [k for k in ORDER if voice_file(k, part)]
    if limit:
        keys = keys[:limit]
    if not keys:
        raise SystemExit("no cast voices found in voices/cast or voices/design")
    rnd = studio_root() / "round"
    round_a = Image.open(rnd / ("round_tall.jpg" if portrait else "round_wide.jpg")).convert("RGB")
    round_b = Image.open(rnd / ("round_tall.jpg" if portrait else "round_low.jpg")).convert("RGB")
    top = (1080, 960)
    studio = Set3D(top if portrait else size, seed=7)

    # timeline: intro card, one segment per character, outro
    intro_len, outro_len = (2.4, 2.6) if portrait else (5.0, 6.0)
    segs, narr, words, t = [], [], [], intro_len
    for k in keys:
        a = load_audio(voice_file(k, part))
        dur = len(a) / SR
        w = align.estimate(spoken(CAST[k][part]), dur)
        lip = Lipsync(a, SR, w, FPS)
        segs.append({"key": k, "start": t, "end": t + dur + GAP, "lip": lip})
        narr.append((t, a))
        words += [{**x, "start": x["start"] + t, "end": x["end"] + t} for x in w]
        t += dur + GAP
    total = t + outro_len
    n = int(total * FPS)

    work = Path(tempfile.mkdtemp(prefix="meet_"))
    vo = np.zeros(int((total + 1) * SR), dtype="float32")
    for at, a in narr:
        i = int(at * SR)
        vo[i:i + len(a)] += a
    music.write_wav(work / "vo.wav", vo[: int(total * SR)])
    cuts = [s["start"] for s in segs] + [segs[-1]["end"]]
    bed, sfx = music.build_tracks(work, total, seed=11, cuts=cuts, button_at=total - 1.8)
    fx = np.zeros(int((total + 2) * SR))
    g = music.gavel(2, seed=1)
    fx[int(0.35 * SR): int(0.35 * SR) + len(g)] += 0.8 * g
    g3 = music.gavel(3, seed=2)
    i0 = int((total - outro_len + 0.6) * SR)
    fx[i0: i0 + len(g3)] += 0.8 * g3
    base = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", str(sfx), "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"],
                                        capture_output=True, check=True).stdout, dtype="<f4")
    fx[: len(base)] += base[: len(fx)]
    music.write_wav(work / "fx.wav", fx[: int(total * SR)])
    ass = work / "captions.ass"
    write_captions(words, ass, fmt, brand.YELLOW)

    logo = brand.logo(int(size[0] * (0.8 if portrait else 0.5)))
    title_f = font(int(size[0] * (0.11 if portrait else 0.075)), "black")
    thirds = {s["key"]: LowerThird(size[0], CAST[s["key"]]["name"], CAST[s["key"]]["vibe"], i + 1, len(segs), portrait)
              for i, s in enumerate(segs)}
    silent = work / "video.mp4"
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{size[0]}x{size[1]}",
                            "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
                            "-pix_fmt", "yuv420p", str(silent)], stdin=subprocess.PIPE)
    prev = whip_src = None
    starts = [intro_len] + [s['end'] for s in segs]

    def solo_frame(seg, tt):
        local = tt - seg["start"]
        speaking = local < seg["end"] - seg["start"] - GAP * 0.5
        mood = {seg["key"]: "half"} if seg["key"] in ("phishino",) else None
        img = studio.frame(local, seg["key"], seg["key"] if speaking else None, seg["lip"], t_scene=local, mood=mood).convert("RGB")
        x0, _, x1, _ = studio.head_box(seg["key"], seg["key"])
        img = spotlight(img, (x0 + x1) / 2)
        if portrait:
            canvas = Image.new("RGB", size)
            canvas.paste(img, (0, 0))
            bottom = ken_burns(round_b, (size[0], size[1] - top[1]), min(1, local / 3), 1.15, 1.25, (-0.1, 0.1))
            bottom = Image.eval(bottom, lambda v: int(v * 0.55))
            canvas.paste(bottom, (0, top[1]))
            thirds[seg["key"]].draw(canvas, (40, top[1] + 220), local)
            return canvas
        thirds[seg["key"]].draw(img, (70, size[1] - 330), local)
        return img

    for f in range(n):
        tt = f / FPS
        seg = next((s for s in segs if s["start"] <= tt < s["end"]), None)
        if tt < intro_len:
            frame = ken_burns(round_a, size, tt / intro_len, 1.0, 1.08)
            d = ImageDraw.Draw(frame)
            p = ease((tt - 0.3) / 0.5)
            if p > 0:
                frame.paste(logo, ((size[0] - logo.width) // 2, int(size[1] * 0.12 - (1 - p) * 60)), logo)
                txt = "MEET THE TEAM"
                tw = d.textlength(txt, font=title_f)
                d.text(((size[0] - tw) / 2 + 6, size[1] * 0.12 + logo.height + 26), txt, font=title_f, fill=(0, 0, 0))
                d.text(((size[0] - tw) / 2, size[1] * 0.12 + logo.height + 20), txt, font=title_f, fill=brand.YELLOW)
        elif seg is not None:
            frame = solo_frame(seg, tt)
        else:                                        # outro: the whole table, then the button
            local = tt - segs[-1]["end"]
            frame = ken_burns(round_b, size, local / outro_len, 1.05, 1.0, (0.06, -0.06))
            d = ImageDraw.Draw(frame)
            p = ease((local - 0.5) / 0.6)
            if p > 0:
                lines = [f"{len(segs)} HOSTS.", "ONE QUESTION:"]
                y = size[1] * (0.2 if portrait else 0.16)
                for ln in lines:
                    tw = d.textlength(ln, font=title_f)
                    d.text(((size[0] - tw) / 2 + 5, y + 5), ln, font=title_f, fill=(0, 0, 0))
                    d.text(((size[0] - tw) / 2, y), ln, font=title_f, fill=brand.WHITE)
                    y += title_f.size * 1.15
                frame.paste(logo, ((size[0] - logo.width) // 2, int(y + 20)), logo)
        # whip-pan into each new shot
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
    final = out / f"meet-the-team_{fmt}.mp4"
    af = ("[2:a]aformat=sample_rates=48000:channel_layouts=stereo,volume=0.18[m];"
          "[1:a]aformat=sample_rates=48000:channel_layouts=stereo,asplit=2[vo][sc];"
          "[m][sc]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[duck];"
          "[3:a]aformat=sample_rates=48000:channel_layouts=stereo,volume=0.9[fx];"
          "[vo][duck][fx]amix=inputs=3:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[a]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(silent), "-i", str(work / "vo.wav"), "-stream_loop", "-1",
                    "-i", str(bed), "-i", str(work / "fx.wav"), "-filter_complex", f"[0:v]ass={ass}[v];{af}",
                    "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest", str(final)], check=True)
    chapters = ["0:00 Meet the team"] + [f"{int(s['start'] // 60)}:{int(s['start'] % 60):02d} {CAST[s['key']]['name']}" for s in segs]
    (out / f"meet-the-team_{fmt}_chapters.txt").write_text("\n".join(chapters) + "\n")
    print(final, f"{total:.1f}s", flush=True)
    return final


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--fmt", choices=["long", "short"], default="long")
    ap.add_argument("--out", default="out/meet")
    ap.add_argument("--limit", type=int, default=None, help="only the first N characters (for quick tests)")
    a = ap.parse_args()
    build(a.fmt, Path(a.out), a.limit)
