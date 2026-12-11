"""Scam or Nah commands: `python -m ddl.son.cli <command>`.

  scout                       fetch fresh dated cases -> state/son_shortlist.{json,md}
  backlog [--cat C] [--lean L] [--unused]   list topics from the backlog
  brief <topic-id>            print the writer's brief: topic, suggested cast, their engines, rules
  validate <pack.json>        check a pack (honesty, freshness, writing rules, exhibits)
  exhibits <pack.json> [--out DIR]   fetch/draw every exhibit, write cards + rights ledger
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

from .. import ROOT
from . import pack as packmod

CFG = ROOT / "config" / "scam_or_nah"
log = logging.getLogger("son")


def backlog() -> list[dict]:
    return yaml.safe_load((CFG / "backlog.yaml").read_text())["topics"]


def used_ids() -> set[str]:
    out = set()
    for p in (ROOT / "stories" / "son").glob("*/pack.json"):
        try:
            bid = json.loads(p.read_text())["case"].get("backlog_id")
            if bid:
                out.add(bid)
        except (ValueError, KeyError):
            pass
    return out


def cmd_scout(a) -> int:
    from . import scout
    cfg = yaml.safe_load((CFG / "sources.yaml").read_text())
    bl = backlog()
    rows = scout.score_items(scout.collect_all(cfg), cfg, bl)
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    st = ROOT / "state"
    st.mkdir(exist_ok=True)
    (st / "son_shortlist.json").write_text(json.dumps({"generated": now, "cases": rows[: a.top]}, indent=2))
    (st / "son_shortlist.md").write_text(scout.render_md(rows, bl, now, a.top))
    print(f"{len(rows)} fresh cases; top: {rows[0]['title'] if rows else 'none'}")
    return 0


def cmd_backlog(a) -> int:
    used = used_ids()
    for t in backlog():
        if (a.cat and t["cat"] != a.cat) or (a.lean and t["lean"] != a.lean) or (a.unused and t["id"] in used):
            continue
        mark = "x" if t["id"] in used else " "
        print(f"[{mark}] {t['id']:<32} {t['lean']:<5} {t['fmt']:<5} {t['q']}")
    return 0


def cmd_brief(a) -> int:
    t = next((x for x in backlog() if x["id"] == a.topic), None)
    if not t:
        print(f"no topic {a.topic!r}", file=sys.stderr)
        return 1
    R = packmod.room()
    hosts = ["gavelini", "phishino"] + [h for h in R["casting"].get(t["cat"], []) if h not in ("gavelini", "phishino")]
    print(f"# Brief: {t['q']}\n")
    for k in ("lean", "hook", "angle", "research", "exhibits", "fmt"):
        print(f"- **{k}**: {t.get(k)}")
    if t.get("fresh"):
        print(f"- **latest known hook**: {t['fresh']['date']} {t['fresh']['note']} ({t['fresh']['url']})")
    print("\n> lean is a hypothesis. Research first, then call it.\n\n## Suggested cast\n")
    for h in hosts:
        c = R["cast"][h]
        print(f"### {c['name']} ({h})\n- job: {c['job']}\n- engine: {c['engine']}")
        print("- rules: " + " / ".join(c["rules"]))
        print("- never: " + "; ".join(c.get("never", [])) + "\n")
    print("## Punch-up checklist\n" + "\n".join(f"- {x}" for x in R["style"]["techniques"]))
    return 0


def cmd_validate(a) -> int:
    errs = packmod.validate(packmod.load(a.pack))
    for e in errs:
        print(f"ERROR {e}")
    print("OK" if not errs else f"{len(errs)} problem(s)")
    return 1 if errs else 0


def cmd_exhibits(a) -> int:
    from .exhibits import card, resolve
    p = packmod.load(a.pack)
    story = Path(a.pack).parent
    out = Path(a.out or story / "exhibits")
    out.mkdir(parents=True, exist_ok=True)
    used: set[str] = set()
    ledger, failed = [], 0
    from ..render.style import SIZES
    for fmt, f in p["formats"].items():
        n = 0
        for s in f["scenes"]:
            v = s["visual"]
            if v["type"] != "exhibit":
                continue
            n += 1
            try:
                ex = resolve(v, fmt, out / "src", used, story)
            except Exception as exc:  # noqa: BLE001
                failed += 1
                print(f"FAIL {fmt}/{s['id']}: {exc}")
                continue
            label = v.get("label") or f"EXHIBIT {chr(64 + n)}"
            img = card(ex, SIZES[fmt], label, v.get("caption", ""), p["verdict"]["call"])
            dest = out / f"{fmt}_{s['id']}.png"
            img.save(dest)
            ledger.append({"format": fmt, "scene": s["id"], "card": str(dest), **ex.as_dict()})
            print(f"ok   {fmt}/{s['id']}: {ex.source} ({ex.basis}) -> {dest}")
    (out / "rights.json").write_text(json.dumps(ledger, indent=2))
    credits = sorted({e["credit"] for e in ledger if e["credit"]})
    (out / "credits.txt").write_text("Exhibits:\n" + "\n".join(f"- {c}" for c in credits) +
                                     "\nLogos and trademarks belong to their owners and are shown for identification only.\n")
    return 1 if failed else 0


def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    ap = argparse.ArgumentParser(prog="ddl.son.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scout"); s.add_argument("--top", type=int, default=40); s.set_defaults(fn=cmd_scout)
    s = sub.add_parser("backlog"); s.add_argument("--cat"); s.add_argument("--lean"); s.add_argument("--unused", action="store_true"); s.set_defaults(fn=cmd_backlog)
    s = sub.add_parser("brief"); s.add_argument("topic"); s.set_defaults(fn=cmd_brief)
    s = sub.add_parser("validate"); s.add_argument("pack"); s.set_defaults(fn=cmd_validate)
    s = sub.add_parser("exhibits"); s.add_argument("pack"); s.add_argument("--out"); s.set_defaults(fn=cmd_exhibits)
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
