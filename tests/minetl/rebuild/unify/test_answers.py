"""The proposals of what two looks say alike, and how often each author is right (`openspec/changes/unify-layer`, task
2.3c)."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml

from minetl.contracts.columns import SOURCE_ROW_HASH
from minetl.contracts.metadata import META_CONTENT, META_FETCHED
from minetl.contracts.types import ChangeOperation, ChangeState, MappingOrigin
from minetl.engine.stamp import hashed
from minetl.unify.answers import MIN_SCORED, Agreed, Score, agreed, precision, scores, share_lines, shares
from minetl.unify.ask import ask
from minetl.unify.calls import Call, CallBook
from minetl.unify.columns import Column, read_columns
from minetl.unify.map import map_table
from minetl.unify.mapping import TableMapping
from minetl.unify.names import CallState, CodeMeaning, Look, QuestionKind, ValueType, Verdict
from minetl.unify.opening import Opening
from minetl.unify.profile import profile_table
from minetl.unify.questions import Coded
from minetl.unify.score import Judge, Judged, verdicts
from minetl.unify.trial import PRECISION, Bound, Inputs, Settled, Table, settle
from rebuild.unify.fixtures import (
    ABOUT,
    CATALOG,
    SETTINGS,
    SHAFTS,
    Answering,
    answer,
    at_every,
    profiled,
    row,
    shafts,
    write,
)
from rebuild.unify.test_drafting import LISTS
from rebuild.unify.test_trial import NOW

pytestmark = pytest.mark.fast

TABLE = f"{SHAFTS}:data"
FIRST_TABLE = "session:m/first/table:2"
FIRST_CODE = "session:m/first/code:1"
Changed = Callable[[Call, dict[str, Any]], None]


class _Says(Answering):
    """The fixtures' answers, each changed by `change`."""

    def __init__(self, change: Changed) -> None:
        super().__init__()
        self._change = change

    def send(self, calls: Sequence[Call]) -> list[Call]:
        out: list[Call] = []
        depth = {Look.FIRST: "working.depth_b", Look.SECOND: "working.depth_a"}
        for call in calls:
            said = answer(call.question, depth[call.look])
            self._change(call, said)
            out.append(call.ended(CallState.ANSWERED, model="m", answer=said))
        return out


def _as_given(call: Call, said: dict[str, Any]) -> None: ...


def _new_term(call: Call, said: dict[str, Any]) -> None:
    """Both looks give `Shaft` a term that no list has, and `Adit` one that the list has."""
    if call.kind != QuestionKind.CODE:
        return
    terms = {"Adit": "ADIT", "Shaft": "TIMBERED"}
    shown = call.question.shown["evidence"]["values"]
    for value in said["values"]:
        term = terms[shown[value["value"]]["value"]]
        meaning = CodeMeaning.NEW_TERM if term == "TIMBERED" else CodeMeaning.TERM
        value |= {"meaning": meaning, "term": term}
    said["new_terms"] = [
        {"code": "TIMBERED", "label": "Timbered", "definition": "Held up by timber.", "why": "w", "confidence": 0.9}
    ]


def _answered(root: Path, change: Changed = _as_given) -> tuple[list[Column], list[Call]]:
    columns = [c for c in profiled(root) if c.source == SHAFTS]
    provider = _Says(change)
    for _ in range(8):
        ask(columns, ABOUT, LISTS, SETTINGS, at_every(SETTINGS, provider), CallBook(root), lambda _: None)
    return columns, list(CallBook(root).calls)


def _open(columns: list[Column], calls: list[Call]) -> Opening:
    return Opening(columns, ABOUT, LISTS, SETTINGS, calls)


def _subjects(found: Agreed) -> list[tuple[ChangeOperation, str]]:
    return [(p.operation, p.subject) for p in found.proposals]


def test_what_both_looks_say_alike_is_proposed(tmp_path: Path) -> None:
    columns, calls = _answered(tmp_path, _new_term)
    found = agreed(_open(columns, calls), CATALOG)
    assert _subjects(found) == [
        (ChangeOperation.ADD, "classes.working.attributes.depth_a"),
        (ChangeOperation.ADD, "enums.working_type.permissible_values.TIMBERED"),
        (ChangeOperation.MAP, TABLE),
        (ChangeOperation.MAP, f"{TABLE}.DEPTH"),
        (ChangeOperation.MAP, f"{TABLE}.KIND"),
        (ChangeOperation.MAP, f"{TABLE}.KIND=Adit"),
        (ChangeOperation.MAP, f"{TABLE}.KIND=Shaft"),
    ]
    assert (found.differing, found.unsayable, found.sources) == (0, 0, {SHAFTS})
    by = {p.subject: p for p in found.proposals}
    assert {p.origin for p in found.proposals} == {MappingOrigin.INFERRED}
    assert by[TABLE].author == FIRST_TABLE and by[f"{TABLE}.KIND=Adit"].author == FIRST_CODE
    column = by[f"{TABLE}.KIND"]
    assert json.loads(column.after or "") == {"is": ["working_type"], "by": "label"}
    assert column.profile == next(c.key for c in columns if c.name == "KIND")
    evidence = json.loads(column.evidence)
    looked = {c.id for c in calls if c.kind == QuestionKind.TABLE}
    assert set(evidence["calls"]) == looked and evidence["rests_on"] == ["name"]
    assert column.reason == "w"


def test_what_the_looks_say_differently_gives_nothing_and_is_counted(tmp_path: Path) -> None:
    def differ(call: Call, said: dict[str, Any]) -> None:
        if call.look != Look.SECOND:
            return
        if call.kind == QuestionKind.TABLE:
            next(r for r in said["blocks"][0]["columns"] if r["column"] == "DEPTH")["unit"] = "[ft_i]"
        if call.kind == QuestionKind.CODE:
            said["values"][0] |= {"meaning": CodeMeaning.TERM, "term": "ADIT"}

    columns, calls = _answered(tmp_path, differ)
    found = agreed(_open(columns, calls), CATALOG)
    assert _subjects(found) == [
        (ChangeOperation.MAP, TABLE),
        (ChangeOperation.MAP, f"{TABLE}.KIND"),
        (ChangeOperation.MAP, f"{TABLE}.KIND=Shaft"),
    ]
    assert found.differing == 2


def test_the_same_answers_give_the_same_proposals_in_any_order(tmp_path: Path) -> None:
    columns, calls = _answered(tmp_path, _new_term)
    first = agreed(_open(columns, calls), CATALOG)
    assert agreed(_open(columns[::-1], calls[::-1]), CATALOG) == first


def _cut_by(first: str, second: str) -> Changed:
    """Each look reads `METALS` as a list in one cell, cut by its own pattern."""

    def change(call: Call, said: dict[str, Any]) -> None:
        if call.kind == QuestionKind.TABLE:
            split = first if call.look == Look.FIRST else second
            said["blocks"][0]["columns"].append(row("METALS", "commodity", by="label", split=split))
            said["aside"] = [a for a in said["aside"] if a["column"] != "METALS"]

    return change


def _listed_in_cells(root: Path, mark: str, change: Changed) -> tuple[list[Column], list[Call]]:
    """`_answered` of the shafts with the metals of a cell parted by `mark`."""
    metals = shafts()["METALS"].to_pylist()
    table = shafts().set_column(5, "METALS", pa.array([str(v).replace(";", mark) for v in metals]))
    profile = profile_table(SHAFTS, "data", [write(table, root / "cells.parquet")], SETTINGS)
    said = profile.append_column("source", pa.array([SHAFTS] * profile.num_rows))
    columns = read_columns([write(said, root / "cells-p.parquet")])
    provider = _Says(change)
    for _ in range(8):
        ask(columns, ABOUT, LISTS, SETTINGS, at_every(SETTINGS, provider), CallBook(root), lambda _: None)
    return columns, list(CallBook(root).calls)


# `;` is a mark that the profile knows, and it holds the items; `+` is none, and it holds the cells
@pytest.mark.parametrize("mark", [";", "+"], ids=["items", "cells"])
@pytest.mark.parametrize("is_kept", [True, False], ids=["the same pieces", "other pieces"])
def test_two_patterns_that_cut_alike_are_the_same(tmp_path: Path, mark: str, is_kept: bool) -> None:
    first = rf"\s*[{mark}]\s*"
    columns, calls = _listed_in_cells(tmp_path, mark, _cut_by(first, f"[{mark}]" if is_kept else ","))
    found = _open(columns, calls).drafted(SHAFTS, "data")
    assert found is not None
    rows = found[0].blocks[0].columns
    assert (rows["METALS"].split if "METALS" in rows else None) == (first if is_kept else None)


def test_two_patterns_that_cut_no_value_are_not_the_same(tmp_path: Path) -> None:
    columns, calls = _listed_in_cells(tmp_path, "+", _cut_by(",", "[|]"))
    found = _open(columns, calls).drafted(SHAFTS, "data")
    assert found is not None
    assert "METALS" not in found[0].blocks[0].columns


def test_the_words_of_a_cut_column_are_its_pieces(tmp_path: Path) -> None:
    _, calls = _listed_in_cells(tmp_path, "+", _cut_by("[+]", "[+]"))
    asked = [
        (v["value"], v["rows"])
        for call in calls
        if call.kind == QuestionKind.CODE and call.look == Look.FIRST
        for v in (call.shown or {})["evidence"]["values"].values()
        if v["value"] not in ("Adit", "Shaft")
    ]
    assert sorted(asked) == [("Au", 20), ("Cu", 20), ("Pb", 15), ("Sn", 15)]


def test_a_new_property_says_all_of_itself_with_no_unit_too(tmp_path: Path) -> None:
    def unitless(call: Call, said: dict[str, Any]) -> None:
        for new in said.get("new_properties", ()):
            new |= {"type": ValueType.TEXT, "unit": None}
        for block in said.get("blocks", ()):
            for one in block["columns"]:
                one["unit"] = None

    columns, calls = _answered(tmp_path, unitless)
    opening = _open(columns, calls)
    found = opening.new_properties()
    assert found and all({"label", "definition", "type", "unit", "terms"} == set(said) for said in found.values())
    agreed(opening, CATALOG)


def _persons(catalog: Path) -> Path:
    """A person's mapping of the shafts: the depth is `depth_m`, and `Adit` is a term."""
    folder = catalog / "mappings" / SHAFTS
    folder.mkdir(parents=True)
    record = {"kind": "working", "key_space": SHAFTS, "key": "ID"}
    said = {
        "KIND": {"is": "working_type", "by": "label", "codes": "kinds"},
        "DEPTH": {"is": "depth_m", "unit": "m"},
    }
    aside = dict.fromkeys(("OWNER", "SIZE", "METALS", "REMARKS", "BLANK"), "system")
    block = {"record": record, "columns": said}
    (folder / "mapping.yaml").write_text(yaml.safe_dump({"data": {"blocks": [block], "aside": aside}}))
    (folder / "kinds.sssom.tsv").write_text(
        "subject_label\tobject_id\tconfidence\nAdit\tamaterm:working_type/adit\t1\nShaft\tsssom:NoTermFound\t1\n"
    )
    return catalog


def _judge(root: Path) -> Judge:
    """The person's mapping of the shafts over their stored table."""
    rows, content = hashed(shafts())
    said = {META_CONTENT: content, META_FETCHED: "2026-01-01T00:00:00+00:00"}
    stored = root / "stored.parquet"
    pq.write_table(rows.replace_schema_metadata(said), stored)
    catalog = _persons(root / "catalog")
    for name in ("sources", "unify"):
        (catalog / name).symlink_to((CATALOG / name).resolve())
    assert LISTS.ontology is not None
    return Judge(catalog, [Table(SHAFTS, "data", (stored,), "CC-BY-4.0")], LISTS.ontology)


def test_an_author_is_scored_on_what_a_person_wrote_too(tmp_path: Path) -> None:
    columns, calls = _answered(tmp_path)
    judge = _judge(tmp_path)
    found = scores(_open(columns, calls), judge)
    second = [name.replace("first", "second") for name in (FIRST_CODE, FIRST_TABLE)]
    # of seven columns the drafts give two a meaning, and both are wrong: the depth's names a property that no list has,
    # and the kind states what one of its words was judged to be, which the person's code row does not say
    assert (found[FIRST_TABLE], found[FIRST_CODE]) == (Score(0, 2), Score(1, 2))
    assert found.keys() == {FIRST_CODE, FIRST_TABLE, *second}
    assert scores(_open(columns, calls), judge, left_out={SHAFTS}) == {}
    catalog = tmp_path / "catalog"
    assert agreed(_open(columns, calls), catalog).sources == {SHAFTS}  # a property of ours is no person's


def test_a_column_left_out_leaves_the_others_of_its_source_scored(tmp_path: Path) -> None:
    columns, calls = _answered(tmp_path)
    found = scores(_open(columns, calls), _judge(tmp_path), left_out={f"{SHAFTS}:data.DEPTH"})
    assert (found[FIRST_TABLE], found[FIRST_CODE]) == (Score(0, 1), Score(1, 2))


def test_only_a_column_given_a_meaning_counts_towards_the_bar(tmp_path: Path) -> None:
    said = {
        "KIND": Judged(Verdict.UNSAID, True),
        "DEPTH": Judged(Verdict.RIGHT, True),
        "OWNER": Judged(Verdict.UNSCORED, True),
        "SIZE": Judged(Verdict.RIGHT, False),
        "METALS": Judged(Verdict.MISSED, False),
    }

    class Said(Judge):
        def judge(
            self, source: str, table: str, draft: TableMapping, queries: Mapping[str, str], words: Sequence[Coded]
        ) -> dict[str, Judged]:
            return said

    columns, calls = _answered(tmp_path)
    assert LISTS.ontology is not None
    found = scores(_open(columns, calls), Said(_persons(tmp_path / "catalog"), [], LISTS.ontology))
    assert found[FIRST_TABLE] == Score(1, 2)


def test_the_share_right_is_said_of_each_look_and_of_both_over_facts_and_columns_apart(tmp_path: Path) -> None:
    def differ(call: Call, said: dict[str, Any]) -> None:
        if call.kind == QuestionKind.TABLE and call.look == Look.SECOND:
            next(r for r in said["blocks"][0]["columns"] if r["column"] == "DEPTH")["unit"] = "[ft_i]"

    columns, calls = _answered(tmp_path, differ)
    found = shares(_open(columns, calls), _judge(tmp_path))
    for who in ("first", "second", "agreed"):
        assert [found.facts[what, who] for what in ("kind", "key", "key space")] == [[1, 1]] * 3
    first, both = (verdicts(found.columns[who].values(), True) for who in ("first", "agreed"))
    assert (first[Verdict.CONTRADICTS], first[Verdict.UNSAID], sum(first.values())) == (1, 1, 2)
    # the looks differ on the depth, so it is set aside, and what it says is said by no other column
    assert (both[Verdict.CONTRADICTS], sum(both.values())) == (1, 1)
    aside = verdicts(found.columns["agreed"].values(), False)
    assert (aside[Verdict.MISSED], aside[Verdict.UNSCORED]) == (1, 5)  # a column of which nothing is said
    lines = share_lines(found)
    assert lines[0] == "facts, first look: kind 1 of 1, key 1 of 1, key space 1 of 1"
    assert lines[1:3] == [
        "columns given a meaning, first look: right 0, contradicts 1, unsaid 1, unscored 0, of 2",
        "columns set aside, first look: right 0, missed 0, unscored 5, of 5",
    ]


def test_too_few_answers_give_no_precision() -> None:
    assert precision({"a": Score(MIN_SCORED - 1, MIN_SCORED - 1), "b": Score(MIN_SCORED - 1, MIN_SCORED)}) == {
        "b": (MIN_SCORED - 1) / MIN_SCORED
    }
    assert PRECISION**MIN_SCORED < 0.05 <= PRECISION ** (MIN_SCORED - 1)


def _settle(root: Path, found: Agreed, figures: dict[str, float]) -> Settled:
    stored = shafts()
    stored = stored.append_column(SOURCE_ROW_HASH, pa.array([f"r{i}" for i in range(stored.num_rows)]))
    part = root / "stored.parquet"
    pq.write_table(stored.replace_schema_metadata({META_FETCHED: "2026-12-01T00:00:00+00:00"}), part)
    inputs = Inputs(
        file=CATALOG / "unify" / "minetl.yaml",
        catalog=root / "empty",
        tables=(Table(SHAFTS, "data", (part,), "CC-BY-4.0"),),
        map_table=map_table,
        work=root / "work",
        precision=figures,
    )
    return settle(found.proposals, inputs=inputs, stored=(), run="run-1", now=NOW)


def test_settle_applies_a_good_proposal_and_holds_back_a_bad_one(tmp_path: Path) -> None:
    def bad(call: Call, said: dict[str, Any]) -> None:
        _new_term(call, said)
        if call.kind == QuestionKind.TABLE:  # both looks take a size written as `1x2.0` for a length
            said["aside"] = [a for a in said["aside"] if a["column"] != "SIZE"]
            said["blocks"][0]["columns"].append(row("SIZE", "length_m", unit="m"))

    columns, calls = _answered(tmp_path, bad)
    found = agreed(_open(columns, calls), CATALOG)
    done = _settle(tmp_path, found, {FIRST_TABLE: 1.0, FIRST_CODE: 1.0})
    states = {r.subject: r.state for r in done.rows}
    assert states.pop(f"{TABLE}.SIZE") == ChangeState.WAITING
    assert Bound.PARSED in next(r.trial or "" for r in done.rows if r.subject == f"{TABLE}.SIZE")
    assert set(states.values()) == {ChangeState.APPLIED} and len(states) == len(found.proposals) - 1
    held = _settle(tmp_path, found, {})
    assert {r.state for r in held.rows} == {ChangeState.WAITING}
    assert all(Bound.BELOW_BAR in (r.trial or "") for r in held.rows)
