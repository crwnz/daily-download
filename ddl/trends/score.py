"""Group raw items into topics and score them 0-100 with a transparent heuristic.

The heuristic is deliberately simple and explainable. The writing session (Claude)
makes the final editorial call from the shortlist, so this only has to rank well
enough that good stories reach the top 10.
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone

from ..db import now
from .collect import Item

STOP = set("""a an the of to in on for and or but with at by from as is are was were be been it its this that
these those how why what who when where new says say said after over into about more than just your you we our
their they he she his her will can could would should may might not no yes up out off vs via amid""".split())


def _stem(w: str) -> str:
    for suf in ("ing", "ed", "es", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            return w[: -len(suf)]
    return w


def tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", text.lower().replace("\u2019s", "").replace("'s", ""))
    return {_stem(w) for w in words if w not in STOP and (len(w) > 2 or w in ("ai", "vr", "ar", "5g"))}


def topic_key(title: str) -> str:
    return " ".join(sorted(tokens(title)))[:200]


@dataclass
class Topic:
    title: str
    items: list[Item] = field(default_factory=list)
    toks: set[str] = field(default_factory=set)

    @property
    def sources(self) -> set[str]:
        return {i.source for i in self.items}


def cluster(items: list[Item], threshold: float = 0.34) -> list[Topic]:
    """Greedy single-pass clustering on title-token Jaccard similarity."""
    topics: list[Topic] = []
    for it in sorted(items, key=lambda i: -i.credibility):
        t = tokens(it.title)
        if not t:
            continue
        best, best_sim = None, 0.0
        for tp in topics:
            inter = len(t & tp.toks)
            sim = inter / len(t | tp.toks) if inter else 0.0
            if sim > best_sim:
                best, best_sim = tp, sim
        if best and best_sim >= threshold:
            best.items.append(it)
            best.toks |= t
        else:
            topics.append(Topic(title=it.title, items=[it], toks=set(t)))
    return topics


def _pillar(tp: Topic, pillars: dict) -> tuple[str | None, float]:
    text = " ".join([tp.title] + [i.summary for i in tp.items]).lower()
    best, hits = None, 0
    for key, p in pillars.items():
        n = sum(1 for kw in p["keywords"] if re.search(rf"\b{re.escape(kw)}\b", text))
        if n > hits:
            best, hits = key, n
    if best is None:
        return None, 0.15
    fit = min(1.0, 0.45 + 0.18 * hits)
    return best, fit if pillars[best].get("active") else min(fit, 0.25)


def _hours_old(tp: Topic, ref: datetime) -> float:
    ages = []
    for i in tp.items:
        if i.published:
            try:
                ages.append((ref - datetime.fromisoformat(i.published.replace("Z", "+00:00"))).total_seconds() / 3600)
            except ValueError:
                pass
    return min(ages) if ages else 24.0


def score_topic(tp: Topic, cfg: dict, ref: datetime | None = None) -> tuple[float, dict, str | None]:
    ref = ref or datetime.now(timezone.utc)
    sc = cfg["scoring"]
    pillar, fit = _pillar(tp, cfg["pillars"])
    n_sources = len({s.split(":")[0] if not s.startswith("rss:") else s for s in tp.sources})
    hn_points = max((i.metric for i in tp.items if i.source == "hn"), default=0)
    wiki_views = max((i.metric for i in tp.items if i.source == "wikipedia"), default=0)
    velocity = min(1.0, 0.2 * n_sources + 0.25 * math.log10(1 + hn_points) / 3 + 0.25 * math.log10(1 + wiki_views) / 6)
    cred_vals = sorted((i.credibility for i in tp.items), reverse=True)
    credibility = min(1.0, cred_vals[0] + (0.1 if len(cred_vals) > 1 and cred_vals[1] >= 0.7 else 0.0))
    if any(i.official for i in tp.items):
        credibility = max(credibility, 0.9)
    text = (tp.title + " " + " ".join(i.summary for i in tp.items)).lower()
    explain = 0.55 + (0.15 if re.search(r"\b(how|why|what|explained|inside|behind)\b", text) else 0) \
        + (0.1 if len(tp.items) >= 2 else 0) + (0.1 if any(len(i.summary) > 200 for i in tp.items) else 0)
    visual = {"ai_tech": 0.75, "internet": 0.65, "business": 0.7, "science": 0.8}.get(pillar or "", 0.35)
    unsafe = any(b in text for b in cfg.get("blocklist", []))
    safety = 0.0 if unsafe else 0.85
    age = _hours_old(tp, ref)
    fresh = max(0.0, 1 - age / sc.get("max_age_hours", 96))
    parts = {"channel_fit": fit, "velocity": velocity, "explainability": min(1.0, explain),
             "credibility": credibility, "visual_feasibility": visual, "saturation_inverse": 0.5,
             "advertiser_safety": safety, "freshness": fresh}
    total = sum(sc["weights"][k] * v for k, v in parts.items())
    for k, floor in sc.get("floors", {}).items():
        if parts[k] < floor:
            total = min(total, 10.0)
            parts.setdefault("rejected_by", k)
    parts = {k: (round(v, 3) if isinstance(v, float) else v) for k, v in parts.items()}
    return round(total, 1), parts, pillar


def upsert(con: sqlite3.Connection, topics: list[Topic], cfg: dict) -> list[dict]:
    """Write topics and their signals; return scored rows, best first."""
    ts = now()
    rows = []
    for tp in topics:
        total, parts, pillar = score_topic(tp, cfg)
        key = topic_key(tp.title)
        summary = next((i.summary for i in tp.items if i.summary), "")
        cur = con.execute("SELECT id, status FROM topics WHERE key=?", (key,)).fetchone()
        if cur:
            tid = cur["id"]
            con.execute("UPDATE topics SET last_seen=?, score=?, score_detail=? WHERE id=?",
                        (ts, total, json.dumps(parts), tid))
            status = cur["status"]
        else:
            tid = con.execute("INSERT INTO topics(key,title,summary,pillar,first_seen,last_seen,score,score_detail)"
                              " VALUES (?,?,?,?,?,?,?,?)",
                              (key, tp.title, summary, pillar, ts, ts, total, json.dumps(parts))).lastrowid
            status = "new"
        for i in tp.items:
            con.execute("INSERT OR IGNORE INTO signals(topic_id,source,url,published,metric,credibility,seen_at)"
                        " VALUES (?,?,?,?,?,?,?)", (tid, i.source, i.url, i.published, i.metric, i.credibility, ts))
        rows.append({"id": tid, "title": tp.title, "pillar": pillar, "score": total, "parts": parts,
                     "status": status, "sources": [{"source": i.source, "url": i.url, "published": i.published}
                                                   for i in tp.items][:8], "summary": summary})
    con.commit()
    return sorted(rows, key=lambda r: -r["score"])
