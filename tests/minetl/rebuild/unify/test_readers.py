"""The readers of free text (task 3.1r): what each reads out of a text, and what it must not."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from minetl.unify import readers
from minetl.unify.mapping import ColumnRow, ReaderRow, load_mapping
from minetl.unify.names import ReaderName
from minetl.unify.readers import READERS, Finding

pytestmark = pytest.mark.fast
CATALOG = Path(__file__).parents[4] / "catalog"
# what a source says to each reader, as its mapping says it
TEXT = load_mapping(CATALOG, "au_qld_minocc_db").tables["text"].blocks[0].columns["text"].readers
ROWS = {ReaderName.DIMENSIONS: ReaderRow(read=ReaderName.DIMENSIONS)} | {row.read: row for row in TEXT}


def _read(name: ReaderName, text: str, kind: str | None = None) -> list[Finding]:
    return READERS[name].read(text, kind, ROWS[name])


Said = list[tuple[str, float | str | None, str | None]]


def _said(name: ReaderName, text: str, kind: str | None = None) -> Said:
    return [
        (f.property, f.number if f.number is not None else f.ref_key or f.term or f.text, f.qualifier)
        for f in _read(name, text, kind)
    ]


@pytest.mark.parametrize(
    ("text", "said"),
    [
        (
            "12 LONG, 3 WIDE AND >5 DEEP",
            [("length_m", 12.0, None), ("width_m", 3.0, None), ("depth_m", 5.0, "at least")],
        ),
        ("10 FT DEEP", [("depth_m", pytest.approx(3.048), None)]),
        ("ABOUT 3-6 M DEEP", [("depth_m", 6.0, "range"), ("depth_m_min", 3.0, None), ("depth_m_max", 6.0, None)]),
        (
            "1 000 LONG AND 20-30 WIDE",
            [
                ("length_m", 1000.0, None),
                ("width_m", 30.0, "range"),
                ("width_m_min", 20.0, None),
                ("width_m_max", 30.0, None),
            ],
        ),
        ("50 M WIDE", [("width_m", 50.0, None)]),  # a width is no depth
        ("7 000 LONG", [("length_m", 7000.0, None)]),  # thousands after a space
        (">10 000 M LONG", [("length_m", 10000.0, "at least")]),
        (
            "200M LONG X 10M WIDE X 5,8M DEEP",  # a decimal comma
            [("length_m", 200.0, None), ("width_m", 10.0, None), ("depth_m", 5.8, None)],
        ),
        (
            "30 LONG, 2 WIDE AND ~.9 DEEP",
            [("length_m", 30.0, None), ("width_m", 2.0, None), ("depth_m", 0.9, "about")],
        ),
        ("1,000 LONG", [("length_m", 1000.0, None)]),
        ("X > 15M DEEP", [("depth_m", 15.0, "at least")]),
        ("< 6 DEEP", [("depth_m", 6.0, "at most")]),
        ("MORE THAN 100M DEEP", [("depth_m", 100.0, "at least")]),
        ("Less than 10 m deep", [("depth_m", 10.0, "at most")]),
        ("8 KM DEEP", []),  # a slip: deeper than any working
        ("OPENED 1902, BACKFILLED", []),  # a number that is a date
        ("NOT DEEP", []),
    ],
)
def test_dimensions(text: str, said: Said) -> None:
    assert _said(ReaderName.DIMENSIONS, text) == said


def test_a_finding_quotes_the_words_it_was_read_from() -> None:
    [found] = _read(ReaderName.DIMENSIONS, "shaft, 36.6m deep, timbered")
    assert found.quote == "36.6m deep"
    [found] = _read(ReaderName.DIMENSIONS, "shaft > 15M DEEP")
    assert found.quote == "> 15M DEEP"
    [found] = _read(ReaderName.DIMENSIONS, "shaft 5,8M DEEP, dry")
    assert found.quote == "5,8M DEEP"  # the publisher's own characters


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
        # drilling and no working: the depth of a hole is not the site's
        ("This hole was drilled to a depth of 200 m", []),
        ("Three holes were drilled to test the oxide zone to a depth of 50 m", []),
        ("The percussion holes were 30m deep", []),
        ("The shaft beside the drill hole is 12 m deep.", [("depth_m", 12.0, None)]),
        ("Drilling failed. The old shaft is 12 m deep.", [("depth_m", 12.0, None)]),
        ("Pits up to 3 m deep", [("depth_m", 3.0, "at most")]),
        ("worked to a depth of about 20 m", [("depth_m", 20.0, "about")]),
        ("a shaft > 30 m deep", [("depth_m", 30.0, "at least")]),
        ("sunk to a depth of more than 24 m", [("depth_m", 24.0, "at least")]),
        ("Less than 10 m deep", [("depth_m", 10.0, "at most")]),
        ("a shaft 20mdeep", [("depth_m", 20.0, None)]),  # no space, as one text has it
        ("not more than 10 m deep", [("depth_m", 10.0, "at most")]),
        (
            "excavated to a depth of 2 to 3 m",
            [("depth_m", 3.0, "range"), ("depth_m_min", 2.0, None), ("depth_m_max", 3.0, None)],
        ),
        (
            "a 5-20m deep open cut",
            [("depth_m", 20.0, "range"), ("depth_m_min", 5.0, None), ("depth_m_max", 20.0, None)],
        ),
    ],
)
def test_depth_phrase(text: str, said: Said) -> None:
    assert _said(ReaderName.DEPTH_PHRASE, text) == said


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("Field inspection/100m.", [("location_method", "FIELD_INSPECTION", None)]),
        ("FIELD CHECK/100m", [("location_method", "FIELD_INSPECTION", None)]),
        ("Field ispection/100m", [("location_method", "FIELD_INSPECTION", None)]),  # as the publisher wrote it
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
        ("ML 1234 CHRT and ML 1234 RAVE", ["ml-1234chrt", "ml-1234rave"]),  # the district's letters are the number's
        ("ML 12 WAS HELD", ["ml-12"]),
        ("ML 1292-1295", ["ml-1292", "ml-1295"]),  # both ends; the numbers between are not said
        ("ML 1533-36", ["ml-1533", "ml-1536"]),
        ("ML 758-760 CHRT", ["ml-758chrt", "ml-760chrt"]),
        ("GML 39 - 1910", ["gml-39"]),  # a year
        ("ML 5568 - 3264 ha", ["ml-5568"]),  # an area: the second number is not higher
        ("(ML's 1784, 1834)", ["ml-1784", "ml-1834"]),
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
        ("GML 39", "HISTORIC MINING FIELD", []),  # a title
        ("East of the Talgai Goldfield", "HISTORIC MINING FIELD", []),
        ("EASTERN BOYNE GOLDFIELD", "HISTORIC MINING FIELD", [("site_place", "eastern-boyne-goldfield", None)]),
    ],
)
def test_mining_field(text: str, kind: str, said: Said) -> None:
    assert _said(ReaderName.MINING_FIELD, text, kind) == said


@pytest.mark.parametrize(
    ("text", "addresses"),
    [
        (" WWW.Example.com.au/Mines.", ["https://www.example.com.au/Mines"]),
        ("HTTP://example.com", ["http://example.com"]),
        ("see www.example.com.au for more", ["https://www.example.com.au"]),
        (
            "www.montominerals.com, www.spmining.com.au/ ",
            ["https://www.montominerals.com", "https://www.spmining.com.au/"],
        ),
        # a space inside an address leaves neither half
        ("www.metallica minerals.com.au; www.capealumina.com.au ", ["https://www.capealumina.com.au"]),
        ("Mt. Isa", []),
    ],
)
def test_url(text: str, addresses: list[str]) -> None:
    found = _read(ReaderName.URL, text)
    assert [f.text for f in found] == addresses


def test_every_name_that_a_mapping_can_give_has_a_reader() -> None:
    assert set(READERS) == set(ReaderName)


def test_a_mapping_that_names_no_reader_of_ours_is_refused() -> None:
    with pytest.raises(ValidationError, match="readers"):
        ColumnRow.model_validate({"is": "narrative", "readers": ["depth_v9"]})


def test_readers_name_no_source_and_no_publishers_kind() -> None:
    code = Path(readers.__file__).read_text()
    rows = ROWS.values()
    said = {word for row in rows for word in [*row.kinds, *row.places, *row.districts, row.key_space or "au_qld"]}
    assert not [word for word in sorted(said) if word in code]
