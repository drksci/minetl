"""Request outputs -> next edition: pushed once to the blob store, merged newest-first by the Job, never deleted."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from test_facet_stage import KINDS
from test_ingest_job import CONFIG, ROOT

from minetl.core.errors import MinetlError
from minetl.core.ids import Urn
from minetl.jobs.facet_stage import plan_facets
from minetl.jobs.minetl_ingest import IngestContext, _results  # pyright: ignore[reportPrivateUsage]
from minetl.publish.config import ResultsConfig
from minetl.publish.layout import is_managed, result_manifest_path, result_table_file, result_table_path
from minetl.publish.results import materialise, push_result

TABLE = "urn:minetl:table:derived/terrain/site-scene-enhanced"
T0 = datetime(2026, 12, 22, tzinfo=UTC)


class FakeHub:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.commits = 0

    def list_paths(self, repo: str) -> set[str]:
        return set(self.files)

    def list_under(self, repo: str, prefix: str) -> set[str]:
        return {p for p in self.files if p.startswith(prefix)}

    def read(self, repo: str, path: str) -> bytes:
        return self.files[path]

    def add(self, repo: str, files: dict[str, bytes], message: str) -> None:
        self.files.update(files)
        self.commits += 1


def write(root: Path, sites: dict[str, str]) -> None:
    file = root / result_table_file(Urn.parse(TABLE))
    file.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table({"site_id": list(sites), "elements": list(sites.values())}), file)  # pyright: ignore[reportUnknownMemberType]


def test_paths_are_built_by_the_layout_and_results_are_never_managed() -> None:
    table, req = Urn.parse(TABLE), Urn.parse("urn:minetl:request:r1")
    assert result_table_file(table) == "derived/terrain/site_scene_enhanced/site_scene_enhanced.parquet"
    assert result_table_path(table, req) == "results/facets/terrain/site-scene-enhanced/r1.parquet"
    assert result_manifest_path(table, req) == "results/manifests/facets/terrain/site-scene-enhanced/r1.json"
    assert not is_managed(result_table_path(table, req)) and not is_managed(result_manifest_path(table, req))
    assert is_managed("facets/terrain/site_scene/part-00000.parquet")
    with pytest.raises(Exception, match="only a derived table"):
        result_table_path(Urn.parse("urn:minetl:table:registry/sites"), req)


def test_push_is_one_commit_and_idempotent(tmp_path: Path) -> None:
    hub = FakeHub()
    write(tmp_path, {"a": "1", "b": "2"})
    kw: dict[str, Any] = {
        "root": tmp_path,
        "table": TABLE,
        "request": "urn:minetl:request:r1",
        "facet": "terrain/site_scene_enhanced",
    }
    first = push_result(hub, "r", now=T0, **kw)
    assert (first.sites, first.added, hub.commits) == (2, 2, 1)
    manifest = json.loads(hub.files["results/manifests/facets/terrain/site-scene-enhanced/r1.json"])
    assert manifest["site_ids"] == ["a", "b"] and manifest["table"] == TABLE and manifest["created_at"]
    assert push_result(hub, "r", now=T0 + timedelta(days=1), **kw).added == 0 and hub.commits == 1
    write(tmp_path, {"a": "9"})  # changed bytes: rewritten, still one commit
    assert push_result(hub, "r", now=T0, **kw).added == 2 and hub.commits == 2
    with pytest.raises(MinetlError, match="does not exist"):
        push_result(hub, "r", root=tmp_path / "none", table=TABLE, request="urn:minetl:request:r1", facet="f")


def test_materialise_keeps_the_newest_row_of_each_site(tmp_path: Path) -> None:
    hub, work = FakeHub(), tmp_path / "work"
    for n, (sites, day) in enumerate([({"a": "old", "b": "old"}, 0), ({"b": "new", "c": "new"}, 1)], 1):
        write(work, sites)
        push_result(
            hub,
            "r",
            root=work,
            table=TABLE,
            request=f"urn:minetl:request:r{n}",
            facet="f",
            now=T0 + timedelta(days=day),
        )
    home = tmp_path / "home"
    got = materialise(hub, "r", root=home, table=TABLE)
    assert (got.requests, got.sites, got.rows) == (2, 3, 3)
    rows = pq.read_table(home / result_table_file(Urn.parse(TABLE))).to_pylist()  # pyright: ignore[reportUnknownMemberType]
    assert {r["site_id"]: r["elements"] for r in rows} == {"a": "old", "b": "new", "c": "new"}
    assert materialise(FakeHub(), "r", root=tmp_path / "empty", table=TABLE).requests == 0
    assert not (tmp_path / "empty").exists()


def test_one_request_writing_two_tables_keeps_both(tmp_path: Path) -> None:
    hub, work, other = FakeHub(), tmp_path / "work", "urn:minetl:table:derived/dossier/site-dossier"
    write(work, {"a": "scene"})
    file = work / result_table_file(Urn.parse(other))
    file.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table({"site_id": ["a"], "dossier": ["d"]}), file)  # pyright: ignore[reportUnknownMemberType]
    for table in (other, TABLE):
        push_result(hub, "r", root=work, table=table, request="urn:minetl:request:r1", facet="f", now=T0)
    for table in (other, TABLE):
        assert materialise(hub, "r", root=tmp_path / "home", table=table).sites == 1


def test_the_job_materialises_declared_tables_and_notes_the_count(tmp_path: Path) -> None:
    hub, work = FakeHub(), tmp_path / "work"
    write(work, {"a": "1"})
    push_result(hub, "r", root=work, table=TABLE, request="urn:minetl:request:r1", facet="f", now=T0)
    config = CONFIG.model_copy(
        update={"blobs": "r", "results": ResultsConfig(store="blobs", tables=("derived/terrain/site-scene-enhanced",))}
    )
    ctx = IngestContext(
        home=tmp_path / "home",
        catalog=ROOT / "catalog",
        config=config,
        ops=None,  # pyright: ignore[reportArgumentType]
        repos={},
        http=None,  # pyright: ignore[reportArgumentType]
        code_version="x",
        blobs=hub,
    )
    notes: list[str] = []
    _results(ctx, notes, lambda _: None)
    assert (ctx.home / result_table_file(Urn.parse(TABLE))).is_file()
    assert notes == ["results derived/terrain/site-scene-enhanced: 1 sites from 1 requests"]


def test_the_catalogue_declares_the_results_and_the_scene_is_planned(tmp_path: Path) -> None:
    from minetl.publish.config import load_config

    config = load_config(ROOT / "catalog" / "minetl" / "publish.yaml")
    assert config.results is not None and config.results.tables == (
        "derived/terrain/site-scene-enhanced",
        "derived/dossier/site-dossier",
        "derived/dossier/dossier-prints",
    )
    assert config.results.publish == ("derived/dossier/site-dossier", "derived/dossier/dossier-prints")
    # the optional enhancement table never blocks; the captured elevation tiles do, until `capture-views` has run
    bare = plan_facets(ROOT / "catalog", KINDS)
    assert bare.skipped["terrain/site_scene"] == "not captured yet: run minetl capture-views"
    home = tmp_path
    (home / "imagery").mkdir()
    pq.write_table(pa.table({"x": [1]}), home / "imagery" / "elevation_tiles.parquet")  # pyright: ignore[reportUnknownMemberType]
    assert "terrain/site_scene" in plan_facets(ROOT / "catalog", KINDS, home).specs


def test_a_manifest_left_by_an_earlier_layout_does_not_hold_the_edition(tmp_path: Path) -> None:
    """A request pushed under the old one-manifest-a-request path and pushed again today has two manifests of one
    table; only its own-path one describes the table's bytes. A request with only the old one is still read."""
    hub, work = FakeHub(), tmp_path / "work"
    write(work, {"a": "first"})
    kw: dict[str, Any] = {"root": work, "table": TABLE, "facet": "f"}
    push_result(hub, "r", request="urn:minetl:request:r1", now=T0, **kw)
    own = result_manifest_path(Urn.parse(TABLE), Urn.parse("urn:minetl:request:r1"))
    hub.files["results/manifests/r1.json"] = hub.files[own]  # as the earlier layout left it
    write(work, {"a": "second"})
    push_result(hub, "r", request="urn:minetl:request:r1", now=T0 + timedelta(days=1), **kw)
    # a second request that has only the old path
    write(work, {"b": "kept"})
    push_result(hub, "r", request="urn:minetl:request:r2", now=T0, **kw)
    moved = result_manifest_path(Urn.parse(TABLE), Urn.parse("urn:minetl:request:r2"))
    hub.files["results/manifests/r2.json"] = hub.files.pop(moved)
    home = tmp_path / "home"
    got = materialise(hub, "r", root=home, table=TABLE)
    assert (got.requests, got.sites) == (2, 2)
    rows = pq.read_table(home / result_table_file(Urn.parse(TABLE))).to_pylist()  # pyright: ignore[reportUnknownMemberType]
    assert {r["site_id"]: r["elements"] for r in rows} == {"a": "second", "b": "kept"}
