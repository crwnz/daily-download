"""Scam or Nah episode pack: schema + validator.

A pack lives at stories/son/<id>/pack.json. The writing session creates it following
docs/SCAM_OR_NAH_WRITING.md. validate() returns a list of problems; the pack must be clean
before it goes to voice/render. It enforces three things:

1. Honest verdicts: every source is dated, research is fresh, claims and verdict reasons
   cite real sources, a SCAM call has official or multiple independent backing, affiliate
   links only on NAH.
2. Punchy, distinct writing: per-line word limits, hand the mic around, catchphrases at most
   once, banned YouTube filler, minimum cast size, Gavelini delivers the verdict.
3. Real visuals done safely: exhibits have a valid source and rights basis.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime
from pathlib import Path

import jsonschema
import yaml

from .. import ROOT

CFG_DIR = ROOT / "config" / "scam_or_nah"
VISUALS = ["desk", "exhibit", "verdict", "title", "stat", "quote", "list", "chart", "timeline", "compare", "stock", "sponsor"]
CALLS = ["scam", "sus", "nah"]


def _yaml(name: str) -> dict:
    return yaml.safe_load((CFG_DIR / name).read_text())


def room() -> dict:
    return _yaml("writers_room.yaml")


def show() -> dict:
    return _yaml("show.yaml")


def cast_keys() -> list[str]:
    return list(room()["cast"].keys())


SCENE = {
    "type": "object",
    "required": ["id", "host", "narration", "visual"],
    "additionalProperties": False,
    "properties": {
        "id": {"type": "string"},
        "host": {"type": "string"},
        "with": {"type": "array", "items": {"type": "string"}},   # other hosts in shot / reacting
        "narration": {"type": "string", "minLength": 2},
        "segment": {"type": "string"},
        "chapter": {"type": "string"},
        "sources": {"type": "array", "items": {"type": "string"}},
        "bit": {"type": "boolean"},           # pure comedy line: makes no factual claim
        "delivery": {"type": "string"},       # performance note for the voice: "whisper, then SHOUT"
        "visual": {"type": "object", "required": ["type"], "properties": {"type": {"enum": VISUALS}}},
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
        "scenes": {"type": "array", "minItems": 3, "items": SCENE},
    },
}

DATE = {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"}

SCHEMA = {
    "type": "object",
    "required": ["id", "show", "as_of", "case", "verdict", "why_now", "sources", "claims", "cast", "formats", "ai_disclosure"],
    "properties": {
        "id": {"type": "string", "pattern": "^[a-z0-9-]{8,80}$"},
        "show": {"const": "scam_or_nah"},
        "as_of": DATE,
        "case": {"type": "object", "required": ["question", "subject", "kind", "category"], "properties": {
            "question": {"type": "string"}, "subject": {"type": "string"},
            "subject_type": {"enum": ["scheme", "product", "company", "practice", "trend"]},
            "kind": {"enum": ["news", "evergreen"]}, "category": {"type": "string"},
            "backlog_id": {"type": "string"}}},
        "verdict": {"type": "object", "required": ["call", "reasons"], "properties": {
            "call": {"enum": CALLS},
            "reasons": {"type": "array", "minItems": 2, "maxItems": 4, "items": {
                "type": "object", "required": ["text", "sources"],
                "properties": {"text": {"type": "string"}, "sources": {"type": "array", "minItems": 1, "items": {"type": "string"}}}}},
            "watch_out": {"type": "string"}}},
        "side_verdicts": {"type": "array", "items": {"type": "object", "required": ["subject", "call", "reason", "sources"],
            "properties": {"subject": {"type": "string"}, "call": {"enum": CALLS}, "reason": {"type": "string"},
                           "sources": {"type": "array", "minItems": 1, "items": {"type": "string"}}}}},
        "why_now": {"type": "string"},
        "sources": {"type": "array", "minItems": 2, "items": {
            "type": "object", "required": ["id", "url", "publisher", "published"],
            "properties": {"id": {"type": "string"}, "url": {"type": "string"}, "publisher": {"type": "string"},
                           "published": DATE, "primary": {"type": "boolean"}, "official": {"type": "boolean"},
                           "signal_only": {"type": "boolean"}, "accessed": DATE}}},
        "claims": {"type": "array", "minItems": 1, "items": {
            "type": "object", "required": ["text", "status", "sources"],
            "properties": {"text": {"type": "string"},
                           "status": {"enum": ["confirmed", "reported", "alleged", "estimate", "opinion", "unverified"]},
                           "sources": {"type": "array", "minItems": 1, "items": {"type": "string"}}}}},
        "cast": {"type": "array", "minItems": 1, "items": {"type": "string"}},
        "pronunciations": {"type": "object", "additionalProperties": {"type": "string"}},
        "sponsor": {"type": "object", "properties": {"id": {"type": "string"}}},
        "affiliate": {"type": "array", "items": {"type": "object", "required": ["url", "disclosure"]}},
        "ai_disclosure": {"type": "object", "required": ["contains_synthetic_media"]},
        "formats": {"type": "object", "minProperties": 1, "additionalProperties": False,
                    "properties": {"long": FORMAT, "short": FORMAT}},
    },
}

EXHIBIT_NEEDS = {"wikimedia": ["query"], "logo": ["brand"], "url": ["image_url", "basis"], "screenshot": ["page_url"],
                 "recreation": ["kind", "text"], "own_photo": ["path"]}
NUMBERISH = re.compile(r"(\$\s?\d|\d+(?:[.,]\d+)?\s?(?:%|percent|million|billion|thousand)|\b\d{2,}\b)", re.I)


class PackError(ValueError):
    pass


def load(path: str | Path) -> dict:
    return json.loads(Path(path).read_text())


def _d(s: str) -> date:
    return datetime.strptime(s, "%Y-%m-%d").date()


def _words(s: str) -> int:
    return len(re.sub(r"\[[^\]]*\]", " ", s).split())          # [tags] are performance cues, not words


def validate(pack: dict, today: date | None = None) -> list[str]:
    try:
        jsonschema.validate(pack, SCHEMA)
    except jsonschema.ValidationError as e:
        return [f"schema: {'/'.join(map(str, e.absolute_path))}: {e.message}"]
    R, S = room(), show()
    style = R["style"]
    errs: list[str] = []
    srcs = {s["id"]: s for s in pack["sources"]}
    as_of = _d(pack["as_of"])
    today = today or date.today()

    # ---------------------------------------------------------------- research: dated + fresh
    if as_of > today:
        errs.append(f"as_of {as_of} is in the future")
    for s in pack["sources"]:
        if _d(s["published"]) > as_of:
            errs.append(f"source {s['id']} published {s['published']} after as_of {as_of}")
    citable = [s for s in pack["sources"] if not s.get("signal_only")]
    newest = max((_d(s["published"]) for s in citable), default=None)
    fr = S["freshness"]
    limit = fr["news_max_age_days"] if pack["case"]["kind"] == "news" else fr["evergreen_hook_max_age_days"]
    if newest is None or (as_of - newest).days > limit:
        errs.append(f"research is stale: newest citable source is {newest}, needs one within {limit} days of {as_of} "
                    f"({pack['case']['kind']} case). Find a current, dated source.")
    if (today - as_of).days > 14:
        errs.append(f"pack researched {as_of}, more than 14 days ago: re-check the facts and bump as_of")

    def check_refs(where: str, ids: list[str], need_citable=True) -> None:
        for i in ids:
            if i not in srcs:
                errs.append(f"{where} cites unknown source {i!r}")
        if need_citable and ids and all(srcs.get(i, {}).get("signal_only") for i in ids):
            errs.append(f"{where} cites only signal-only sources (Reddit etc.); add a reputable source")

    for c in pack["claims"]:
        check_refs(f"claim '{c['text'][:50]}'", c["sources"])
    v = pack["verdict"]
    for r in v["reasons"]:
        check_refs(f"verdict reason '{r['text'][:50]}'", r["sources"])
    for sv in pack.get("side_verdicts", []):
        check_refs(f"side verdict '{sv['subject']}'", sv["sources"])

    # ---------------------------------------------------------------- honest verdicts
    reason_srcs = [srcs[i] for r in v["reasons"] for i in r["sources"] if i in srcs]
    if v["call"] == "scam":
        official = any(s.get("official") or s.get("primary") for s in reason_srcs)
        publishers = {s["publisher"] for s in reason_srcs if not s.get("signal_only")}
        if not official and len(publishers) < 2:
            errs.append("SCAM verdict needs an official/primary source or two independent publishers behind its reasons")
        if pack["case"].get("subject_type") == "company":
            weak = [c for c in pack["claims"] if c["status"] in ("unverified", "opinion")]
            if weak:
                errs.append("SCAM verdict about a named company can't rest on unverified/opinion claims; attribute or cut them")
    if pack.get("affiliate"):
        if v["call"] != "nah":
            errs.append("affiliate links are allowed only on NAH verdicts")
        for fmt, f in pack["formats"].items():
            if "affiliate" not in f["description"].lower():
                errs.append(f"{fmt}: description must disclose the affiliate link (say 'affiliate')")

    # ---------------------------------------------------------------- cast + writing
    known = set(R["cast"].keys())
    for k in pack["cast"]:
        if k not in known:
            errs.append(f"cast: unknown host {k!r} (see config/scam_or_nah/writers_room.yaml)")
    banned = [b.lower() for b in style["banned_phrases"]]
    sponsors = _sponsor_ids()
    if pack.get("sponsor", {}).get("id") and sponsors is not None and pack["sponsor"]["id"] not in sponsors:
        errs.append(f"sponsor {pack['sponsor']['id']!r} not in config/sponsors.yaml")

    for fmt, f in pack["formats"].items():
        sc = f["scenes"]
        max_w = style["max_words_per_line"] if fmt == "long" else style["short_max_words_per_line"]
        ids, run_host, run = set(), None, 0
        catch_count: dict[str, int] = {}
        hosts_used = set()
        for s in sc:
            where = f"{fmt}/{s['id']}"
            if s["id"] in ids:
                errs.append(f"{where}: duplicate scene id")
            ids.add(s["id"])
            h = s["host"]
            hosts_used.add(h)
            if h not in pack["cast"]:
                errs.append(f"{where}: host {h!r} is not in this episode's cast")
            for o in s.get("with", []):
                if o not in pack["cast"]:
                    errs.append(f"{where}: 'with' host {o!r} is not in the cast")
            n = s["narration"]
            wc = _words(n)
            if wc > max_w:
                errs.append(f"{where}: {wc} words; keep lines to {max_w} or fewer (split it, hand it to another host)")
            low = n.lower()
            for b in banned:
                if b in low:
                    errs.append(f"{where}: banned filler phrase {b!r}")
            cp = R["cast"].get(h, {}).get("catchphrase", "")
            if cp and _norm(cp) in _norm(n):
                catch_count[h] = catch_count.get(h, 0) + 1
            run = run + 1 if h == run_host else 1
            run_host = h
            if run > style["host_max_consecutive_lines"] and s["visual"]["type"] != "sponsor":
                errs.append(f"{where}: {h} has {run} lines in a row; hand the mic over (max {style['host_max_consecutive_lines']})")
            check_refs(where, s.get("sources", []), need_citable=bool(s.get("sources")))
            vis = s["visual"]
            t = vis["type"]
            if NUMBERISH.search(re.sub(r"\[[^\]]*\]", "", n)) and not s.get("sources") and not s.get("bit") and t != "sponsor":
                errs.append(f"{where}: line states a number but cites no source (add sources, or mark \"bit\": true if it's pure comedy)")
            if s.get("bit") and t in ("stat", "chart", "quote", "verdict"):
                errs.append(f"{where}: a 'bit' line can't carry a {t} visual")
            if t in ("stat", "chart", "quote") and not s.get("sources"):
                errs.append(f"{where}: {t} visual shows a fact but cites no source")
            if t == "exhibit":
                errs += [f"{where}: {e}" for e in check_exhibit(vis)]
            if t == "verdict":
                if vis.get("call") != v["call"] and vis.get("subject") is None:
                    errs.append(f"{where}: verdict visual says {vis.get('call')!r} but the pack verdict is {v['call']!r}")
                if h != "gavelini" and "gavelini" in pack["cast"]:
                    errs.append(f"{where}: Gavelini delivers the verdict")
            if t == "sponsor":
                if fmt != "long":
                    errs.append(f"{where}: sponsor slot is for long videos only")
            if t == "desk" and vis.get("shot") not in (None, "single", "two", "round"):
                errs.append(f"{where}: desk shot must be single, two or round")
        for h, c in catch_count.items():
            if c > style["catchphrase_max_per_episode"]:
                errs.append(f"{fmt}: {h} says their catchphrase {c} times (max {style['catchphrase_max_per_episode']}); find a new joke from their engine")
        types = [s["visual"]["type"] for s in sc]
        if "verdict" not in types:
            errs.append(f"{fmt}: no verdict scene")
        words = sum(_words(s["narration"]) for s in sc)
        lo, hi = S["formats"][fmt]["words"]
        if not lo <= words <= hi:
            errs.append(f"{fmt}: {words} words; aim for {lo}-{hi}")
        if fmt == "long":
            if len(hosts_used) < style["min_hosts_long"]:
                errs.append(f"long: only {len(hosts_used)} hosts speak; use at least {style['min_hosts_long']}")
            ex = types.count("exhibit")
            need = S["formats"]["long"]["scenes_with_exhibits_min"]
            if ex < need:
                errs.append(f"long: {ex} exhibit scenes; show at least {need} pieces of real evidence")
            if len(set(types)) < 5:
                errs.append("long: use at least 5 visual types")
        if fmt == "short" and _words(sc[0]["narration"]) > 12:
            errs.append("short: the first line is the hook; keep it to 12 words or fewer")
    return errs


def check_exhibit(v: dict) -> list[str]:
    from .exhibits import BASES, SOURCES, gov_domain
    out = []
    src = v.get("source")
    if src not in SOURCES:
        return [f"exhibit source must be one of {SOURCES}"]
    for k in EXHIBIT_NEEDS[src]:
        if not v.get(k):
            out.append(f"{src} exhibit needs {k!r}")
    if not v.get("caption"):
        out.append("exhibit needs a caption (what we're looking at, in a few words)")
    if src == "screenshot" and v.get("live_scam"):
        out.append("never screenshot a live scam site; use a recreation")
    if src == "url":
        b = v.get("basis")
        if b not in ("public_domain_us_gov", "press_kit", "license"):
            out.append("url exhibit basis must be public_domain_us_gov, press_kit or license")
        if b == "public_domain_us_gov" and not gov_domain(v.get("page_url") or v.get("image_url", "")):
            out.append("public_domain_us_gov needs a US federal .gov page_url")
        if b == "press_kit" and not v.get("terms_url"):
            out.append("press_kit needs terms_url")
        if b == "license" and not v.get("license"):
            out.append("license basis needs license")
    if src == "recreation" and v.get("kind") not in ("sms", "dm", "chat", "email", "popup", "ad"):
        out.append("recreation kind must be sms, dm, chat, email, popup or ad")
    assert BASES
    return out


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", s.lower()).strip()


def _sponsor_ids() -> set[str] | None:
    p = ROOT / "config" / "sponsors.yaml"
    if not p.exists():
        return None
    return {s["id"] for s in (yaml.safe_load(p.read_text()) or {}).get("sponsors", [])}
