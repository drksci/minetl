import json

import pytest

from ama import config, gold


def test_every_gold_country_and_region_has_a_name():
    idx = json.loads((config.DATA / "gold" / "index.json").read_text())
    assert idx["regions"] == "regions.json"
    reg = json.loads((config.DATA / "gold" / idx["regions"]).read_text())
    cnames = {c["code"]: c["name"] for c in reg["countries"]}
    rnames = {r["code"]: r for r in reg["regions"]}
    for e in idx["sites"]:
        if e["country"] is not None:
            assert cnames.get(e["country"]), e
        if e["admin1"] is not None:
            assert rnames[e["admin1"]]["name"] and rnames[e["admin1"]]["country"] == e["country"], e
    total = {c["code"]: c["sites"] for c in reg["countries"]}
    for code, n in total.items():
        placed = sum(r["sites"] for r in reg["regions"] if r["country"] == code)
        unplaced = next(c["unplaced"] for c in reg["countries"] if c["code"] == code)
        assert placed + unplaced == n == sum(e["rows"] for e in idx["sites"] if e["country"] == code)


def test_regions_is_deterministic_and_rejects_unnamed_codes():
    entries = [{"country": "AU", "admin1": "AU-WA", "rows": 3}, {"country": "AU", "admin1": None, "rows": 2}]
    assert gold.regions(entries) == gold.regions(list(reversed(entries)))
    with pytest.raises(ValueError):
        gold.regions([{"country": "AU", "admin1": "AU-ZZ", "rows": 1}])
