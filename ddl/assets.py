"""Find and download licensed visuals, recording every one in the rights ledger.

Order: the pack's own image (with its stated license) -> Pixabay video -> Pexels video
(only if a key exists) -> Pixabay photo -> Wikimedia Commons (no key) -> Pexels photo
-> an original generated background. Nothing unlicensed is ever used:
if a lookup fails, the scene falls back to an original graphic.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from dataclasses import dataclass, asdict
from pathlib import Path

from . import http

log = logging.getLogger(__name__)


@dataclass
class Asset:
    kind: str                 # video | image | generated
    provider: str
    license: str
    local_path: str
    provider_id: str = ""
    url: str = ""
    author: str = ""
    attribution_required: bool = False
    attribution_text: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


def _download(url: str, dest_dir: Path, suffix: str) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    out = dest_dir / (hashlib.sha1(url.encode()).hexdigest()[:16] + suffix)
    if not out.exists():
        r = http.get(url, timeout=120)
        tmp = out.with_suffix(".part")
        tmp.write_bytes(r.content)
        tmp.rename(out)
    return out


def pexels_video(query: str, orientation: str, dest: Path, exclude: set[str]) -> Asset | None:
    key = os.environ.get("PEXELS_API_KEY")
    if not key:
        return None
    r = http.get("https://api.pexels.com/videos/search", headers={"Authorization": key},
                 params={"query": query, "orientation": orientation, "per_page": 15, "size": "medium"})
    for v in r.json().get("videos", []):
        pid = f"pexels-video-{v['id']}"
        if pid in exclude or v.get("duration", 0) < 4:
            continue
        files = sorted((f for f in v.get("video_files", []) if f.get("file_type") == "video/mp4" and f.get("width")),
                       key=lambda f: abs((f["height"] if orientation == "portrait" else f["width"]) - 1920))
        if not files:
            continue
        path = _download(files[0]["link"], dest, ".mp4")
        return Asset("video", "pexels", "Pexels License (free commercial use, no attribution required)", str(path),
                     pid, v.get("url", ""), (v.get("user") or {}).get("name", ""))
    return None


def pexels_photo(query: str, orientation: str, dest: Path, exclude: set[str]) -> Asset | None:
    key = os.environ.get("PEXELS_API_KEY")
    if not key:
        return None
    r = http.get("https://api.pexels.com/v1/search", headers={"Authorization": key},
                 params={"query": query, "orientation": orientation, "per_page": 15})
    for p in r.json().get("photos", []):
        pid = f"pexels-photo-{p['id']}"
        if pid in exclude:
            continue
        path = _download(p["src"]["large2x"], dest, ".jpg")
        return Asset("image", "pexels", "Pexels License (free commercial use, no attribution required)", str(path),
                     pid, p.get("url", ""), p.get("photographer", ""))
    return None


def pixabay_video(query: str, orientation: str, dest: Path, exclude: set[str]) -> Asset | None:
    key = os.environ.get("PIXABAY_API_KEY")
    if not key:
        return None
    r = http.get("https://pixabay.com/api/videos/", params={"key": key, "q": query, "per_page": 15, "safesearch": "true"})
    for h in r.json().get("hits", []):
        pid = f"pixabay-video-{h['id']}"
        v = (h.get("videos") or {}).get("large") or (h.get("videos") or {}).get("medium")
        if pid in exclude or not v or not v.get("url"):
            continue
        path = _download(v["url"], dest, ".mp4")
        return Asset("video", "pixabay", "Pixabay Content License", str(path), pid, h.get("pageURL", ""), h.get("user", ""))
    return None


def pixabay_photo(query: str, orientation: str, dest: Path, exclude: set[str]) -> Asset | None:
    key = os.environ.get("PIXABAY_API_KEY")
    if not key:
        return None
    r = http.get("https://pixabay.com/api/", params={"key": key, "q": query, "per_page": 20, "safesearch": "true",
                                                    "image_type": "photo", "orientation": "vertical" if orientation == "portrait" else "horizontal"})
    for h in r.json().get("hits", []):
        pid = f"pixabay-photo-{h['id']}"
        url = h.get("largeImageURL") or h.get("webformatURL")
        if pid in exclude or not url:
            continue
        path = _download(url, dest, ".jpg")
        return Asset("image", "pixabay", "Pixabay Content License", str(path), pid, h.get("pageURL", ""), h.get("user", ""))
    return None


# Only licenses that allow commercial reuse in a video without share-alike or no-derivatives terms.
WIKI_OK = re.compile(r"^(cc0|public domain|pd|cc by \d|cc-by-\d|cc by$|cc-by$)", re.I)


def wikimedia_image(query: str, orientation: str, dest: Path, exclude: set[str]) -> Asset | None:
    """Wikimedia Commons search (no key). Real photos of real things, license checked per file."""
    r = http.get("https://commons.wikimedia.org/w/api.php", params={
        "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6, "gsrlimit": 20,
        "gsrsearch": f"{query} filetype:bitmap", "prop": "imageinfo", "iiprop": "url|extmetadata|size",
        "iiurlwidth": 1920})
    pages = sorted((r.json().get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 0))
    for pg in pages:
        ii = (pg.get("imageinfo") or [{}])[0]
        meta = ii.get("extmetadata", {})
        lic = (meta.get("LicenseShortName") or {}).get("value", "").strip()
        pid = f"wikimedia-{pg.get('pageid')}"
        if pid in exclude or not WIKI_OK.match(lic) or ii.get("width", 0) < 1000:
            continue
        artist = re.sub(r"<[^>]+>", "", (meta.get("Artist") or {}).get("value", "")).strip() or "Unknown"
        url = ii.get("thumburl") or ii.get("url")
        path = _download(url, dest, Path(url.split("?")[0]).suffix or ".jpg")
        pd = lic.lower().startswith(("cc0", "public domain", "pd"))
        return Asset("image", "wikimedia", lic, str(path), pid, ii.get("descriptionurl", ""), artist,
                     attribution_required=not pd,
                     attribution_text="" if pd else f"{pg.get('title', '').removeprefix('File:')} by {artist}, {lic}, via Wikimedia Commons")
    return None


def generated(seed: str) -> Asset:
    """An original abstract background drawn at render time. We own it."""
    return Asset("generated", "original", "Original work (The Daily Download)", f"generated:{seed}")


def for_scene(visual: dict, fmt: str, dest: Path, used: set[str]) -> Asset:
    orientation = "portrait" if fmt == "short" else "landscape"
    if visual.get("image_url"):
        try:
            suffix = Path(visual["image_url"].split("?")[0]).suffix or ".jpg"
            path = _download(visual["image_url"], dest, suffix)
            lic = visual.get("image_license", "")
            return Asset("image", "pack", lic, str(path), visual["image_url"], visual["image_url"],
                         visual.get("image_author", ""), attribution_required=not lic.lower().startswith(("public domain", "cc0")),
                         attribution_text=f"{visual.get('image_author', 'Unknown')} / {lic}")
        except Exception as exc:  # noqa: BLE001
            log.warning("pack image failed (%s); trying stock", exc)
    queries = [q for q in [visual.get("query")] + list(visual.get("fallback_queries", [])) if q]
    for q in queries:
        for finder in (pixabay_video, pexels_video, pixabay_photo, wikimedia_image, pexels_photo):
            try:
                a = finder(q, orientation, dest, used)
            except Exception as exc:  # noqa: BLE001
                log.warning("%s(%r) failed: %s", finder.__name__, q, exc)
                a = None
            if a:
                used.add(a.provider_id)
                return a
    return generated(hashlib.sha1(json.dumps(visual, sort_keys=True).encode()).hexdigest()[:8])
