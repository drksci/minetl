"""The readers of free text (task 3.1r): what each reads out of a text, and what it must not."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from minetl.unify.mapping import ColumnRow
from minetl.unify.names import ReaderName
from minetl.unify.readers import READERS

pytestmark = pytest.mark.fast

Said = list[tuple[str, float | str | None, str | None]]


def _said(name: ReaderName, text: str, kind: str | None = None) -> Said:
    found = READERS[name].read(text, kind)
    return [
        (f.property, f.number if f.number is not None else f.ref_key or f.term or f.text, f.qualifier) for f in found
    ]


@pytest.mark.parametrize(
    ("text", "said"),
    [
        (
            "12 LONG, 3 WIDE AND >5 DEEP",
            [("length_m", 12.0, None), ("width_m", 3.0, None), ("depth_m", 5.0, "at least")],
        ),
        ("10 FT DEEP", [("depth_m", pytest.approx(3.048), None)]),
        ("ABOUT 3-6 M DEEP", [("depth_m", 6.0, "range")]),
        ("50 M WIDE", [("width_m", 50.0, None)]),  # a width is no depth
        ("8 KM DEEP", []),  # a slip: deeper than any working
        ("OPENED 1902, BACKFILLED", []),  # a number that is a date
        ("NOT DEEP", []),
    ],
)
def test_dimensions(text: str, said: Said) -> None:
    assert _said(ReaderName.DIMENSIONS, text) == said


def test_a_finding_quotes_the_words_it_was_read_from() -> None:
    [found] = READERS[ReaderName.DIMENSIONS].read("shaft, 36.6m deep, timbered", None)
    assert found.quote == "36.6m deep"


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("shaft 120m deep and a winze 20 feet deep", [("depth_m", 120.0, None)]),  # the greatest
        ("a depth of 66 ft", [("depth_m", pytest.approx(66 * 0.3048), None)]),
        ("shaft 40' deep", [("depth_m", pytest.approx(40 * 0.3048), None)]),
        ("40 m wide", []),  # a width is no depth
        ("IN 1902 DEEP LEADS WERE WORKED", []),  # a number that is a date
        ("the shaft is not 30 m deep", []),
        ("3000 m deep", []),  # a slip
    ],
)
def test_depth_phrase(text: str, said: Said) -> None:
    assert _said(ReaderName.DEPTH_PHRASE, text) == said


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("Field inspection/100m.", [("location_method", "FIELD_INSPECTION", None)]),
        ("FIELD CHECK/100m", [("location_method", "FIELD_INSPECTION", None)]),
        # a field sheet, a place's name and a season are no visit
        ("Dry River2mile Field Sheet/1000m.", [("location_method", "OTHER", None)]),
        ("Field compilation sheet 7860(6) (1986) / 100 m.", [("location_method", "PUBLISHED_REPORT", None)]),
        ("Greenfield (1911)/100m", [("location_method", "PUBLISHED_REPORT", None)]),
        ("Site was not field checked.", [("field_checked", "false", None)]),
        ("Mine not field checked.", [("field_checked", "false", None)]),
        ("CR18273/100m.", [("location_method", "PUBLISHED_REPORT", None)]),
        ("NOT BEEN FIELD-CHECKED", [("field_checked", "false", None)]),
        ("FIELD CHECKED IN 2003", []),
        ("GRID REFERENCE 100m east", []),  # no method before a slash
    ],
)
def test_location_note(text: str, said: Said) -> None:
    assert _said(ReaderName.LOCATION_NOTE, text) == said


@pytest.mark.parametrize(
    ("text", "titles"),
    [
        ("HERBERTON: MLs 8939 and 8940", ["ml-8939", "ml-8940"]),
        ("GML71LEYB, GML 3; GML71LEYB", ["gml-71leyb", "gml-3"]),  # a number keeps all its letters; each once
        ("OLD MS 2668.", []),  # no kind of title
        ("MINED IN 1952 AT 40 M", []),
        ("(ML96WARW, 14/09/1989 to 16/11/1994)", ["ml-96warw"]),  # a number that is a date
        ("ML 5921/5922", ["ml-5921"]),
    ],
)
def test_old_tenure(text: str, titles: list[str]) -> None:
    assert [key for _, key, _ in _said(ReaderName.OLD_TENURE, text)] == titles


@pytest.mark.parametrize(
    ("text", "kind", "said"),
    [
        ("CRACOW GOLDFIELD.", "HISTORIC MINING FIELD", [("site_place", "cracow-goldfield", None)]),
        ("Orange Creek", "STREAM NAME", [("site_place", "orange-creek", None)]),
        ("Could be part of the Mount Spencer Field.", "HISTORIC MINING FIELD", []),  # a sentence names nothing
        ("Orange Creek", "MINERAL OCCURRENCE REMARKS", []),
    ],
)
def test_mining_field(text: str, kind: str, said: Said) -> None:
    assert _said(ReaderName.MINING_FIELD, text, kind) == said


@pytest.mark.parametrize(
    ("text", "addresses"),
    [
        (" WWW.Example.com.au/Mines.", ["https://www.example.com.au/Mines"]),
        ("HTTP://example.com", ["http://example.com"]),
        ("see www.example.com.au for more", []),
        ("Mt. Isa", []),
    ],
)
def test_url(text: str, addresses: list[str]) -> None:
    found = READERS[ReaderName.URL].read(text, None)
    assert [f.text for f in found] == addresses


def test_every_name_that_a_mapping_can_give_has_a_reader() -> None:
    assert set(READERS) == set(ReaderName)


def test_a_mapping_that_names_no_reader_of_ours_is_refused() -> None:
    with pytest.raises(ValidationError, match="readers"):
        ColumnRow.model_validate({"is": "narrative", "readers": ["depth_v9"]})
