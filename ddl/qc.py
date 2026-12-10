"""Automated quality control. A video that fails any 'fail' check is never uploaded.

Each check returns (level, message) with level in {"pass", "warn", "fail"}.
Warnings go into the approval report for a human to judge; failures send the story
back to the stage that caused them.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from .render.style import SIZES

CLICKBAIT = ["you won't believe", "shocking", "gone wrong", "must see", "insane", "destroyed", "exposed", "!!!"]
NUMBER_WORDS = {"twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety", "hundred", "thousand", "very", "that", "had"}
POLICY_FLAGS = ["kill", "dead", "death", "shooting", "weapon", "drug", "suicide", "nude", "hate", "terror", "scam", "gambling"]


def _ffprobe(path: str) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height:format=duration",
                          "-of", "json", path], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def _ffmpeg_stderr(path: str, af: str | None = None, vf: str | None = None) -> str:
    cmd = ["ffmpeg", "-hide_banner", "-nostats", "-i", path]
    if af:
        cmd += ["-af", af]
    if vf:
        cmd += ["-vf", vf]
    cmd += ["-f", "null", "-"]
    return subprocess.run(cmd, capture_output=True, text=True).stderr


def check_video(manifest: dict, series_cfg: dict) -> list[tuple[str, str]]:
    r: list[tuple[str, str]] = []
    fmt, path = manifest["format"], manifest["video"]
    info = _ffprobe(path)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    want = SIZES[fmt]
    r.append(("pass" if (v["width"], v["height"]) == want else "fail", f"resolution {v['width']}x{v['height']} (want {want[0]}x{want[1]})"))
    if not any(s["codec_type"] == "audio" for s in info["streams"]):
        r.append(("fail", "no audio track"))
    dur = float(info["format"]["duration"])
    lo, hi = series_cfg.get("target_seconds", [0, 10_000])
    if fmt == "short" and dur >= 60:
        r.append(("fail", f"Short is {dur:.0f}s; keep it under 60s"))
    elif not lo <= dur <= hi:
        r.append(("warn", f"duration {dur:.0f}s outside target {lo}-{hi}s"))
    else:
        r.append(("pass", f"duration {dur:.0f}s"))

    loud = _ffmpeg_stderr(path, af="ebur128=peak=true")
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", loud)
    tp = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", loud)
    if m:
        lufs = float(m[-1])
        lvl = "pass" if -16.5 <= lufs <= -11.5 else ("warn" if -20 <= lufs <= -9 else "fail")
        r.append((lvl, f"loudness {lufs:.1f} LUFS (target -14)"))
    if tp:
        peak = float(tp[-1])
        r.append(("pass" if peak <= -0.5 else "warn", f"true peak {peak:.1f} dBFS"))

    sil = re.findall(r"silence_duration: ([\d.]+)", _ffmpeg_stderr(path, af="silencedetect=noise=-45dB:d=2"))
    longest = max(map(float, sil), default=0.0)
    r.append(("fail" if longest > 2.5 else "pass", f"longest silence {longest:.1f}s"))

    blk = re.findall(r"black_duration:([\d.]+)", _ffmpeg_stderr(path, vf="blackdetect=d=0.5:pix_th=0.04"))
    r.append(("fail" if blk else "pass", f"black segments: {len(blk)}"))
    return r


def check_story(pack: dict, manifest: dict, recent_sequences: list[list[str]] | None = None) -> list[tuple[str, str]]:
    r: list[tuple[str, str]] = []
    fmt = manifest["format"]
    spec = pack["formats"][fmt]
    scenes = manifest["scenes"]

    # Rights: every visual has a license; anything needing credit must be credited in the description.
    for s in scenes:
        a = s["asset"]
        if not a.get("license"):
            r.append(("fail", f"scene {s['id']}: asset has no license record"))
        if a.get("attribution_required") and a.get("attribution_text") and a["attribution_text"] not in manifest.get("description", ""):
            r.append(("fail", f"scene {s['id']}: credit '{a['attribution_text']}' missing from description"))
    ids = [s["asset"]["provider_id"] for s in scenes if s["asset"].get("provider_id")]
    if len(ids) != len(set(ids)):
        r.append(("fail", "the same stock clip is used twice"))

    # Sources: any narration with a number or a quote needs a cited source.
    for sc in spec["scenes"]:
        if re.search(r"\d|percent|million|billion|\"", sc["narration"]) and not sc.get("sources") and sc["visual"]["type"] != "title":
            r.append(("warn", f"scene {sc['id']}: states a number or quote without a cited source"))
    weak = [c["text"] for c in pack["claims"] if c["status"] in ("alleged", "unverified")]
    if weak:
        r.append(("warn", f"{len(weak)} claim(s) are alleged/unverified; check the script qualifies them: " + "; ".join(w[:60] for w in weak)))
    if pack.get("confidence") == "low":
        r.append(("fail", "research confidence is low"))

    # Variety: not a slideshow, not a copy of recent videos.
    story = [s for s in scenes if s["id"] not in ("intro", "satisfying") and not str(s["id"]).startswith("outro")]
    types = [s["type"] for s in story]
    run = max((len(list(g)) for _, g in __import__("itertools").groupby(types)), default=0)
    if run > 2:
        r.append(("fail", f"{run} scenes in a row use the same visual type"))
    if fmt == "long" and len(set(types)) < 4:
        r.append(("fail", f"only {len(set(types))} visual types"))
    for prev in recent_sequences or []:
        same = sum(1 for a, b in zip(types, prev) if a == b) / max(1, min(len(types), len(prev)))
        if same > 0.8:
            r.append(("warn", f"scene pattern is {same:.0%} identical to a recent video; vary the structure"))
            break

    # Packaging: titles, thumbnail, policy words, disclosure.
    title = spec["title_options"][0]
    caps = sum(1 for c in title if c.isupper()) / max(1, sum(1 for c in title if c.isalpha()))
    if len(title) > 100:
        r.append(("fail", "title longer than 100 characters"))
    if caps > 0.5 or any(w in title.lower() for w in CLICKBAIT):
        r.append(("warn", f"title may read as clickbait: {title}"))
    if fmt == "long":
        th = manifest.get("thumbnail")
        if not th or not Path(th).exists():
            r.append(("fail", "no thumbnail"))
        elif Path(th).stat().st_size > 2_000_000:
            r.append(("fail", "thumbnail over 2 MB"))
    text = " ".join(sc["narration"] for sc in spec["scenes"]).lower()
    hits = sorted({w for w in POLICY_FLAGS if re.search(rf"\b{w}\b", text)})
    if hits:
        r.append(("warn", "advertiser-sensitive words: " + ", ".join(hits)))
    rep = [m.group(0) for m in re.finditer(r"\b(\w+) \1\b", text) if m.group(1) not in NUMBER_WORDS]
    if rep:
        r.append(("warn", "repeated word in narration: " + rep[0]))
    disc = pack["ai_disclosure"]["contains_synthetic_media"]
    r.append(("pass", f"AI disclosure flag will be set to {disc}"))
    return r


def run(pack: dict, manifest: dict, series_cfg: dict, recent_sequences=None) -> dict:
    results = check_video(manifest, series_cfg) + check_story(pack, manifest, recent_sequences)
    passed = not any(lvl == "fail" for lvl, _ in results)
    return {"passed": passed, "checks": [{"level": l, "message": m} for l, m in results]}
