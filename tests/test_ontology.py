"""The universe of discourse in catalog/ontology is the vocabulary every rule refers to."""

from ama import config, schema


def test_every_vocabulary_is_well_formed():
    for name, voc in config.ontology().items():
        assert voc["name"] == name and voc["terms"], name
        for term, spec in voc["terms"].items():
            assert spec.get("label") or spec.get("name"), f"{name}.{term}"


def test_status_enum_is_the_ontology_status():
    terms = config.ontology("site_status")["terms"]
    assert list(terms) == schema.STATUS
    assert [t for t, s in terms.items() if s.get("legacy")] == schema.LEGACY_STATUS
    quinten = set(config.ontology("occurrence_status")["terms"])
    assert {s["quinten"] for s in terms.values()} <= quinten


def test_status_maps_only_use_ontology_terms():
    terms = set(config.ontology("site_status")["terms"])
    for sid in config.sources():
        used = set(config.mapping(sid).get("maps", {}).get("status", {}).values())
        assert used <= terms, f"{sid}: {used - terms}"


def test_working_types_have_a_group():
    for term, spec in config.ontology("working_type")["terms"].items():
        assert spec.get("group"), term


# ---- A1.4 B1: versions, groups, realms, bounds (docs/SPEC-ONTOLOGY.md sections 2 and 9)
def test_every_vocabulary_has_an_int_version():
    for name, voc in config.ontology().items():
        assert isinstance(voc.get("version"), int) and voc["version"] >= 1, name


def test_vocabulary_term_counts():
    onto = config.ontology()
    counts = {
        n: len(onto[n]["terms"]) for n in ("site_kind", "commodity", "commodity_group", "working_type", "working_realm")
    }
    assert counts == {"site_kind": 11, "commodity": 106, "commodity_group": 10, "working_type": 89, "working_realm": 5}


def test_commodity_groups_are_terms_and_all_used():
    com, groups = config.ontology("commodity"), config.ontology("commodity_group")
    used = {s["group"] for s in com["terms"].values()}
    assert all(s.get("group") for s in com["terms"].values())
    assert used == set(groups["terms"])


def test_commodity_names_have_no_conflicts():
    from ama import harmonise

    com = config.ontology("commodity")
    names = harmonise.commodity_names(com)  # raises when one name names two terms
    for name, terms in (com.get("compound_aliases") or {}).items():
        assert set(terms) <= set(com["terms"]), name
        assert names[name] == terms


def test_every_working_type_has_a_realm():
    realms = set(config.ontology("working_realm")["terms"])
    for term, spec in config.ontology("working_type")["terms"].items():
        assert spec.get("realm") in realms, term
    terms = config.ontology("working_type")["terms"]
    assert terms["DECLINE"]["realm"] == "UNDERGROUND" and terms["DECLINE"]["group"] == "UNDERGROUND_ACCESS"
    assert terms["TAILINGS"]["realm"] == "SURFACE" and terms["DRILLHOLE"]["realm"] == "EXPLORATION"


def test_feature_types_are_working_types():
    """The A1.3 feature_type values (SPEC section 9) are working_type terms, so sites and features share one vocabulary."""
    feature_types = [
        "SHAFT",
        "ADIT",
        "PIT",
        "OPEN_CUT",
        "DUMP",
        "TAILINGS",
        "COSTEAN",
        "SUBSIDENCE",
        "DECLINE",
        "OTHER",
    ]
    assert set(feature_types) <= set(config.ontology("working_type")["terms"])


def test_mining_era_bounds_ascend_without_overlap():
    bounded = [s for s in config.ontology("mining_era")["terms"].values() if "from_year" in s or "to_year" in s]
    assert len(bounded) == 9
    prev_end = None
    for s in bounded:
        a, b = s.get("from_year"), s.get("to_year")
        assert prev_end == a  # each era starts where the last one ended
        assert b is None or a is None or a < b
        prev_end = b
    assert prev_end is None  # the last era is open-ended


def test_site_kind_terms_carry_worked():
    terms = config.ontology("site_kind")["terms"]
    assert all(isinstance(s.get("worked"), bool) for s in terms.values())
    assert {t for t, s in terms.items() if s["worked"]} == {"MINE", "QUARRY", "WORKINGS", "TREATMENT"}
