import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
FIX = Path(__file__).parent / "fixtures"


@pytest.fixture
def pack():
    return json.loads((FIX / "pipeline-test-pack.json").read_text())


@pytest.fixture
def con(tmp_path, monkeypatch):
    monkeypatch.setenv("DDL_DB", str(tmp_path / "t.sqlite"))
    from ddl import db
    return db.connect()


@pytest.fixture
def cfg():
    from ddl.cli import cfg as load
    return load()
