"""Turn a validated story pack into finished videos (long 16:9 and/or Short 9:16).

Steps per format: voice each scene -> time every word -> fetch licensed visuals ->
draw frames (background + word-timed overlay) into one encoder -> mux narration,
music bed and word-highlight captions -> loudness normalize -> thumbnail -> manifest.
"""
from __future__ import annotations

import json
import logging
import math
import random
import shutil
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

from .. import align, assets, voice
from .backgrounds import FieldBG, StillBG, VideoBG, darken
from .scenes import OVERLAYS
from .style import ACCENTS, FPS, SIZES

log = logging.getLogger(__name__)
GAP = 0.25           # silence between scenes, seconds
XFADE = 8            # crossfade frames between scenes


def _ass_color(rgb, alpha=0):
    r, g, b = rgb
    return f"&H{alpha:02X}{b:02X}{g:02X}{r:02X}"


def write_captions(words: list[dict], path: Path, fmt: str, accent) -> None:
    """Word-highlight captions in ASS format: each word lights up as it is spoken."""
    w, h = SIZES[fmt]
    short = fmt == "short"
    size = 84 if short else 58
    margin_v = int(h * 0.17) if short else 70
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Inter,{size},{_ass_color(accent)},{_ass_color((255, 255, 255))},{_ass_color((0, 0, 0))},{_ass_color((0, 0, 0), 0x80)},-1,0,0,0,100,100,0,0,1,{6 if short else 4},0,2,80,80,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    def ts(s):
        s = max(0.0, s)
        return f"{int(s // 3600)}:{int(s % 3600 // 60):02d}:{s % 60:05.2f}"

    per = 3 if short else 5
    lines = []
    for i in range(0, len(words), per):
        chunk = words[i:i + per]
        start, end = chunk[0]["start"], chunk[-1]["end"] + 0.15
        parts, t = [], start
        for wd in chunk:
            pre = max(0, int(round((wd["start"] - t) * 100)))
            dur = max(1, int(round((wd["end"] - wd["start"]) * 100)))
            txt = wd["word"].replace("{", "(").replace("}", ")")
            if short:
                txt = txt.upper()
            parts.append((f"{{\\k{pre}}}" if pre else "") + f"{{\\k{dur}}}{txt} ")
            t = wd["end"]
        lines.append(f"Dialogue: 0,{ts(start)},{ts(end)},Cap,,0,0,0,,{''.join(parts).strip()}")
    path.write_text(head + "\n".join(lines) + "\n")


def _background(asset: assets.Asset, size, accent, seed):
    if asset.kind == "video":
        return VideoBG(asset.local_path, size)
    if asset.kind == "image":
        return StillBG(asset.local_path, size, seed)
    return FieldBG(size, accent, seed)


def render_format(pack: dict, fmt: str, work: Path, out_dir: Path, *, pillar=None, tts_backend=None,
                  music: Path | None = None) -> dict:
    spec = pack["formats"][fmt]
    size = SIZES[fmt]
    accent = ACCENTS.get(pillar, ACCENTS[None])
    rnd_seed = abs(hash(pack["id"])) % 10_000
    work.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    pron = pack.get("pronunciations", {})

    # 1. Voice, per scene (cached, so re-takes only regenerate changed lines)
    wavs = [voice.synthesize(sc["narration"], work / "voice", backend=tts_backend, pronunciations=pron) for sc in spec["scenes"]]
    narration = work / f"{fmt}_narration.wav"
    spans = voice.concat(wavs, narration, gap=GAP)

    # 2. Word timings, shifted to the video timeline
    timeline_words, scene_words = [], []
    for sc, wav, (s0, s1) in zip(spec["scenes"], wavs, spans):
        local = align.word_timings(wav, sc["narration"], s1 - s0)
        scene_words.append(local)
        timeline_words += [{**w, "start": w["start"] + s0, "end": w["end"] + s0} for w in local]

    # 3. Licensed visuals
    used: set[str] = set()
    scene_assets = [assets.for_scene(sc["visual"], fmt, work / "assets", used) for sc in spec["scenes"]]

    # 4. Frames -> one encoder
    silent = work / f"{fmt}_video.mp4"
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{size[0]}x{size[1]}",
                            "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
                            "-pix_fmt", "yuv420p", str(silent)], stdin=subprocess.PIPE)
    prev_last = None
    scene_log = []
    total_frames = 0
    try:
        for idx, (sc, asset, words, (s0, s1)) in enumerate(zip(spec["scenes"], scene_assets, scene_words, spans)):
            dur = (s1 - s0) + GAP
            n = max(1, round((s0 + dur) * FPS) - total_frames)   # frame-accurate against the audio clock
            ov = OVERLAYS[sc["visual"]["type"]](sc, size, accent, words, dur, fmt)
            bg = _background(asset, size, accent, rnd_seed + idx)
            last = None
            try:
                for i in range(n):
                    frame = bg.frame(i, n)
                    if asset.kind != "generated":
                        frame = darken(frame, ov.dim, blur=ov.blur)
                    layer = ov.draw(i / FPS)
                    if layer is not None:
                        base = Image.fromarray(frame).convert("RGBA")
                        base.alpha_composite(layer)
                        frame = np.asarray(base.convert("RGB"))
                    if prev_last is not None and i < XFADE:
                        a = (i + 1) / (XFADE + 1)
                        frame = (frame.astype("float32") * a + prev_last.astype("float32") * (1 - a)).astype("uint8")
                    enc.stdin.write(np.ascontiguousarray(frame).tobytes())
                    last = frame
            finally:
                bg.close()
            prev_last = last
            total_frames += n
            scene_log.append({"id": sc["id"], "type": sc["visual"]["type"], "start": round(s0, 2), "end": round(s0 + dur, 2),
                              "asset": asset.as_dict(), "chapter": sc.get("chapter")})
    finally:
        enc.stdin.close()
        enc.wait()
    if enc.returncode != 0:
        raise RuntimeError("video encode failed")

    # 5. Captions + audio mix + loudness
    ass = work / f"{fmt}.ass"
    write_captions(timeline_words, ass, fmt, accent)
    final = out_dir / f"{pack['id']}_{fmt}.mp4"
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(silent), "-i", str(narration)]
    if music and music.exists():
        cmd += ["-stream_loop", "-1", "-i", str(music)]
        af = ("[2:a]volume=0.22,aformat=sample_rates=48000:channel_layouts=stereo[m];"
              "[1:a]aformat=sample_rates=48000:channel_layouts=stereo,asplit=2[v][sc];"
              "[m][sc]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[duck];"
              "[v][duck]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[a]")
    else:
        af = "[1:a]aformat=sample_rates=48000:channel_layouts=stereo,loudnorm=I=-14:TP=-1.5:LRA=11[a]"
    cmd += ["-filter_complex", f"[0:v]ass={ass}[v];{af}", "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "medium",
            "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest", str(final)]
    subprocess.run(cmd, check=True)

    thumb = render_thumbnail(pack, fmt, scene_assets, accent, out_dir) if fmt == "long" else None
    sheet = contact_sheet(final, [(s["start"] + s["end"]) / 2 for s in scene_log], out_dir / f"{pack['id']}_{fmt}_sheet.jpg", fmt)
    manifest = {"story": pack["id"], "format": fmt, "video": str(final), "thumbnail": str(thumb) if thumb else None,
                "duration": round(total_frames / FPS, 2), "scenes": scene_log, "sheet": str(sheet), "words": len(timeline_words),
                "chapters": chapters(scene_log) if fmt == "long" else []}
    from .. import metadata
    manifest["metadata"] = metadata.build(pack, manifest)
    manifest["description"] = manifest["metadata"]["description"]
    (out_dir / f"{pack['id']}_{fmt}.json").write_text(json.dumps(manifest, indent=2))
    return manifest


def contact_sheet(video: Path, times: list[float], out: Path, fmt: str) -> Path:
    """One small frame from the middle of every scene, in a grid: a 5-second visual review of the whole video."""
    tw = 384 if fmt == "long" else 216
    th = tw * 9 // 16 if fmt == "long" else tw * 16 // 9
    cols = 4 if fmt == "long" else min(6, max(1, len(times)))
    rows = math.ceil(len(times) / cols)
    sheet = Image.new("RGB", (cols * tw, rows * th), (0, 0, 0))
    for i, t in enumerate(times):
        png = out.with_suffix(f".{i}.png")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
                        "-vf", f"scale={tw}:{th}", str(png)], check=True)
        sheet.paste(Image.open(png).convert("RGB"), ((i % cols) * tw, (i // cols) * th))
        png.unlink()
    sheet.save(out, quality=80)
    return out


def chapters(scene_log: list[dict]) -> list[dict]:
    """YouTube chapters: first at 0:00, at least 3, each at least 10 seconds long."""
    marks = [(s["start"], s["chapter"]) for s in scene_log if s.get("chapter")]
    if not marks or marks[0][0] > 0.5:
        marks = [(0.0, "Intro")] + marks
    keep = []
    for i, (t, name) in enumerate(marks):
        nxt = marks[i + 1][0] if i + 1 < len(marks) else scene_log[-1]["end"]
        if nxt - t >= 10 or not keep:
            keep.append({"start": 0.0 if not keep else t, "title": name})
    return keep if len(keep) >= 3 else []


def render_thumbnail(pack: dict, fmt: str, scene_assets, accent, out_dir: Path) -> Path:
    from PIL import ImageDraw
    from .style import INK, fit_text
    th = pack["formats"][fmt].get("thumbnail", {})
    W, H = 1280, 720
    pick = next((a for a in scene_assets if a.kind == "image"), None) or next((a for a in scene_assets if a.kind == "video"), None)
    if pick and pick.kind == "image":
        bg = StillBG(pick.local_path, (W, H)).frame(0, 1)
    elif pick:
        v = VideoBG(pick.local_path, (W, H), start=1.0)
        bg = v.frame(0, 1)
        v.close()
    else:
        bg = FieldBG((W, H), accent, 7).frame(30, 60)
    img = Image.fromarray(darken(bg, 0.45)).convert("RGBA")
    grad = Image.linear_gradient("L").rotate(90).resize((W, H))
    shade = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    shade.putalpha(grad.point(lambda x: int(x * 0.85)))
    img.alpha_composite(shade)
    d = ImageDraw.Draw(img)
    text = th.get("text") or pack["formats"][fmt]["title_options"][0]
    f, lines, lh = fit_text(d, text.upper(), int(W * 0.62), int(H * 0.62), 150, "black", min_size=60, spacing=1.0)
    y = (H - lh * len(lines)) // 2
    for i, line in enumerate(lines):
        col = accent if i == len(lines) - 1 else INK
        d.text((56, y), line, font=f, fill=col + (255,), stroke_width=4, stroke_fill=(0, 0, 0, 255))
        y += lh
    d.rectangle([0, H - 14, W, H], fill=accent + (255,))
    out = out_dir / f"{pack['id']}_thumb.jpg"
    img.convert("RGB").save(out, quality=92)
    return out
