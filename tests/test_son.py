"""Scam or Nah: pack validator, scout parsing/scoring, exhibit safety and recreations."""
import copy
import json
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
import yaml

from ddl.son import exhibits, pack as son, scout
from ddl.trends.collect import Item

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "stories" / "son" / "2026-12-11-bitcoin-atm" / "pack.json"
TODAY = date(2026, 12, 11)


@pytest.fixture
def p():
    return json.loads(EXAMPLE.read_text())


def test_example_pack_is_clean(p):
    assert son.validate(p, today=TODAY) == []


def test_backlog_is_big_and_well_formed():
    topics = yaml.safe_load((ROOT / "config/scam_or_nah/backlog.yaml").read_text())["topics"]
    assert len(topics) >= 140
    assert len({t["id"] for t in topics}) == len(topics)
    room = son.room()
    for t in topics:
        assert t["lean"] in ("scam", "sus", "nah", "open"), t["id"]
        assert t["cat"] in room["casting"], t["id"]
        assert t["kw"] and t["q"].lower().endswith("scam or nah?"), t["id"]


def test_every_cast_member_has_an_engine():
    for k, c in son.room()["cast"].items():
        assert c["job"] and c["engine"] and c["rules"], k


def test_stale_research_rejected(p):
    for s in p["sources"]:
        s["published"] = "2026-01-01"
    assert any("stale" in e for e in son.validate(p, today=TODAY))


def test_undated_source_rejected(p):
    del p["sources"][0]["published"]
    assert son.validate(p, today=TODAY)[0].startswith("schema")


def test_long_lines_and_hogging_rejected(p):
    sc = p["formats"]["long"]["scenes"]
    sc[0]["narration"] = " ".join(["word"] * 30)
    sc[1]["host"] = sc[2]["host"] = sc[0]["host"]
    errs = " ".join(son.validate(p, today=TODAY))
    assert "30 words" in errs and "in a row" in errs


def test_banned_filler_and_catchphrase_overuse(p):
    sc = p["formats"]["long"]["scenes"]
    sc[0]["narration"] = "In today's video we look at Bitcoin machines."
    gav = [s for s in sc if s["host"] == "gavelini"]
    gav[1]["narration"] = "ORDER! Again."
    errs = " ".join(son.validate(p, today=TODAY))
    assert "in today's video" in errs and "catchphrase 2 times" in errs


def test_number_without_source_rejected(p):
    s = next(s for s in p["formats"]["long"]["scenes"] if s.get("bit") and s["visual"]["type"] == "desk")
    s["bit"] = False
    s["narration"] = "Fees are 45 percent now."
    assert any("cites no source" in e for e in son.validate(p, today=TODAY))


def test_scam_needs_official_or_two_publishers(p):
    p["verdict"]["call"] = "scam"
    for r in p["verdict"]["reasons"]:
        r["sources"] = ["stateline"]
    for f in p["formats"].values():
        for s in f["scenes"]:
            if s["visual"]["type"] == "verdict" and "subject" not in s["visual"]:
                s["visual"]["call"] = "scam"
    assert any("SCAM verdict needs" in e for e in son.validate(p, today=TODAY))


def test_affiliate_only_on_nah(p):
    p["affiliate"] = [{"url": "https://example.com", "disclosure": "affiliate link"}]
    errs = son.validate(p, today=TODAY)
    assert any("only on NAH" in e for e in errs)


def test_verdict_must_match_and_gavelini_delivers(p):
    v = next(s for s in p["formats"]["long"]["scenes"] if s["visual"]["type"] == "verdict" and "subject" not in s["visual"])
    v["visual"]["call"] = "nah"
    v["host"] = "tonno"
    errs = " ".join(son.validate(p, today=TODAY))
    assert "pack verdict is 'sus'" in errs and "Gavelini delivers" in errs


def test_exhibit_rules():
    assert son.check_exhibit({"source": "screenshot", "page_url": "https://x.com", "caption": "c", "live_scam": True})
    assert son.check_exhibit({"source": "url", "image_url": "https://example.com/a.jpg", "basis": "public_domain_us_gov",
                              "caption": "c", "page_url": "https://example.com"})
    assert not son.check_exhibit({"source": "url", "image_url": "https://www.fda.gov/a.jpg", "basis": "public_domain_us_gov",
                                  "caption": "c", "page_url": "https://www.fda.gov/x"})
    assert son.check_exhibit({"source": "url", "image_url": "https://a.com/x.jpg", "basis": "press_kit", "caption": "c"})
    assert son.check_exhibit({"source": "recreation", "kind": "sms"})          # no text, no caption


def test_defang_and_gov():
    s = exhibits.defang("Pay at https://usps-redelivery.top/pay or call 1-800-555-0199")
    assert "hxxps://usps-redelivery[.]top/pay" in s and "0199" not in s and s.endswith("99")
    assert exhibits.gov_domain("https://www.ic3.gov/PSA") and not exhibits.gov_domain("https://ic3-gov.com")


def test_recreation_and_card_render(tmp_path):
    img = exhibits.recreation({"kind": "sms", "sender": "USPS", "text": "Your parcel is held. Pay $1.99 at usps-help.top"})
    assert img.width > 300 and img.height > 300
    path = tmp_path / "r.png"
    img.save(path)
    ex = exhibits.Exhibit("recreation", "original_recreation", str(path), credit="Recreation by Scam or Nah")
    for size in [(1920, 1080), (1080, 1920)]:
        c = exhibits.card(ex, size, "EXHIBIT A", "The text, recreated", "scam")
        assert c.size == size
    for kind in ("email", "popup"):
        assert exhibits.recreation({"kind": kind, "subject": "WARNING", "text": "Call now", "button": "Call"}).width > 100


def test_scout_html_list_and_scoring():
    html = ('<a href="/consumer-alerts/2026/12/that-home-warranty-letter-may-not-be-what-it-seems">That home warranty '
            'letter may not be what it seems</a><a href="/PSA/2026/psa260917">Scammers Impersonating Law Enforcement</a>')
    ftc = scout.parse_html_list(html, {"name": "FTC", "link_pattern": r"/consumer-alerts/(\d{4})/(\d{2})/[a-z0-9-]+",
                                       "base": "https://consumer.ftc.gov", "credibility": 0.95, "official": True})
    ic3 = scout.parse_html_list(html, {"name": "IC3", "link_pattern": r"/PSA/(\d{4})/[Pp][Ss][Aa](\d{6})",
                                       "base": "https://www.ic3.gov"})
    assert ftc[0].published.startswith("2026-12-01") and ftc[0].url.startswith("https://consumer.ftc.gov/")
    assert ic3[0].published.startswith("2026-09-17")
    cfg = yaml.safe_load((ROOT / "config/scam_or_nah/sources.yaml").read_text())
    backlog = yaml.safe_load((ROOT / "config/scam_or_nah/backlog.yaml").read_text())["topics"]
    now = datetime(2026, 12, 11, tzinfo=timezone.utc)
    items = ftc + [
        Item("Viral TikTok toll text scam hits drivers in 3 states", "rss:x", "https://a", published="2026-12-09T00:00:00+00:00", credibility=0.8),
        Item("Viral TikTok toll text scam hits drivers in three states", "rss:y", "https://b", published="2026-12-10T00:00:00+00:00", credibility=0.8),
        Item("FTC hosts webinar on report to Congress", "rss:z", "https://c", published="2026-12-10T00:00:00+00:00", credibility=0.95),
        Item("Old story", "rss:z", "https://d", published="2025-01-01T00:00:00+00:00"),
        Item("Undated story", "rss:z", "https://e"),
    ]
    rows = scout.score_items(items, cfg, backlog, now=now)
    titles = [r["title"] for r in rows]
    assert "Old story" not in titles and "Undated story" not in titles
    assert "toll-text" in rows[0]["matches"]
    assert any("home-warranty-letter" in r["matches"] for r in rows)
    md = scout.render_md(rows, backlog, "now")
    assert "toll-text" in md


def test_seo_review_pages_sink():
    cfg = yaml.safe_load((ROOT / "config/scam_or_nah/sources.yaml").read_text())
    assert scout.intrigue("TradeBrahma Review 2026: AI Bot Features, Pricing, Is It Legit?", cfg) < \
        scout.intrigue("Deepfake celebrity ads push a fake crypto app", cfg)
