import json

import pytest

from ddl import assets, metadata, qc
from ddl.render import compose


def test_captions_highlight_each_word(tmp_path):
    words = [{"word": w, "start": i * 0.4, "end": i * 0.4 + 0.3} for i, w in enumerate("one two three four five six".split())]
    out = tmp_path / "c.ass"
    compose.write_captions(words, out, "short", (124, 240, 190))
    text = out.read_text()
    assert text.count("Dialogue:") == 2 and "\\k" in text and "ONE" in text


def test_chapters_rules():
    log = [{"start": 0, "end": 12, "chapter": "Intro"}, {"start": 12, "end": 15, "chapter": "Too short"},
           {"start": 15, "end": 40, "chapter": "Middle"}, {"start": 40, "end": 70, "chapter": "End"}]
    ch = compose.chapters(log)
    assert ch[0]["start"] == 0 and len(ch) >= 3 and all(c["title"] != "Too short" for c in ch)


def test_wikimedia_license_filter():
    ok = ["CC0", "Public domain", "CC BY 4.0", "CC BY 2.0"]
    bad = ["CC BY-SA 4.0", "CC BY-NC 2.0", "CC BY-ND 3.0", "Fair use", ""]
    assert all(assets.WIKI_OK.match(x) for x in ok)
    assert not any(assets.WIKI_OK.match(x) for x in bad)


def test_credits_land_in_description(pack):
    m = {"format": "long", "chapters": [], "scenes": [{"asset": {"attribution_required": True, "attribution_text": "Photo by A, CC BY 4.0"}}]}
    meta = metadata.build(pack, m)
    assert "Photo by A, CC BY 4.0" in meta["description"] and "Sources" in meta["description"]


@pytest.mark.slow
def test_short_renders_and_passes_qc(pack, tmp_path, cfg):
    """End to end on the real renderer with the silent test voice (QC then fails only on silence)."""
    m = compose.render_format(pack, "short", tmp_path / "w", tmp_path / "o", pillar="ai_tech", tts_backend="test")
    assert m["duration"] > 5 and json.loads((tmp_path / "o" / "pipeline-self-test_short.json").read_text())
    rep = qc.run(pack, {**m, "description": m["metadata"]["description"]}, cfg["series"]["sixty_second"])
    fails = {c["message"].split()[0] for c in rep["checks"] if c["level"] == "fail"}
    assert fails <= {"loudness", "longest"}, rep


def test_alignment_survives_misheard_words():
    from ddl import align
    words = "Cloudflare moved its deadline to twenty twenty seven".split()
    heard = [{"word": w, "start": i * 0.5, "end": i * 0.5 + 0.4} for i, w in
             enumerate("cloud flare moved its deadline to 2027".split())]
    out = align._match(words, heard)
    assert out is not None and [o["word"] for o in out] == words
    assert all(out[i]["start"] <= out[i + 1]["start"] for i in range(len(out) - 1))
