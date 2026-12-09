"""SQLite access. Everything goes through connect() so tests can point at a temp file."""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from . import ROOT

DEFAULT_DB = ROOT / "state" / "ddl.sqlite"


def now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    path = Path(path or os.environ.get("DDL_DB", DEFAULT_DB))
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript((Path(__file__).parent / "schema.sql").read_text())
    return con


@contextmanager
def run_log(con: sqlite3.Connection, stage: str):
    """Record start/finish of a stage so failures are visible in the database and the logs."""
    cur = con.execute("INSERT INTO runs(stage, started_at) VALUES (?, ?)", (stage, now()))
    run_id = cur.lastrowid
    con.commit()
    detail: dict = {}
    try:
        yield detail
    except Exception as exc:  # noqa: BLE001 - we re-raise after logging
        con.execute("UPDATE runs SET finished_at=?, ok=0, detail=? WHERE id=?",
                    (now(), json.dumps({**detail, "error": repr(exc)}), run_id))
        con.commit()
        raise
    con.execute("UPDATE runs SET finished_at=?, ok=1, detail=? WHERE id=?",
                (now(), json.dumps(detail), run_id))
    con.commit()
