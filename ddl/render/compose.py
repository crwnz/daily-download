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


CAPTION_NUM = (255, 214, 90)


def write_captions(words: list[dict], path: Path, fmt: str, accent) -> None:
    """Word-by-word captions: each line pops in, the spoken word lights up in the accent colour and
    grows slightly, numbers stay gold. Shorts sit on the split-screen seam in bold caps."""
    w, h = SIZES[fmt]
    short = fmt == "short"
    size = 92 if short else 60
    align, margin_v, margin_lr = (5, 0, 60) if short else (2, 64, 330)
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Inter,{size},{_ass_color((255, 255, 255))},{_ass_color((255, 255, 255))},{_ass_color((0, 0, 0))},{_ass_color((0, 0, 0), 0x60)},-1,0,0,0,100,100,0,0,1,{7 if short else 4},{3 if short else 2},{align},{margin_lr},{margin_lr},{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    def ts(s):
        s = max(0.0, s)
        return f"{int(s // 3600)}:{int(s % 3600 // 60):02d}:{s % 60:05.2f}"

    def clean(t):
        t = t.replace("{", "(").replace("}", ")").replace("\\", "/")
        return t.upper() if short else t

    hi = _ass_color(accent)
    num = _ass_color(CAPTION_NUM)
    grow = 116 if short else 106
    per = 3 if short else 5
    events = []
    groups, cur = [], []
    for wd in words:                       # never let a caption line run across a scene cut
        if cur and wd.get("scene") != cur[-1].get("scene"):
            groups.append(cur)
            cur = []
        cur.append(wd)
    if cur:
        groups.append(cur)
    budget = 15 if short else 34              # characters that fit on one line with the active word enlarged
    chunks = []
    for g in groups:                           # short lines by word count AND width: one line, never wrapped
        cur = []
        for wd in g:
            n = sum(len(x["word"]) + 1 for x in cur) + len(wd["word"])
            if cur and (len(cur) >= per or n > budget):
                chunks.append(cur)
                cur = []
            cur.append(wd)
        if cur:
            chunks.append(cur)
    pos = f"\\an5\\pos({w // 2},{h // 2})" if short else ""   # pinned to the seam: never drifts or stacks
    for ci, chunk in enumerate(chunks):
        c_start, c_end = chunk[0]["start"], chunk[-1]["end"] + 0.12
        nxt = chunks[ci + 1][0]["start"] if ci + 1 < len(chunks) else c_end + 1
        c_end = min(c_end + 0.25, nxt) if nxt > c_end else c_end
        for j, wd in enumerate(chunk):
            st = c_start if j == 0 else wd["start"]
            en = chunk[j + 1]["start"] if j + 1 < len(chunk) else c_end
            if en <= st:
                continue
            parts = []
            for k, other in enumerate(chunk):
                txt = clean(other["word"])
                if k == j:
                    parts.append(f"{{\\1c{hi}\\fscx{grow}\\fscy{grow}}}{txt}{{\\r}}")
                elif any(ch.isdigit() for ch in txt):
                    parts.append(f"{{\\1c{num}}}{txt}{{\\r}}")
                else:
                    parts.append(txt)
            chars = sum(len(x["word"]) + 1 for x in chunk) - 1
            fit = f"\\fs{max(40, int(size * budget / chars))}" if chars > budget else ""
            pop = "\\fscx82\\fscy82\\t(0,90,\\fscx100\\fscy100)" if j == 0 else ""
            events.append([st, en, f"{{{pos}{fit}{pop}}}{' '.join(parts)}"])
    events.sort(key=lambda e: e[0])
    for a, b in zip(events, events[1:]):       # never two caption lines on screen at once
        a[1] = min(a[1], b[0])
    lines = [f"Dialogue: 0,{ts(st)},{ts(en)},Cap,,0,0,0,,{txt}" for st, en, txt in events if en - st >= 0.01]
    path.write_text(head + "\n".join(lines) + "\n")


def _background(asset: assets.Asset, size, accent, seed):
    if asset.kind == "video":
        return VideoBG(asset.local_path, size)
    if asset.kind == "image":
        return StillBG(asset.local_path, size, seed)
    return FieldBG(size, accent, seed)


INTRO_SECONDS = 3.6
OUTRO = {
    "long": [("ava", "That's your Daily Download."),
             ("max", "Every source we used is linked in the description. See you next time.")],
    "short": [(None, "Follow for your daily download.")],
}


def default_host(fmt: str, index: int, pack_id: str) -> str:
    """Long videos alternate hosts scene by scene; each Short has one host, alternating by story."""
    if fmt == "short":
        return "ava" if sum(map(ord, pack_id)) % 2 == 0 else "max"
    return "ava" if index % 2 == 0 else "max"


def plan_scenes(pack: dict, fmt: str) -> list[dict]:
    """The story's scenes plus the network intro (long only) and the outro (every video)."""
    scenes = [dict(sc) for sc in pack["formats"][fmt]["scenes"]]
    for i, sc in enumerate(scenes):
        sc.setdefault("host", default_host(fmt, i, pack["id"]))
    solo = default_host("short", 0, pack["id"])
    for i, (who, line) in enumerate(OUTRO[fmt]):
        scenes.append({"id": f"outro{i}", "narration": line, "host": who or solo, "outro": True,
                       "visual": {"type": "desk", "shot": "two"}})
    if fmt == "long":
        scenes.insert(0, {"id": "intro", "narration": "", "host": "both", "sting": True, "visual": {"type": "sting"}})
    return scenes


def _silence(path: Path, seconds: float) -> Path:
    if not path.exists():
        voice._write_wav(path, np.zeros(int(seconds * voice.SR), dtype="float32"))
    return path


def _user_music() -> Path | None:
    from .. import ROOT
    d = ROOT / "assets" / "music"
    tracks = sorted([*d.glob("*.mp3"), *d.glob("*.wav")]) if d.exists() else []
    return tracks[0] if tracks else None


def render_format(pack: dict, fmt: str, work: Path, out_dir: Path, *, pillar=None, tts_backend=None,
                  music: Path | None = None) -> dict:
    from .. import music as musicmod
    from .hosts import HOSTS, Lipsync
    from .satisfying import pick as pick_satisfying
    from .studio import Studio, sting

    spec = pack["formats"][fmt]
    size = SIZES[fmt]
    split = fmt == "short"
    main = (size[0], size[1] // 2) if split else size      # Shorts: story on top, satisfying loop below
    accent = ACCENTS.get(pillar, ACCENTS[None])
    rnd_seed = sum(map(ord, pack["id"])) % 10_000
    work.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    pron = pack.get("pronunciations", {})
    scenes = plan_scenes(pack, fmt)

    # 1. Voice, per scene, in the speaking host's voice (cached, so re-takes only regenerate changed lines)
    (work / "voice").mkdir(parents=True, exist_ok=True)
    wavs = []
    for sc in scenes:
        if sc.get("sting"):
            wavs.append(_silence(work / "voice" / f"silence_{INTRO_SECONDS}.wav", INTRO_SECONDS))
        else:
            who = sc["host"] if sc["host"] in HOSTS else "ava"
            wavs.append(voice.synthesize(sc["narration"], work / "voice", backend=tts_backend, pronunciations=pron,
                                         voice=HOSTS[who].voice))
    narration = work / f"{fmt}_narration.wav"
    (work / "voice").mkdir(parents=True, exist_ok=True)
    spans = voice.concat(wavs, narration, gap=GAP)

    # 2. Word timings, shifted to the video timeline; loudness per frame for lip-sync
    timeline_words, scene_words = [], []
    for sc, wav, (s0, s1) in zip(scenes, wavs, spans):
        local = [] if sc.get("sting") else align.word_timings(wav, sc["narration"], s1 - s0)
        scene_words.append(local)
        timeline_words += [{**w, "start": w["start"] + s0, "end": w["end"] + s0, "scene": sc["id"]} for w in local]
    import wave as _wave
    with _wave.open(str(narration)) as wv:
        samples = np.frombuffer(wv.readframes(wv.getnframes()), dtype="<i2").astype("float32") / 32767
    lip = Lipsync(samples, voice.SR, timeline_words, FPS)

    # 3. Licensed visuals (desk, intro and outro shots are drawn, not fetched)
    used: set[str] = set()
    scene_assets = [assets.generated(f"studio-{sc['id']}") if sc["visual"]["type"] in ("desk", "sting")
                    else assets.for_scene(sc["visual"], fmt, work / "assets", used) for sc in scenes]
    studio = Studio(main, seed=rnd_seed)
    sat, sat_asset = pick_satisfying(main, rnd_seed, work / "assets", used) if split else (None, None)
    pip_d = int(main[1] * (0.21 if not split else 0.2))

    # 4. Frames -> one encoder
    silent = work / f"{fmt}_video.mp4"
    total_n = round((spans[-1][1] + GAP) * FPS)
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{size[0]}x{size[1]}",
                            "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
                            "-pix_fmt", "yuv420p", str(silent)], stdin=subprocess.PIPE)
    prev_last = None
    scene_log = []
    total_frames = 0
    first_desk = True
    try:
        for idx, (sc, asset, words, (s0, s1)) in enumerate(zip(scenes, scene_assets, scene_words, spans)):
            dur = (s1 - s0) + GAP
            n = max(1, round((s0 + dur) * FPS) - total_frames)   # frame-accurate against the audio clock
            vtype = sc["visual"]["type"]
            names = vtype == "desk" and first_desk and not sc.get("outro") and fmt == "long"
            if vtype == "desk":
                first_desk = False
            ov = None if vtype in ("desk", "sting") else OVERLAYS[vtype](sc, main, accent, words, dur, fmt)
            bg = None if ov is None else _background(asset, main, accent, rnd_seed + idx)
            last = None
            try:
                for i in range(n):
                    tg = (total_frames + i) / FPS
                    pip_frame = None
                    if vtype == "sting":
                        frame = np.asarray(sting(main, i / FPS, dur).convert("RGB"))
                    elif vtype == "desk":
                        v = sc["visual"]
                        speaker = sc["host"] if sc.get("narration") else "both"
                        img = studio.shot(tg, speaker, lip, v.get("shot", "single"),
                                          screen=v.get("screen") or sc.get("on_screen_text"), names=names, accent=accent)
                        frame = np.asarray(img.convert("RGB"))
                    else:
                        frame = bg.frame(i, n)
                        if asset.kind != "generated":
                            frame = darken(frame, ov.dim, blur=ov.blur)
                        base = Image.fromarray(frame).convert("RGBA")
                        layer = ov.draw(i / FPS)
                        if layer is not None:
                            base.alpha_composite(layer)
                        p = studio.pip(tg, sc["host"], lip, pip_d)
                        if split:
                            pip_frame = p                    # drawn on the lower half, clear of the seam captions
                        else:
                            base.alpha_composite(p, (36, main[1] - pip_d - 36))
                        frame = np.asarray(base.convert("RGB"))
                    if prev_last is not None and i < XFADE:
                        a = (i + 1) / (XFADE + 1)
                        frame = (frame.astype("float32") * a + prev_last.astype("float32") * (1 - a)).astype("uint8")
                    last = frame
                    if split:
                        full = np.empty((size[1], size[0], 3), dtype="uint8")
                        full[: main[1]] = frame
                        full[main[1]:] = sat.frame(total_frames + i, total_n)[: size[1] - main[1]]
                        if pip_frame is not None:
                            py, pa = main[1] + 96, np.asarray(pip_frame).astype("float32")
                            region = full[py:py + pip_d, 32:32 + pip_d].astype("float32")
                            al = pa[..., 3:4] / 255
                            full[py:py + pip_d, 32:32 + pip_d] = (pa[..., :3] * al + region * (1 - al)).astype("uint8")
                        prog = int(size[0] * (total_frames + i + 1) / total_n)
                        full[:8, :prog] = accent                     # progress bar along the top edge
                        full[:8, prog:] = (30, 34, 44)
                        full[main[1] - 2: main[1] + 2] = (10, 12, 18)  # thin seam between the halves
                        frame = full
                    enc.stdin.write(np.ascontiguousarray(frame).tobytes())
            finally:
                if bg:
                    bg.close()
            prev_last = last
            total_frames += n
            scene_log.append({"id": sc["id"], "type": vtype, "start": round(s0, 2), "end": round(s0 + dur, 2),
                              "asset": asset.as_dict(), "chapter": sc.get("chapter"), "host": sc.get("host")})
    finally:
        enc.stdin.close()
        enc.wait()
        if sat:
            sat.close()
    if enc.returncode != 0:
        raise RuntimeError("video encode failed")
    if sat_asset and sat_asset.kind == "video":
        scene_log.append({"id": "satisfying", "type": "stock", "start": 0, "end": round(total_frames / FPS, 2),
                          "asset": sat_asset.as_dict(), "chapter": None, "host": None})

    # 5. Captions + audio mix (voice, ducked music bed, sound effects) + loudness
    ass = work / f"{fmt}.ass"
    write_captions([w for w in timeline_words], ass, fmt, accent)
    seconds = total_frames / FPS
    content = [s for s in scene_log if s["id"] not in ("intro", "satisfying")]
    cuts = [s["start"] for s in content[1:] if not str(s["id"]).startswith("outro")]
    outro_start = next((s["start"] for s in scene_log if str(s["id"]).startswith("outro")), None)
    user = music if (music and music.exists()) else _user_music()
    bed, sfx = musicmod.build_tracks(work, seconds, seed=rnd_seed, pillar=pillar,
                                     sting_at=0.0 if fmt == "long" else None, cuts=cuts,
                                     button_at=(seconds - 1.8) if outro_start else None, user_music=user)
    bed = bed or user
    final = out_dir / f"{pack['id']}_{fmt}.mp4"
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(silent), "-i", str(narration), "-stream_loop", "-1", "-i", str(bed),
           "-i", str(sfx)]
    intro_dip = f"volume=enable='lt(t,{INTRO_SECONDS})':volume=0.25," if fmt == "long" else ""
    af = (f"[2:a]aformat=sample_rates=48000:channel_layouts=stereo,{intro_dip}volume=0.20[m];"
          "[1:a]aformat=sample_rates=48000:channel_layouts=stereo,asplit=2[vo][sc];"
          "[m][sc]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[duck];"
          "[3:a]aformat=sample_rates=48000:channel_layouts=stereo,volume=0.9[fx];"
          "[vo][duck][fx]amix=inputs=3:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[a]")
    cmd += ["-filter_complex", f"[0:v]ass={ass}[v];{af}", "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "medium",
            "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest", str(final)]
    subprocess.run(cmd, check=True)

    thumb = render_thumbnail(pack, fmt, scene_assets, accent, out_dir) if fmt == "long" else None
    sheet = contact_sheet(final, [(s["start"] + s["end"]) / 2 for s in scene_log if s["id"] != "satisfying"],
                          out_dir / f"{pack['id']}_{fmt}_sheet.jpg", fmt)
    manifest = {"story": pack["id"], "format": fmt, "video": str(final), "thumbnail": str(thumb) if thumb else None,
                "duration": round(total_frames / FPS, 2), "scenes": scene_log, "sheet": str(sheet), "words": len(timeline_words),
                "chapters": chapters([s for s in scene_log if s["id"] != "satisfying"]) if fmt == "long" else [],
                "music": "original (generated)" if not user else f"user track {user.name}"}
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
