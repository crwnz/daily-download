import pytest

from ddl import youtube


def test_upload_body_is_always_private():
    for synthetic in (True, False):
        body = youtube.upload_body({"title": "t", "description": "d", "contains_synthetic_media": synthetic})
        assert body["status"]["privacyStatus"] == "private"
        assert body["status"]["containsSyntheticMedia"] is synthetic


def test_publish_blocked_without_switch(con, monkeypatch):
    monkeypatch.setenv("DDL_ALLOW_PUBLISH", "false")
    with pytest.raises(youtube.PublishBlocked):
        youtube.publish(con, "abc", service=object())


def test_publish_blocked_without_approval(con, monkeypatch):
    monkeypatch.setenv("DDL_ALLOW_PUBLISH", "true")
    con.execute("INSERT INTO stories(id,series,pack_path,status,created_at,updated_at) VALUES ('s','the_download','p','uploaded_private','x','x')")
    con.execute("INSERT INTO uploads(story_id,format,video_id,content_hash,privacy,uploaded_at) VALUES ('s','long','vid1','h','private','x')")
    with pytest.raises(youtube.PublishBlocked):
        youtube.publish(con, "vid1", service=object())


def test_duplicate_upload_skipped(con, tmp_path):
    f = tmp_path / "v.mp4"
    f.write_bytes(b"same bytes")
    con.execute("INSERT INTO stories(id,series,pack_path,status,created_at,updated_at) VALUES ('s','the_download','p','rendered','x','x')")
    con.execute("INSERT INTO uploads(story_id,format,video_id,content_hash,privacy,uploaded_at) VALUES ('s','long','old',?,'private','x')",
                (youtube.file_hash(f),))

    class Boom:
        def videos(self):
            raise AssertionError("must not call the API for a duplicate")
    assert youtube.upload_private(con, "s", "long", str(f), {"title": "t", "description": "d"}, service=Boom()) == "old"


class FakeYT:
    def __init__(self):
        self.updates = []

    def videos(self):
        return self

    def list(self, **kw):
        return self._exec({"items": [{"status": {"containsSyntheticMedia": False}}]})

    def update(self, part, body):
        self.updates.append(body)
        return self._exec({"status": body["status"]})

    @staticmethod
    def _exec(v):
        class E:
            def execute(self_inner):
                return v
        return E()


def test_publish_after_approval_schedules(con, monkeypatch):
    from datetime import datetime, timedelta, timezone
    monkeypatch.setenv("DDL_ALLOW_PUBLISH", "true")
    con.execute("INSERT INTO stories(id,series,pack_path,status,created_at,updated_at) VALUES ('s','the_download','p','uploaded_private','x','x')")
    con.execute("INSERT INTO uploads(story_id,format,video_id,content_hash,privacy,uploaded_at) VALUES ('s','long','vid1','h','private','x')")
    youtube.record_approval(con, "vid1", "owner")
    yt = FakeYT()
    at = datetime.now(timezone.utc) + timedelta(days=1)
    st = youtube.publish(con, "vid1", at, service=yt)
    assert st["privacyStatus"] == "private" and st["publishAt"].endswith("Z")
    assert con.execute("SELECT status FROM stories WHERE id='s'").fetchone()[0] == "scheduled"
