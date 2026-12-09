"""Collect candidate stories from free, permitted sources.

Each collector returns a list of Item dicts. A failing source is logged and skipped,
so one broken feed never stops the run.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Callable

import feedparser

from .. import http

log = logging.getLogger(__name__)


@dataclass
class Item:
    title: str
    source: str
    url: str | None = None
    summary: str = ""
    published: str | None = None      # ISO 8601 UTC
    metric: float = 0.0               # source-specific popularity number
    credibility: float = 0.5
    official: bool = False
    extra: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return asdict(self)


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _strip_html(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s or "")).strip()


def parse_feed(text: str, name: str, credibility: float, official: bool = False) -> list[Item]:
    feed = feedparser.parse(text)
    items = []
    for e in feed.entries:
        published = None
        for key in ("published", "updated"):
            if e.get(key):
                try:
                    published = _iso(parsedate_to_datetime(e[key]))
                except (TypeError, ValueError):
                    try:
                        published = _iso(datetime.fromisoformat(e[key].replace("Z", "+00:00")))
                    except ValueError:
                        pass
                break
        items.append(Item(title=_strip_html(e.get("title", "")), source=f"rss:{name}", url=e.get("link"),
                          summary=_strip_html(e.get("summary", ""))[:600], published=published,
                          credibility=credibility, official=official))
    return [i for i in items if i.title]


def collect_rss(cfg: dict) -> list[Item]:
    out: list[Item] = []
    for f in cfg.get("rss", []):
        try:
            r = http.get(f["url"])
            out += parse_feed(r.text, f["name"], f.get("credibility", 0.6), f.get("official", False))
        except Exception as exc:  # noqa: BLE001
            log.warning("rss %s skipped: %s", f["name"], exc)
    return out


def collect_hn(cfg: dict) -> list[Item]:
    c = cfg.get("hacker_news", {})
    if not c.get("enabled"):
        return []
    r = http.get("https://hn.algolia.com/api/v1/search", params={"tags": "front_page", "hitsPerPage": c.get("top_n", 60)})
    out = []
    for h in r.json().get("hits", []):
        out.append(Item(title=h.get("title") or "", source="hn", url=h.get("url") or f"https://news.ycombinator.com/item?id={h['objectID']}",
                        published=h.get("created_at"), metric=float(h.get("points") or 0),
                        credibility=c.get("credibility", 0.6), extra={"comments": h.get("num_comments", 0)}))
    return [i for i in out if i.title]


SKIP_WIKI = re.compile(r"^(Main_Page|Special:|Wikipedia:|Portal:|File:|Help:|Talk:|Category:|Template:|.*_\(disambiguation\))")


def collect_wikipedia(cfg: dict, day: datetime | None = None) -> list[Item]:
    """Most-viewed articles yesterday. A sudden spike is a strong, clean interest signal."""
    c = cfg.get("wikipedia_pageviews", {})
    if not c.get("enabled"):
        return []
    day = day or (datetime.now(timezone.utc) - timedelta(days=1))
    url = (f"https://wikimedia.org/api/rest_v1/metrics/pageviews/top/{c.get('project', 'en.wikipedia')}"
           f"/all-access/{day:%Y/%m/%d}")
    data = http.get(url).json()
    arts = data["items"][0]["articles"][: c.get("top_n", 200)]
    out = []
    for a in arts:
        if SKIP_WIKI.match(a["article"]):
            continue
        out.append(Item(title=a["article"].replace("_", " "), source="wikipedia",
                        url=f"https://en.wikipedia.org/wiki/{a['article']}", metric=float(a["views"]),
                        published=_iso(day), credibility=0.5, extra={"rank": a["rank"]}))
    return out


def gdelt_coverage(query: str, timespan: str = "24h") -> int:
    """How many distinct articles GDELT saw for a query in the window (0 on failure)."""
    words = [w for w in re.findall(r"[A-Za-z0-9]{4,}", query)][:4]
    if not words:
        return 0
    q = " ".join(f'"{w}"' if " " in w else w for w in words)
    try:
        r = http.get("https://api.gdeltproject.org/api/v2/doc/doc",
                     params={"query": q, "mode": "artlist", "format": "json", "maxrecords": 250, "timespan": timespan},
                     retries=2)
        return len(r.json().get("articles", []))
    except Exception as exc:  # noqa: BLE001
        log.info("gdelt skipped for %r: %s", query, exc)
        return 0


COLLECTORS: dict[str, Callable[[dict], list[Item]]] = {
    "rss": collect_rss,
    "hn": collect_hn,
    "wikipedia": collect_wikipedia,
}


def collect_all(cfg: dict) -> list[Item]:
    items: list[Item] = []
    for name, fn in COLLECTORS.items():
        try:
            got = fn(cfg)
            log.info("%s: %d items", name, len(got))
            items += got
        except Exception as exc:  # noqa: BLE001
            log.warning("collector %s failed: %s", name, exc)
    return items
