"""`site_profile`: the current rule over the rebuild's rows."""

from __future__ import annotations

from pathlib import Path

import pyarrow as pa
import pytest

from minetl.engine.stamp import stamp
from minetl.producers.profile import SITE_PROFILE, profile_spec, site_profile_rows

pytestmark = pytest.mark.fast

CATALOG = Path(__file__).resolve().parents[3] / "catalog"
LICENCES = {"au_qld_minocc": "CC-BY-4.0", "au_qld_minocc_db": "CC-BY-SA-4.0", "au_nat_deposits": "CC0-1.0"}


def _statement(source: str, key: str, attribute: str, **values: object) -> dict[str, object]:
    empty = dict.fromkeys(("v_text", "v_num", "v_term_code", "of_term", "v_start", "v_end"))
    return {
        **empty,
        "site_namespace": "au_qld_minocc",
        "site_key": key,
        "source_id": source,
        "source_table": "data",
        "attribute": attribute,
        "origin": "source",
        "confidence": 1.0,
        **values,
    }


def _rows(statements: list[dict[str, object]], resources: list[str]) -> pa.Table:
    sites = pa.table({"site_id": ["s1", "s2"], "name": ["Big Hill", "Quiet"], "licence": ["CC-BY-4.0", "CC-BY-4.0"]})
    members = pa.table({"site_id": ["s1", "s2"], "namespace": ["au_qld_minocc"] * 2, "key": ["1", "2"]})
    return site_profile_rows(
        sites,
        members,
        [pa.Table.from_pylist(statements)],
        pa.table({"SITE_NO": pa.array(resources, pa.string())}),
        catalog=CATALOG,
        licences=LICENCES,
    )["site_profile"]


def test_a_row_holds_what_the_statements_say_and_nothing_where_they_are_silent() -> None:
    rows = _rows(
        [
            _statement("au_qld_minocc", "1", "name", v_text="Big Hill"),
            _statement("au_qld_minocc", "1", "name", v_text="Old Big Hill"),
            _statement("au_qld_minocc", "1", "ore_mineral", v_text="galena"),
        ],
        [],
    ).to_pylist()
    assert len(rows) == 1  # a site with nothing to say has no row
    assert rows[0]["alt_names"] == ["Old Big Hill"]
    assert rows[0]["ore_minerals"] == ["galena"]
    assert rows[0]["has_production"] is None and rows[0]["has_resource"] is None


def test_columns_keep_their_declared_types_when_no_site_has_a_value() -> None:
    rows = _rows([_statement("au_qld_minocc", "1", "ore_mineral", v_text="galena")], [])
    declared = profile_spec(CATALOG).outputs.arrow_schema()
    assert rows.schema.names == [*profile_spec(CATALOG).outputs.columns, "licence"]
    assert all(rows.schema.field(c).type == declared.field(c).type for c in profile_spec(CATALOG).outputs.columns)


def test_a_row_carries_the_licence_of_everything_it_rests_on() -> None:
    rows = _rows(
        [
            _statement("au_nat_deposits", "1", "ore_mineral", v_text="galena"),
            _statement("au_nat_deposits", "2", "comment", v_text="not read by any column"),
            _statement("au_qld_minocc", "2", "host_unit", v_text="granite"),
        ],
        ["2.0"],
    ).to_pylist()
    assert [r["licence"] for r in rows] == ["CC-BY-4.0 AND CC0-1.0", "CC-BY-4.0 AND CC-BY-SA-4.0"]
    assert rows[1]["has_resource"] is True


def test_rows_stamp_as_a_derived_facet() -> None:
    rows = _rows([_statement("au_qld_minocc", "1", "ore_mineral", v_text="galena")], [])
    stamped, _ = stamp(
        rows,
        SITE_PROFILE.output("site_profile"),
        source=None,
        licence=None,
        producer=SITE_PROFILE.id,
        producer_version=SITE_PROFILE.version,
        input_hash="0" * 64,
    )
    assert stamped["id"].to_pylist() == ["s1"]
    assert stamped["origin"].to_pylist() == ["derived"]
