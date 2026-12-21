"""Crosswalks (SPEC-MODEL 5.2): every object term exists; every value in a staged column a mapping crosswalks has a row
(otherwise it is listed as drift, never silently mapped). The staged half is skipped where the tables are not staged."""

from __future__ import annotations

import glob

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from ama import config
from ama.model import crosswalk, mapping2, registry

REG = registry.load()


def test_every_object_term_exists_in_its_vocabulary():
    assert crosswalk.validate(REG) == []


def test_every_crosswalk_has_the_sssom_header_and_columns():
    for stem in REG.crosswalk_files():
        cw = crosswalk.load(stem)
        assert cw.header.get("mapping_set_id") and cw.header.get("object_source", "").startswith("amaterm:"), stem
        assert cw.rows and {"subject_id", "subject_label", "predicate_id", "object_id", "confidence"} <= set(
            cw.rows[0]
        ), stem
        assert all(r["predicate_id"] in crosswalk.PREDICATES or r["object_id"] == crosswalk.NO_TERM for r in cw.rows), (
            stem
        )


def _staged_column(product: str, table: str, column: str):
    from ama.stage import safe_name

    files = sorted(glob.glob(str(config.ROOT / "stage" / product / table / "part-*.parquet"))) or sorted(
        glob.glob(str(config.ROOT / "stage" / product / f"*.mdb_{safe_name(table)}-*" / "part-*.parquet"))
    )
    if not files:
        pytest.skip(f"{product}/{table} is not staged on this machine")
    return pa.concat_tables([pq.read_table(f, columns=[column]) for f in files]).column(column).to_pylist()


# values with no crosswalk row, found by this test on the staged data of 2026-12-13 (empty: every value is covered)
KNOWN_DRIFT: dict[tuple[str, str, str], dict[str, int]] = {}


@pytest.mark.parametrize("product", ["au_qld_miningresources", "au_qld_minocc_db", "au_qld_abandonedmines"])
def test_every_value_of_a_crosswalked_column_has_a_row(product):
    m = mapping2.load(product)
    for tid, spec in m.tables.items():
        for col, line in (spec.get("columns") or {}).items():
            name = (
                line.get("crosswalk")
                if isinstance(line, dict) and isinstance(line.get("map"), str) and "rule" not in line
                else None
            )
            if not name or col == "shape" or "of_term" in line:
                continue
            vals = _staged_column(product, tid, col)
            if line.get("op") == "upper":  # the op runs before the crosswalk (engine._statement_value)
                vals = [str(v).upper() if v is not None else None for v in vals]
            assert crosswalk.drift(m.crosswalk_stem(name), vals) == KNOWN_DRIFT.get((product, tid, col), {}), (
                product,
                tid,
                col,
            )
