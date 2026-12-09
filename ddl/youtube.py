"""YouTube upload, approval-gated publishing and analytics.

Safety rules enforced here, not just in docs:
  * Every upload is created with privacyStatus=private, explicitly. (Since Nov 2026 the API
    defaults to public when privacy is missing.)
  * The same file is never uploaded twice (content hash stored with a UNIQUE constraint).
  * Publishing or scheduling refuses to run unless DDL_ALLOW_PUBLISH=true AND the video
    has an approval recorded.
"""
from __future__ import annotations

import hashlib
import logging
import os
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

from .db import now

log = logging.getLogger(__name__)
SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",          # upload + thumbnails
    "https://www.googleapis.com/auth/youtube",                 # change privacy / schedule after approval
    "https://www.googleapis.com/auth/yt-analytics.readonly",   # read our own analytics
]


class PublishBlocked(RuntimeError):
    pass


def file_hash(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _service(name="youtube", version="v3"):
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    creds = Credentials(None, refresh_token=os.environ["YT_REFRESH_TOKEN"], client_id=os.environ["YT_CLIENT_ID"],
                        client_secret=os.environ["YT_CLIENT_SECRET"], token_uri="https://oauth2.googleapis.com/token",
                        scopes=SCOPES)
    return build(name, version, credentials=creds, cache_discovery=False)


def upload_body(meta: dict) -> dict:
    """The request body. Kept separate so tests can prove privacy is always private."""
    return {
        "snippet": {"title": meta["title"], "description": meta["description"], "tags": meta.get("tags", []),
                    "categoryId": "28", "defaultLanguage": "en", "defaultAudioLanguage": "en"},
        "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False,
                   "containsSyntheticMedia": bool(meta.get("contains_synthetic_media"))},
    }


def upload_private(con: sqlite3.Connection, story_id: str, fmt: str, video: str, meta: dict,
                   thumbnail: str | None = None, service=None) -> str:
    digest = file_hash(video)
    dup = con.execute("SELECT video_id FROM uploads WHERE content_hash=?", (digest,)).fetchone()
    if dup:
        log.info("already uploaded as %s; skipping", dup["video_id"])
        return dup["video_id"]
    from googleapiclient.http import MediaFileUpload
    yt = service or _service()
    body = upload_body(meta)
    assert body["status"]["privacyStatus"] == "private"
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(video, chunksize=8 << 20, resumable=True, mimetype="video/mp4"))
    resp, tries = None, 0
    while resp is None:
        try:
            _, resp = req.next_chunk()
        except Exception as exc:  # noqa: BLE001 - resumable upload: retry the chunk with backoff
            tries += 1
            if tries > 6:
                raise
            log.warning("upload chunk failed (%s); retry %d", exc, tries)
            time.sleep(2 ** tries)
    vid = resp["id"]
    if resp.get("status", {}).get("privacyStatus") != "private":
        # Should never happen; fail loudly and lock it down.
        yt.videos().update(part="status", body={"id": vid, "status": {"privacyStatus": "private"}}).execute()
        raise RuntimeError(f"video {vid} came back {resp.get('status')}; forced to private")
    if thumbnail:
        try:
            from googleapiclient.http import MediaFileUpload as MFU
            yt.thumbnails().set(videoId=vid, media_body=MFU(thumbnail, mimetype="image/jpeg")).execute()
        except Exception as exc:  # noqa: BLE001 - custom thumbnails need a phone-verified channel
            log.warning("thumbnail not set (is the channel phone-verified?): %s", exc)
    con.execute("INSERT INTO uploads(story_id, format, video_id, content_hash, privacy, uploaded_at) VALUES (?,?,?,?,?,?)",
                (story_id, fmt, vid, digest, "private", now()))
    con.execute("UPDATE stories SET status='uploaded_private', updated_at=? WHERE id=?", (now(), story_id))
    con.commit()
    return vid


def record_approval(con: sqlite3.Connection, video_id: str, by: str) -> None:
    con.execute("UPDATE uploads SET approved_at=?, approved_by=? WHERE video_id=?", (now(), by, video_id))
    con.commit()


def publish(con: sqlite3.Connection, video_id: str, publish_at: datetime | None = None, service=None) -> dict:
    if os.environ.get("DDL_ALLOW_PUBLISH", "false").lower() != "true":
        raise PublishBlocked("publishing is switched off (DDL_ALLOW_PUBLISH is not 'true')")
    row = con.execute("SELECT * FROM uploads WHERE video_id=?", (video_id,)).fetchone()
    if not row or not row["approved_at"]:
        raise PublishBlocked(f"{video_id} has no recorded approval")
    status: dict = {"privacyStatus": "private"}
    if publish_at:
        if publish_at <= datetime.now(timezone.utc):
            raise ValueError("publish time must be in the future")
        status["publishAt"] = publish_at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    else:
        status["privacyStatus"] = "public"
    yt = service or _service()
    cur = yt.videos().list(part="status", id=video_id).execute()["items"][0]["status"]
    status["containsSyntheticMedia"] = cur.get("containsSyntheticMedia", False)
    status["selfDeclaredMadeForKids"] = False
    resp = yt.videos().update(part="status", body={"id": video_id, "status": status}).execute()
    final = resp["status"]
    con.execute("UPDATE uploads SET privacy=?, publish_at=? WHERE video_id=?",
                (final.get("privacyStatus"), final.get("publishAt"), video_id))
    con.execute("UPDATE stories SET status=?, updated_at=? WHERE id=?",
                ("scheduled" if publish_at else "published", now(), row["story_id"]))
    con.commit()
    return final


ANALYTICS_METRICS = ("views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,"
                     "subscribersGained,likes,comments,shares")


def pull_analytics(con: sqlite3.Connection, video_id: str, checkpoint: str, start: str, end: str, service=None) -> dict:
    import json
    ya = service or _service("youtubeAnalytics", "v2")
    resp = ya.reports().query(ids="channel==MINE", startDate=start, endDate=end, metrics=ANALYTICS_METRICS,
                              filters=f"video=={video_id}").execute()
    headers = [h["name"] for h in resp.get("columnHeaders", [])]
    row = (resp.get("rows") or [[0] * len(headers)])[0]
    metrics = dict(zip(headers, row))
    con.execute("INSERT OR REPLACE INTO analytics(video_id, checkpoint, metrics, pulled_at) VALUES (?,?,?,?)",
                (video_id, checkpoint, json.dumps(metrics), now()))
    con.commit()
    return metrics
