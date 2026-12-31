"""A drafted column is right where what it states is true by a person's mapping of its source
(`openspec/changes/unify-layer`, design section 5)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml

from minetl.contracts.metadata import META_CONTENT, META_FETCHED
from minetl.engine.stamp import hashed
from minetl.unify.mapping import TableMapping
from minetl.unify.names import ColumnPart, Verdict
from minetl.unify.questions import Coded
from minetl.unify.score import Judge
from minetl.unify.trial import Table
from rebuild.unify.fixtures import CATALOG
from rebuild.unify.test_drafting import LISTS

pytestmark = pytest.mark.fast
SOURCE = "xx_example_shafts"
RECORD = {"kind": "working", "key_space": SOURCE, "key": ["ID"]}
DEPTHS = [3.0 + 7 * i / 3 for i in range(40)]
ASIDE = {"AGAIN": "repeated", "LONG": "not_understood", "NOTE": "system", "EMPTY": "empty"}
COLUMNS = ("KIND", "DEPTH", "AGAIN", "LONG", "NOTE", "ZERO", "EMPTY")


def _store(root: Path, name: str, columns: dict[str, Any]) -> Table:
    root.mkdir(exist_ok=True)
    stored = root / f"{name}.parquet"
    rows, content = hashed(pa.table(columns))
    said = {META_CONTENT: content, META_FETCHED: "2026-01-01T00:00:00+00:00"}
    pq.write_table(rows.replace_schema_metadata(said), stored)
    return Table(SOURCE, name, (stored,), "CC-BY-4.0")


def _judge(
    root: Path, more: Mapping[str, tuple[dict[str, Any], dict[str, Any]]] | None = None, records: int = 3000
) -> Judge:
    """A person maps the kind, the depth and the least depth (all 0) of 40 workings; `AGAIN` is the depth, stored with
    another rounding, and `EMPTY` has no value. `more` are further tables, each with its columns and its mapping."""
    n = len(DEPTHS)
    tables = [
        _store(
            root,
            "data",
            {
                "ID": [f"S-{i}" for i in range(n)],
                "KIND": ["Shaft", "Adit"] * (n // 2),
                "DEPTH": DEPTHS,
                "AGAIN": [round(d, 4) for d in DEPTHS],
                "LONG": [d + 100 for d in DEPTHS],
                "NOTE": ["x"] * n,
                "ZERO": [0.0] * n,
                "EMPTY": pa.nulls(n, pa.string()),
            },
        )
    ]
    folder = root / "catalog" / "mappings" / SOURCE
    folder.mkdir(parents=True)
    columns = {
        "KIND": {"is": "working_type", "by": "label", "codes": "kinds"},
        "DEPTH": {"is": "depth_m", "unit": "m"},
        "ZERO": {"is": "depth_min_m", "unit": "m"},
    }
    mapping = {"data": {"blocks": [{"record": RECORD, "columns": columns}], "aside": ASIDE}}
    for name, (stored, said) in (more or {}).items():
        if stored:
            tables.append(_store(root, name, stored))
        mapping[name] = said
    (folder / "mapping.yaml").write_text(yaml.safe_dump(mapping))
    (folder / "kinds.sssom.tsv").write_text(
        "subject_label\tobject_id\tconfidence\nAdit\tamaterm:working_type/adit\t1\nShaft\tamaterm:working_type/shaft\t1\n"
    )
    catalog = root / "catalog"
    for name in ("sources", "unify"):
        (catalog / name).symlink_to((CATALOG / name).resolve())
    assert LISTS.ontology is not None
    return Judge(catalog, tables, LISTS.ontology, records=records)


def _draft(columns: dict[str, Any], record: dict[str, Any] = RECORD, aside: Sequence[str] = ()) -> TableMapping:
    left = [c for c in COLUMNS if c not in columns or c in aside]
    block = {"record": record, "columns": columns}
    return TableMapping.model_validate({"blocks": [block], "aside": dict.fromkeys(left, "not_understood")})


KIND = {"is": ["working_type"], "by": "label"}
DEPTH = {"is": ["depth_m"], "unit": "m"}
ZERO = {"is": ["depth_min_m"], "unit": "m"}
DEPTH_ROW = {"is": ["depth_m"], "unit": "m"}
GOOD = {"KIND": KIND, "DEPTH": DEPTH, "ZERO": ZERO}


def _verdicts(judge: Judge, draft: TableMapping, words: Sequence[Coded] = ()) -> dict[str, Verdict]:
    return {column: found.verdict for column, found in judge.judge(SOURCE, "data", draft, {}, words).items()}


def test_what_a_draft_states_of_a_person_s_record_is_right(tmp_path: Path) -> None:
    found = _judge(tmp_path).judge(SOURCE, "data", _draft(GOOD), {}, ())
    assert {c: (f.verdict, f.is_row) for c, f in found.items()} == {
        c: (Verdict.RIGHT if c in GOOD else Verdict.UNSCORED, c in GOOD) for c in COLUMNS
    }


def test_a_repeat_with_other_rounding_is_right(tmp_path: Path) -> None:
    found = _verdicts(_judge(tmp_path), _draft({**GOOD, "AGAIN": DEPTH}))
    assert found["AGAIN"] == Verdict.RIGHT


@pytest.mark.parametrize(
    ("row", "verdict"),
    [
        ({"is": ["length_m"], "unit": "m"}, Verdict.UNSAID),  # another property of the same type
        ({"is": ["depth_m"], "unit": "[ft_i]"}, Verdict.CONTRADICTS),
        ({"is": ["depth_b"]}, Verdict.UNSAID),  # one that no list has
    ],
    ids=["property", "unit", "unlisted"],
)
def test_a_column_that_states_something_else_is_wrong(tmp_path: Path, row: dict[str, Any], verdict: Verdict) -> None:
    found = _verdicts(_judge(tmp_path), _draft({**GOOD, "DEPTH": row}))
    assert (found["DEPTH"], found["KIND"]) == (verdict, Verdict.RIGHT)


def test_a_wrong_unit_is_wrong_where_every_value_is_zero(tmp_path: Path) -> None:
    found = _verdicts(_judge(tmp_path), _draft({**GOOD, "ZERO": {"is": ["depth_min_m"], "unit": "[ft_i]"}}))
    assert found["ZERO"] == Verdict.CONTRADICTS


def test_a_word_judged_as_another_term_is_wrong(tmp_path: Path) -> None:
    words = [Coded("KIND", "Adit", "working_type", "WINZE", 1.0, False)]
    found = _verdicts(_judge(tmp_path), _draft(GOOD), words)
    assert (found["KIND"], found["DEPTH"]) == (Verdict.CONTRADICTS, Verdict.RIGHT)


@pytest.mark.parametrize("dropped", ["nothing", "unknown"])
def test_a_column_whose_words_are_dropped_is_wrong(tmp_path: Path, dropped: str) -> None:
    kind = {**KIND, "nothing": ["Adit"]} if dropped == "nothing" else KIND
    words = [Coded("KIND", "Adit", "working_type", "UNKNOWN", 1.0, False)] if dropped == "unknown" else []
    found = _verdicts(_judge(tmp_path), _draft({**GOOD, "KIND": kind}), words)
    assert found["KIND"] == Verdict.UNSAID


def test_another_record_key_makes_every_statement_unsaid(tmp_path: Path) -> None:
    found = _verdicts(_judge(tmp_path), _draft(GOOD, {**RECORD, "key": ["LONG"]}))
    assert (found["KIND"], found["DEPTH"]) == (Verdict.UNSAID, Verdict.UNSAID)


def test_a_wrong_part_is_not_credited_with_what_the_other_column_says(tmp_path: Path) -> None:
    found = _verdicts(
        _judge(tmp_path), _draft({**GOOD, "NOTE": {"part": "unit", "with": "DEPTH"}, "DEPTH": {"is": ["depth_m"]}})
    )
    assert Verdict.RIGHT not in (found["NOTE"], found["DEPTH"])
    labelled = _verdicts(_judge(tmp_path / "label"), _draft({**GOOD, "NOTE": {"part": "label", "with": "KIND"}}))
    assert (labelled["NOTE"], labelled["KIND"]) == (Verdict.UNSAID, Verdict.RIGHT)


@pytest.mark.parametrize("part", list(ColumnPart))  # every part: none takes the credit of the column it hangs on
def test_no_part_takes_the_other_column_s_credit(tmp_path: Path, part: ColumnPart) -> None:
    found = _verdicts(_judge(tmp_path), _draft({**GOOD, "NOTE": {"part": part.value, "with": "DEPTH"}}))
    assert found["NOTE"] != Verdict.RIGHT


@pytest.mark.parametrize("part", [ColumnPart.NOTE, ColumnPart.ZONE, ColumnPart.QUALIFIER, ColumnPart.LABEL])
def test_a_part_that_the_person_gave_too_is_right(tmp_path: Path, part: ColumnPart) -> None:
    held = {"ID": [f"S-{i}" for i in range(len(DEPTHS))], "DEPTH": DEPTHS, "SAID": ["x"] * len(DEPTHS)}
    columns = {"DEPTH": {"is": "depth_m", "unit": "m"}, "SAID": {"part": part.value, "with": "DEPTH"}}
    judge = _judge(tmp_path, {"more": (held, {"blocks": [{"record": RECORD, "columns": columns}]})})
    said = {"DEPTH": DEPTH, "SAID": {"part": part.value, "with": "DEPTH"}}
    draft = TableMapping.model_validate({"blocks": [{"record": RECORD, "columns": said}]})
    assert judge.judge(SOURCE, "more", draft, {}, ())["SAID"].verdict == Verdict.RIGHT


@pytest.mark.parametrize("column", ["NEG", "OTHER"], ids=["the same column", "another"])
def test_a_value_invalid_on_both_sides_counts_neither_way_in_its_own_column(tmp_path: Path, column: str) -> None:
    held = {"ID": [f"N-{i}" for i in range(len(DEPTHS))], "NEG": [-1.0] * len(DEPTHS), "OTHER": [-1.0] * len(DEPTHS)}
    said = {"blocks": [{"record": RECORD, "columns": {"NEG": {"is": "depth_m", "unit": "m"}}}]}
    judge = _judge(tmp_path, {"bad": (held, {**said, "aside": {"OTHER": "system"}})})
    draft = TableMapping.model_validate({"blocks": [{"record": RECORD, "columns": {column: DEPTH_ROW}}]})
    found = judge.judge(SOURCE, "bad", draft, {}, ())[column].verdict
    assert found == (Verdict.UNSCORED if column == "NEG" else Verdict.UNSAID)


def test_what_changes_nothing_is_not_scored(tmp_path: Path) -> None:
    found = _verdicts(_judge(tmp_path), _draft({**GOOD, "EMPTY": {"part": "note", "with": "DEPTH"}}))
    assert (found["EMPTY"], found["DEPTH"]) == (Verdict.UNSCORED, Verdict.RIGHT)
    described = _verdicts(_judge(tmp_path / "row"), _draft({**GOOD, "EMPTY": {"is": ["description"]}}))
    assert described["EMPTY"] == Verdict.UNSCORED


def test_a_column_set_aside_that_alone_says_something_is_missed(tmp_path: Path) -> None:
    found = _verdicts(_judge(tmp_path), _draft({"KIND": KIND}))
    assert (found["DEPTH"], found["AGAIN"]) == (Verdict.MISSED, Verdict.UNSCORED)


def test_a_column_set_aside_whose_statements_another_column_makes_is_right(tmp_path: Path) -> None:
    copy = {"ID": [f"S-{i}" for i in range(len(DEPTHS))], "DEEP": DEPTHS}
    block = {"record": RECORD, "columns": {"DEEP": {"is": "depth_m", "unit": "m"}}}
    judge = _judge(tmp_path, {"copy": (copy, {"blocks": [block]})})
    assert _verdicts(judge, _draft({"KIND": KIND}))["DEPTH"] == Verdict.RIGHT


@pytest.mark.parametrize(("rows", "filled"), [(20, 20), (6000, 6)], ids=["a small table", "a rare column"])
def test_the_sample_reaches_every_table_and_every_column_s_rows(tmp_path: Path, rows: int, filled: int) -> None:
    many = {"ID": [f"B-{i}" for i in range(6000)], "NAME": ["n"] * 6000}
    few = {"ID": [f"F-{i}" for i in range(rows)], "DEPTH": [1.5 if i < filled else None for i in range(rows)]}
    block = {"record": RECORD, "columns": {"DEPTH": {"is": "depth_m", "unit": "m"}}}
    big = {"record": RECORD, "columns": {"NAME": {"is": "description"}}}
    judge = _judge(tmp_path, {"big": (many, {"blocks": [big]}), "few": (few, {"blocks": [block]})}, records=100)
    wrong = {"record": RECORD, "columns": {"DEPTH": {"is": ["length_m"], "unit": "m"}}}
    found = judge.judge(SOURCE, "few", TableMapping.model_validate({"blocks": [wrong]}), {}, ())
    assert found["DEPTH"].verdict == Verdict.UNSAID


def test_a_table_that_a_person_mapped_and_that_is_not_stored_is_left_out_and_said(tmp_path: Path) -> None:
    block = {"record": RECORD, "columns": {"DEPTH": {"is": "depth_m", "unit": "m"}}}
    judge = _judge(tmp_path, {"gone": ({}, {"blocks": [block]})})
    assert _verdicts(judge, _draft(GOOD))["DEPTH"] == Verdict.RIGHT
    assert judge.notes == [f"not judged by {SOURCE}:gone: it is not stored"]


def test_a_source_that_no_person_has_mapped_is_not_judged(tmp_path: Path) -> None:
    assert _judge(tmp_path).judge("xx_example_pits", "data", _draft({"KIND": KIND}), {}, ()) == {}
