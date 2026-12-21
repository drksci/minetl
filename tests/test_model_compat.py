"""Stage A (SPEC-MODEL 9.4): the compatibility silver compiled from statements equals today's silver, byte for byte, on the
staged Queensland tables of layer 12 (au_qld_minocc) and layer 45 (au_qld_mineopenings). Skipped where they are not staged."""

from __future__ import annotations

import glob

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from ama import config, transform
from ama.model import compat, engine, mapping2, registry, statements as S

STAGE = config.ROOT / "stage"


def staged(product: str, layer: str) -> pa.Table:
    files = sorted(glob.glob(str(STAGE / product / layer / "part-*.parquet")))
    if not files:
        pytest.skip(f"{product}/{layer} is not staged on this machine")
    return pa.concat_tables([pq.read_table(f) for f in files])


def canonical_of(mt: engine.MappedTable) -> dict:
    return {"statements": mt.statements, "entities": mt.entities, "records": mt.records, "relations": mt.relations}


@pytest.fixture(scope="module")
def layer12():
    st = staged("au_qld_miningresources", "12")
    mt = engine.map_table("au_qld_miningresources", "12", st, mapping2.load("au_qld_miningresources"), registry.load())
    return st, mt


@pytest.fixture(scope="module")
def layer45():
    st = staged("au_qld_abandonedmines", "45")
    mt = engine.map_table("au_qld_abandonedmines", "45", st, mapping2.load("au_qld_abandonedmines"), registry.load())
    return st, mt


def test_stage_a_sites_equal_the_format_1_silver_byte_for_byte(layer12):
    st, mt = layer12
    legacy, source = config.mapping("au_qld_minocc"), config.all_sources()["au_qld_minocc"]
    oracle = transform.silver_table(
        "au_qld_minocc", [engine.staged_record(r, "site_no") for r in st.to_pylist()], legacy, source
    )
    got = compat.compat_silver(
        "au_qld_minocc", canonical_of(mt), source, legacy, "match", tables={("au_qld_miningresources", "12")}
    )
    assert got.schema.equals(oracle.schema) and got.num_rows == oracle.num_rows == 21380
    for name in oracle.schema.names:
        assert got.column(name).equals(oracle.column(name)), name
    assert transform.to_parquet(got) == transform.to_parquet(oracle)


def test_stage_a_features_equal_the_format_1_silver_byte_for_byte(layer45):
    st, mt = layer45
    legacy, source = config.mapping("au_qld_mineopenings"), config.all_sources()["au_qld_mineopenings"]
    oracle = transform.silver_features_table(
        "au_qld_mineopenings", [engine.staged_record(r, "objectid") for r in st.to_pylist()], legacy, source
    )
    got = compat.compat_features("au_qld_mineopenings", canonical_of(mt), source, legacy)
    assert got.schema.equals(oracle.schema) and got.num_rows == oracle.num_rows == 10439
    for name in oracle.schema.names:
        assert got.column(name).equals(oracle.column(name)), name
    assert transform.to_parquet(got) == transform.to_parquet(oracle)
