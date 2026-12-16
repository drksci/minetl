"""Imagery selection: the workings scale's rules (catalog/models/scales.yaml) and the site list, from committed gold."""
from __future__ import annotations

import json


import pytest
import yaml

from ama import config, scales
from ama.imagery import select as sel


# --- the workings scale (catalog/models/scales.yaml) ---------------------------------------------------------------

def test_expressions_refuse_anything_outside_the_subset():
    for bad in ("__import__('os')", "a.b()", "[1][0]", "x if y else z", "a and b", "lambda: 1", "a.b ** 2"):
        with pytest.raises((ValueError, SyntaxError)):
            scales.compile_expr(bad)


def test_unknown_never_promotes():
    env = {"a.n": None, "a.flag": None}
    assert not scales.evaluate("a.n >= 3", env)
    assert not scales.evaluate("!a.flag", env)
    assert scales.evaluate("a.n >= 3 || true", env)
    assert not scales.evaluate("(a.n + 1) >= 0", env)


def _row(wt, realm, presence="PRESENT", stated=None, positioned=0, depth=None, remediated=0):
    return {"working_type": wt, "realm": realm, "stated_presence": presence, "stated_count": stated, "positioned_count": positioned,
            "positioned_count_nearest": 0, "min_depth_m": depth, "max_depth_m": depth, "remediated_count": remediated}


@pytest.mark.parametrize("rows,depth,tier", [
    ([_row("SHAFT", "UNDERGROUND", stated=3)], None, 1),                                   # three openings
    ([_row("SHAFT", "UNDERGROUND")], 45.0, 1),                                             # one shaft, 45 m
    ([_row("ADIT", "UNDERGROUND")], None, 2),                                              # an adit
    ([_row("SHAFT", "UNDERGROUND")], 12.0, 2),                                             # a shaft of 12 m
    ([_row("SHAFT", "UNDERGROUND")], 4.0, 3),                                              # a shallow shaft
    ([_row("UNDERGROUND_UNSPECIFIED", "UNDERGROUND")], None, 3),                            # underground in words
    ([_row("PIT", "SURFACE")], 80.0, 4),                                                    # depth without an opening: surface
    ([_row("SHAFT", "UNDERGROUND", presence="ABSENT", stated=0)], None, 5),                # stated absent
    ([_row("SHAFT", "UNDERGROUND", stated=1, positioned=1, remediated=1)], 60.0, 5),       # remediated
    ([], 100.0, None),                                                                      # nothing said: unranked
])
def test_workings_tiers(rows, depth, tier):
    assert scales.tier("workings", scales.workings_inputs(rows, depth)) == tier


# --- the selection --------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def selected():
    s = sel.load_selection("qld-tsv-cooktown")
    chosen, funnel = sel.select(s)
    return s, chosen, funnel


def test_selection_is_in_the_window_abandoned_explorable_and_ranked(selected):
    s, chosen, funnel = selected
    w = s["window"]
    assert 0 < len(chosen) <= s["limit"] and funnel["qualifying"] >= len(chosen)
    for c in chosen:
        assert w["lat_min"] <= c["lat"] <= w["lat_max"] and w["lon_min"] <= c["lon"] <= w["lon_max"]
        assert c["status"] in s["status_in"] and c["openings"] >= 1 and c["workings_tier"] in s["tiers"]
    depths = [c["depth_m"] for c in chosen if c["depth_m"] is not None]
    assert depths == sorted(depths, reverse=True)
    assert [c["rank"] for c in chosen] == list(range(1, len(chosen) + 1))


def test_committed_list_is_current(selected):
    """data/imagery/selections/<id>.csv is regenerated, never edited: it equals a fresh run with the window, limit and
    named sites its .json records."""
    s, chosen, _ = selected
    meta = json.loads((sel.OUT / f"{s['id']}.json").read_text())
    if meta.get("include") or meta["limit"] != s["limit"] or meta["window"] != s["window"]:
        chosen, _ = sel.select(s, meta["window"], meta["limit"], include=meta.get("include"))
    assert (sel.OUT / f"{s['id']}.csv").read_text() == sel.to_csv(chosen)


def test_include_adds_named_qualifying_sites_after_the_limit(selected):
    s, chosen, _ = selected
    beyond, _ = sel.select(s, None, len(chosen) + 3)
    extra = [c["ama_id"] for c in beyond[len(chosen):]] + ["AMA-NOTASITE00"]
    out, funnel = sel.select(s, None, len(chosen), include=extra)
    assert [c["ama_id"] for c in out[:len(chosen)]] == [c["ama_id"] for c in chosen]
    assert [c["ama_id"] for c in out[len(chosen):]] == extra[:3]
    assert funnel["included"] == 3 and funnel["include_not_qualifying"] == 1
    assert [c["rank"] for c in out] == list(range(1, len(out) + 1))


def test_window_override_narrows(selected):
    s, chosen, _ = selected
    narrow, funnel = sel.select(s, sel.parse_window("-17.5,-17.0,145.0,145.5"), 1000)
    assert funnel["in_window"] < sel.select(s, None, 1000)[1]["in_window"]
    assert all(-17.5 <= c["lat"] <= -17.0 and 145.0 <= c["lon"] <= 145.5 for c in narrow)
    with pytest.raises(ValueError):
        sel.parse_window("1,0,2,3")


def test_scales_yaml_names_every_input_it_uses():
    doc = yaml.safe_load((config.CATALOG / "models" / "scales.yaml").read_text())["scales"]["workings"]
    env = scales.workings_inputs([], None)
    assert set(env) == set(doc["inputs"])
    for t in doc["tiers"]:
        scales.evaluate(t["when"], env)   # every input a rule names exists
