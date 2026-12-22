"""A whole run on the fake ArcGIS layer: land, decode, statements, sites; then a second run that does nothing."""

from __future__ import annotations

import asyncio
import shutil
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fakes import FakeArcgis

from minetl.connectors import registry
from minetl.connectors.ports import ConnectorContext
from minetl.contracts import BASE_COLUMNS, COMMON_COLUMNS, facet_path, table_path
from minetl.engine.stamp import stamp
from minetl.harness.baseline import differences
from minetl.landing.connector import adapter_of
from minetl.landing.land import land
from minetl.landing.raw import StoreRaw
from minetl.producers.site import SITE
from minetl.producers.statement import STATEMENT, mapping_tables
from minetl.runner.catalogue import Catalogue
from minetl.runner.run import run
from minetl.sources.harmonise import harmonise
from minetl.sources.statements import STATEMENT_SCHEMA
from minetl.store.files import FsFiles

SOURCE = "au_qld_minocc"
CATALOG = Path(__file__).resolve().parents[3] / "catalog"


def _run(tmp: Path, fake: Any = None) -> Any:
    store = FsFiles(f"file://{tmp / 'store'}")
    raw = StoreRaw(store)
    spec = Catalogue(CATALOG).source(SOURCE).entry.spec
    none: Any = None

    async def go() -> Any:
        snapshot = await land(adapter_of(spec, fake or FakeArcgis(), none), raw)
        return snapshot, await run(store, raw, tmp / "work", CATALOG, [SOURCE])

    return asyncio.run(go())


def test_a_run_gives_the_statements_of_the_old_path_and_a_second_run_does_nothing(tmp_path: Path) -> None:
    snapshot, first = _run(tmp_path)
    assert first.error is None, first.error
    assert [s.counts.total_calls for s in first.stages] == [1, 1, 1]

    plan = Catalogue(CATALOG).source(SOURCE)
    none: Any = None
    connector = registry.build(plan.entry.spec, ConnectorContext(http=FakeArcgis(), staging=none))
    tables = connector.decode(list(connector.pages()))
    table = pq.read_table(tmp_path / "store" / table_path(SOURCE, "data", 1, 0))
    assert table.replace_schema_metadata(None).equals(tables["data"].replace_schema_metadata(None))

    from datetime import datetime

    old = harmonise(
        mapping_tables({"data": tables["data"]}, plan.entry, plan.mapping),
        plan.mapping,
        source_id=SOURCE,
        retrieved_at=datetime.fromisoformat(snapshot.fetched_at),
        vocabs=Catalogue(CATALOG).vocabs,
        crs=plan.entry.crs,
    ).statements.cast(STATEMENT_SCHEMA)
    new = pq.read_table(tmp_path / "store" / facet_path("statement", 1, SOURCE, 0))
    assert old.num_rows > 0 and differences(new, old, STATEMENT.output("statement"), key=["statement_id"]) == []
    assert set(BASE_COLUMNS) <= set(new.schema.names)
    assert set(new["producer"].to_pylist()) == {"statement"} and set(new["licence"].to_pylist()) == {"CC-BY-4.0"}

    sites = pq.read_table(tmp_path / "store" / facet_path("site", 1, "all", 0))
    assert sites.num_rows > 0 and set(COMMON_COLUMNS) <= set(sites.schema.names)
    assert "site_id" not in sites.schema.names and sites.schema.names[0] == "id"  # one name for a site's identity
    assert set(sites["origin"].to_pylist()) == {"derived"}

    _, second = _run(tmp_path)
    assert second.calls == 0 and second.written == 0


@pytest.mark.slow
def test_published_rows_are_reused_when_the_engine_state_is_lost(tmp_path: Path) -> None:
    _run(tmp_path)
    shutil.rmtree(tmp_path / "work")
    _, again = _run(tmp_path)
    by_stage = {s.name: s.counts for s in again.stages}
    assert by_stage["base"].total_calls == 0 and by_stage["base"].reused == {"statement": 1}
    assert by_stage["derived"].total_calls == 0 and by_stage["derived"].reused == {"site": 1}
    assert again.written == 0


@pytest.mark.slow
def test_a_changed_page_reruns_only_what_depends_on_it(tmp_path: Path) -> None:
    _run(tmp_path)
    changed = FakeArcgis()
    changed.features = changed.features[:-1]
    _, second = _run(tmp_path, changed)
    assert second.error is None and [s.counts.total_calls for s in second.stages] == [1, 1, 1]


def test_a_member_is_identified_by_its_subject_and_the_source_that_lists_it() -> None:
    members = pa.table({"member_uid": ["a:1", "a:1", "a:2"], "source_id": ["s", "t", None]})
    output = SITE.output("site_member")
    stamped, _ = stamp(
        members, output, producer="site", producer_version=1, input_hash="0" * 64, source=None, licence=None
    )
    assert stamped["id"].to_pylist() == ["a:1|s", "a:1|t", "a:2|"]
    assert differences(stamped, members, output, key=["member_uid", "source_id"]) == []
    assert "repeat the key" in differences(stamped, members, output, key=["member_uid"])[0]
