"""Command line entry point: `python -m ddl.cli <command>`. Every workflow calls this."""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import datetime
from pathlib import Path

import yaml

from . import ROOT, db, pack as packmod, qc
from .db import now

log = logging.getLogger("ddl")


def cfg() -> dict:
    c = yaml.safe_load((ROOT / "config" / "channel.yaml").read_text())
    c.update(yaml.safe_load((ROOT / "config" / "sources.yaml").read_text()))
    return c


def cmd_trends(args) -> int:
    from .trends import collect, score
    c = cfg()
    con = db.connect()
    with db.run_log(con, "trends") as detail:
        items = collect.collect_all(c)
        items = fresh_items(items, c["scoring"].get("max_age_hours", 96))
        topics = score.cluster(items)
        rows = score.upsert(con, topics, c)
        top = [r for r in rows if r["status"] in ("new", "shortlisted")][: args.top]
        for r in top[:3]:
            r["gdelt_articles_24h"] = collect.gdelt_coverage(r["title"])
        detail.update(items=len(items), topics=len(topics))
    state = ROOT / "state"
    state.mkdir(exist_ok=True)
    (state / "shortlist.json").write_text(json.dumps({"generated": now(), "topics": top}, indent=2))
    lines = [f"# Topic shortlist ({now()})", "", "Score is 0-100. The writing session makes the final call.", ""]
    for r in top:
        lines.append(f"## {r['score']:.0f} | {r['title']}  (topic {r['id']}, {r['pillar'] or 'no pillar'})")
        if r["summary"]:
            lines.append(r["summary"][:300])
        lines += [f"- {s['source']}: {s['url']}" for s in r["sources"][:5]] + [""]
    (state / "shortlist.md").write_text("\n".join(lines))
    print(f"{len(items)} items -> {len(topics)} topics; top: {top[0]['title'] if top else 'none'}")
    return 0


SKIP_URL = ("bbc.co.uk/sounds", "/podcast", "/video/", "/live/")


def fresh_items(items, max_age_hours: float):
    """Drop stale feed entries (feeds often list years of posts), audio/video pages and bare titles."""
    from datetime import datetime, timedelta, timezone
    cutoff = datetime.now(timezone.utc) - timedelta(hours=max_age_hours)
    keep = []
    for i in items:
        if i.url and any(s in i.url for s in SKIP_URL):
            continue
        if len(i.title.split()) < 4 and i.source != "wikipedia":
            continue
        if i.published:
            try:
                if datetime.fromisoformat(i.published.replace("Z", "+00:00")) < cutoff:
                    continue
            except ValueError:
                pass
        keep.append(i)
    return keep


def cmd_validate(args) -> int:
    bad = 0
    for p in args.packs:
        errs = packmod.validate(packmod.load(p))
        print(f"{p}: {'OK' if not errs else 'INVALID'}")
        for e in errs:
            print("  -", e)
        bad += bool(errs)
    return 1 if bad else 0


def _recent_sequences(con, limit=10) -> list[list[str]]:
    rows = con.execute("SELECT qc_report FROM renders WHERE qc_passed=1 ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [json.loads(r["qc_report"]).get("sequence", []) for r in rows]


def produce(story_dir: Path, *, formats=None, tts=None, upload=True) -> dict:
    from .render.compose import render_format
    c = cfg()
    p = packmod.load(story_dir / "pack.json")
    errs = packmod.validate(p)
    con = db.connect()
    ts = now()
    con.execute("INSERT INTO stories(id, series, pack_path, pack_hash, status, created_at, updated_at) VALUES (?,?,?,?,?,?,?)"
                " ON CONFLICT(id) DO UPDATE SET pack_hash=excluded.pack_hash, updated_at=excluded.updated_at",
                (p["id"], p["series"], str(story_dir / "pack.json"), packmod.pack_hash(p), "written", ts, ts))
    con.commit()
    if errs:
        con.execute("UPDATE stories SET status='qc_failed', stage_error=? WHERE id=?", (json.dumps(errs), p["id"]))
        con.commit()
        raise SystemExit("pack invalid:\n  " + "\n  ".join(errs))
    for cl in p["claims"]:
        con.execute("INSERT INTO sources_ledger(story_id, claim, status, source_urls) VALUES (?,?,?,?)",
                    (p["id"], cl["text"], cl["status"],
                     json.dumps([s["url"] for s in p["sources"] if s["id"] in cl["sources"]])))
    pillar = p.get("pillar")
    work, out = ROOT / "work" / p["id"], ROOT / "out" / p["id"]
    music = next(iter(sorted((ROOT / "assets" / "music").glob("*.mp3"))), None) if (ROOT / "assets" / "music").exists() else None
    results = {}
    with db.run_log(con, f"produce:{p['id']}") as detail:
        for fmt in formats or list(p["formats"]):
            series = c["series"]["sixty_second" if fmt == "short" else p["series"]]
            m = render_format(p, fmt, work, out, pillar=pillar, tts_backend=tts, music=music)
            report = qc.run(p, m, series, _recent_sequences(con))
            report["sequence"] = [s["type"] for s in m["scenes"]]
            for s in m["scenes"]:
                a = s["asset"]
                con.execute("INSERT INTO assets(story_id, kind, provider, provider_id, url, author, license, attribution_required,"
                            " attribution_text, local_path, used_in_scene, fetched_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                            (p["id"], a["kind"], a["provider"], a["provider_id"], a["url"], a["author"], a["license"],
                             int(a["attribution_required"]), a["attribution_text"], a["local_path"], None, now()))
            con.execute("INSERT INTO renders(story_id, format, path, duration_s, qc_passed, qc_report, created_at) VALUES (?,?,?,?,?,?,?)",
                        (p["id"], fmt, m["video"], m["duration"], int(report["passed"]), json.dumps(report), now()))
            con.commit()
            (out / f"{p['id']}_{fmt}_qc.json").write_text(json.dumps(report, indent=2))
            vid = None
            if report["passed"] and upload and os.environ.get("YT_REFRESH_TOKEN"):
                from . import youtube
                vid = youtube.upload_private(con, p["id"], fmt, m["video"], m["metadata"], m.get("thumbnail"))
            results[fmt] = {"manifest": m, "qc": report, "video_id": vid}
            detail[fmt] = {"passed": report["passed"], "video_id": vid}
        status = "uploaded_private" if all(r["video_id"] for r in results.values()) else \
            ("rendered" if all(r["qc"]["passed"] for r in results.values()) else "qc_failed")
        con.execute("UPDATE stories SET status=?, updated_at=? WHERE id=?", (status, now(), p["id"]))
        con.commit()
    (out / "review.md").write_text(review_markdown(p, results))
    return results


def review_markdown(p: dict, results: dict) -> str:
    """Body of the GitHub issue you approve from."""
    L = [f"## {p['topic']}", "", f"**Why now:** {p['why_now']}", f"**Angle:** {p['angle']}",
         f"**Research confidence:** {p.get('confidence', 'n/a')}", ""]
    if p.get("unresolved"):
        L += ["**Unresolved:**"] + [f"- {u}" for u in p["unresolved"]] + [""]
    for fmt, r in results.items():
        m, q = r["manifest"], r["qc"]
        L.append(f"### {fmt.title()} ({m['duration']:.0f}s) {'passed QC' if q['passed'] else 'FAILED QC'}")
        if r["video_id"]:
            L.append(f"Watch (private): https://studio.youtube.com/video/{r['video_id']}/edit")
        else:
            L.append("Watch: download the `videos` file from this run's Actions page (YouTube not connected yet).")
        sheet = Path(m.get("sheet") or "")
        if sheet.name:
            L.append(f"![{fmt} scenes](../blob/main/previews/{p['id']}/{sheet.name}?raw=true)")
        L.append(f"**Title:** {m['metadata']['title']}")
        L += [f"- {c['level'].upper()}: {c['message']}" for c in q["checks"] if c["level"] != "pass"] or ["- all checks passed"]
        L.append("")
    L += ["### Claims and sources"] + [f"- [{c['status']}] {c['text']} ({', '.join(c['sources'])})" for c in p["claims"]]
    L += [""] + [f"- {s['id']}: {s['publisher']} {s['url']}" for s in p["sources"]]
    L += ["", "---", "Reply with one of:", "`/approve` publish now, `/approve 2026-12-12T15:00-05:00` schedule,",
          "`/changes <what to fix>` send back, `/reject <why>` drop it."]
    return "\n".join(L)


def cmd_produce(args) -> int:
    dirs = [ROOT / "stories" / s for s in args.stories] if args.stories else pending()
    if not dirs:
        print("nothing to produce")
        return 0
    failed = 0
    for d in dirs:
        try:
            res = produce(d, formats=args.formats, tts=args.tts, upload=not args.no_upload)
            failed += not all(r["qc"]["passed"] for r in res.values())
            print(d.name, {k: (v["qc"]["passed"], v["video_id"]) for k, v in res.items()})
        except SystemExit as e:
            print(d.name, "invalid:", e)
            failed += 1
    return 1 if failed else 0


def pending() -> list[Path]:
    con = db.connect()
    out = []
    for pj in sorted((ROOT / "stories").glob("*/pack.json")):
        p = packmod.load(pj)
        row = con.execute("SELECT pack_hash, status FROM stories WHERE id=?", (p["id"],)).fetchone()
        if row is None or (row["pack_hash"] != packmod.pack_hash(p) and row["status"] not in ("published", "scheduled")):
            out.append(pj.parent)
    return out


def cmd_decide(args) -> int:
    """Handle an approval comment: /approve [when] | /changes ... | /reject ..."""
    from . import youtube
    con = db.connect()
    text = args.comment.strip()
    vids = [r["video_id"] for r in con.execute("SELECT video_id FROM uploads WHERE story_id=?", (args.story,)).fetchall()]
    if text.startswith("/approve"):
        when = text[len("/approve"):].strip()
        at = datetime.fromisoformat(when) if when else None
        for v in vids:
            youtube.record_approval(con, v, args.by)
            print(v, youtube.publish(con, v, at))
    elif text.startswith(("/changes", "/reject")):
        status = "rejected" if text.startswith("/reject") else "written"
        con.execute("UPDATE stories SET status=?, stage_error=?, updated_at=? WHERE id=?", (status, text, now(), args.story))
        con.commit()
        print(args.story, "->", status)
    else:
        print("not a command; ignoring")
    return 0


def cmd_analytics(args) -> int:
    from datetime import date, timedelta
    from . import youtube
    con = db.connect()
    rows = con.execute("SELECT video_id, COALESCE(publish_at, approved_at) AS live FROM uploads WHERE privacy IN ('public') "
                       "OR publish_at IS NOT NULL").fetchall()
    for r in rows:
        if not r["live"]:
            continue
        live = datetime.fromisoformat(r["live"].replace("Z", "+00:00")).date()
        age = (date.today() - live).days
        for cp, days in (("24h", 1), ("72h", 3), ("7d", 7)):
            if age >= days and not con.execute("SELECT 1 FROM analytics WHERE video_id=? AND checkpoint=?", (r["video_id"], cp)).fetchone():
                youtube.pull_analytics(con, r["video_id"], cp, live.isoformat(), (live + timedelta(days=days)).isoformat())
    return 0


def main(argv=None) -> int:
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    ap = argparse.ArgumentParser(prog="ddl")
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("trends", help="collect and score topics, write state/shortlist.md")
    t.add_argument("--top", type=int, default=15)
    t.set_defaults(fn=cmd_trends)
    v = sub.add_parser("validate", help="check story packs")
    v.add_argument("packs", nargs="+")
    v.set_defaults(fn=cmd_validate)
    p = sub.add_parser("produce", help="render, check and privately upload stories")
    p.add_argument("stories", nargs="*", help="story ids under stories/ (default: all new or changed)")
    p.add_argument("--formats", nargs="*", choices=["long", "short"])
    p.add_argument("--tts", choices=["kokoro", "espeak", "test"])
    p.add_argument("--no-upload", action="store_true")
    p.set_defaults(fn=cmd_produce)
    d = sub.add_parser("decide", help="apply an approval comment")
    d.add_argument("story")
    d.add_argument("comment")
    d.add_argument("--by", default="owner")
    d.set_defaults(fn=cmd_decide)
    a = sub.add_parser("analytics", help="pull 24h/72h/7d analytics for live videos")
    a.set_defaults(fn=cmd_analytics)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
