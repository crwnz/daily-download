-- One SQLite file (state/ddl.sqlite). Workflows run one at a time, so a single writer is safe.
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS topics (
  id            INTEGER PRIMARY KEY,
  key           TEXT UNIQUE NOT NULL,        -- normalized title, used for dedupe
  title         TEXT NOT NULL,
  summary       TEXT,
  pillar        TEXT,
  first_seen    TEXT NOT NULL,
  last_seen     TEXT NOT NULL,
  score         REAL,
  score_detail  TEXT,                        -- JSON of sub-scores
  status        TEXT NOT NULL DEFAULT 'new'  -- new | shortlisted | picked | rejected | produced | stale
);

CREATE TABLE IF NOT EXISTS signals (         -- one row per sighting of a topic in a source
  id          INTEGER PRIMARY KEY,
  topic_id    INTEGER NOT NULL REFERENCES topics(id),
  source      TEXT NOT NULL,                 -- rss:The Verge | hn | wikipedia | gdelt | youtube
  url         TEXT,
  published   TEXT,
  metric      REAL,                          -- points, pageviews, article count...
  credibility REAL,
  seen_at     TEXT NOT NULL,
  UNIQUE(topic_id, source, url)
);

CREATE TABLE IF NOT EXISTS stories (         -- a story pack being produced
  id          TEXT PRIMARY KEY,              -- e.g. 2026-12-10-nvidia-export-rules
  topic_id    INTEGER REFERENCES topics(id),
  series      TEXT NOT NULL,
  pack_path   TEXT NOT NULL,
  pack_hash   TEXT,
  status      TEXT NOT NULL DEFAULT 'written', -- written | voiced | rendered | qc_failed | uploaded_private | approved | scheduled | published | rejected
  stage_error TEXT,
  created_at  TEXT NOT NULL,
  updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sources_ledger (  -- every claim and the sources behind it
  id          INTEGER PRIMARY KEY,
  story_id    TEXT NOT NULL REFERENCES stories(id),
  claim       TEXT NOT NULL,
  status      TEXT NOT NULL,                 -- confirmed | reported | alleged | estimate | opinion | unverified
  source_urls TEXT NOT NULL                  -- JSON list
);

CREATE TABLE IF NOT EXISTS assets (          -- rights ledger
  id            INTEGER PRIMARY KEY,
  story_id      TEXT NOT NULL REFERENCES stories(id),
  kind          TEXT NOT NULL,               -- video | image | music | sfx | generated
  provider      TEXT NOT NULL,               -- pexels | pixabay | wikimedia | nasa | original | youtube_audio_library
  provider_id   TEXT,
  url           TEXT,
  author        TEXT,
  license       TEXT NOT NULL,
  attribution_required INTEGER NOT NULL DEFAULT 0,
  attribution_text TEXT,
  local_path    TEXT,
  used_in_scene INTEGER,
  fetched_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS renders (
  id          INTEGER PRIMARY KEY,
  story_id    TEXT NOT NULL REFERENCES stories(id),
  format      TEXT NOT NULL,                 -- long | short
  path        TEXT NOT NULL,
  duration_s  REAL,
  qc_passed   INTEGER,
  qc_report   TEXT,                          -- JSON
  created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS uploads (
  id            INTEGER PRIMARY KEY,
  story_id      TEXT NOT NULL REFERENCES stories(id),
  format        TEXT NOT NULL,
  video_id      TEXT UNIQUE,
  content_hash  TEXT UNIQUE NOT NULL,        -- duplicate guard: same file never uploaded twice
  privacy       TEXT NOT NULL,
  publish_at    TEXT,
  uploaded_at   TEXT NOT NULL,
  approved_at   TEXT,
  approved_by   TEXT
);

CREATE TABLE IF NOT EXISTS analytics (
  id          INTEGER PRIMARY KEY,
  video_id    TEXT NOT NULL,
  checkpoint  TEXT NOT NULL,                 -- 24h | 72h | 7d | weekly
  metrics     TEXT NOT NULL,                 -- JSON
  pulled_at   TEXT NOT NULL,
  UNIQUE(video_id, checkpoint)
);

CREATE TABLE IF NOT EXISTS runs (            -- log of every pipeline run, for monitoring
  id          INTEGER PRIMARY KEY,
  stage       TEXT NOT NULL,
  started_at  TEXT NOT NULL,
  finished_at TEXT,
  ok          INTEGER,
  detail      TEXT
);
