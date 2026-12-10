"""Build the final YouTube title, description, tags and chapters from a pack and its render."""
from __future__ import annotations


def _ts(s: float) -> str:
    s = int(s)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def build(pack: dict, manifest: dict) -> dict:
    fmt = manifest["format"]
    spec = pack["formats"][fmt]
    parts = [spec["description"].strip()]
    if manifest.get("chapters"):
        parts.append("Chapters\n" + "\n".join(f"{_ts(c['start'])} {c['title']}" for c in manifest["chapters"]))
    cited = {s for sc in spec["scenes"] for s in sc.get("sources", [])} | {s for c in pack["claims"] for s in c["sources"]}
    srcs = [s for s in pack["sources"] if s["id"] in cited] or pack["sources"]
    parts.append("Sources\n" + "\n".join(f"- {s['publisher']}: {s['url']}" for s in srcs))
    credits = sorted({sc["asset"]["attribution_text"] for sc in manifest["scenes"]
                      if sc["asset"].get("attribution_required") and sc["asset"].get("attribution_text")})
    if credits:
        parts.append("Image credits\n" + "\n".join(f"- {c}" for c in credits))
    if pack.get("affiliate"):
        parts.append("Some links above are affiliate links. If you buy through them we may earn a commission, "
                     "at no extra cost to you.\n" + "\n".join(f"- {a.get('label', '')}: {a.get('url', '')}" for a in pack["affiliate"]))
    parts.append("Hosted by Ava and Max, animated characters with synthetic (AI) voices. Visuals are licensed stock, "
                 "public sources credited above, or original graphics made by The Daily Download. Music and sound "
                 "effects are original.")
    desc = "\n\n".join(parts)
    if len(desc.encode()) > 5000:
        desc = desc.encode()[:4990].decode(errors="ignore") + "…"
    tags = (spec.get("tags") or [])[:15]
    title = spec["title_options"][0][:100]
    if fmt == "short" and "#shorts" not in title.lower() and len(title) <= 92:
        title += " #Shorts"
    return {"title": title, "description": desc, "tags": tags,
            "contains_synthetic_media": pack["ai_disclosure"]["contains_synthetic_media"]}
