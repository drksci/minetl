"""The registry of the canonical model (SPEC-MODEL 4 to 6): attributes, rules, vocabularies, crosswalks, ids."""

from __future__ import annotations

import pytest

from ama import ids
from ama.model import crosswalk, registry
from ama.model.rules import names

REG = registry.load()


def test_every_attribute_has_storage_value_type_and_cardinality():
    assert REG.problems() == []


def test_attribute_and_rule_lookup_and_fingerprint():
    assert REG.attribute("site", "depth_m")["unit"] == "m"
    assert REG.rule("depth_consistency_v1")["version"] == 1
    with pytest.raises(KeyError):
        REG.attribute("site", "no_such_attribute")
    with pytest.raises(KeyError):
        REG.rule("no_such_rule")
    assert REG.fingerprint() == registry.Registry().fingerprint() and len(REG.fingerprint()) == 16


def test_every_rule_and_check_id_a_mapping_names_exists_and_every_vocabulary_exists():
    from ama.model import mapping2

    for prod in mapping2.format2_products():
        m = mapping2.load(prod)
        for spec in m.tables.values():
            for c in spec.get("checks") or []:
                assert c in REG.rules, (prod, c)
            for line in (spec.get("columns") or {}).values():
                for r in mapping2._refs(line, "rule"):
                    assert r in REG.rules, (prod, r)
    for (ent, aid), a in REG.attributes.items():
        v = a.get("vocabulary")
        if v and v in {p for p in REG._vocab}:
            assert REG.has_vocabulary(v)
    for cid, r in REG.rules.items():
        assert isinstance(r["version"], int), cid


def test_crosswalk_object_terms_all_exist():
    assert crosswalk.validate(REG) == []
    assert len(REG.crosswalk_files()) == 22


def test_crosswalk_lookup_shapes():
    m = crosswalk.lookup("au_qld_minocc.mine_status", " ABANDONED MINE ")
    assert (m.vocabulary, m.code, m.predicate, m.confidence) == ("site_status", "ABANDONED", "exact", 1.0)
    assert crosswalk.lookup("au_qld_minocc.mine_status", "MINERAL OCCURRENCE").predicate == "close"
    assert crosswalk.lookup("au_qld_minocc.mine_status", "NOT A STATUS") is crosswalk.UNMAPPED
    assert crosswalk.lookup("au_qld_minocc.mine_status", None) is crosswalk.UNMAPPED
    none = crosswalk.lookup("au_qld_minocc_db.general_deposit_model", "SEE COMMENTS")
    assert none.code is None and none.predicate == "none"  # a stated non-value, not a drift
    assert crosswalk.drift("au_qld_minocc.mine_status", ["ABANDONED MINE", "X", "X", None, ""]) == {"X": 2}


def test_new_id_kinds_and_segments():
    assert (
        str(ids.parse("ama://record/au-qld/minocc/578045"))
        and ids.parse("ama://record/au-qld/p/location/5").segments[-1] == "5"
    )
    assert ids.is_valid("ama://activity/au-qld/au_qld_minocc_db/production/12345/1")
    assert (
        ids.is_valid("ama://measure/au-qld/p/resources/9")
        and ids.is_valid("ama://party/au-qld/acme-pty-ltd")
        and ids.is_valid("ama://place/au-qld/mining_field/cooktown")
    )
    assert not ids.is_valid("ama://party/au-qld/a/b") and not ids.is_valid("ama://place/au-qld/x")
    assert ids.table_segment("Queensland/MINOCC 2017.mdb/Company reports") == "company-reports"
    assert ids.table_segment("12") == "12"
    assert (
        ids.row_segment("21371") == "21371"
        and ids.row_segment("x|1") != ids.row_segment("x-1")
        and ids.is_valid("ama://record/au-qld/p/t/" + ids.row_segment("X|1 Y"))
    )


def test_name_rules():
    assert names.name_key("Café  Mines (N.L.)") == "cafe-mines-n-l"
    long = names.name_key("A" * 100)
    assert len(long) <= 64 and long.startswith("a" * 40)
    assert names.name_fold("St. Mary’s  MINE") == "st mary s mine"
    assert [names.party_kind(n) for n in ["ACME MINING PTY LTD", "QUEENSLAND GOVERNMENT", "J SMITH", None]] == [
        "ORGANISATION",
        "GOVERNMENT",
        "PERSON",
        "UNKNOWN",
    ]
