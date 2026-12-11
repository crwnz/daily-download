"""Scam or Nah scout: find fresh, dated cases and match them to the topic backlog.

Pulls regulator alerts (FTC, FBI IC3), security/scam reporting, Google News searches and
Reddit's scam forums (as a signal only, never as a citation), keeps items from the last
`max_age_days`, scores them for intrigue + credibility + freshness, and tags each with the
backlog topics it matches. Writes state/son_shortlist.json and state/son_shortlist.md.

The writer uses this to (a) pick today's case and (b) find the dated "why now" hook for an
evergreen backlog topic.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

from .. import http
from ..trends.collect import Item, _iso, parse_feed

log = logging.getLogger(__name__)


# ------------------------------------------------------------------ collectors
def collect_rss(cfg: dict) -> list[Item]:
    out: list[Item] = []
    for f in cfg.get("rss", []):
        try:
            items = parse_feed(http.get(f["url"], retries=2).text, f["name"], f.get("credibility", 0.6), f.get("official", False))
            for i in items:
                i.extra["signal_only"] = bool(f.get("signal_only"))
            out += items
        except Exception as exc:  # noqa: BLE001
            log.warning("rss %s skipped: %s", f["name"], exc)
    return out


def collect_google_news(cfg: dict) -> list[Item]:
    g = cfg.get("google_news") or {}
    out: list[Item] = []
    for q in g.get("queries", []):
        url = f"{g['base']}?{urlencode({'q': q, **g.get('params', {})})}"
        try:
            items = parse_feed(http.get(url, retries=2).text, f"Google News: {q}", g.get("credibility", 0.6))
            for i in items:
                # Google News titles end with " - Publisher"; keep the publisher for credit.
                m = re.match(r"^(.*) - ([^-]{2,60})$", i.title)
                if m:
                    i.title, i.extra["publisher"] = m.group(1).strip(), m.group(2).strip()
                i.summary = ""            # Google's summary only repeats the title and publisher
                if any(b.lower() in i.extra.get("publisher", "").lower() for b in g.get("skip_publishers", [])):
                    continue
                if "site:" in q:          # official sites, found through Google News
                    i.official, i.credibility = True, max(i.credibility, 0.9)
                out.append(i)
        except Exception as exc:  # noqa: BLE001
            log.warning("google news %r skipped: %s", q, exc)
    return out


def _months(now: datetime, n: int = 2) -> list[str]:
    y, m, out = now.year, now.month, []
    for _ in range(n):
        out.append(f"{y:04d}{m:02d}")
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return out


def parse_html_list(html: str, spec: dict) -> list[Item]:
    """Pull dated alert links from an index page. Dates come from the URL itself."""
    out, seen = [], set()
    pat = re.compile(r'<a[^>]+href="(' + spec["link_pattern"] + r')"[^>]*>(.*?)</a>', re.S | re.I)
    for m in pat.finditer(html):
        href = m.group(1)
        title = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", m.group(m.lastindex))).strip()
        if not title or href in seen or len(title) < 12:
            continue
        seen.add(href)
        published = None
        g = m.groups()[1:3]
        try:
            if len(g[1] or "") == 6:          # IC3 style: psaYYMMDD
                published = _iso(datetime.strptime(g[1], "%y%m%d"))
            elif g[0] and g[1]:               # FTC style: /YYYY/MM/
                published = _iso(datetime(int(g[0]), int(g[1]), 1))
        except ValueError:
            pass
        url = href if href.startswith("http") else spec.get("base", "") + href
        out.append(Item(title=title, source=f"html:{spec['name']}", url=url, published=published,
                        credibility=spec.get("credibility", 0.8), official=spec.get("official", False),
                        extra={"date_precision": "day" if len(g[1] or "") == 6 else "month"}))
    return out


def collect_html_lists(cfg: dict, now: datetime | None = None) -> list[Item]:
    now = now or datetime.now(timezone.utc)
    out: list[Item] = []
    for spec in cfg.get("html_lists", []):
        urls = [spec["url"].format(yyyymm=ym) for ym in _months(now)] if "{yyyymm}" in spec["url"] else [spec["url"]]
        for u in urls:
            try:
                out += parse_html_list(http.get(u, retries=2).text, spec)
            except Exception as exc:  # noqa: BLE001
                log.warning("html list %s skipped: %s", spec["name"], exc)
    return out


COLLECTORS = {"rss": collect_rss, "google_news": collect_google_news, "html_lists": collect_html_lists}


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


# ------------------------------------------------------------------ scoring
def _term_re(term: str) -> re.Pattern:
    t = str(term).strip()
    term = str(term)
    if re.match(r"^\w", t) and re.search(r"\w$", t):
        return re.compile(r"\b" + re.escape(t) + r"\b", re.I)
    return re.compile(re.escape(term), re.I)


def intrigue(text: str, cfg: dict) -> float:
    rules = cfg.get("intrigue") or {}
    s = 0.0
    for term, w in {**rules.get("plus", {}), **rules.get("minus", {})}.items():
        if _term_re(term).search(text):
            s += w
    if "?" in text:
        s += 1
    return s


def blocked(text: str, cfg: dict) -> bool:
    return any(_term_re(b).search(text) for b in (cfg.get("intrigue") or {}).get("block", []))


def match_backlog(text: str, backlog: list[dict]) -> list[str]:
    hits = []
    for t in backlog:
        for kw in t.get("kw", []):
            if _term_re(kw).search(text):
                hits.append(t["id"])
                break
    return hits


def _norm(title: str) -> str:
    return " ".join(sorted(set(re.findall(r"[a-z0-9]{4,}", title.lower()))))[:120]


def score_items(items: list[Item], cfg: dict, backlog: list[dict], now: datetime | None = None) -> list[dict]:
    """Fresh, deduplicated, scored rows. Higher = better case for the show."""
    now = now or datetime.now(timezone.utc)
    max_age = timedelta(days=cfg.get("max_age_days", 21))
    rows: dict[str, dict] = {}
    for i in items:
        if not i.published:
            continue                      # undated = can't prove it's current; skip
        try:
            pub = datetime.fromisoformat(i.published.replace("Z", "+00:00"))
        except ValueError:
            continue
        if pub.tzinfo is None:
            pub = pub.replace(tzinfo=timezone.utc)
        age = now - pub
        # month-precision dates (FTC archive) count from the 1st; allow the whole month
        slack = timedelta(days=31) if i.extra.get("date_precision") == "month" else timedelta(0)
        if age > max_age + slack or age < -timedelta(days=1):
            continue
        text = f"{i.title} {i.summary}"
        if blocked(text, cfg):
            continue
        matches = match_backlog(text, backlog)
        fresh = max(0.0, 1 - age.days / max_age.days)
        s = 10 * fresh + 8 * i.credibility + 2.5 * intrigue(text, cfg) + (6 if matches else 0) + (3 if i.official else 0)
        key = _norm(i.title)
        row = rows.get(key)
        if row is None:
            rows[key] = row = {"title": i.title, "score": 0.0, "published": i.published[:10], "matches": [],
                               "summary": i.summary[:300], "sources": [], "official": i.official,
                               "signal_only": bool(i.extra.get("signal_only"))}
        row["score"] = max(row["score"], round(s, 1)) + (2 if row["sources"] else 0)   # repeats across outlets = momentum
        row["matches"] = sorted(set(row["matches"]) | set(matches))
        row["official"] = row["official"] or i.official
        row["signal_only"] = row["signal_only"] and bool(i.extra.get("signal_only"))
        row["published"] = max(row["published"], i.published[:10])
        row["sources"].append({"source": i.source, "url": i.url, "publisher": i.extra.get("publisher", ""),
                               "published": i.published[:10]})
    return sorted(rows.values(), key=lambda r: -r["score"])


def render_md(rows: list[dict], backlog: list[dict], generated: str, top: int = 40) -> str:
    by_id = {t["id"]: t for t in backlog}
    lines = [f"# Scam or Nah scout ({generated})", "",
             "Fresh, dated cases. Score = freshness + credibility + intrigue + backlog match.",
             "Reddit rows are *signal only*: find an official or reputable source before using them.", ""]
    lines += ["## Top fresh cases", ""]
    for r in rows[:top]:
        tag = " [official]" if r["official"] else " [signal only]" if r["signal_only"] else ""
        lines.append(f"### {r['score']:.0f} | {r['title']}{tag}")
        lines.append(f"newest: {r['published']}" + (f" · backlog: {', '.join(r['matches'])}" if r["matches"] else " · NEW (not in backlog)"))
        if r["summary"]:
            lines.append(r["summary"][:240])
        lines += [f"- {s['published']} {s['publisher'] or s['source']}: {s['url']}" for s in r["sources"][:4]] + [""]
    hot: dict[str, list[dict]] = {}
    for r in rows:
        for m in r["matches"]:
            hot.setdefault(m, []).append(r)
    lines += ["## Backlog topics with a fresh hook this window", ""]
    for tid, rs in sorted(hot.items(), key=lambda kv: -max(x["score"] for x in kv[1])):
        t = by_id.get(tid, {})
        best = max(rs, key=lambda x: x["score"])
        lines.append(f"- **{tid}**: {t.get('q', '')} (lean {t.get('lean', '?')}) <- {best['published']} \"{best['title']}\" {best['sources'][0]['url']}")
    return "\n".join(lines) + "\n"
