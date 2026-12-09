"""Agent Town: a one-page dashboard of the pipeline, drawn as a little town of workers.

    python -m ddl.dashboard                 # full build -> site/index.html (add --json path for the raw data)
    python -m ddl.dashboard --public        # safe to host publicly: aggregates and published videos only

Data comes from the SQLite state file, the story packs, GitHub Actions run history (when
GITHUB_TOKEN + GITHUB_REPOSITORY are set) and YouTube channel stats (when the YT_* secrets are
set). Every outside call is optional: a missing secret or a failed request just leaves that
part of the page empty, the build never fails because of it.

Secrets are only ever used to make requests here; nothing secret is written to the output.
"""
from __future__ import annotations

import argparse
import base64
import json
import logging
import os
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import ROOT, db

log = logging.getLogger("ddl.dashboard")
TEMPLATE = ROOT / "dashboard" / "town.html"
ASSETS = ROOT / "dashboard" / "assets"

# Story status -> how far along the line it is (used for the conveyor belt).
STAGES = ["written", "voiced", "rendered", "uploaded_private", "approved", "scheduled", "published"]
PUBLIC_STATUSES = {"scheduled", "published"}

# Which GitHub workflow wakes which townsfolk.
WORKFLOW_AGENTS = {
    "Trends": ["scout"],
    "Produce": ["voice", "editor", "qc", "poster"],
    "Approve or reject": ["manager", "poster"],
    "Analytics": ["analyst"],
    "Tests": ["inspector"],
}

AGENTS = [
    # id, name, job, building, schedule
    ("scout", "Scout", "Trend scout", "Lookout Tower", "every 6h, :15 past (UTC)"),
    ("writer", "Quill", "Scriptwriter", "Writers' Cottage", "daily 11:47 UTC (Claude)"),
    ("factcheck", "Ledger", "Fact-checker", "Records Office", "with every script"),
    ("voice", "Echo", "Voice (Kokoro + Whisper)", "Sound Booth", "on new scripts"),
    ("editor", "Reel", "Video editor", "Cutting Room", "on new scripts"),
    ("qc", "Hawk", "Quality control", "Inspection Gate", "after every render"),
    ("poster", "Dispatch", "Uploader / poster", "Post Office", "after QC + on approval"),
    ("analyst", "Tally", "Analyst", "Observatory", "daily 13:30 UTC"),
    ("manager", "Boss", "Manager (you approve)", "Town Hall", "when you comment /approve"),
    ("inspector", "Bolt", "Test runner", "Workshop", "on every code change"),
]


def _iso(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _q(con, sql, args=()):
    return [dict(r) for r in con.execute(sql, args).fetchall()]


# ---------------------------------------------------------------- outside sources (optional)

def github_runs(limit: int = 60) -> list[dict]:
    token, repo = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not (token and repo):
        return []
    try:
        import requests
        r = requests.get(f"https://api.github.com/repos/{repo}/actions/runs", params={"per_page": limit},
                         headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
                         timeout=20)
        r.raise_for_status()
        return [{"workflow": w.get("name"), "status": w.get("status"), "conclusion": w.get("conclusion"),
                 "started": w.get("run_started_at") or w.get("created_at"), "updated": w.get("updated_at"),
                 "event": w.get("event"), "url": w.get("html_url")}
                for w in r.json().get("workflow_runs", [])]
    except Exception as e:  # noqa: BLE001 - optional source
        log.warning("GitHub runs unavailable: %s", e)
        return []


def youtube_stats(days: int = 28) -> dict:
    """Channel totals + daily views split by long-form vs Shorts. Empty dict if not connected."""
    if not os.environ.get("YT_REFRESH_TOKEN"):
        return {}
    out: dict = {}
    try:
        from .youtube import _service
        yt = _service()
        ch = yt.channels().list(part="statistics,snippet", mine=True).execute().get("items", [])
        if ch:
            s = ch[0]["statistics"]
            out["channel"] = {"title": ch[0]["snippet"].get("title"),
                              "subscribers": None if s.get("hiddenSubscriberCount") else int(s.get("subscriberCount", 0)),
                              "views": int(s.get("viewCount", 0)), "videos": int(s.get("videoCount", 0))}
    except Exception as e:  # noqa: BLE001
        log.warning("YouTube channel stats unavailable: %s", e)
    try:
        from .youtube import _service
        ya = _service("youtubeAnalytics", "v2")
        end = date.today()
        start = end - timedelta(days=days - 1)
        resp = ya.reports().query(ids="channel==MINE", startDate=start.isoformat(), endDate=end.isoformat(),
                                  metrics="views,estimatedMinutesWatched,subscribersGained",
                                  dimensions="day,creatorContentType", sort="day").execute()
        heads = [h["name"] for h in resp.get("columnHeaders", [])]
        daily: dict[str, dict] = {}
        for row in resp.get("rows") or []:
            r = dict(zip(heads, row))
            kind = {"SHORTS": "yt_shorts", "VIDEO_ON_DEMAND": "yt_long"}.get(r.get("creatorContentType"), "yt_other")
            d = daily.setdefault(r["day"], {})
            d[kind] = d.get(kind, 0) + int(r.get("views", 0))
            d[kind + "_min"] = d.get(kind + "_min", 0) + float(r.get("estimatedMinutesWatched", 0))
            d["subs"] = d.get("subs", 0) + int(r.get("subscribersGained", 0))
        out["daily"] = [{"day": (start + timedelta(days=i)).isoformat(), **daily.get((start + timedelta(days=i)).isoformat(), {})}
                        for i in range(days)]
    except Exception as e:  # noqa: BLE001
        log.warning("YouTube analytics unavailable: %s", e)
    return out


# ---------------------------------------------------------------- build the data

def collect(con, *, public: bool, runs_gh: list[dict] | None = None, yt: dict | None = None,
            now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    runs_gh = runs_gh if runs_gh is not None else []
    yt = yt if yt is not None else {}

    stories = _q(con, "SELECT id, status, series, created_at, updated_at, stage_error FROM stories ORDER BY created_at DESC")
    titles = {}
    for pj in (ROOT / "stories").glob("*/pack.json"):
        try:
            p = json.loads(pj.read_text())
            opts = (p.get("formats", {}).get("long") or {}).get("title_options") or []
            titles[p["id"]] = opts[0] if opts else (p.get("topic") or p["id"])
        except Exception:  # noqa: BLE001
            pass
    uploads = _q(con, "SELECT story_id, format, video_id, privacy, publish_at, uploaded_at, approved_at FROM uploads ORDER BY uploaded_at DESC")
    renders = _q(con, "SELECT story_id, format, duration_s, qc_passed, created_at FROM renders ORDER BY created_at DESC")
    db_runs = _q(con, "SELECT stage, started_at, finished_at, ok, detail FROM runs ORDER BY id DESC LIMIT 200")
    ledger = Counter(r["status"] for r in _q(con, "SELECT status FROM sources_ledger"))
    assets = Counter(r["provider"] for r in _q(con, "SELECT provider FROM assets"))
    analytics = _q(con, "SELECT video_id, checkpoint, metrics, pulled_at FROM analytics ORDER BY pulled_at DESC")
    topics_total = con.execute("SELECT COUNT(*) FROM topics").fetchone()[0]
    signals_total = con.execute("SELECT COUNT(*) FROM signals").fetchone()[0]
    sources_total = con.execute("SELECT COUNT(DISTINCT source) FROM signals").fetchone()[0]
    shortlist = _q(con, "SELECT title, score FROM topics WHERE status IN ('new','shortlisted') ORDER BY score DESC LIMIT 5")

    def visible(story_id: str) -> bool:
        st = next((s["status"] for s in stories if s["id"] == story_id), None)
        return (not public) or st in PUBLIC_STATUSES

    def story_label(sid: str) -> str:
        return titles.get(sid, sid) if visible(sid) else "an unreleased story"

    feed: list[dict] = []

    def add(agent, t, text, kind="info"):
        if t:
            feed.append({"agent": agent, "t": t, "text": text, "kind": kind})

    # ---- events from our own database
    for r in db_runs:
        d = {}
        try:
            d = json.loads(r["detail"] or "{}")
        except ValueError:
            pass
        if r["stage"] == "trends":
            if r["ok"] == 1:
                add("scout", r["finished_at"], f"Scanned {d.get('items', '?')} headlines, tracking {d.get('topics', '?')} topics")
            elif r["ok"] == 0:
                add("scout", r["finished_at"], "Trend scan failed", "bad")
        elif r["stage"].startswith("produce:"):
            sid = r["stage"].split(":", 1)[1]
            if r["ok"] == 0:
                add("editor", r["finished_at"], f"Production crashed on {story_label(sid)}", "bad")
                continue
            for fmt, res in (d or {}).items():
                if not isinstance(res, dict):
                    continue
                add("qc", r["finished_at"], f"{'Passed' if res.get('passed') else 'Failed'} the {fmt} cut of {story_label(sid)}",
                    "good" if res.get("passed") else "bad")
    for s in stories:
        add("writer", s["created_at"], f"Wrote {story_label(s['id'])}")
    for s in stories:
        n = con.execute("SELECT COUNT(*) FROM sources_ledger WHERE story_id=?", (s["id"],)).fetchone()[0]
        if n:
            add("factcheck", s["created_at"], f"Logged {n} claims with sources for {story_label(s['id'])}")
    seen_render = set()
    for r in renders:
        key = (r["story_id"], r["format"])
        if key in seen_render:
            continue
        seen_render.add(key)
        mins = f"{(r['duration_s'] or 0) / 60:.1f} min" if r["format"] == "long" else f"{(r['duration_s'] or 0):.0f}s"
        add("editor", r["created_at"], f"Cut a {mins} {'video' if r['format'] == 'long' else 'Short'}: {story_label(r['story_id'])}")
        add("voice", r["created_at"], f"Narrated the {r['format']} cut of {story_label(r['story_id'])}")
    for u in uploads:
        if visible(u["story_id"]):
            add("poster", u["uploaded_at"], f"Uploaded the {u['format']} cut privately for review")
        else:
            add("poster", u["uploaded_at"], f"Uploaded a {u['format']} cut privately for review")
        if u["approved_at"]:
            add("manager", u["approved_at"], f"Approved the {u['format']} cut of {story_label(u['story_id'])}", "good")
        if u["publish_at"] and visible(u["story_id"]):
            add("poster", u["publish_at"], f"Scheduled the {u['format']} cut to go live", "good")
    for a in analytics:
        add("analyst", a["pulled_at"], f"Pulled {a['checkpoint']} numbers for a live video")

    # ---- events from GitHub Actions
    for g in runs_gh:
        for agent in WORKFLOW_AGENTS.get(g["workflow"], []):
            if g["status"] != "completed":
                continue
            if g["conclusion"] == "failure":
                add(agent, g["updated"], f"{g['workflow']} run failed", "bad")
        if g["workflow"] == "Tests" and g["status"] == "completed":
            add("inspector", g["updated"], "All tests passed" if g["conclusion"] == "success" else "Tests failed",
                "good" if g["conclusion"] == "success" else "bad")

    feed.sort(key=lambda e: e["t"], reverse=True)

    # ---- per-agent status
    def latest_gh(agent):
        for g in runs_gh:  # newest first from the API
            if agent in WORKFLOW_AGENTS.get(g["workflow"], []):
                return g
        return None

    pending_review = [u for u in uploads if not u["approved_at"] and u["privacy"] == "private"]
    pending_stories = sorted({u["story_id"] for u in pending_review})
    published = [u for u in uploads if u["privacy"] == "public" or u["publish_at"]]
    qc_all = [r for r in renders if r["qc_passed"] is not None]
    qc_rate = round(100 * sum(1 for r in qc_all if r["qc_passed"]) / len(qc_all)) if qc_all else None
    today_iso = now.date().isoformat()
    wrote_today = any((s["created_at"] or "").startswith(today_iso) for s in stories)

    stats = {
        "scout": [("Topics tracked", topics_total), ("Sightings", signals_total), ("Sources", sources_total)],
        "writer": [("Scripts written", len(stories)), ("Today", "done" if wrote_today else "not yet")],
        "factcheck": [("Claims logged", sum(ledger.values())), ("Confirmed", ledger.get("confirmed", 0)),
                      ("Reported/other", sum(ledger.values()) - ledger.get("confirmed", 0))],
        "voice": [("Voiced cuts", len({(r["story_id"], r["format"]) for r in renders}))],
        "editor": [("Renders", len(renders)), ("Licensed clips/images", sum(assets.values())),
                   ("Top source", assets.most_common(1)[0][0] if assets else "none")],
        "qc": [("QC checks", len(qc_all)), ("Pass rate", f"{qc_rate}%" if qc_rate is not None else "n/a")],
        "poster": [("Uploads", len(uploads)), ("Live or scheduled", len(published)), ("Awaiting you", len(pending_review))],
        "analyst": [("Checkpoints pulled", len(analytics)),
                    ("Channel connected", "yes" if yt.get("channel") else "no")],
        "manager": [("Stories awaiting review", len(pending_stories)), ("Approved", sum(1 for u in uploads if u["approved_at"]))],
        "inspector": [],
    }

    agents = []
    for aid, name, job, building, schedule in AGENTS:
        mine = [e for e in feed if e["agent"] == aid]
        last = mine[0]["t"] if mine else None
        g = latest_gh(aid)
        status, note = "idle", ""
        if g and g["status"] in ("in_progress", "queued", "waiting", "requested", "pending"):
            status, note = "working", f"{g['workflow']} is running now"
            last = g["started"] or last
        elif mine and mine[0]["kind"] == "bad" and (_iso(mine[0]["t"]) or now) > now - timedelta(days=2):
            status, note = "trouble", mine[0]["text"]
        elif aid == "manager" and pending_stories:
            status, note = "waiting", f"{len(pending_stories)} {'story needs' if len(pending_stories) == 1 else 'stories need'} your review"
        elif last and (_iso(last) or now) < now - timedelta(days=3):
            status, note = "asleep", "Nothing to do lately"
        elif not last:
            status, note = "asleep", "Hasn't started yet"
        if aid == "inspector":
            ok = [g2 for g2 in runs_gh if g2["workflow"] == "Tests" and g2["status"] == "completed"]
            stats["inspector"] = [("Last test run", ok[0]["conclusion"] if ok else "n/a")]
        agents.append({"id": aid, "name": name, "job": job, "building": building, "schedule": schedule,
                       "status": status, "note": note, "last": last,
                       "stats": [{"label": k, "value": v} for k, v in stats.get(aid, [])],
                       "recent": [{"t": e["t"], "text": e["text"], "kind": e["kind"]} for e in mine[:4]]})

    # ---- conveyor belt: where each story is
    belt = []
    for s in stories[:12]:
        if public and s["status"] not in PUBLIC_STATUSES:
            continue
        belt.append({"title": titles.get(s["id"], s["id"]), "status": s["status"],
                     "stage": STAGES.index(s["status"]) if s["status"] in STAGES else -1,
                     "formats": sorted({u["format"] for u in uploads if u["story_id"] == s["id"]})})
    belt_hidden = Counter(s["status"] for s in stories if public and s["status"] not in PUBLIC_STATUSES)

    # ---- platforms
    daily = yt.get("daily", [])
    def tot(key):
        return sum(d.get(key, 0) for d in daily) if daily else None
    platforms = [
        {"key": "yt_long", "name": "YouTube", "sub": "Long-form", "live": True, "views_28d": tot("yt_long"),
         "minutes_28d": round(tot("yt_long_min")) if daily else None,
         "videos": sum(1 for u in published if u["format"] == "long")},
        {"key": "yt_shorts", "name": "YouTube", "sub": "Shorts", "live": True, "views_28d": tot("yt_shorts"),
         "minutes_28d": round(tot("yt_shorts_min")) if daily else None,
         "videos": sum(1 for u in published if u["format"] == "short")},
        {"key": "tiktok", "name": "TikTok", "sub": "coming soon", "live": False},
        {"key": "reels", "name": "Instagram", "sub": "Reels, coming soon", "live": False},
    ]

    return {
        "generated_at": now.replace(microsecond=0).isoformat(),
        "public": public,
        "channel": yt.get("channel"),
        "daily": daily,
        "platforms": platforms,
        "agents": agents,
        "feed": feed[:40],
        "belt": belt,
        "belt_hidden": dict(belt_hidden),
        "stages": STAGES,
        "pipeline": {"topics": topics_total, "stories": len(stories), "renders": len(renders),
                     "uploads": len(uploads), "published": len(published), "awaiting_review": len(pending_stories)},
        "shortlist": [] if public else [{"title": t["title"], "score": round(t["score"] or 0, 1)} for t in shortlist],
        "workflows": [] if public else [{k: g[k] for k in ("workflow", "status", "conclusion", "started", "url")}
                                        for g in runs_gh[:10]],
    }


def render_html(data: dict) -> str:
    html = TEMPLATE.read_text()
    fonts = "".join(
        f"@font-face{{font-family:'{fam}';font-style:{style};font-weight:{w};{extra}font-display:swap;"
        f"src:url(data:font/woff2;base64,{base64.b64encode((ASSETS / f).read_bytes()).decode()}) format('woff2')}}"
        for fam, style, w, extra, f in [
            ("Archivo", "normal", "100 900", "font-stretch:62% 125%;", "k3kQo8UDI-1M0wlSfdnoLg.woff2"),
            ("Instrument Serif", "italic", "400", "", "jizHRFtNs2ka5fXjeivQ4LroWlx-6zAjjH7M.woff2"),
            ("Instrument Serif", "normal", "400", "", "jizBRFtNs2ka5fXjeivQ4LroWlx-6zUTjg.woff2"),
            ("JetBrains Mono", "normal", "400 700", "", "tDbv2o-flEEny0FZhsfKu5WU4zr3E_BX0PnT8RD8yKwBNntkaToggR7BYRbKPxDcwg.woff2"),
        ])
    logo = "data:image/png;base64," + base64.b64encode((ASSETS / "logo-glasses.png").read_bytes()).decode()
    payload = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    return (html.replace("/*__FONTS__*/", fonts).replace("__LOGO__", logo)
                .replace("/*__DATA__*/null", payload))


def main(argv=None) -> int:
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(levelname)s %(name)s: %(message)s")
    ap = argparse.ArgumentParser(prog="ddl.dashboard")
    ap.add_argument("--public", action="store_true", help="only aggregates and published videos (safe to host publicly)")
    ap.add_argument("--out", default=str(ROOT / "site" / "index.html"))
    ap.add_argument("--json", default="")
    ap.add_argument("--offline", action="store_true", help="skip GitHub and YouTube calls")
    args = ap.parse_args(argv)
    con = db.connect()
    data = collect(con, public=args.public,
                   runs_gh=[] if args.offline else github_runs(),
                   yt={} if args.offline else youtube_stats())
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_html(data))
    if args.json:
        Path(args.json).write_text(json.dumps(data, indent=1))
    print(f"wrote {out} ({out.stat().st_size // 1024} KB), {len(data['agents'])} agents, {len(data['feed'])} events")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
