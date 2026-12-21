"""Unit tests for the pure harmonisation functions (docs/SPEC-ONTOLOGY.md section 9). No data."""

import pytest

from ama import config, harmonise as h


@pytest.mark.parametrize(
    "raw, want",
    [
        ("(SILVER", "SILVER"),
        ("SILVER)", "SILVER"),
        ("(SILVER)", "SILVER"),
        (" gold ", "GOLD"),
        ('"Copper', "COPPER"),
        ("Coal  -  black", "COAL - BLACK"),
        ("QUARTZ (LUMP FORM)", "QUARTZ (LUMP FORM)"),
        ("TERBIUM(III", "TERBIUM(III"),
        ("IV) OXIDE", "IV) OXIDE"),
        ("TUNGSTEN TRIOXIDE (WOLFRAMITE))", "TUNGSTEN TRIOXIDE (WOLFRAMITE))"),
    ],
)
def test_clean_token(raw, want):
    assert h.clean_token(raw) == want


COM = {
    "terms": {"AU": {"name": "Gold", "aliases": ["AURUM"]}, "ZN": {"name": "Zinc"}, "PB": {"name": "Lead"}},
    "compound_aliases": {"LEAD-ZINC": ["PB", "ZN"]},
}
NAMES = h.commodity_names(COM)


def test_commodity_names_conflicts_raise():
    with pytest.raises(ValueError):
        h.commodity_names({"terms": {"A": {"name": "X"}, "B": {"name": "x"}}})
    with pytest.raises(ValueError):
        h.commodity_names({"terms": {"A": {"name": "X"}}, "compound_aliases": {"X": ["A"]}})


def test_commodity_terms():
    spec = {"names": True, "map": {"GR": "STONE", "POWER": None, "TANB2O5": ["NB", "TA"], "GOLD": "XX"}}
    # the map beats names; a list expands; ~ is ignored; unmapped tokens are returned
    assert h.commodity_terms(["GOLD", "GR", "POWER", "TANB2O5", "ZINC", "WAT"], spec, NAMES) == (
        ["NB", "STONE", "TA", "XX", "ZN"],
        ["WAT"],
    )
    assert h.commodity_terms(["LEAD-ZINC", "AURUM"], spec, NAMES) == (["AU", "PB", "ZN"], [])
    # names are used only with names: true
    assert h.commodity_terms(["ZINC"], {"names": False, "map": {}}, NAMES) == ([], ["ZINC"])
    assert h.commodity_terms(["ZINC"], {"map": {}}, NAMES) == ([], ["ZINC"])


def test_tokens():
    assert h.tokens({"commodity_codes": ["au", " (Ag", "AU", ""]}, {"from": "commodity_codes"}) == ["AG", "AU"]
    assert h.tokens({"commodity_codes": None}, {"from": "commodity_codes"}) == []
    assert h.tokens({"commodities_raw": "Gold; Copper;;"}, {"from": "commodities_raw", "sep": ";"}) == [
        "COPPER",
        "GOLD",
    ]
    assert h.tokens({"commodities_raw": None}, {"from": "commodities_raw", "sep": ";"}) == []


def test_site_kind():
    rules = [
        {"when": {"a": ["x"], "b": ["y"]}, "then": "QUARRY"},
        {"when": {"a": ["x"]}, "then": "MINE"},
        {"when": {"b": [None]}, "then": "UNKNOWN"},
    ]
    assert h.site_kind({"a": "x", "b": "y"}, rules) == "QUARRY"  # first match wins
    assert h.site_kind({"a": "x", "b": "z"}, rules) == "MINE"  # an omitted column matches anything
    assert h.site_kind({"a": "q", "b": None}, rules) == "UNKNOWN"  # ~ matches null
    assert h.site_kind({"a": "q", "b": "z"}, rules) is None  # no match
    assert h.site_kind({"a": "q"}, rules) == "UNKNOWN"  # a missing column reads as null


def test_quarry_rule():
    assert h.quarry_rule("MINE", ["CONSTRUCTION"]) == "QUARRY"
    assert h.quarry_rule("MINE", ["CONSTRUCTION", "PRECIOUS"]) == "MINE"
    assert h.quarry_rule("MINE", []) == "MINE"
    assert h.quarry_rule("PROSPECT", ["CONSTRUCTION"]) == "PROSPECT"


def test_working_types():
    spec = {"from": "w", "sep": ";", "map": {"Adit": "ADIT", "Shaft": "SHAFT", "Both": ["ADIT", "SHAFT"], "None": None}}
    assert h.working_types({"w": "Adit; Shaft;"}, spec) == (["ADIT", "SHAFT"], [])
    assert h.working_types({"w": "Both"}, spec) == (["ADIT", "SHAFT"], [])  # a list value
    assert h.working_types({"w": "None"}, spec) == ([], [])  # ~
    assert h.working_types({"w": "Adit;Nope"}, spec) == (["ADIT"], ["Nope"])  # unmapped
    assert h.working_types({"w": None}, spec) == ([], [])
    assert h.working_types({"w": "Adit"}, None) == ([], [])
    assert h.working_types({"w": "Adit; Shaft"}, {"from": "w", "map": {"Adit; Shaft": "SHAFT"}}) == (
        ["SHAFT"],
        [],
    )  # no sep


def test_size_class():
    spec = {"basis": "deposit", "map": {"LARGE": 4, "Unknown": None}}
    assert h.size_class("LARGE", spec) == (4, "deposit", True)
    assert h.size_class("Unknown", spec) == (None, None, True)  # ~: known to be unknown
    assert h.size_class("HUGE", spec) == (None, None, False)  # unmapped
    assert h.size_class(None, spec) == (None, None, True)
    assert h.size_class("LARGE", None) == (None, None, True)  # source with no size field


@pytest.mark.parametrize(
    "year, want",
    [
        (1849, "EARLY_INDUSTRIAL"),
        (1850, "MID_INDUSTRIAL"),
        (1944, "LATE_INDUSTRIAL"),
        (1945, "POST_WAR"),
        (2009, "MODERN"),
        (2010, "CONTEMPORARY"),
        (None, None),
        (499, "ANCIENT"),
        (500, "MEDIEVAL"),
    ],
)
def test_era(year, want):
    assert h.era(year, config.ontology("mining_era")) == want


def test_apply_end_to_end():
    vocab = {n: config.ontology(n) for n in ("commodity", "site_kind", "size_class", "mining_era", "working_type")}
    mapping = {
        "harmonise": {
            "site_kind": {"rules": [{"when": {"site_class_raw": ["Mine"]}, "then": "MINE"}]},
            "commodity": {"from": "commodity_codes", "names": False, "map": {"GVL": "GRAVEL", "XX": None}},
            "size_class": {"basis": "deposit", "map": {"S": 2}},
            "working_type": {"from": "working_type_raw", "map": {"Shaft": "SHAFT", "Pit": "PIT"}},
        }
    }
    row = {
        "site_class_raw": "Mine",
        "commodity_codes": ["GVL", "XX"],
        "size_class_raw": "S",
        "working_type_raw": "Shaft",
        "discovery_year": 1900,
    }
    out, problems = h.apply_checked(row, mapping, vocab)
    assert (out["site_kind"], out["commodity_symbols"], out["commodity_groups"]) == (
        "QUARRY",
        ["GRAVEL"],
        ["CONSTRUCTION"],
    )
    assert (out["working_types"], out["working_realms"], out["size_class"], out["size_basis"], out["era"]) == (
        ["SHAFT"],
        ["UNDERGROUND"],
        2,
        "deposit",
        "LATE_INDUSTRIAL",
    )
    assert not any(problems.values()) and h.apply(row, mapping, vocab) == out
    assert row.get("site_kind") is None  # the input is not mutated
    out, problems = h.apply_checked(
        {"site_class_raw": "?", "commodity_codes": ["ZZ"], "size_class_raw": "Q", "working_type_raw": "Bore"},
        mapping,
        vocab,
    )
    assert out["site_kind"] == "UNKNOWN" and problems == {
        "no_rule": True,
        "unmapped_tokens": ["ZZ"],
        "unmapped_working": ["Bore"],
        "unmapped_size": True,
    }
