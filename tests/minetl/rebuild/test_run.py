"""A whole run on the fake ArcGIS layer: land, decode, statements, sites; then a second run that does nothing."""

from __future__ import annotations

import asyncio
import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml
from fakes import FakeArcgis

from minetl.connectors import registry
from minetl.connectors.ports import ConnectorContext
from minetl.contracts import BASE_COLUMNS, COMMON_COLUMNS, facet_path, table_path
from minetl.contracts.columns import NOT_STATED_LICENCE
from minetl.core.arrow import parquet_bytes
from minetl.engine.app import META_CONTENT
from minetl.engine.stamp import stamp, unstamp
from minetl.harness.baseline import differences
from minetl.landing.connector import adapter_of
from minetl.landing.land import land
from minetl.landing.raw import StoreRaw
from minetl.producers.site import SITE
from minetl.producers.statement import STATEMENT, mapping_tables, with_record_ids
from minetl.runner.catalogue import Catalogue
from minetl.runner.publish_facets import FACETS_REPO, RefusedError, publish_facets, verify_facets
from minetl.runner.run import META_SOURCES, run
from minetl.sources.harmonise import harmonise
from minetl.sources.statements import STATEMENT_SCHEMA
from minetl.store.files import FsFiles
from minetl.store.publisher import FilePublisher

SOURCE = "au_qld_minocc"
CATALOG = Path(__file__).resolve().parents[3] / "catalog"
SITE_FILE = facet_path("site", "all", 0)


def _run(tmp: Path, fake: Any = None, catalog: Path = CATALOG, at: datetime | None = None) -> Any:
    store = FsFiles(f"file://{tmp / 'store'}")
    raw = StoreRaw(store)
    spec = Catalogue(CATALOG).source(SOURCE).entry.spec
    none: Any = None

    async def go() -> Any:
        snapshot = await land(adapter_of(spec, fake or FakeArcgis(), none), raw, now=lambda: at or datetime.now(UTC))
        return snapshot, await run(store, raw, tmp / "work", catalog, [SOURCE])

    return asyncio.run(go())


def test_a_run_gives_the_statements_of_the_old_path_and_a_second_run_does_nothing(tmp_path: Path) -> None:
    snapshot, first = _run(tmp_path)
    assert first.error is None, first.error
    assert [s.counts.total_calls for s in first.stages] == [1, 1, 1]

    plan = Catalogue(CATALOG).source(SOURCE)
    none: Any = None
    connector = registry.build(plan.entry.spec, ConnectorContext(http=FakeArcgis(), staging=none))
    tables = connector.decode(list(connector.pages()))
    table = pq.read_table(tmp_path / "store" / table_path(SOURCE, "data", 0))
    assert table.replace_schema_metadata(None).equals(tables["data"].replace_schema_metadata(None))

    old = harmonise(
        mapping_tables({"data": tables["data"]}, plan.entry, plan.mapping),
        plan.mapping,
        source_id=SOURCE,
        retrieved_at=datetime.fromisoformat(snapshot.fetched_at),
        vocabs=Catalogue(CATALOG).vocabs,
        crs=plan.entry.crs,
    ).statements.cast(STATEMENT_SCHEMA)
    old = with_record_ids(old)  # the one thing that differs: a statement is named by its record, not its row
    new = pq.read_table(tmp_path / "store" / facet_path("statement", SOURCE, 0))
    assert old.num_rows > 0 and differences(new, old, STATEMENT.output("statement"), key=["statement_id"]) == []
    assert set(BASE_COLUMNS) <= set(new.schema.names)
    assert set(new["producer"].to_pylist()) == {"statement"} and set(new["licence"].to_pylist()) == {"CC-BY-4.0"}

    sites = pq.read_table(tmp_path / "store" / facet_path("site", "all", 0))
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


def _facet(tmp: Path, name: str, partition: str = "all") -> pa.Table:
    return pq.read_table(tmp / "store" / facet_path(name, partition, 0))


def _put(tmp: Path, name: str, partition: str, rows: pa.Table) -> None:
    """Rows written by another hand than the run's producers."""
    output = (STATEMENT if name == "statement" else SITE).output(name)
    table, content = stamp(
        rows, output, producer="import", producer_version=1, input_hash="0" * 64, source=None, licence=None
    )
    path = tmp / "store" / facet_path(name, partition, 0)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(parquet_bytes(table, {META_CONTENT: content}))


def test_an_unchanged_record_keeps_its_hash_when_the_source_is_fetched_again(tmp_path: Path) -> None:
    _run(tmp_path, at=datetime(2026, 12, 1, tzinfo=UTC))
    first = _facet(tmp_path, "statement", SOURCE)
    fewer = FakeArcgis()
    fewer.features = fewer.features[:-1]  # one record gone, so the table is decoded and stated again
    _run(tmp_path, fewer, at=datetime(2026, 12, 8, tzinfo=UTC))
    second = _facet(tmp_path, "statement", SOURCE)
    before = dict(zip(first["id"].to_pylist(), first["row_hash"].to_pylist(), strict=True))
    after = dict(zip(second["id"].to_pylist(), second["row_hash"].to_pylist(), strict=True))
    assert set(first["retrieved_at"].to_pylist()).isdisjoint(second["retrieved_at"].to_pylist())
    assert after and len(after) < len(before) and after.items() <= before.items()


def test_a_record_added_first_renames_no_other_statement(tmp_path: Path) -> None:
    fewer = FakeArcgis()
    fewer.features = fewer.features[1:]
    _run(tmp_path, fewer)
    before = _facet(tmp_path, "statement", SOURCE)
    _run(tmp_path)
    after = _facet(tmp_path, "statement", SOURCE)
    assert after.num_rows > before.num_rows
    hashes = dict(zip(after["id"].to_pylist(), after["row_hash"].to_pylist(), strict=True))
    assert all(
        hashes.get(i) == h for i, h in zip(before["id"].to_pylist(), before["row_hash"].to_pylist(), strict=True)
    )


def test_sites_are_built_from_every_published_statement_whatever_the_run_names(tmp_path: Path) -> None:
    _run(tmp_path)
    statement = STATEMENT.output("statement")
    rows = unstamp(_facet(tmp_path, "statement", SOURCE), statement, keep=("origin",))
    ids = pa.array([f"x{i}" for i in range(rows.num_rows)])
    _put(tmp_path, "statement", "au_act_minocc", rows.set_column(0, "statement_id", ids))
    _, again = _run(tmp_path)  # names one source only
    assert again.error is None and [s.counts.total_calls for s in again.stages] == [0, 0, 1]
    site = tmp_path / "store" / facet_path("site", "all", 0)
    assert set(json.loads(pq.read_schema(site).metadata[META_SOURCES.encode()])) == {"au_act_minocc", SOURCE}


def test_aliases_changed_by_hand_are_read_and_the_ids_stay(tmp_path: Path) -> None:
    _run(tmp_path)
    ids = _facet(tmp_path, "site")["id"].to_pylist()
    alias = SITE.output("site_alias")
    rows = unstamp(_facet(tmp_path, "site_alias"), alias, keep=("licence",))
    added = {"alias_id": "old", "site_id": ids[0], "alias_kind": "retired", "reason": "by hand"}
    _put(tmp_path, "site_alias", "all", pa.concat_tables([rows, pa.Table.from_pylist([added], schema=rows.schema)]))
    _, again = _run(tmp_path)
    assert again.error is None and again.stages[2].counts.total_calls == 1
    assert _facet(tmp_path, "site")["id"].to_pylist() == ids
    assert "old" in _facet(tmp_path, "site_alias")["id"].to_pylist()
    _, third = _run(tmp_path)
    assert third.calls == 0 and third.written == 0


def test_a_source_without_a_named_licence_is_published_as_not_stated(tmp_path: Path) -> None:
    catalog = tmp_path / "catalog"
    shutil.copytree(CATALOG, catalog)
    entries = yaml.safe_load((catalog / "sources" / "au.yaml").read_text())
    del entries[SOURCE]["licence"]
    (catalog / "sources" / "au.yaml").write_text(yaml.safe_dump(entries))
    _, report = _run(tmp_path, catalog=catalog)
    assert not report.failed
    assert set(_facet(tmp_path, "site")["licence"].to_pylist()) == {NOT_STATED_LICENCE}

    repo = _repo(tmp_path)
    publish_facets(tmp_path / "store", catalog, repo)
    files = _files(repo)
    assert {f["licence"] for f in json.loads(files["manifest.json"])["files"]} == {NOT_STATED_LICENCE}
    assert "| not stated |" in files["README.md"].decode()


def test_a_member_is_identified_by_its_subject_and_the_source_that_lists_it() -> None:
    members = pa.table({"member_uid": ["a:1", "a:1", "a:2"], "source_id": ["s", "t", None]})
    output = SITE.output("site_member")
    stamped, _ = stamp(
        members, output, producer="site", producer_version=1, input_hash="0" * 64, source=None, licence=None
    )
    assert stamped["id"].to_pylist() == ["a:1|s", "a:1|t", "a:2|"]
    assert differences(stamped, members, output, key=["member_uid", "source_id"]) == []
    assert "repeat the key" in differences(stamped, members, output, key=["member_uid"])[0]


# -- publishing them


def _repo(tmp: Path) -> FilePublisher:
    return FilePublisher(tmp / "facets-repo", FACETS_REPO)


def _files(repo: FilePublisher) -> dict[str, bytes]:
    return {path: repo.read(path) for path in repo.tree()}


def test_facets_are_one_commit_that_a_reader_can_check(tmp_path: Path) -> None:
    _run(tmp_path)
    root = tmp_path / "store"
    repo = _repo(tmp_path)
    assert publish_facets(root, CATALOG, repo, dry_run=True).uploaded == 11 and repo.head() is None

    first = publish_facets(root, CATALOG, repo)
    assert first.commit and first.commit == repo.head()
    files = _files(repo)
    record = json.loads(files["manifest.json"])
    assert {f["path"] for f in record["files"]} == {p for p in files if p.startswith("facets/")}
    assert list(record["snapshots"]) == [SOURCE]
    assert verify_facets(repo) == (first.commit, first.rows)
    front, card = files["README.md"].decode().split("---\n", 2)[1:]
    assert yaml.safe_load(front)["configs"][0]["config_name"] == "site"
    assert f"`{SOURCE}`" in card and "CC-BY-4.0" in card and "not a statement that a site is safe" in card

    again = publish_facets(root, CATALOG, repo)
    assert again.commit is None and repo.head() == first.commit


def test_sites_older_than_their_statements_are_refused(tmp_path: Path) -> None:
    _run(tmp_path)
    kept = (tmp_path / "store" / SITE_FILE).read_bytes()
    fewer = FakeArcgis()
    fewer.features = fewer.features[:-1]
    _run(tmp_path, fewer)
    (tmp_path / "store" / SITE_FILE).write_bytes(kept)
    repo = _repo(tmp_path)
    with pytest.raises(RefusedError, match="not built from the statements"):
        publish_facets(tmp_path / "store", CATALOG, repo)
    assert repo.head() is None


def test_a_source_that_may_not_be_redistributed_stops_the_publish(tmp_path: Path) -> None:
    _run(tmp_path)
    catalog = tmp_path / "catalog"
    shutil.copytree(CATALOG, catalog)
    entries = yaml.safe_load((catalog / "sources" / "au.yaml").read_text())
    entries[SOURCE]["redistribute"] = False
    (catalog / "sources" / "au.yaml").write_text(yaml.safe_dump(entries))
    repo = _repo(tmp_path)
    with pytest.raises(RefusedError, match=SOURCE):
        publish_facets(tmp_path / "store", catalog, repo)
    assert repo.head() is None


def test_many_site_ids_gone_with_no_alias_stop_the_publish(tmp_path: Path) -> None:
    _run(tmp_path)
    root = tmp_path / "store"
    repo = _repo(tmp_path)
    first = publish_facets(root, CATALOG, repo)
    fewer = FakeArcgis()
    fewer.features = fewer.features[:1]
    shutil.rmtree(root)  # a store that has forgotten the earlier sites
    _run(tmp_path, fewer)
    assert pq.read_metadata(root / SITE_FILE).num_rows == 1
    with pytest.raises(RefusedError, match="gone with no alias"):
        publish_facets(root, CATALOG, repo)
    assert repo.head() == first.commit
    taken = publish_facets(root, CATALOG, repo, accept_gone=True)
    assert taken.commit == repo.head() != first.commit and taken.gone > 0
