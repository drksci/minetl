import pytest
from pydantic import TypeAdapter

from minetl.core.errors import IdError
from minetl.core.ids import Kind, Urn, from_urn, path_to_source_id, source_id_to_path, to_urn

VALID = [
    "urn:minetl:dataset:registry",
    "urn:minetl:source:au/qld/minocc",
    "urn:minetl:table:sources/au/qld/minocc/harmonised",
    "urn:minetl:edition:2026-12-21.1",
    "urn:minetl:facet:workings/workings-from-documents",
    "urn:minetl:original:sha256/9f2c",
    "urn:minetl:site:av7mt7wmsc@2026-12-21.1",
]


@pytest.mark.parametrize("text", VALID)
def test_urn_round_trips_through_text_and_json(text: str) -> None:
    urn = Urn.parse(text)
    assert str(urn) == text
    adapter = TypeAdapter(Urn)
    assert adapter.validate_json(adapter.dump_json(urn)) == urn


@pytest.mark.parametrize(
    "text",
    [
        "urn:other:site:x",  # wrong namespace
        "urn:minetl:planet:earth",  # unknown kind
        "urn:minetl:source:au_qld_minocc",  # underscore: URN ids use hyphens
        "urn:minetl:site:AV7",  # upper case
        "urn:minetl:site:a//b",  # empty segment
        "urn:minetl:edition:2026-12-21",  # no counter
        "urn:minetl:edition:2026-12-21.1@2026-12-21.1",  # already pinned
        "urn:minetl:site:x@latest",  # bad edition pin
        "urn:minetl:site",  # no id
    ],
)
def test_urn_rejects_outside_the_grammar(text: str) -> None:
    with pytest.raises(ValueError):
        Urn.parse(text)


@pytest.mark.parametrize("source_id", ["au_qld_minocc", "au_qld_minocc_db", "au_nsw_a_b_c"])
def test_source_id_and_path_form_are_reversible(source_id: str) -> None:
    path = source_id_to_path(source_id)
    assert path_to_source_id(path) == source_id
    urn = to_urn(Kind.SOURCE, source_id)
    assert urn.id == path
    assert from_urn(urn).machine_id == source_id


def test_machine_id_examples_from_the_spec() -> None:
    assert source_id_to_path("au_qld_minocc_db") == "au/qld/minocc-db"
    assert str(to_urn(Kind.VOCABULARY, "site_status")) == "urn:minetl:vocabulary:site-status"
    facet = to_urn(Kind.FACET, "workings_from_documents", group="workings")
    assert facet.id == "workings/workings-from-documents"
    assert from_urn(facet).group == "workings"


@pytest.mark.parametrize("bad", ["au_qld", "au-qld-minocc", "Au_qld_minocc", "au__minocc"])
def test_source_id_rejects_ambiguous_forms(bad: str) -> None:
    with pytest.raises(IdError):
        source_id_to_path(bad)
