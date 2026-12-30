"""Records joined into things (design section 6, task 2.6b). Every record, name and place here is invented."""

from __future__ import annotations

import itertools
import json
import random
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import duckdb
import jsonschema
import pyarrow as pa
import pytest

from minetl.contracts import record_id, unify_id
from minetl.contracts.records import SCHEMA_FOLDER
from minetl.contracts.types import ErratumOp, UnifyTable
from minetl.core.errors import ChangedShapeError
from minetl.engine.stamp import stamp
from minetl.producers.spec import Output
from minetl.unify.join import MemberMethod, join
from minetl.unify.link import LINK_SCHEMA, LinkRelation, UnusedReason, near_links, said_links
from minetl.unify.names import LinkMethod
from tests.minetl.rebuild.unify.test_link import (
    CC_BY,
    COMMODITIES,
    CONFIDENCE,
    ERRATA,
    NAMES,
    NOISE,
    RECORDS,
    REFERENCES,
    at,
    erratum,
    named,
    says,
    table,
)

JOINED = (
    RECORDS.append(pa.field("compiles", pa.bool_()))
    .append(pa.field("keyless", pa.bool_()))
    .append(pa.field("lists", pa.bool_()))
)
NAME = "Lady Jane"


@pytest.fixture
def con() -> Iterator[duckdb.DuckDBPyConnection]:
    with duckdb.connect() as open_:
        yield open_


def space(n: int) -> str:
    return f"xx_example_s{n:02d}"


def one(n: int, key: str = "1") -> str:
    """A record of the `n`th key space."""
    return record_id("site", space(n), key)


SPACES = {space(n): space(n) for n in range(1, 13)}  # each its own source's, in the order they joined


def rec(
    record: str, north_m: float = 0, *, compiles: bool = False, keyless: bool = False, lists: bool = False, **how: Any
):
    said = {"compiles": compiles, "keyless": keyless, "lists": lists}
    return {**at(record, north_m, **how), **said}


@dataclass
class Built:
    things: dict[str, str]  # record -> thing
    members: list[dict[str, Any]]
    links: list[dict[str, Any]]

    def together(self, *records: str) -> bool:
        return len({self.things[r] for r in records}) == 1

    def link(self, a: str, b: str) -> dict[str, Any]:
        """The one pair of these two records, an `unlink`'s own row aside."""
        rows = [r for r in self.links if {r["from_id"], r["to_id"]} == {a, b}]
        [row] = [r for r in rows if r["unused_reason"] != UnusedReason.UNLINK]
        return row


def build(
    con: duckdb.DuckDBPyConnection,
    records: Sequence[Mapping[str, Any]],
    *,
    names: Sequence[Mapping[str, Any]] | None = None,
    references: Sequence[Mapping[str, Any]] = (),
    errata: Sequence[Mapping[str, str]] = (),
    spaces: Mapping[str, str] = SPACES,
    shuffle: random.Random | None = None,
) -> Built:
    """`near_links`, `said_links` and `join` of these records. With no `names`, every record is named alike."""
    if names is None:
        names = [named(r["record_id"], NAME) for r in records]
    found = near_links(
        con,
        records=table(RECORDS, records),
        names=table(NAMES, names),
        commodities=table(COMMODITIES, []),
        errata=table(ERRATA, errata),
        noise=NOISE,
        confidence=CONFIDENCE,
    ).read_all()
    stated = said_links(
        con,
        records=table(RECORDS, records),
        references=table(REFERENCES, references),
        errata=table(ERRATA, errata),
        confidence=CONFIDENCE,
    ).read_all()
    pairs = found.to_pylist() + stated.to_pylist()
    rows = list(records)
    if shuffle:
        shuffle.shuffle(pairs)
        shuffle.shuffle(rows)
    made = join(con, records=table(JOINED, rows), pairs=table(LINK_SCHEMA, pairs), key_spaces=spaces)
    members = made.members.to_pylist()
    assert len(made.links) == len(pairs)
    return Built({m["id"]: m["thing_id"] for m in members}, members, made.links.to_pylist())


# ---- ids and members


def test_a_things_id_is_the_id_of_its_first_record_by_key_space_then_key(con: duckdb.DuckDBPyConnection) -> None:
    built = build(con, [rec(one(2, "a")), rec(one(10, "a")), rec(one(1, "z"), 5000)])
    assert built.things == {one(2, "a"): one(2, "a"), one(10, "a"): one(2, "a"), one(1, "z"): one(1, "z")}
    assert [m["id"] for m in built.members] == sorted(built.things)
    first, second = (next(m for m in built.members if m["id"] == r) for r in (one(2, "a"), one(10, "a")))
    assert (first["method"], first["link_id"]) == (MemberMethod.KEY, None)
    assert (second["method"], second["link_id"]) == (LinkMethod.PLACE_NAME, built.link(one(2, "a"), one(10, "a"))["id"])
    assert (second["source"], second["licence"]) == (space(10), CC_BY)


def test_the_order_of_key_spaces_is_the_list_not_their_names(con: duckdb.DuckDBPyConnection) -> None:
    reversed_ = dict(reversed(list(SPACES.items())))
    built = build(con, [rec(one(1)), rec(one(2))], spaces=reversed_)
    assert built.things[one(1)] == one(2)


def test_a_keyless_record_is_never_first_while_a_keyed_one_is_a_member(con: duckdb.DuckDBPyConnection) -> None:
    built = build(con, [rec(one(1), keyless=True), rec(one(2))])
    assert built.things[one(1)] == one(2)


def test_a_record_that_its_own_source_does_not_hold_makes_no_thing(con: duckdb.DuckDBPyConnection) -> None:
    other = {**rec(one(1, "other")), "source": space(2)}  # a block of another source that names the key space
    also = {**rec(one(1)), "source": space(3)}  # and speaks of a record that the key space's own source holds
    built = build(con, [rec(one(1)), also, other, rec(one(2))])
    assert built.things == {one(1): one(1), one(2): one(1)}
    reasons = {(r["from_id"], r["to_id"]): r["unused_reason"] for r in built.links}
    assert reasons[one(1, "other"), one(2)] == UnusedReason.NO_THING


def test_a_key_space_with_no_line_is_refused(con: duckdb.DuckDBPyConnection) -> None:
    with pytest.raises(ChangedShapeError, match=space(2)):
        build(con, [rec(one(1)), rec(one(2))], spaces={space(1): space(1)})


def test_members_and_links_are_rows_of_their_schemas(con: duckdb.DuckDBPyConnection) -> None:
    records = [rec(one(1), compiles=True, within=2000), rec(one(2)), rec(one(3), 900)]
    built = build(con, records)
    assert {r["relation"] for r in built.links} == {LinkRelation.SAME, LinkRelation.COMPILES}
    for name, rows in (("member", built.members), ("link", built.links)):
        stamped, _ = stamp(
            pa.Table.from_pylist(rows),
            Output(name, id=("id",)),
            producer="join",
            producer_version=1,
            input_hash="0" * 64,
            source=None,
            licence=None,
        )
        validator = jsonschema.Draft202012Validator(json.loads((SCHEMA_FOLDER / f"{name}.json").read_text()))
        for row in stamped.to_pylist():
            validator.validate({c: v for c, v in row.items() if v is not None})
    for row in built.links:
        assert row["id"] == unify_id(UnifyTable.LINK, row)


# ---- the rules' refusals


def test_place_and_name_never_join_two_records_of_one_key_space(con: duckdb.DuckDBPyConnection) -> None:
    built = build(con, [rec(one(1, "a")), rec(one(1, "b"))])
    assert not built.together(one(1, "a"), one(1, "b"))
    row = built.link(one(1, "a"), one(1, "b"))
    assert (row["used"], row["unused_reason"]) == (False, UnusedReason.SAME_KEY_SPACE)


def test_of_two_records_of_one_key_space_the_nearest_joins(con: duckdb.DuckDBPyConnection) -> None:
    built = build(con, [rec(one(1), 0), rec(one(2, "far"), 60), rec(one(2, "near"), -20)])
    assert built.together(one(1), one(2, "near"))
    assert built.link(one(1), one(2, "far"))["unused_reason"] == UnusedReason.SAME_KEY_SPACE


def test_by_place_alone_a_copied_position_joins_the_nearest(con: duckdb.DuckDBPyConnection) -> None:
    records = [rec(one(1, "far"), 8, within=None), rec(one(1, "near"), 2, within=None)]
    built = build(con, [*records, rec(one(2), 0, within=None, copied=10)], names=[])
    assert built.together(one(2), one(1, "near"))
    assert not built.together(one(2), one(1, "far"))


def test_a_rules_pair_is_never_the_only_tie_between_two_older_things(con: duckdb.DuckDBPyConnection) -> None:
    records = [rec(one(1), 0), rec(one(2), 160), rec(one(3), 70)]  # the two are 160 m apart, the third between them
    built = build(con, records)
    assert not built.together(one(1), one(2))
    assert built.together(one(1), one(3))
    assert built.link(one(2), one(3))["unused_reason"] == UnusedReason.TWO_THINGS


def test_a_publisher_and_a_correction_may_join_two_records_of_one_key_space(con: duckdb.DuckDBPyConnection) -> None:
    a, b, c, d = one(1, "a"), one(1, "b"), one(1, "c"), one(1, "d")
    built = build(
        con,
        [rec(a, 0), rec(b, 5000), rec(c, 10000), rec(d, 15000)],
        references=[says(a, b)],
        errata=[erratum("e1", ErratumOp.LINK, c, d)],
    )
    assert built.together(a, b) and built.together(c, d) and not built.together(a, c)
    assert next(m for m in built.members if m["id"] == d)["method"] == LinkMethod.ERRATUM


def test_a_link_from_a_record_to_itself_is_ignored(con: duckdb.DuckDBPyConnection) -> None:
    built = build(
        con, [rec(one(1))], references=[says(one(1), one(1))], errata=[erratum("e1", ErratumOp.UNLINK, one(1), one(1))]
    )
    assert built.things == {one(1): one(1)}
    assert {r["unused_reason"] for r in built.links if r["method"] == LinkMethod.STATED} <= {
        UnusedReason.SELF,
        UnusedReason.UNLINKED,
    }


# ---- unlink


@pytest.mark.parametrize("how", ["direct", "place_and_name", "statement", "correction"])
def test_an_unlink_is_never_out_ordered(con: duckdb.DuckDBPyConnection, how: str) -> None:
    a, b, c = one(2), one(3), one(1)  # the third record is of an older key space: its pairs come first
    far = 0 if how == "place_and_name" else 5000
    records = [rec(a, 0), rec(b, 80 if how == "place_and_name" else 40 if how == "direct" else far), rec(c, 20)]
    references = [says(c, a), says(c, b)] if how == "statement" else []
    errata = [erratum("no", ErratumOp.UNLINK, a, b)]
    if how == "correction":
        errata += [erratum("e1", ErratumOp.LINK, c, a), erratum("e2", ErratumOp.LINK, c, b)]
    if how == "direct":
        records = records[:2]
    built = build(con, records, references=references, errata=errata)
    assert not built.together(a, b)
    if how != "direct":
        assert built.together(c, a)
        refused = [r for r in built.links if {r["from_id"], r["to_id"]} == {b, c}]
        assert refused and all(r["unused_reason"] == UnusedReason.UNLINKED for r in refused if not r["used"])
        assert not any(r["used"] for r in refused)


def test_an_unlink_holds_however_long_the_way_round(con: duckdb.DuckDBPyConnection) -> None:
    chain = [one(n) for n in range(1, 7)]
    records = [rec(r, 5000 * i) for i, r in enumerate(chain)]
    references = [says(a, b) for a, b in itertools.pairwise(chain)]
    built = build(con, records, references=references, errata=[erratum("no", ErratumOp.UNLINK, chain[-1], chain[0])])
    assert not built.together(chain[0], chain[-1])
    assert sorted(r["unused_reason"] for r in built.links if not r["used"]) == ["unlink", "unlinked"]


def test_an_unlink_splits_a_thing_and_the_first_record_keeps_the_id(con: duckdb.DuckDBPyConnection) -> None:
    records = [rec(one(1)), rec(one(2), 10), rec(one(3), -20)]  # the third is nearer the first than the second
    before = build(con, records)
    after = build(con, records, errata=[erratum("no", ErratumOp.UNLINK, one(1), one(2))])
    assert set(before.things.values()) == {one(1)}
    assert after.things == {one(1): one(1), one(3): one(1), one(2): one(2)}


# ---- compiled records


@pytest.mark.parametrize("national", [1, 9])  # a list that joined before the registers, and one that joined after
def test_a_compiled_record_joins_one_site_and_compiles_the_others(
    con: duckdb.DuckDBPyConnection, national: int
) -> None:
    listed, first, second, third = one(national), one(3), one(4), one(5)
    records = [
        rec(listed, 0, compiles=True, within=1000),
        rec(first, 100),
        rec(second, -200),
        rec(third, 300),
    ]
    built = build(con, records)
    assert built.together(listed, first)
    assert len(set(built.things.values())) == 3  # the registers' three sites stand apart
    for other in (second, third):
        row = built.link(listed, other)
        assert (row["relation"], row["used"], row["unused_reason"]) == (LinkRelation.COMPILES, True, None)
        assert (row["from_id"], row["to_id"]) == (listed, other)  # from the record that compiles
        assert row["id"] == unify_id(UnifyTable.LINK, row)


def test_two_national_lists_do_not_weld_two_registers(con: duckdb.DuckDBPyConnection) -> None:
    a, b = one(1), one(2)  # two compiled lists, older than the registers
    records = [
        rec(a, 0, compiles=True, within=50),
        rec(b, 40, compiles=True, within=50),
        rec(one(3), -40),
        rec(one(4), 80),
    ]
    records[2]["distance_m"] = records[3]["distance_m"] = 50
    built = build(con, records)
    assert built.together(a, b, one(3))
    assert not built.together(one(3), one(4))
    assert built.link(b, one(4))["relation"] == LinkRelation.COMPILES


def test_a_compiled_record_that_an_unlink_keeps_from_a_site_does_not_compile_it(con: duckdb.DuckDBPyConnection) -> None:
    listed = one(9)
    records = [rec(listed, 0, compiles=True), rec(one(3), 40), rec(one(4), -60)]
    built = build(con, records, errata=[erratum("no", ErratumOp.UNLINK, listed, one(4))])
    row = built.link(listed, one(4))
    assert (row["relation"], row["used"], row["unused_reason"]) == (LinkRelation.SAME, False, UnusedReason.UNLINKED)


def test_a_table_that_lists_a_key_space_makes_things_as_its_own_source_does(con: duckdb.DuckDBPyConnection) -> None:
    only = {**rec(one(1, "only"), 5000, lists=True), "source": space(2)}
    also = {**rec(one(1), lists=True), "source": space(3)}
    built = build(con, [rec(one(1)), also, only])
    assert built.things == {one(1): one(1), one(1, "only"): one(1, "only")}
    assert {m["id"]: m["source"] for m in built.members} == {one(1): space(1), one(1, "only"): space(2)}


def test_a_compiling_list_may_number_apart_what_a_register_numbers_as_one(con: duckdb.DuckDBPyConnection) -> None:
    deposit, zone, mine = one(9, "deposit"), one(9, "zone"), one(3)
    built = build(con, [rec(deposit, 0, compiles=True), rec(zone, 30, compiles=True), rec(mine, 10)])
    assert built.together(deposit, zone, mine)
    assert built.link(deposit, zone)["unused_reason"] == UnusedReason.SAME_KEY_SPACE


def test_a_correction_is_not_welded_to_what_a_rule_would_choose(con: duckdb.DuckDBPyConnection) -> None:
    listed, wrong, right = one(5), one(1), one(2)
    records = [rec(listed, 0), rec(wrong, 10), rec(right, 5000)]
    built = build(con, records, errata=[erratum("e1", ErratumOp.LINK, listed, right)])
    assert built.together(listed, right)
    assert not built.together(listed, wrong)


@pytest.mark.parametrize("turned", [False, True])
def test_an_unlink_of_compiles_keeps_the_link_from_being_made(con: duckdb.DuckDBPyConnection, turned: bool) -> None:
    listed, near_, other = one(9), one(3), one(4)
    records = [rec(listed, 0, compiles=True), rec(near_, 40), rec(other, -60)]
    ends = (other, listed) if turned else (listed, other)
    no = {**erratum("no", ErratumOp.UNLINK, *ends), "relation": LinkRelation.COMPILES}
    built = build(con, records, errata=[no])
    row = built.link(listed, other)
    assert (row["relation"], row["used"], row["unused_reason"]) == (LinkRelation.SAME, False, UnusedReason.UNLINKED)


@pytest.mark.parametrize("how", ["statement", "correction"])
def test_same_between_records_of_two_kinds_is_not_used(con: duckdb.DuckDBPyConnection, how: str) -> None:
    site, working = one(1), record_id("working", space(2), "1")
    built = build(
        con,
        [rec(site), rec(working, 5000)],
        references=[says(site, working)] if how == "statement" else [],
        errata=[erratum("e1", ErratumOp.LINK, site, working)] if how == "correction" else [],
    )
    assert not built.together(site, working)
    assert built.link(site, working)["unused_reason"] == UnusedReason.TWO_KINDS


def test_a_pair_given_twice_is_refused(con: duckdb.DuckDBPyConnection) -> None:
    records = [rec(one(1)), rec(one(2))]
    pairs = near_links(
        con,
        records=table(RECORDS, records),
        names=table(NAMES, [named(r, NAME) for r in (one(1), one(2))]),
        commodities=table(COMMODITIES, []),
        errata=table(ERRATA, []),
        noise=NOISE,
        confidence=CONFIDENCE,
    ).read_all()
    twice = pa.concat_tables([pairs, pairs])
    with pytest.raises(ChangedShapeError, match="twice"):
        join(con, records=table(JOINED, records), pairs=twice, key_spaces=SPACES)


# ---- order and growth


def world(
    seed: int, spaces: int, each: int = 40
) -> tuple[list[dict[str, Any]], list[dict[str, str]], list[dict[str, Any]]]:
    """Records close together with few names, so that the rules have much to refuse."""
    chance = random.Random(seed)
    records: list[dict[str, Any]] = []
    names: list[dict[str, str]] = []
    references: list[dict[str, Any]] = []
    made: list[str] = []
    for n in range(1, spaces + 1):
        compiles, copies = n in (2, 7), n in (2, 5)
        for key in range(each):
            record = one(n, str(key))
            records.append(
                rec(
                    record,
                    chance.uniform(0, 3000),
                    compiles=compiles,
                    within=chance.choice([None, 100.0, 400.0]),
                    copied=30.0 if copies else None,
                )
            )
            names.append(named(record, chance.choice(["Lady Jane", "Golden Gate", "Federation", "Unnamed"])))
            if made and chance.random() < 0.03:
                references.append(says(record, chance.choice(made)))
            made.append(record)
    return records, names, references


def test_the_result_does_not_depend_on_the_order_of_pairs_or_records(con: duckdb.DuckDBPyConnection) -> None:
    records, names, references = world(1, 8)
    errata = [erratum("no", ErratumOp.UNLINK, one(1, "0"), one(3, "0"))]
    built = build(con, records, names=names, references=references, errata=errata)
    for seed in (2, 3):
        again = build(con, records, names=names, references=references, errata=errata, shuffle=random.Random(seed))
        assert again.members == built.members
        assert again.links == built.links
    reasons = {r["unused_reason"] for r in built.links}
    assert {UnusedReason.SAME_KEY_SPACE, UnusedReason.TWO_THINGS} <= reasons
    assert LinkRelation.COMPILES in {r["relation"] for r in built.links}


def test_adding_a_source_ends_no_id_and_moves_no_record(con: duckdb.DuckDBPyConnection) -> None:
    for seed in range(5):
        records, names, _ = world(seed, 9)
        before: dict[str, str] = {}
        for last in range(1, 10):
            held = {space(n) for n in range(1, last + 1)}
            some = [r for r in records if r["source"] in held]
            known = {r["record_id"] for r in some}
            # a new publisher's own statements may join two things; those are left out here
            after = build(con, some, names=[n for n in names if n["record_id"] in known]).things
            assert {r: after[r] for r in before} == before, (seed, last)
            before = after
        assert len(set(before.values())) < len(before)
