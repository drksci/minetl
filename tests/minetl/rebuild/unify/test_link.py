"""Pairs of records that may be one thing (design section 6). Every record, name and place here is invented."""

from __future__ import annotations

import json
import random
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

import duckdb
import jsonschema
import pyarrow as pa
import pytest

from minetl.contracts import record_id, unify_id
from minetl.contracts.columns import NOT_STATED_LICENCE
from minetl.contracts.records import SCHEMA_FOLDER
from minetl.contracts.types import ErratumOp, UnifyTable
from minetl.engine.stamp import stamp
from minetl.producers.spec import Output
from minetl.unify.link import (
    LicenceCondition,
    LinkRelation,
    UnusedReason,
    load_noise,
    name_keys,
    near_links,
    said_links,
)
from minetl.unify.names import LinkMethod
from minetl.unify.settings import Settings

CATALOG = Path(__file__).resolve().parents[4] / "catalog"
NOISE = load_noise(CATALOG)
CONFIDENCE = Settings.load(CATALOG).confidence
CC_BY, SHARE_ALIKE = "CC-BY-4.0", "ODbL-1.0"
CONDITIONS = {
    CC_BY: [LicenceCondition.ATTRIBUTION],
    SHARE_ALIKE: [LicenceCondition.ATTRIBUTION, LicenceCondition.SHARE_ALIKE],
    NOT_STATED_LICENCE: [],
}
_TEXT, _NUMBER = pa.string(), pa.float64()
RECORDS = pa.schema(
    [
        *[("record_id", _TEXT), ("lon", _NUMBER), ("lat", _NUMBER), ("distance_m", _NUMBER), ("copied_m", _NUMBER)],
        *[("source", _TEXT), ("licence", _TEXT), ("conditions", pa.list_(_TEXT))],
    ]
)
NAMES = pa.schema([("record_id", pa.string()), ("name", pa.string()), ("lang", pa.string())])
COMMODITIES = pa.schema([("record_id", pa.string()), ("code", pa.string())])
REFERENCES = pa.schema([(c, pa.string()) for c in ("from_id", "relation", "of", "to_id", "reference", "evidence")])
ERRATA = pa.schema([(c, pa.string()) for c in ("erratum_id", "op", "from_id", "relation", "to_id")])
METRE = 1 / 111_320.0  # in degrees of latitude


def one(key: str, space: str = "xx_example_shafts", kind: str = "site") -> str:
    return record_id(kind, space, key)


A, B, C, D = one("a"), one("b", "xx_example_pits"), one("c"), one("d", "xx_example_pits")


def table(schema: pa.Schema, rows: Sequence[Mapping[str, Any]]) -> pa.Table:
    return pa.Table.from_pylist([dict(r) for r in rows], schema=schema)


def at(
    record: str,
    north_m: float = 0,
    east: float = 145.0,
    within: float | None = 100,
    copied: float | None = None,
    licence: str = CC_BY,
):
    lat = -20.0 + north_m * METRE
    source = record.split(":")[3].split("/")[0]
    own = {"record_id": record, "lon": east, "lat": lat, "distance_m": within, "copied_m": copied}
    return {**own, "source": source, "licence": licence, "conditions": CONDITIONS[licence]}


def named(record: str, name: str, lang: str = "en") -> dict[str, str]:
    return {"record_id": record, "name": name, "lang": lang}


def says(source: str, target: str | None, reference: str | None = None, relation: str = LinkRelation.SAME):
    return {"from_id": source, "relation": relation, "to_id": target, "reference": reference}


def erratum(identity: str, op: ErratumOp, source: str, target: str) -> dict[str, str]:
    return {"erratum_id": identity, "op": op, "from_id": source, "relation": LinkRelation.SAME, "to_id": target}


@pytest.fixture
def con() -> Iterator[duckdb.DuckDBPyConnection]:
    with duckdb.connect() as open_:
        yield open_


def near(
    con: duckdb.DuckDBPyConnection,
    records: Sequence[Mapping[str, Any]],
    names: Sequence[Mapping[str, Any]] = (),
    commodities: Sequence[tuple[str, str]] = (),
    errata: Sequence[Mapping[str, str]] = (),
) -> list[dict[str, Any]]:
    wares = [{"record_id": r, "code": c} for r, c in commodities]
    return (
        near_links(
            con,
            records=table(RECORDS, records),
            names=table(NAMES, names),
            commodities=table(COMMODITIES, wares),
            errata=table(ERRATA, errata),
            noise=NOISE,
            confidence=CONFIDENCE,
        )
        .read_all()
        .to_pylist()
    )


def said(
    con: duckdb.DuckDBPyConnection,
    records: Sequence[str],
    references: Sequence[Mapping[str, Any]] = (),
    errata: Sequence[Mapping[str, str]] = (),
) -> list[dict[str, Any]]:
    return (
        said_links(
            con,
            records=table(RECORDS, [at(r) for r in records]),
            references=table(REFERENCES, references),
            errata=table(ERRATA, errata),
            confidence=CONFIDENCE,
        )
        .read_all()
        .to_pylist()
    )


def keys(con: duckdb.DuckDBPyConnection, names: Sequence[tuple[str, str]]) -> dict[str, str | None]:
    rows = table(NAMES, [named(A, name, lang) for name, lang in names])
    return {name: key for name, _, key in con.execute(name_keys(con, rows, NOISE)).fetchall()}


def check_rows(rows: Sequence[Mapping[str, Any]]) -> None:
    schema = json.loads((SCHEMA_FOLDER / "link.json").read_text())
    filled = [{c: v for c, v in r.items() if v is not None} for r in rows]
    stamped, _ = stamp(
        pa.Table.from_pylist([dict(r) for r in rows]),
        Output("link", id=("id",)),
        producer="link",
        producer_version=1,
        input_hash="0" * 64,
        source=None,
        licence=None,
    )
    for row, own in zip(stamped.to_pylist(), filled, strict=True):
        jsonschema.Draft202012Validator(schema).validate({c: v for c, v in row.items() if v is not None})
        assert own["id"] == unify_id(UnifyTable.LINK, own)


# ---- names


def test_a_commodity_is_not_noise_and_a_kind_of_place_is(con: duckdb.DuckDBPyConnection) -> None:
    found = keys(con, [(n, "en") for n in ("Lady Jane Gold", "Lady Jane Copper", "LADY JANE Gold Mine No. 2")])
    assert found["Lady Jane Gold"] == "lady jane gold"
    assert found["Lady Jane Copper"] == "lady jane copper"
    assert found["LADY JANE Gold Mine No. 2"] == "lady jane gold 2"


def test_letters_and_digits_of_any_script_are_kept(con: duckdb.DuckDBPyConnection) -> None:
    wide = "".join(chr(ord(c) + 0xFEE0) for c in "Wheal") + "\u3000" + "".join(chr(ord(c) + 0xFEE0) for c in "Sarah")
    found = keys(con, [("Шахта №1", "ru"), ("大立坑", "ja"), (wide, "en"), ("?? -", "en")])
    assert found == {"Шахта №1": "шахта no1", "大立坑": "大立坑", wide: "wheal sarah", "?? -": None}


def test_a_czech_name_keeps_a_key_unless_it_names_nothing(con: duckdb.DuckDBPyConnection) -> None:
    named_ones = ["Štola Šárka č. 2", "Jáma Václav", "Důl Řimbaba", "Komín č. 3 Barbora", "Lom U Lesa", "Svatá Anna"]
    nameless = ["Šachtice", "Štola", "Komín č. 3", "12", "Bezejmenná štola", "Neznámé důlní dílo", "Opuštěný lom 4"]
    found = keys(con, [(n, "cs") for n in named_ones + nameless])
    assert all(found[n] for n in named_ones)
    assert [found[n] for n in nameless] == [None] * len(nameless)
    assert found["Štola Šárka č. 2"] == "šárka 2"
    assert found["Lom U Lesa"] == "u lesa"
    assert found["Svatá Anna"] == "sv anna"


def test_a_name_that_names_nothing_has_no_key(con: duckdb.DuckDBPyConnection) -> None:
    nameless = [
        "Shaft",
        "Adit No 1",
        "Unnamed Gold",
        "Un-named",
        "Unrecorded Mine",
        "Abandoned shaft 2",
        "Name unknown",
    ]
    found = keys(con, [(n, "en") for n in nameless])
    assert [found[n] for n in nameless] == [None] * len(nameless)
    assert keys(con, [("Abandoned Hope", "en")]) == {"Abandoned Hope": "abandoned hope"}


def test_a_word_and_its_short_form_are_one(con: duckdb.DuckDBPyConnection) -> None:
    found = keys(con, [(n, "en") for n in ("Mount Saint Creek", "Mt St Ck")])
    assert set(found.values()) == {"mt st ck"}
    found = keys(con, [(n, "en") for n in ("Hammer & Tap", "The Hammer and Tap")])
    assert set(found.values()) == {"hammer and tap"}


def test_noise_is_of_the_names_language(con: duckdb.DuckDBPyConnection) -> None:
    assert keys(con, [("Old Mine", "cs")]) == {"Old Mine": "old mine"}
    assert keys(con, [("Old Mine", "en-AU")]) == {"Old Mine": "old"}


# ---- pairs by place


def test_golden_pairs(con: duckdb.DuckDBPyConnection) -> None:
    records = [at(A), at(B, 60), at(C, 500), at(D, 530), at(one("e"), 1000), at(one("f"), 1200)]
    names = [
        named(A, "Lady Jane Gold Mine"),
        named(B, "Lady Jane Gold"),
        named(C, "Lady Jane Gold"),  # too far from A and B
        named(D, "Lady Jane Copper"),  # near C, another name
        named(one("e"), "Comet"),  # the same name as f, 200 m away
        named(one("f"), "Comet"),
    ]
    rows = near(con, records, names)
    assert [(r["from_id"], r["to_id"], r["method"]) for r in rows] == [(*sorted((A, B)), LinkMethod.PLACE_NAME)]
    assert rows[0]["distance_m"] == pytest.approx(60, abs=0.01)
    assert rows[0]["used"] and json.loads(rows[0]["evidence"]) == {"name_key": "lady jane gold"}
    check_rows(rows)


def test_a_source_that_copies_positions_pairs_whatever_the_name(con: duckdb.DuckDBPyConnection) -> None:
    records = [at(A, within=100, copied=10), at(B, 5, within=100, copied=10), at(C, 7)]
    rows = near(con, records, [named(A, "Comet"), named(B, "Rocket"), named(C, "Comet")])
    methods = {(r["from_id"], r["to_id"]): r["method"] for r in rows}
    # A and B copy; C does not say how near a copy lies, so the pair's limit is the one that is given
    assert methods == {
        tuple(sorted((A, B))): LinkMethod.PLACE,
        tuple(sorted((A, C))): LinkMethod.PLACE_NAME,
        tuple(sorted((B, C))): LinkMethod.PLACE,
    }


def test_of_two_copy_distances_the_smaller_holds(con: duckdb.DuckDBPyConnection) -> None:
    names = [named(A, "Comet"), named(B, "Rocket")]
    assert not near(con, [at(A, copied=50), at(B, 20, copied=10)], names)
    assert near(con, [at(A, copied=50), at(B, 20, copied=None)], names)


def test_the_larger_name_distance_of_the_two_holds_and_one_given_is_enough(con: duckdb.DuckDBPyConnection) -> None:
    names = [named(A, "Comet"), named(B, "Comet")]
    assert near(con, [at(A, within=500), at(B, 200, within=100)], names)
    assert near(con, [at(A, within=100), at(B, 200, within=500)], names)
    assert near(con, [at(A, within=500), at(B, 200, within=None)], names)
    assert near(con, [at(A, within=None), at(B, 200, within=500)], names)
    assert not near(con, [at(A, within=100), at(B, 200, within=100)], names)
    assert not near(con, [at(A, within=None), at(B, within=None)], names)


def test_nameless_records_do_not_pair_by_name(con: duckdb.DuckDBPyConnection) -> None:
    assert not near(con, [at(A), at(B, 1)], [named(A, "Shaft"), named(B, "Shaft")])
    assert not near(con, [at(A), at(B, 1)], [named(A, "Adit No 1"), named(B, "Shaft No 1")])


def test_a_position_that_is_none_pairs_with_nothing(con: duckdb.DuckDBPyConnection) -> None:
    names = [named(r, "Comet") for r in (A, B, C, D)]
    for lon, lat in ((-1.8e308, -1.8e308), (1e30, -20.0), (145.0, 91.0), (0.0, 0.0), (float("nan"), -20.0)):
        records = [{**at(r, copied=10), "lon": lon, "lat": lat} for r in (A, B)]
        assert not near(con, [*records, at(C), at(D, 1)], names)[1:]


def test_a_row_of_two_sources_has_no_source_and_the_more_restrictive_licence(
    con: duckdb.DuckDBPyConnection,
) -> None:
    def rights(a: str, b: str, one_licence: str, other: str) -> tuple[str | None, str]:
        records = [at(a, licence=one_licence), at(b, 1, licence=other)]
        [row] = near(con, records, [named(a, "Comet"), named(b, "Comet")])
        return row["source"], row["licence"]

    assert rights(A, C, CC_BY, CC_BY) == ("xx_example_shafts", CC_BY)
    assert rights(A, B, CC_BY, NOT_STATED_LICENCE) == (None, NOT_STATED_LICENCE)
    assert rights(A, B, NOT_STATED_LICENCE, SHARE_ALIKE) == (None, SHARE_ALIKE)
    assert rights(A, B, SHARE_ALIKE, CC_BY) == (None, SHARE_ALIKE)
    [row] = said(con, [A], [says(A, None, "gone")])
    assert (row["source"], row["licence"]) == ("xx_example_shafts", CC_BY)


def test_commodities_that_share_nothing_lower_the_confidence(con: duckdb.DuckDBPyConnection) -> None:
    records, names = [at(A), at(B, 1)], [named(A, "Comet"), named(B, "Comet")]
    plain = near(con, records, names)[0]["confidence"]
    assert near(con, records, names, [(A, "AU"), (B, "AU"), (B, "CU")])[0]["confidence"] == plain
    assert near(con, records, names, [(A, "AU")])[0]["confidence"] == plain
    assert near(con, records, names, [(A, "AU"), (B, "CU")])[0]["confidence"] < plain


def test_only_records_of_one_kind_pair(con: duckdb.DuckDBPyConnection) -> None:
    shaft = one("a", kind="working")
    assert not near(con, [at(A), at(shaft)], [named(A, "Comet"), named(shaft, "Comet")])


def test_pairs_are_found_across_the_antimeridian_and_near_a_pole(con: duckdb.DuckDBPyConnection) -> None:
    names = [named(A, "Comet"), named(B, "Comet")]
    assert near(con, [at(A, east=179.9999), at(B, east=-179.9999)], names)
    far_north = [{**at(A), "lat": 85.0, "lon": 10.0}, {**at(B), "lat": 85.0, "lon": 10.009}]
    assert near(con, far_north, names)


def test_every_pair_within_reach_is_found(con: duckdb.DuckDBPyConnection) -> None:
    random_ = random.Random(1)
    ids = [one(str(i)) for i in range(300)]
    records = [at(r, random_.uniform(0, 3000), 145 + random_.uniform(0, 0.03), within=250) for r in ids]
    rows = near(con, records, [named(r, "Comet") for r in ids])
    con.register("pts", table(RECORDS, records))
    brute = con.execute("""
        SELECT count(*) FROM pts a JOIN pts b ON a.record_id < b.record_id
        WHERE sqrt(pow((a.lat - b.lat) * 111320, 2)
              + pow((a.lon - b.lon) * 111320 * cos(radians((a.lat + b.lat) / 2)), 2)) <= 250
    """).fetchone()
    assert brute and len(rows) == brute[0] > 100


def test_the_order_of_the_input_changes_nothing(con: duckdb.DuckDBPyConnection) -> None:
    ids = [one(str(i)) for i in range(40)]
    records = [at(r, i * 7, copied=8) for i, r in enumerate(ids)] + [at(ids[0], 3)]
    names = [named(r, "Comet" if i % 2 else "Rocket") for i, r in enumerate(ids)] + [named(ids[0], "Comet")]
    wares = [(r, "AU" if i % 3 else "CU") for i, r in enumerate(ids)]
    errata = [erratum("e1", ErratumOp.UNLINK, ids[3], ids[1]), erratum("e2", ErratumOp.UNLINK, ids[1], ids[3])]
    first = near(con, records, names, wares, errata)
    random_ = random.Random(2)
    for rows in (records, names, wares, errata):
        random_.shuffle(rows)
    assert near(con, records, names, wares, errata) == first
    refs = [says(ids[i], ids[i + 1], str(i)) for i in range(20)] * 2
    before = said(con, ids, refs, errata)
    random_.shuffle(refs)
    assert said(con, list(reversed(ids)), refs, list(reversed(errata))) == before


# ---- what is said


def test_an_unlink_forbids_the_pair_whichever_way_it_is_said(con: duckdb.DuckDBPyConnection) -> None:
    never = [erratum("e1", ErratumOp.UNLINK, B, A)]
    rows = near(con, [at(A), at(B, 1)], [named(A, "Comet"), named(B, "Comet")], errata=never)
    assert [(r["used"], r["unused_reason"]) for r in rows] == [(False, UnusedReason.UNLINKED)]
    assert json.loads(rows[0]["evidence"])["erratum_id"] == "e1"

    rows = said(con, [A, B], [{**says(A, B), "evidence": '{"column": "same_as"}'}], never)
    stated = next(r for r in rows if r["method"] == LinkMethod.STATED)
    assert json.loads(stated["evidence"]) == {"column": "same_as", "erratum_id": "e1"}
    found = {(r["method"], r["used"], r["unused_reason"]) for r in rows}
    assert found == {
        (LinkMethod.STATED, False, UnusedReason.UNLINKED),
        (LinkMethod.ERRATUM, False, UnusedReason.UNLINK),
    }
    check_rows(rows)


def test_an_erratum_that_links_is_curated_and_used(con: duckdb.DuckDBPyConnection) -> None:
    rows = said(con, [A, C], errata=[erratum("e2", ErratumOp.LINK, A, C)])
    assert [(r["method"], r["origin"], r["used"], r["confidence"]) for r in rows] == [("erratum", "curated", True, 1.0)]
    check_rows(rows)


def test_a_reference_that_finds_no_record_stays(con: duckdb.DuckDBPyConnection) -> None:
    gone, also = one("gone"), one("also")
    rows = said(con, [A, C], [says(A, C, "c"), says(A, gone, "gone"), says(A, also, "also"), says(A, None, "?")])
    found = {r["reference"]: (r["to_id"], r["used"], r["unused_reason"]) for r in rows}
    assert found["c"] == (C, True, None)
    assert found["gone"] == found["also"] == found["?"] == (None, False, UnusedReason.NO_RECORD)
    assert len({r["id"] for r in rows}) == 4
    check_rows(rows)


def test_nothing_said_and_nothing_near_is_no_row(con: duckdb.DuckDBPyConnection) -> None:
    assert said(con, []) == [] == near(con, [])
