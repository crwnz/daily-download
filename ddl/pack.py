"""Story pack: the hand-off between the writing session and the production pipeline.

A pack lives at stories/<id>/pack.json. The writing session (Claude) creates it;
everything after that is automated. validate() is strict on purpose: a pack with
a factual claim that has no source, or a visual with no plan, never reaches render.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import jsonschema

VISUAL_TYPES = ["title", "stat", "quote", "list", "chart", "stock", "image", "timeline", "compare", "desk"]

SCENE = {
    "type": "object",
    "required": ["id", "narration", "visual"],
    "additionalProperties": False,
    "properties": {
        "id": {"type": "string"},
        "narration": {"type": "string", "minLength": 3},
        "sources": {"type": "array", "items": {"type": "string"}},
        "on_screen_text": {"type": "string"},
        "chapter": {"type": "string"},
        "host": {"enum": ["ava", "max"]},
        "visual": {
            "type": "object",
            "required": ["type"],
            "properties": {
                "type": {"enum": VISUAL_TYPES},
                "headline": {"type": "string"},
                "value": {"type": "string"},
                "label": {"type": "string"},
                "quote": {"type": "string"},
                "attribution": {"type": "string"},
                "items": {"type": "array", "items": {"type": "string"}},
                "query": {"type": "string"},
                "fallback_queries": {"type": "array", "items": {"type": "string"}},
                "image_url": {"type": "string"},
                "image_license": {"type": "string"},
                "image_author": {"type": "string"},
                "chart": {"type": "object"},
                "events": {"type": "array", "items": {"type": "object"}},
                "left": {"type": "object"}, "right": {"type": "object"},
                "caption": {"type": "string"},
                "accent": {"type": "string"},
                "shot": {"enum": ["single", "two"]},
                "screen": {"type": "string"},
            },
        },
    },
}

FORMAT = {
    "type": "object",
    "required": ["title_options", "description", "scenes"],
    "properties": {
        "title_options": {"type": "array", "minItems": 1, "items": {"type": "string", "maxLength": 100}},
        "description": {"type": "string"},
        "tags": {"type": "array", "items": {"type": "string"}},
        "thumbnail": {"type": "object"},
        "scenes": {"type": "array", "minItems": 2, "items": SCENE},
    },
}

SCHEMA = {
    "type": "object",
    "required": ["id", "series", "topic", "why_now", "angle", "sources", "claims", "formats", "ai_disclosure"],
    "properties": {
        "id": {"type": "string", "pattern": "^[a-z0-9-]{8,80}$"},
        "pillar": {"enum": ["ai_tech", "internet", "business", "science", "gaming", "sports"]},
        "series": {"enum": ["the_download", "deep_download", "sixty_second"]},
        "topic": {"type": "string"},
        "why_now": {"type": "string"},
        "angle": {"type": "string"},
        "confidence": {"enum": ["high", "medium", "low"]},
        "unresolved": {"type": "array", "items": {"type": "string"}},
        "sources": {"type": "array", "minItems": 2, "items": {
            "type": "object", "required": ["id", "url", "publisher"],
            "properties": {"id": {"type": "string"}, "url": {"type": "string"}, "publisher": {"type": "string"},
                           "published": {"type": "string"}, "primary": {"type": "boolean"}}}},
        "claims": {"type": "array", "items": {
            "type": "object", "required": ["text", "status", "sources"],
            "properties": {"text": {"type": "string"},
                           "status": {"enum": ["confirmed", "reported", "alleged", "estimate", "opinion", "unverified"]},
                           "sources": {"type": "array", "minItems": 1, "items": {"type": "string"}}}}},
        "pronunciations": {"type": "object", "additionalProperties": {"type": "string"}},
        "ai_disclosure": {"type": "object", "required": ["contains_synthetic_media"],
                          "properties": {"contains_synthetic_media": {"type": "boolean"}, "reason": {"type": "string"}}},
        "affiliate": {"type": "array", "items": {"type": "object"}},
        "formats": {"type": "object", "minProperties": 1, "additionalProperties": False,
                    "properties": {"long": FORMAT, "short": FORMAT}},
    },
}


class PackError(ValueError):
    pass


def load(path: str | Path) -> dict:
    return json.loads(Path(path).read_text())


def pack_hash(pack: dict) -> str:
    return hashlib.sha256(json.dumps(pack, sort_keys=True).encode()).hexdigest()[:16]


def validate(pack: dict) -> list[str]:
    """Return a list of problems (empty = valid). Schema first, then editorial rules."""
    try:
        jsonschema.validate(pack, SCHEMA)
    except jsonschema.ValidationError as e:
        return [f"schema: {'/'.join(map(str, e.absolute_path))}: {e.message}"]
    errs: list[str] = []
    src_ids = {s["id"] for s in pack["sources"]}
    for c in pack["claims"]:
        for s in c["sources"]:
            if s not in src_ids:
                errs.append(f"claim cites unknown source {s!r}: {c['text'][:60]}")
        if c["status"] in ("confirmed",) and len(c["sources"]) < 1:
            errs.append(f"confirmed claim without source: {c['text'][:60]}")
    for fmt, f in pack["formats"].items():
        ids = set()
        for sc in f["scenes"]:
            if sc["id"] in ids:
                errs.append(f"{fmt}: duplicate scene id {sc['id']}")
            ids.add(sc["id"])
            for s in sc.get("sources", []):
                if s not in src_ids:
                    errs.append(f"{fmt}/{sc['id']}: unknown source {s!r}")
            v = sc["visual"]
            need = {"stat": ["value"], "quote": ["quote", "attribution"], "list": ["items"], "chart": ["chart"],
                    "stock": ["query"], "image": ["image_url", "image_license"], "timeline": ["events"],
                    "compare": ["left", "right"], "title": ["headline"], "desk": []}[v["type"]]
            for k in need:
                if not v.get(k):
                    errs.append(f"{fmt}/{sc['id']}: {v['type']} visual needs {k!r}")
            if v["type"] in ("stat", "chart", "quote") and not sc.get("sources"):
                errs.append(f"{fmt}/{sc['id']}: {v['type']} shows a fact but cites no source")
        types = [s["visual"]["type"] for s in f["scenes"]]
        if fmt == "long" and len(set(types)) < 4:
            errs.append(f"long: only {len(set(types))} visual types; use at least 4 so it isn't a slideshow")
        words = sum(len(s["narration"].split()) for s in f["scenes"])
        if fmt == "short" and words > 125:
            errs.append(f"short: {words} words is too long; keep Shorts to 85-120 words (30-50 seconds)")
    return errs
