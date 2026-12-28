"""A whole run on the fake ArcGIS layer: land, decode, statements, sites; then a second run that does nothing."""

from __future__ import annotations

import asyncio
import json
import shutil
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml
from fakes import FakeArcgis

from minetl.connectors import registry
from minetl.connectors.ports import ConnectorContext
from minetl.contracts import (
    BASE_COLUMNS,
    COMMON_COLUMNS,
    Origin,
    facet_card_path,
    facet_path,
    input_hash,
    source_card_path,
    table_path,
    table_resource,
    tables_prefix,
)
from minetl.contracts.columns import NOT_STATED_LICENCE, SOURCE_ROW_HASH
from minetl.contracts.metadata import META_CONTENT, META_SOURCES
from minetl.contracts.states import BuildStage
from minetl.core.arrow import parquet_bytes
from minetl.core.http import HttpClient
from minetl.engine.app import Step
from minetl.engine.stamp import stamp, unstamp
from minetl.harness.baseline import differences
from minetl.landing.connector import adapter_of
from minetl.landing.land import land
from minetl.landing.ports import PLAIN
from minetl.landing.raw import StoreRaw
from minetl.producers.site import SITE
from minetl.producers.spec import Output, ProducerSpec
from minetl.producers.statement import STATEMENT, mapping_tables, with_record_ids
from minetl.runner import derived
from minetl.runner import run as run_module
from minetl.runner.catalogue import Catalogue
from minetl.runner.derived import links
from minetl.runner.derived.reader import Reader, Registered
from minetl.runner.publish_facets import FACETS_REPO, RefusedError, publish_facets, verify_facets
from minetl.runner.run import StoreReader, run
from minetl.sources.catalogue import load_source_infos
from minetl.sources.harmonise import harmonise
from minetl.sources.statements import STATEMENT_SCHEMA
from minetl.store.files import FsFiles
from minetl.store.publisher import FilePublisher
from minetl.store.tables import as_read

SOURCE = "au_qld_minocc"
CATALOG = Path(__file__).resolve().parents[3] / "catalog"
SITE_FILE = facet_path("site", "all", 0)


def _run(tmp: Path, fake: Any = None, catalog: Path = CATALOG, at: datetime | None = None) -> Any:
    store = FsFiles(f"file://{tmp / 'store'}")
    raw = StoreRaw(store)
    spec = Catalogue(CATALOG).source(SOURCE).entry.spec
    none: Any = None

    async def go() -> Any:
        snapshot = await land(
            adapter_of(spec, cast("HttpClient", fake or FakeArcgis()), none),
            raw,
            PLAIN,
            now=lambda: at or datetime.now(UTC),
        )
        return snapshot, await run(store, raw, tmp / "work", catalog, [SOURCE])

    return asyncio.run(go())


def test_a_run_gives_the_statements_of_the_old_path_and_a_second_run_does_nothing(tmp_path: Path) -> None:
    snapshot, first = _run(tmp_path)
    assert first.error is None, first.error
    assert [s.counts.total_calls for s in first.stages] == [1, 1, 1]

    plan = Catalogue(CATALOG).source(SOURCE)
    none: Any = None
    connector = registry.build(plan.entry.spec, ConnectorContext(http=cast("HttpClient", FakeArcgis()), staging=none))
    tables = connector.decode(list(connector.pages()))
    table = pq.read_table(tmp_path / "store" / table_path(SOURCE, "data", 0))
    assert table.column_names[-1] == SOURCE_ROW_HASH  # ours; the rest is as the connector read it
    assert as_read(table).replace_schema_metadata(None).equals(tables["data"].replace_schema_metadata(None))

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
    assert by_stage["site"].total_calls == 0 and by_stage["site"].reused == {"site": 1}
    assert again.written == 0


@pytest.mark.slow
def test_a_changed_page_reruns_only_what_depends_on_it(tmp_path: Path) -> None:
    _run(tmp_path)
    changed = FakeArcgis()
    changed.features = changed.features[:-1]
    _, second = _run(tmp_path, changed)
    assert second.error is None and [s.counts.total_calls for s in second.stages] == [1, 1, 1]


TWO = "au_xx_two"


def _fetched_and_run(tmp: Path, *collections: str) -> Any:
    """A source of an OGC API with these collections, fetched and run; the run's report."""
    from rebuild.serving import API_ROOT, FakeApi, adapter
    from rebuild.test_cycle import catalogue

    store = FsFiles(f"file://{tmp / 'store'}")
    entry = {"title": "Two", "publisher": "A Survey", "country": "AU", "kind": "ogc_api", "url": API_ROOT}
    options = {"collections": list(collections), "page_size": 2}
    catalog = catalogue(tmp / "catalog", extra={TWO: entry | {"options": options, "licence": "CC-BY-4.0"}})

    async def go() -> Any:
        raw = StoreRaw(store)
        await land(adapter(Catalogue(catalog).source(TWO).entry.spec, FakeApi()), raw, PLAIN)
        return await run(store, raw, tmp / "work", catalog, [TWO])

    return asyncio.run(go())


def _stored_tables(tmp: Path) -> set[str]:
    root = tmp / "store"
    return {table_resource(p.relative_to(root).as_posix()) for p in (root / tables_prefix(TWO)).rglob("*.parquet")}


def _staged_tables(tmp: Path) -> set[str]:
    return {p.parent.name for p in (tmp / "work").rglob("staging/**/*.parquet")}


def test_a_table_that_left_is_gone_and_the_next_run_does_nothing(tmp_path: Path) -> None:
    assert _fetched_and_run(tmp_path, "points", "areas").error is None
    assert _staged_tables(tmp_path) == _stored_tables(tmp_path) == {"points", "areas"}
    assert _fetched_and_run(tmp_path, "points").error is None
    assert _staged_tables(tmp_path) == _stored_tables(tmp_path) == {"points"}

    again = _fetched_and_run(tmp_path, "points")
    assert [s.steps for s in again.stages if s.name == BuildStage.TABLES] == [0], "decoded again"
    assert again.calls == 0 and again.written == 0


def _raises(*_: object) -> None:
    raise ValueError("unreadable")


def _one(*_: object) -> int:
    return 1


STAND_INS: list[tuple[str, Callable[..., object]]] = [("decode_tables", _raises), ("quarantined_count", _one)]


@pytest.mark.parametrize(("name", "stand_in"), STAND_INS, ids=["failed", "set-aside"])
def test_no_table_is_removed_by_a_decode_that_failed_or_set_a_body_aside(
    name: str, stand_in: Callable[..., object], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fetched_and_run(tmp_path, "points", "areas")
    monkeypatch.setattr(f"minetl.runner.run.{name}", stand_in)
    _fetched_and_run(tmp_path, "points")
    assert _stored_tables(tmp_path) == {"points", "areas"}


def test_a_part_of_a_collection_removes_no_table_of_an_earlier_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from rebuild.test_cycle import FILES, GOOD, LISTING, Publishers, World, reports

    portal, clock, decoded = reports(2), [datetime(2026, 12, 23, tzinfo=UTC)], run_module.decode_tables
    names = iter(("ocr_first", "ocr_second"))

    class Slow(Publishers):
        def get(self, url: str, params: Any = None, **kw: Any) -> Any:
            if url in portal.routes:
                clock[0] += timedelta(hours=1)  # a file takes longer than a slice
            return super().get(url, params, **kw)

    def renamed(tables: Any) -> Any:  # each part of the collection gives a table the other does not
        return decoded({next(names) if n == "ocr_text" else n: t for n, t in tables.items()})

    monkeypatch.setattr(run_module, "decode_tables", renamed)
    world = World(tmp_path, GOOD, LISTING, FILES, publishers=Slow(portal))
    assert world.run(clock=lambda: clock[0]) == 0, world.lines
    held = (world.root / tables_prefix(FILES)).rglob("*.parquet")
    assert {"ocr_first", "ocr_second"} <= {p.parent.name for p in held}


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
    assert set(json.loads(cast("dict[bytes, bytes]", pq.read_schema(site).metadata)[META_SOURCES.encode()])) == {
        "au_act_minocc",
        SOURCE,
    }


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
    first = publish_facets(root, CATALOG, repo)
    assert first.uploaded == 12 and first.commit and first.commit == repo.head()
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


# -- producers that join by declaration


def _declared(
    name: str,
    after: tuple[str, ...] = (),
    *,
    reads: str = "statement",
    partitions: tuple[str, ...] = ("all",),
    parts: int = 1,
    broken: str = "",
) -> Registered:
    """A producer as one is written: how many rows the facet it reads holds. `broken` says where it fails: `steps`,
    `compute` (every step), or one step as `<partition>/<part>`."""
    spec = ProducerSpec(id=name, version=1, outputs=(Output(name, id=("note_id",), origin=Origin.DERIVED),))

    async def steps(reader: Reader) -> list[Step]:
        if broken == "steps":
            raise KeyError(name)
        paths = [p for found in (await reader.facet(reads)).values() for p in found]
        read = {p: await reader.content(p) for p in paths}

        def step(partition: str, part: int) -> Step:
            licence = reader.catalogue.source(SOURCE if partition == "all" else partition).licence

            async def load() -> list[pa.Table]:
                return [await reader.table(p) for p in paths]

            def compute(tables: list[pa.Table]) -> dict[str, pa.Table]:
                if broken in ("compute", f"{partition}/{part}"):
                    raise ValueError(name)
                rows = sum(t.num_rows for t in tables)
                return {name: pa.table({"note_id": [f"{name}-{partition}-{part}"], "note_rows": [rows]})}

            return Step(
                producer=spec,
                partition=partition,
                input_hash=input_hash(read, {"licence": licence, "part": part}),
                load=load,
                compute=compute,
                source=None if partition == "all" else partition,
                licence=licence,
                part=part,
            )

        return [step(partition, n) for partition in partitions for n in range(parts)] if paths else []

    return Registered(spec, after, steps)


def _declare(monkeypatch: pytest.MonkeyPatch, *entries: Registered) -> None:
    monkeypatch.setattr(derived, "REGISTRY", entries)


def _describe(catalog: Path, *names: str) -> Path:
    """The facets' authored text, which nothing is published without."""
    path = catalog / "minetl" / "rebuild" / "facets.yaml"
    data = yaml.safe_load(path.read_text())
    data["facets"] |= {n: {"title": n.title(), "summary": f"What {n} counts"} for n in names}
    data["properties"]["note_rows"] = {"summary": "Rows read"}
    path.write_text(yaml.safe_dump(data, sort_keys=False))
    return catalog


def _described(tmp: Path, *names: str) -> Path:
    shutil.copytree(CATALOG, tmp / "catalog")
    return _describe(tmp / "catalog", *names)


def _built(tmp: Path) -> set[str]:
    return {p.name for p in (tmp / "store" / "facets").iterdir()}


SITE_FACETS = {"statement", "site", "site_member", "site_conflict", "site_alias"}


def test_a_declared_producer_is_built_published_and_carded_and_not_called_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalog = _described(tmp_path, "tally", "recount")
    _declare(monkeypatch, _declared("tally", ("statement",)), _declared("recount", ("tally",), reads="tally"))
    _, first = _run(tmp_path, catalog=catalog)
    assert first.error is None, first.error
    assert [(s.name, s.counts.total_calls) for s in first.stages][2:] == [("site", 1), ("tally", 1), ("recount", 1)]
    statements = _facet(tmp_path, "statement", SOURCE).num_rows
    assert _facet(tmp_path, "tally")["note_rows"].to_pylist() == [statements]
    assert _facet(tmp_path, "recount")["note_rows"].to_pylist() == [1]

    repo = _repo(tmp_path)
    publish_facets(tmp_path / "store", catalog, repo)
    files = _files(repo)
    listed = {f["path"]: f for f in json.loads(files["manifest.json"])["files"]}
    for name in ("tally", "recount"):
        assert listed[facet_path(name, "all", 0)]["licence"] == "CC-BY-4.0"
        assert f"What {name} counts" in files[facet_card_path(name)].decode()
        assert f"({facet_card_path(name)})" in files["README.md"].decode()

    _, second = _run(tmp_path, catalog=catalog)
    assert second.calls == 0 and second.written == 0
    assert publish_facets(tmp_path / "store", catalog, repo).commit is None


def test_a_failing_producer_stops_only_those_that_read_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    names = ("broken", "reader", "further", "apart", "unplanned")
    catalog = _described(tmp_path, *names)
    _declare(
        monkeypatch,
        _declared("broken", broken="compute"),
        _declared("reader", ("broken",)),
        _declared("further", ("reader",)),
        _declared("unplanned", broken="steps"),
        _declared("apart"),
    )
    _, report = _run(tmp_path, catalog=catalog)
    assert set(report.failed) == {"broken all", "unplanned all"}
    assert report.error is not None and report.error.startswith("broken all: ValueError")
    assert _built(tmp_path) == SITE_FACETS | {"apart"}
    repo = _repo(tmp_path)
    publish_facets(tmp_path / "store", catalog, repo)
    assert facet_path("apart", "all", 0) in repo.tree() and facet_card_path("broken") not in repo.tree()


def test_a_declared_producer_that_fails_is_in_status(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from rebuild.test_cycle import GOOD, World

    world = World(tmp_path)
    _describe(world.catalog, "apart")
    _declare(monkeypatch, _declared("broken", broken="compute"), _declared("apart"))
    assert world.run() == 1, world.lines
    site = world.states(GOOD)["site"]
    assert site.needs_person and "broken all: ValueError" in site.line
    assert f"drksci/minetl-facets/{facet_path('apart', 'all', 0)}" in world.published


REPORTS = "au_qld_gsq_reports"  # in the catalogue; its rows are no site's records


def test_a_facet_of_a_source_that_states_nothing_is_published_with_every_part(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalog = _described(tmp_path, "pages")
    _declare(monkeypatch, _declared("pages", partitions=(REPORTS,), parts=2))
    _, report = _run(tmp_path, catalog=catalog)
    assert report.error is None, report.error
    repo = _repo(tmp_path)
    publish_facets(tmp_path / "store", catalog, repo)
    files = _files(repo)
    listed = {f["path"] for f in json.loads(files["manifest.json"])["files"]}
    assert {facet_path("pages", REPORTS, 0), facet_path("pages", REPORTS, 1)} <= listed
    card = files[source_card_path(REPORTS)].decode()
    assert "| Licence |" in card and "Statements" not in card and "```sql" not in card
    sources = pq.read_table(repo.fetch(facet_path("catalog_source", "all", 0), tmp_path / "out"))
    assert set(sources["id"].to_pylist()) == set(load_source_infos(catalog))  # every entry, with rows or without
    facets = pq.read_table(repo.fetch(facet_path("catalog_facet", "all", 0), tmp_path / "out")).to_pylist()
    by = {f["id"]: f["partitioned_by"] for f in facets}
    assert (by["pages"], by["statement"], by["site"]) == ("source", "source", "all")
    facet_card = files[facet_card_path("pages")].decode()
    assert f"| [`{REPORTS}`](../sources/{REPORTS}.md) |" in facet_card and "| 2 |" in facet_card

    entries = yaml.safe_load((catalog / "sources" / "au.yaml").read_text())
    entries[REPORTS]["redistribute"] = False
    (catalog / "sources" / "au.yaml").write_text(yaml.safe_dump(entries))
    with pytest.raises(RefusedError, match=REPORTS):
        publish_facets(tmp_path / "store", catalog, repo)


def test_one_step_failing_leaves_the_rest_for_the_readers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    catalog = _described(tmp_path, "pages", "reader")
    reads_pages = _declared("reader", ("pages",), reads="pages")
    good = _declared("pages", partitions=(SOURCE, REPORTS), parts=2)
    _declare(monkeypatch, good, reads_pages)
    _, first = _run(tmp_path, catalog=catalog)
    assert first.error is None, first.error
    parts = [(p, n) for p in (SOURCE, REPORTS) for n in (0, 1)]

    def held() -> dict[tuple[str, int], bytes]:
        return {(p, n): (tmp_path / "store" / facet_path("pages", p, n)).read_bytes() for p, n in parts}

    before = held()
    _declare(monkeypatch, _declared("pages", partitions=(SOURCE, REPORTS), parts=2, broken=f"{REPORTS}/1"), reads_pages)
    changed = FakeArcgis()
    changed.features = changed.features[:-1]
    _, report = _run(tmp_path, changed, catalog=catalog)
    assert set(report.failed) == {f"pages {REPORTS} part 1"}
    after = held()
    assert [k for k in parts if after[k] == before[k]] == [(REPORTS, 1)], "it keeps its last good file, alone"
    calls = {s.name: s.counts.total_calls for s in report.stages}
    assert calls["reader"] == 1 and _facet(tmp_path, "reader")["note_rows"].to_pylist() == [4]


def test_a_producer_declared_before_what_it_reads_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _declare(monkeypatch, _declared("reader", ("later",)), _declared("later"))
    with pytest.raises(ValueError, match="before what it reads: later"):
        _run(tmp_path)


def test_a_producer_reads_only_the_columns_it_names(tmp_path: Path) -> None:
    _run(tmp_path)
    reader = StoreReader(FsFiles(f"file://{tmp_path / 'store'}"), Catalogue(CATALOG))
    path = facet_path("statement", SOURCE, 0)
    whole = asyncio.run(reader.table(path))
    some = asyncio.run(reader.table(path, ["attribute", "id"]))
    assert some.schema.names == ["attribute", "id"] and some.num_rows == whole.num_rows > 0


def test_the_links_read_no_source_file_the_catalogue_has_not(tmp_path: Path) -> None:
    from rebuild.test_catalogue_load import opened

    root = Path(shutil.copytree(CATALOG, tmp_path / "catalog"))
    reader = StoreReader(FsFiles(f"file://{tmp_path / 'store'}"), Catalogue(root))
    with opened(root) as (anyone, ours):
        for steps in (links.extent_steps, links.link_steps, links.extent_steps, links.link_steps):
            assert asyncio.run(steps(reader)) == []
    read = {name: n for name, n in anyone.items() if name.startswith("sources/")}
    assert read["sources/au.yaml"] == 1 and read == {n: c for n, c in ours.items() if n.startswith("sources/")}
