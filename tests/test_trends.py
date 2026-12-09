from datetime import datetime, timezone

from ddl.trends.collect import Item, parse_feed
from ddl.trends import score

RSS = """<?xml version="1.0"?><rss version="2.0"><channel><title>T</title>
<item><title>Nvidia unveils new AI chip for laptops</title><link>https://ex.com/a</link>
<pubDate>Tue, 08 Dec 2026 10:00:00 GMT</pubDate><description>&lt;p&gt;Nvidia said the chip...&lt;/p&gt;</description></item>
</channel></rss>"""


def test_parse_feed():
    items = parse_feed(RSS, "Ex", 0.8)
    assert items[0].title.startswith("Nvidia") and items[0].published.startswith("2026-12-08")
    assert "<p>" not in items[0].summary


def test_cluster_and_score(cfg, con):
    now = datetime(2026, 12, 8, 12, tzinfo=timezone.utc).isoformat()
    items = [Item("Nvidia unveils new AI chip for laptops", "rss:A", "u1", published=now, credibility=0.85),
             Item("Nvidia's new AI laptop chip unveiled", "rss:B", "u2", published=now, credibility=0.8),
             Item("Local team wins championship league final", "rss:C", "u3", published=now, credibility=0.8),
             Item("Mass shooting suspect named", "rss:D", "u4", published=now, credibility=0.9)]
    topics = score.cluster(items)
    assert len(topics) == 3
    rows = score.upsert(con, topics, cfg)
    by = {r["title"][:10]: r for r in rows}
    assert rows[0]["title"].startswith("Nvidia")
    assert by["Mass shoot"]["score"] <= 10          # unsafe for advertisers -> floored
    assert by["Local team"]["parts"]["channel_fit"] <= 0.25  # parked pillar


def test_upsert_dedupes(cfg, con):
    items = [Item("Apple sues startup over chip design", "rss:A", "u1", credibility=0.8)]
    score.upsert(con, score.cluster(items), cfg)
    score.upsert(con, score.cluster(items), cfg)
    assert con.execute("SELECT COUNT(*) FROM topics").fetchone()[0] == 1


def test_fresh_items_drops_old_and_audio():
    from datetime import datetime, timedelta, timezone
    from ddl.cli import fresh_items
    new = datetime.now(timezone.utc).isoformat()
    old = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    items = [Item("A brand new chip launch today", "rss:A", "https://x.com/a", published=new),
             Item("An old post from last month", "rss:A", "https://x.com/b", published=old),
             Item("Podcast episode about chips today", "rss:B", "https://www.bbc.co.uk/sounds/play/x", published=new),
             Item("Tech Life", "rss:B", "https://x.com/c", published=new)]
    assert [i.title for i in fresh_items(items, 96)] == ["A brand new chip launch today"]
