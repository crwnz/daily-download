import json
from datetime import datetime, timezone

from ddl import dashboard


def _seed(con):
    con.execute("INSERT INTO stories(id,series,pack_path,status,created_at,updated_at) VALUES "
                "('2026-01-01-secret-scoop','the_download','p','uploaded_private','2026-01-01T10:00:00+00:00','x')")
    con.execute("INSERT INTO uploads(story_id,format,video_id,content_hash,privacy,uploaded_at) VALUES "
                "('2026-01-01-secret-scoop','long','PRIVATEVID1','h1','private','2026-01-01T11:00:00+00:00')")
    con.execute("INSERT INTO renders(story_id,format,path,duration_s,qc_passed,created_at) VALUES "
                "('2026-01-01-secret-scoop','long','x.mp4',300,1,'2026-01-01T10:50:00+00:00')")
    con.execute("INSERT INTO runs(stage,started_at,finished_at,ok,detail) VALUES "
                "('produce:2026-01-01-secret-scoop','2026-01-01T10:00:00+00:00','2026-01-01T11:00:00+00:00',1,"
                "'{\"long\": {\"passed\": true, \"video_id\": \"PRIVATEVID1\"}}')")
    con.commit()


NOW = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)


def test_public_build_hides_unreleased_work(con):
    _seed(con)
    data = dashboard.collect(con, public=True, now=NOW)
    blob = json.dumps(data) + dashboard.render_html(data)
    assert "secret-scoop" not in blob and "secret scoop" not in blob.lower()
    assert "PRIVATEVID1" not in blob
    assert data["belt"] == [] and data["belt_hidden"] == {"uploaded_private": 1}
    assert data["shortlist"] == [] and data["workflows"] == []


def test_private_build_shows_story_and_statuses(con):
    _seed(con)
    gh = [{"workflow": "Produce", "status": "in_progress", "conclusion": None, "started": "2026-01-01T11:55:00Z",
           "updated": "2026-01-01T11:56:00Z", "event": "push", "url": "u"}]
    data = dashboard.collect(con, public=False, runs_gh=gh, now=NOW)
    agents = {a["id"]: a for a in data["agents"]}
    assert agents["editor"]["status"] == "working"
    assert agents["manager"]["status"] == "waiting"
    assert agents["analyst"]["status"] == "asleep"
    assert data["belt"][0]["status"] == "uploaded_private"
    assert "PRIVATEVID1" not in json.dumps(data)


def test_html_embeds_data_safely(con):
    data = dashboard.collect(con, public=True, now=NOW)
    data["feed"].append({"agent": "scout", "t": "x", "text": "</script><b>", "kind": "info"})
    html = dashboard.render_html(data)
    assert "</script><b>" not in html
