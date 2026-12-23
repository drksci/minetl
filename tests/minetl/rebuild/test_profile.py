"""`site_profile`: the current rule over the rebuild's rows."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from minetl.contracts import facet_card_path, facet_path, table_path
from minetl.contracts.metadata import META_CONTENT
from minetl.core.arrow import parquet_bytes
from minetl.engine.stamp import stamp
from minetl.producers.profile import (
    RESOURCES,
    RESOURCES_SOURCE,
    SITE_PROFILE,
    profile_spec,
    rule_reads,
    site_profile_rows,
)
from minetl.runner.publish_facets import publish_facets
from rebuild.test_run import SOURCE, _facet, _files, _repo, _run  # pyright: ignore[reportPrivateUsage]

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


def test_the_columns_read_are_every_column_the_rule_looks_at() -> None:
    statements = [
        _statement("au_qld_minocc", "1", "name", v_text="Old Big Hill"),
        _statement("au_qld_minocc", "1", "ore_amount", v_num=5.0, source_table="Total_Ores_Prod"),
        _statement("au_qld_minocc", "1", "activity_period", v_start="1901", v_end="1910", source_table="MineHist"),
        _statement("au_qld_minocc", "1", "working_presence", of_term="working_type:OPEN_CUT", v_term_code="PRESENT"),
        _statement("au_qld_minocc", "1", "deposit_model", v_term_code="VEIN"),
        _statement("au_qld_minocc", "1", "host_unit", v_text="granite", origin="derived", confidence=0.5),
    ]
    attributes, columns, key_column = rule_reads(CATALOG)
    assert {str(s["attribute"]) for s in statements} <= set(attributes) and key_column == "SITE_NO"
    pruned = [{c: s[c] for c in columns} for s in statements]
    whole, read = _rows(statements, []), _rows(pruned, [])
    assert read.equals(whole) and whole["working_type_codes"].to_pylist() == [["OPEN_CUT"]]
    assert whole["has_production"].to_pylist() == [True] and whole["last_worked_year"].to_pylist() == [1910]


def _put_resources(tmp: Path, keys: list[str]) -> None:
    """The MINOCC database's `resources` table, as its own fetch would publish it."""
    path = tmp / "store" / table_path(RESOURCES_SOURCE, RESOURCES, 0)
    path.parent.mkdir(parents=True, exist_ok=True)
    table = pa.table({"SITE_NO": pa.array(keys, pa.string()), "OTHER": pa.array(["not read"] * len(keys))})
    path.write_bytes(parquet_bytes(table, {META_CONTENT: hashlib.sha256("|".join(keys).encode()).hexdigest()}))


def test_run_builds_publishes_and_cards_site_profile_and_calls_it_again_only_for_a_change(tmp_path: Path) -> None:
    catalog = tmp_path / "catalog"
    shutil.copytree(CATALOG, catalog)
    built = tmp_path / "store" / facet_path("site_profile", "all", 0)
    _, without = _run(tmp_path, catalog=catalog)
    assert without.error is None and not built.exists()  # no resources table: every site would read as unknown

    members = _facet(tmp_path, "site_member")
    keys = [str(m["key"]) for m in members.to_pylist() if m["namespace"] == SOURCE]
    _put_resources(tmp_path, keys[:1])
    _, first = _run(tmp_path, catalog=catalog)
    assert first.error is None, first.error
    assert [(s.name, s.counts.total_calls) for s in first.stages if s.counts.total_calls] == [("site_profile", 1)]
    rows = pq.read_table(built)
    assert rows["has_resource"].to_pylist().count(True) == 1
    assert set(rows["id"].to_pylist()) <= set(_facet(tmp_path, "site")["id"].to_pylist())

    repo = _repo(tmp_path)
    publish_facets(tmp_path / "store", catalog, repo)
    files = _files(repo)
    assert facet_path("site_profile", "all", 0) in files
    assert "say about it" in files[facet_card_path("site_profile")].decode()

    _, second = _run(tmp_path, catalog=catalog)
    assert second.calls == 0 and second.written == 0

    rule = catalog / "minetl" / "facets" / "derive" / "site_profile.yaml"
    rule.write_text(rule.read_text() + "# changed\n")
    _, third = _run(tmp_path, catalog=catalog)
    assert third.error is None
    assert [(s.name, s.counts.total_calls) for s in third.stages if s.counts.total_calls] == [("site_profile", 1)]
