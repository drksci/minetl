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
