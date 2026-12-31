"""A drafted column is right where what it states is true by a person's mapping of its source
(`openspec/changes/unify-layer`, design section 5)."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml

from minetl.contracts.metadata import META_CONTENT, META_FETCHED
from minetl.engine.stamp import hashed
from minetl.unify.mapping import TableMapping
from minetl.unify.names import Verdict
from minetl.unify.questions import Coded
from minetl.unify.score import Judge
from minetl.unify.trial import Table
from rebuild.unify.fixtures import CATALOG
from rebuild.unify.test_drafting import LISTS

pytestmark = pytest.mark.fast
SOURCE = "xx_example_shafts"
RECORD = {"kind": "working", "key_space": SOURCE, "key": ["ID"]}
DEPTHS = [3.0 + 7 * i / 3 for i in range(40)]
ASIDE = {"AGAIN": "repeated", "LONG": "not_understood", "NOTE": "system"}


def _judge(root: Path) -> Judge:
    """A person maps the kind and the depth of 40 workings; `AGAIN` is the depth, stored with another rounding."""
    n = len(DEPTHS)
    table = pa.table(
        {
            "ID": [f"S-{i}" for i in range(n)],
            "KIND": ["Shaft", "Adit"] * (n // 2),
            "DEPTH": DEPTHS,
            "AGAIN": [round(d, 4) for d in DEPTHS],
            "LONG": [d + 100 for d in DEPTHS],
            "NOTE": ["x"] * n,
        }
    )
    stored = root / "shafts.parquet"
    rows, content = hashed(table)
    pq.write_table(
        rows.replace_schema_metadata({META_CONTENT: content, META_FETCHED: "2026-01-01T00:00:00+00:00"}), stored
    )
    folder = root / "catalog" / "mappings" / SOURCE
    folder.mkdir(parents=True)
    columns = {"KIND": {"is": "working_type", "by": "label", "codes": "kinds"}, "DEPTH": {"is": "depth_m", "unit": "m"}}
    mapping = {"data": {"blocks": [{"record": RECORD, "columns": columns}], "aside": ASIDE}}
    (folder / "mapping.yaml").write_text(yaml.safe_dump(mapping))
    (folder / "kinds.sssom.tsv").write_text(
        "subject_label\tobject_id\tconfidence\nAdit\tamaterm:working_type/adit\t1\nShaft\tamaterm:working_type/shaft\t1\n"
    )
    catalog = root / "catalog"
    for name in ("sources", "unify"):
        (catalog / name).symlink_to((CATALOG / name).resolve())
    assert LISTS.ontology is not None
    return Judge(catalog, [Table(SOURCE, "data", (stored,), "CC-BY-4.0")], LISTS.ontology)


def _draft(columns: dict[str, Any], record: dict[str, Any] = RECORD, aside: Sequence[str] = ()) -> TableMapping:
    left = [c for c in ("KIND", "DEPTH", "AGAIN", "LONG", "NOTE") if c not in columns or c in aside]
    block = {"record": record, "columns": columns}
    return TableMapping.model_validate({"blocks": [block], "aside": dict.fromkeys(left, "not_understood")})


KIND = {"is": ["working_type"], "by": "label"}
DEPTH = {"is": ["depth_m"], "unit": "m"}


def _verdicts(judge: Judge, draft: TableMapping, words: Sequence[Coded] = ()) -> dict[str, Verdict]:
    return judge.judge(SOURCE, "data", draft, {}, words)


def test_what_a_draft_states_of_a_person_s_record_is_right(tmp_path: Path) -> None:
    found = _verdicts(_judge(tmp_path), _draft({"KIND": KIND, "DEPTH": DEPTH}))
    assert found == dict.fromkeys(("KIND", "DEPTH", "AGAIN", "LONG", "NOTE"), Verdict.RIGHT)


def test_a_repeat_with_other_rounding_is_right(tmp_path: Path) -> None:
    found = _verdicts(_judge(tmp_path), _draft({"KIND": KIND, "DEPTH": DEPTH, "AGAIN": DEPTH}))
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
    found = _verdicts(_judge(tmp_path), _draft({"KIND": KIND, "DEPTH": row}))
    assert (found["DEPTH"], found["KIND"]) == (verdict, Verdict.RIGHT)


def test_a_word_judged_as_another_term_is_wrong(tmp_path: Path) -> None:
    words = [Coded("KIND", "Adit", "working_type", "WINZE", 1.0, False)]
    found = _verdicts(_judge(tmp_path), _draft({"KIND": KIND, "DEPTH": DEPTH}), words)
    assert (found["KIND"], found["DEPTH"]) == (Verdict.CONTRADICTS, Verdict.RIGHT)


def test_another_record_key_makes_every_statement_unsaid(tmp_path: Path) -> None:
    record = {**RECORD, "key": ["LONG"]}
    found = _verdicts(_judge(tmp_path), _draft({"KIND": KIND, "DEPTH": DEPTH}, record))
    assert (found["KIND"], found["DEPTH"]) == (Verdict.UNSAID, Verdict.UNSAID)


def test_a_column_set_aside_that_alone_says_something_is_missed(tmp_path: Path) -> None:
    found = _verdicts(_judge(tmp_path), _draft({"KIND": KIND}))
    assert (found["DEPTH"], found["AGAIN"]) == (Verdict.MISSED, Verdict.RIGHT)


def test_a_source_that_no_person_has_mapped_is_not_judged(tmp_path: Path) -> None:
    assert _judge(tmp_path).judge("xx_example_pits", "data", _draft({"KIND": KIND}), {}, ()) == {}
