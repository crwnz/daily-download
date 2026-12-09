import copy

from ddl import pack as P


def test_fixture_is_valid(pack):
    assert P.validate(pack) == []


def test_unknown_source_rejected(pack):
    p = copy.deepcopy(pack)
    p["claims"][0]["sources"] = ["s9"]
    assert any("unknown source" in e for e in P.validate(p))


def test_stat_without_source_rejected(pack):
    p = copy.deepcopy(pack)
    p["formats"]["long"]["scenes"][1].pop("sources")
    assert any("cites no source" in e for e in P.validate(p))


def test_slideshow_rejected(pack):
    p = copy.deepcopy(pack)
    for sc in p["formats"]["long"]["scenes"]:
        sc["visual"] = {"type": "stock", "query": "city"}
    assert any("visual types" in e for e in P.validate(p))


def test_long_short_script_rejected(pack):
    p = copy.deepcopy(pack)
    p["formats"]["short"]["scenes"][0]["narration"] = "word " * 200
    assert any("too long" in e for e in P.validate(p))
