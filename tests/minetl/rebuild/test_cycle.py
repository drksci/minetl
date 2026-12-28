"""`run`, the whole cycle: one command brings everything up to date, holds what looks wrong, and `status` says what
needs a person. The publishers are fakes and both datasets are folders."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import resource
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import AsyncIterator, Callable, Mapping
from datetime import UTC, datetime, timedelta, tzinfo
from email.message import Message
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pyarrow.parquet as pq
import pytest
import yaml
from fakes import FakeArcgis, recorded_features, transient
from test_minetl_documents import Web, client, package
from typer.testing import CliRunner

from minetl.connectors.ports import Backoff
from minetl.contracts import ErrorClass, facet_path, snapshot_id, snapshot_path, table_path
from minetl.contracts.records import RunRow
from minetl.core.errors import RefusedError, TransientError, UpstreamError
from minetl.landing.check import classify
from minetl.landing.ports import Snapshot, UnitRecord, Watermark
from minetl.landing.raw import SOURCE_REPO, StoreRaw
from minetl.publish.stores import LocalObjectStore
from minetl.runner import cycle as cycle_module
from minetl.runner import publish as publish_module
from minetl.runner import run as run_module
from minetl.runner.__main__ import app
from minetl.runner.cycle import FLOOR_BYTES, Options, cycle, plan, rehearse, trim
from minetl.runner.fill import CAPPED, fill, only_run
from minetl.runner.publish import CARDS_MESSAGE, RateLimited
from minetl.runner.publish_facets import FACETS_REPO
from minetl.runner.rehearse import rehearsal
from minetl.runner.runlog import history, record
from minetl.runner.status import PUBLISH_ROW, State, states, summary
from minetl.services.http import Client
from minetl.store.files import FsFiles
from minetl.store.publisher import FilePublisher
from rebuild.serving import docx
from rebuild.test_fetch_integrity import packed, spoil_alone

CATALOG = Path(__file__).resolve().parents[3] / "catalog"
GOOD, BAD = "au_qld_minocc", "au_qld_mineopenings"  # both ArcGIS layers; the fake serves one of them
LISTING, FILES = "au_qld_gsq_reports", "au_qld_gsq_report_files"
AT = datetime(2026, 12, 23, tzinfo=UTC)
WEEK = timedelta(days=7)


def _real() -> dict[str, Any]:
    return yaml.load((CATALOG / "sources" / "au.yaml").read_text(), Loader=yaml.CSafeLoader)


ENTRIES = _real()
COLLECTION = {
    "title": "Report files",
    "publisher": "A Survey",
    "country": "AU",
    "kind": "ckan_files",
    "url": "https://example.org",
    "options": {"from": LISTING, "select": {"near": "site"}},
    "licence": "CC-BY-4.0",
}


def catalogue(folder: Path, *sources: str, extra: Mapping[str, Any] | None = None) -> Path:
    """The real mappings, crosswalks, ontology and facet files with only these source entries."""
    for name in ("crosswalks", "mappings", "model", "ontology", "minetl/lexicon", "minetl/rebuild"):
        shutil.copytree(CATALOG / name, folder / name, dirs_exist_ok=True)
    shutil.copy(CATALOG / "countries.yaml", folder / "countries.yaml")
    (folder / "sources").mkdir(exist_ok=True)
    entries = {s: COLLECTION if s == FILES else ENTRIES[s] for s in sources} | dict(extra or {})
    (folder / "sources" / "au.yaml").write_text(yaml.safe_dump(entries, sort_keys=False))
    return folder


def reports(count: int) -> Web:
    """A CKAN portal of `count` reports, each with one Word file."""
    packages = [package(f"cr{n}", f"Report {n}") for n in range(1, count + 1)]
    routes: dict[str, Any] = {}
    for p in packages:
        for r in p["resources"]:
            r["format"] = "docx"
            routes[r["download_url"]] = docx(p["name"])
    return Web(packages, routes)


class Publishers:
    """The minocc layer and, when given, a CKAN portal; every other server is down."""

    def __init__(self, web: Web | None = None) -> None:
        self.layer = FakeArcgis()
        self.layer.layer = {**self.layer.layer, "editingInfo": {"lastEditDate": 1_750_000_000_000}}  # strong
        self.portal: Any = client(web) if web else None
        self.asked: list[str] = []

    def get(self, url: str, params: Any = None, **kw: Any) -> Any:
        self.asked.append(url)
        if "MiningResources/MapServer/12" in url:
            return self.layer.get(url, params, **kw)
        if self.portal is not None and "MapServer" not in url:
            return self.portal.get(url, params, **kw)
        raise transient()

    def post(self, url: str, body: bytes, headers: Mapping[str, str]) -> Any:
        raise AssertionError("no POST")

    def stats(self) -> Mapping[str, Any]:
        return {}


class World:
    def __init__(self, tmp: Path, *sources: str, publishers: Publishers | None = None) -> None:
        self.tmp = tmp
        self.url = f"file://{tmp / 'store'}"
        self.root = tmp / "store"  # the run history and the lock are in it
        self.work = tmp / "work"
        self.catalog = catalogue(tmp / "catalog", *(sources or (GOOD,)))
        self.publishers = publishers or Publishers()
        self.source_repo = FilePublisher(tmp / "source-repo", SOURCE_REPO)
        self.facets_repo = FilePublisher(tmp / "facets-repo", FACETS_REPO)
        self.lines: list[str] = []

    def run(
        self,
        at: datetime = AT,
        clock: Callable[[], datetime] | None = None,
        sleep: Callable[[float], Any] = asyncio.sleep,
        **options: Any,
    ) -> int:
        return asyncio.run(
            cycle(
                self.url,
                self.work,
                self.catalog,
                self.source_repo,
                self.facets_repo,
                Options(floor_bytes=0, **options),
                http=lambda _: self.publishers,
                staging=LocalObjectStore(self.tmp / "staged"),
                now=clock or (lambda: at),
                sleep=sleep,
                log=self.lines.append,
            )
        )

    def states(self, *sources: str, at: datetime = AT) -> dict[str, State]:
        files = FsFiles(self.url)
        published = set(self.source_repo.tree()) if self.source_repo.head() else set[str]()
        found = asyncio.run(states(files, StoreRaw(files, self.work / "scratch"), self.catalog, sources, published, at))
        return {s.source: s for s in found}

    @property
    def published(self) -> dict[str, str]:
        """Path -> hash, across both datasets."""
        return {
            f"{repo.repo_id}/{path}": str(f.lfs_sha256 or f.blob_id)
            for repo in (self.source_repo, self.facets_repo)
            if repo.head()
            for path, f in repo.tree().items()
        }


def test_a_clean_store_is_published_and_a_second_run_changes_nothing(tmp_path: Path) -> None:
    world = World(tmp_path)
    assert world.run() == 0
    assert f"drksci/minetl-source/{table_path(GOOD, 'data', 0)}" in world.published
    assert f"drksci/minetl-facets/{facet_path('site', 'all', 0)}" in world.published
    assert world.states(GOOD)[GOOD].state == "live"
    heads = world.source_repo.head(), world.facets_repo.head()

    world.publishers.layer.calls.clear()
    assert world.run(AT + WEEK) == 0
    watermark = list(world.publishers.layer.calls)
    assert [kind for kind, *_ in watermark] == ["layer", "count"], "one watermark request: no page"
    assert (world.source_repo.head(), world.facets_repo.head()) == heads
    assert world.run(AT + WEEK) == 0 and world.publishers.layer.calls == watermark, "not due: no request"


def test_one_run_fetches_a_collection_after_its_listing_and_the_facet_it_is_ordered_by(tmp_path: Path) -> None:
    clock = [AT]
    portal = reports(2)

    class Slow(Publishers):
        def get(self, url: str, params: Any = None, **kw: Any) -> Any:
            if url in portal.routes:
                clock[0] += timedelta(hours=1)  # a file takes longer than a slice
            return super().get(url, params, **kw)

    world = World(tmp_path, GOOD, LISTING, FILES, publishers=Slow(portal))
    assert world.run(clock=lambda: clock[0]) == 0, world.lines
    rows = [r for r in history(world.root) if r.source == FILES]
    assert [r.changed_unit_count for r in rows] == [1, 1], world.lines
    assert {s.state for s in world.states(GOOD, LISTING, FILES).values()} == {"live"}


def test_a_run_ends_when_every_remaining_file_of_a_collection_fails_and_outlasts_a_slice(tmp_path: Path) -> None:
    clock = [AT]
    portal = reports(3)
    asked: list[str] = []

    class Gone(Publishers):
        def get(self, url: str, params: Any = None, **kw: Any) -> Any:
            if url not in portal.routes:
                return super().get(url, params, **kw)
            asked.append(url)
            assert len(asked) <= 6, "the run does not end"
            clock[0] += timedelta(hours=1)  # longer than a slice
            if len(asked) == 1:
                return super().get(url, params, **kw)
            raise UpstreamError("HTTP 404", status=404)

    world = World(tmp_path, GOOD, LISTING, FILES, publishers=Gone(portal))
    assert world.run(clock=lambda: clock[0]) in (0, 1), world.lines
    rows = [r for r in history(world.root) if r.source == FILES]
    assert [r.changed_unit_count for r in rows] == [1, 0], world.lines  # one slice that got nothing is the last


def test_one_source_failing_leaves_the_others_published(tmp_path: Path) -> None:
    world = World(tmp_path, GOOD, BAD)
    assert world.run() == 0
    assert world.states(GOOD)[GOOD].state == "live"
    bad = world.states(BAD)[BAD]
    assert (bad.state, bad.is_listed, bad.needs_person) == ("failing", False, False)
    for hours, said in ((1, "(1 tries)  next try 2026-12-23T12:00Z"), (12, "(2 tries)  next try 2026-12-25T00:00Z")):
        assert world.run(AT + timedelta(hours=hours)) == 0
        assert f"transient since 2026-12-23 {said}" in world.states(BAD, at=AT + timedelta(hours=hours))[BAD].line
    assert world.run(AT + timedelta(days=1, hours=1)) == 1, "failed for a day: a person is told"
    assert world.states(BAD, at=AT + timedelta(days=1, hours=1))[BAD].is_listed


SECOND = "au_qld_second"  # the minocc layer again under another name, with a mapping of its own
BROKEN = {
    "a table with no row": ("tables: {data: {disposition: map}}", "table data has no `row` and is not set aside"),
    "a table it does not name": ("tables: {other: {row: {kind: site}}}", "the mapping names no table ['12']"),
    "not YAML": ("tables: {data: [", "not valid YAML at line 1"),
}


@pytest.mark.parametrize("broken", BROKEN)
def test_one_mapping_that_cannot_be_read_leaves_the_rest_published_and_says_what_to_edit(
    tmp_path: Path, broken: str
) -> None:
    text, why = BROKEN[broken]
    world = World(tmp_path)
    catalogue(world.catalog, GOOD, extra={SECOND: ENTRIES[GOOD]})
    mapping = world.catalog / "mappings" / f"{SECOND}.yaml"
    mapping.write_text(text)
    assert world.run() == 1, world.lines
    assert {s.state for s in world.states(GOOD, SECOND).values() if s.source != "site"} == {"live"}
    assert f"drksci/minetl-facets/{facet_path('site', 'all', 0)}" in world.published
    assert f"drksci/minetl-facets/{facet_path('statement', GOOD, 0)}" in world.published
    site = world.states(GOOD, SECOND)["site"]
    assert site.needs_person and f"{SECOND}: {why} (edit catalog/mappings/{SECOND}.yaml)" in site.line
    before = world.published
    assert world.run(AT + timedelta(hours=1)) == 1 and world.published == before, "said again, and nothing is sent"
    mapping.unlink()
    assert world.run(AT + timedelta(hours=2)) == 0, world.lines


def test_a_mapping_that_breaks_later_keeps_the_last_good_facets(tmp_path: Path) -> None:
    world = World(tmp_path)
    assert world.run() == 0
    before = _data(world)
    (world.catalog / "mappings" / f"{GOOD}.yaml").write_text("tables: {data: [")
    assert world.run(AT + timedelta(hours=1)) == 1 and _data(world) == before
    assert f"edit catalog/mappings/{GOOD}.yaml" in world.states(GOOD)["site"].line


def test_a_run_says_each_source_and_facet_as_it_is_built(tmp_path: Path) -> None:
    world = World(tmp_path)
    world.run()
    shutil.rmtree(tmp_path / "store" / "facets")
    shutil.rmtree(tmp_path / "store" / "tables")
    for stage in ("base", "derived"):  # with the engine's memory of them
        shutil.rmtree(world.work / stage)
    world.lines.clear()
    assert world.run(is_offline=True) == 0
    expected = (
        f"{GOOD}: tables: steps=1",
        f"statement {GOOD}: files=1 rows=",
        "base: steps=1",
        "site all: files=4 rows=",
    )
    said = [next((i for i, line in enumerate(world.lines) if line.startswith(what)), -1) for what in expected]
    assert -1 not in said, world.lines
    assert said == sorted(said)


def test_a_later_stage_that_failed_names_the_command_to_look_with(tmp_path: Path) -> None:
    world = World(tmp_path)
    at = AT.isoformat()
    record(world.root, RunRow(GOOD, "r", "check", at, at, "failed", "invalid", "decode: could not be read"))
    found = world.states(GOOD)[GOOD]
    assert (found.state, found.command, found.needs_person) == ("failing", f"check {GOOD}", True)


def _without_column(layer: FakeArcgis, column: str) -> None:
    layer.layer = {**layer.layer, "fields": [f for f in layer.layer["fields"] if f["name"] != column]}
    layer.features = [
        {**f, "attributes": {k: v for k, v in f["attributes"].items() if k != column}} for f in layer.features
    ]


def _data(world: World) -> dict[str, str]:
    """What is published but for what says how the sources are and what was measured: the cards, the catalogue tables,
    `docs.json` and the manifest that lists them."""
    says = ("README.md", ".md", "docs.json", "manifest.json")
    return {p: h for p, h in world.published.items() if not p.endswith(says) and "/facets/catalog_" not in p}


def test_a_column_a_facet_reads_that_is_gone_holds_the_source_until_it_is_accepted(tmp_path: Path) -> None:
    world = World(tmp_path)
    world.run()
    before = _data(world)
    _without_column(world.publishers.layer, "occur_name")

    assert world.run(AT + WEEK) == 1
    assert _data(world) == before, "the last good tables and facets stay published"
    held = world.states(GOOD, at=AT + WEEK)[GOOD]
    assert (held.state, held.command) == ("held", f"run --accept {GOOD}")
    assert held.reason == f"column occur_name of table data is gone (edit catalog/mappings/{GOOD}.yaml)"
    assert world.run(AT + WEEK + timedelta(hours=1)) == 1 and _data(world) == before, "held again, every run"

    assert world.run(AT + WEEK + timedelta(hours=2), accept=frozenset({GOOD})) == 0
    assert _data(world) != before and world.states(GOOD)[GOOD].state == "live"
    assert world.run(AT + WEEK + timedelta(hours=3)) == 0


def test_a_fetch_far_smaller_than_the_last_is_held_until_it_is_accepted(tmp_path: Path) -> None:
    world = World(tmp_path)
    world.run()
    before = _data(world)
    world.publishers.layer.features = world.publishers.layer.features[:1]
    assert world.run(AT + WEEK) == 1 and _data(world) == before
    assert world.states(GOOD, at=AT + WEEK)[GOOD].command == f"run --accept {GOOD}"
    # accepted: the smaller fetch is taken, and then so many site ids are gone that the facets are held
    assert world.run(AT + WEEK * 2, accept=frozenset({GOOD})) == 1
    assert world.states(GOOD)[GOOD].state == "live"
    site = world.states(GOOD)["site"]
    assert (site.state, site.command) == ("held", "run --accept site") and "gone" in site.reason
    assert world.run(AT + WEEK * 2, accept=frozenset({"site"})) == 0 and "site" not in world.states(GOOD)


def test_offline_replays_what_is_landed_without_a_request_or_a_commit(tmp_path: Path) -> None:
    world = World(tmp_path)
    world.run()
    shutil.rmtree(tmp_path / "store" / "facets")
    heads = world.source_repo.head(), world.facets_repo.head()
    world.publishers.asked.clear()
    assert world.run(AT + WEEK, is_offline=True) == 0
    assert (tmp_path / "store" / facet_path("site", "all", 0)).is_file()
    assert world.publishers.asked == [] and (world.source_repo.head(), world.facets_repo.head()) == heads


class NoPublisher:
    """A dataset that nothing may ask or tell anything."""

    repo_id = "a dataset"

    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"the publisher was asked for `{name}`")


def test_a_run_that_does_not_publish_asks_no_publisher_and_the_next_run_sends_what_waits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def measured(_: int) -> Any:  # the `run` facet has each run's memory, the one thing two equal runs differ in
        return SimpleNamespace(ru_maxrss=1)

    monkeypatch.setattr("minetl.runner.fill.resource.getrusage", measured)
    held_back, ordinary = World(tmp_path / "a"), World(tmp_path / "b")
    datasets = held_back.source_repo, held_back.facets_repo
    none: Any = NoPublisher()
    held_back.source_repo = held_back.facets_repo = none
    assert held_back.run(is_unpublished=True) == 0, held_back.lines
    assert (held_back.root / table_path(GOOD, "data", 0)).is_file(), "fetched, stored and decoded"
    assert not (held_back.root / "facets").exists(), "and nothing above the sources' tables is built"
    assert held_back.lines[-1] == cycle_module.UNPUBLISHED
    asked = list(held_back.publishers.layer.calls)
    assert held_back.run(AT + timedelta(minutes=30), is_unpublished=True) == 0
    assert held_back.publishers.layer.calls == asked, "nothing twice"

    held_back.source_repo, held_back.facets_repo = datasets
    assert ordinary.run() == 0 and ordinary.published
    for world in (held_back, ordinary):
        assert world.run(AT + timedelta(hours=1)) == 0, world.lines
    assert held_back.published == ordinary.published
    assert held_back.publishers.layer.calls == asked, "what was stored is published without a fetch"


def test_a_run_that_does_not_publish_leaves_a_failed_publish_to_be_seen(tmp_path: Path) -> None:
    world = World(tmp_path)
    world.run()
    at = AT.isoformat()
    record(world.root, RunRow(GOOD, "r", "check", at, at, "failed", "error", "publish: the dataset holds other bytes"))
    assert world.run(AT + timedelta(minutes=30), is_unpublished=True) == 1
    assert world.states(GOOD)[GOOD].state == "failing"


def test_a_run_that_sends_nothing_hides_neither_a_failed_publish_nor_a_damaged_file(tmp_path: Path) -> None:
    world = World(tmp_path, GOOD, LISTING, FILES, publishers=Publishers(reports(3)))
    assert world.run() == 0, world.lines
    at = AT.isoformat()
    record(world.root, RunRow(GOOD, "r", "check", at, at, "failed", "error", "publish: the dataset holds other bytes"))
    (pack,) = (world.root / "raw" / FILES).rglob("*.parquet")
    spoil_alone(pack, sorted(packed(pack.read_bytes()))[0])
    for folder in (world.root / "tables" / FILES, world.work / "decode"):
        shutil.rmtree(folder)
    modes: list[dict[str, Any]] = [{"is_unpublished": True}, {"is_offline": True}, {"is_unpublished": True}]
    for options in modes:
        assert world.run(AT + timedelta(minutes=30), **options) == 1
        found = world.states(GOOD, FILES)
        assert [s.state for s in found.values()] == ["failing", "failing"], options
        assert "1 stored file is damaged" in found[FILES].reason and "other bytes" in found[GOOD].reason


def test_a_hold_is_not_released_by_a_run_that_does_not_publish(tmp_path: Path) -> None:
    world = World(tmp_path)
    world.run()
    _without_column(world.publishers.layer, "occur_name")
    world.publishers.layer.layer = {**world.publishers.layer.layer, "editingInfo": {"lastEditDate": 1_760_000_000_000}}
    accept = frozenset({GOOD})
    assert world.run(AT + WEEK) == 1
    assert world.run(AT + WEEK + timedelta(hours=1), is_unpublished=True, accept=accept) == 1
    assert world.states(GOOD, at=AT + WEEK)[GOOD].state == "held"
    assert world.run(AT + WEEK + timedelta(hours=2), accept=accept) == 0, world.lines
    assert world.run(AT + WEEK + timedelta(hours=3)) == 0


class Away(FilePublisher):
    """The Hub when it is away: with a status, or with no answer at all."""

    def __init__(self, folder: Path, repo_id: str, status: int | None = None) -> None:
        super().__init__(folder, repo_id)
        self.status, self.is_away = status, True

    def _ask(self) -> None:
        if self.is_away:
            raise TransientError("the Hub did not answer: ConnectError", status=self.status)

    def ensure(self) -> None:
        self._ask()
        super().ensure()

    def head(self) -> str | None:
        self._ask()
        return super().head()


@pytest.mark.parametrize("status", [None, 503])
def test_a_hub_that_is_away_stops_no_fetch_and_is_no_sources_fault(tmp_path: Path, status: int | None) -> None:
    world, sleeps = _many(tmp_path), Sleeps()
    repos = [Away(tmp_path / folder, name, status) for folder, name in
             (("source-repo", SOURCE_REPO), ("facets-repo", FACETS_REPO))]  # fmt: skip
    world.source_repo, world.facets_repo = repos
    for repo in repos:
        repo.is_away = False
    assert world.run(clock=lambda: sleeps.at, sleep=sleeps) == 0, world.lines
    for repo in repos:
        repo.is_away = True
    asked = len(world.publishers.asked)
    code, checks = 0, list[RunRow]()
    for _ in range(2):  # over a day apart: a person is needed by then, for the Hub and for no source
        sleeps.at += WEEK
        code = world.run(clock=lambda: sleeps.at, sleep=sleeps)
        checks = [r for r in history(world.root) if r.kind == "check" and r.status == "failed"]
        assert {r.source for r in checks} == {PUBLISH_ROW}, checks
    why = "the Hub cannot be reached" if status is None else f"the Hub answered {status}"
    assert len(checks) == 1 and str(checks[0].message).startswith(f"publish: {why}: ")
    assert code == 1 and len(world.publishers.asked) > asked, "the publishers are asked all the same"
    for repo in repos:
        repo.is_away = False
    assert world.run(clock=lambda: sleeps.at, sleep=sleeps) == 0, world.lines
    assert {s.state for s in world.states(*CLONES, at=sleeps.at).values()} == {"live"}


class Refusing(FilePublisher):
    """The Hub when it reads, but fails the commits that hold a file of `hurt` (of anything, when it is empty)."""

    hurt = ""
    status: int | None = None

    def commit(self, parent: str | None, add: Mapping[str, Path], delete: Any, message: str) -> str:
        if any(f"/{self.hurt}" in f"/{path}" for path in add):
            raise TransientError("the Hub did not answer: ReadTimeout", status=self.status)
        return super().commit(parent, add, delete, message)


@pytest.mark.parametrize("status", [None, 503])
def test_a_commit_of_several_that_the_hub_fails_is_no_sources_fault(tmp_path: Path, status: int | None) -> None:
    world, sleeps = _many(tmp_path), Sleeps()
    world.source_repo = repo = Refusing(tmp_path / "source-repo", SOURCE_REPO)
    repo.status = status
    world.run(clock=lambda: sleeps.at, sleep=sleeps)
    checks = [r for r in history(world.root) if r.kind == "check"]
    assert {r.source for r in checks} == {PUBLISH_ROW} and "6 sources stay" in str(checks[-1].message), checks


@pytest.mark.parametrize("status", [None, 503])
def test_one_source_that_the_hub_never_takes_keeps_no_other_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, status: int | None
) -> None:
    monkeypatch.setattr(publish_module, "MAX_FILES", 1)  # a commit a source
    world, sleeps = _many(tmp_path), Sleeps()
    world.source_repo = repo = Refusing(tmp_path / "source-repo", SOURCE_REPO)
    repo.hurt, repo.status = f"{CLONES[0]}/", status
    for _ in range(2):
        world.run(clock=lambda: sleeps.at, sleep=sleeps)
        found = world.states(*CLONES, at=sleeps.at)
        assert {found[name].state for name in CLONES[1:]} == {"live"}, world.lines
        assert found[CLONES[0]].state != "live"
        said = [str(r.message) for r in history(world.root) if r.kind == "check" and r.status == "failed"]
        assert any(r.source == CLONES[0] for r in history(world.root) if r.status == "failed") or CLONES[0] in said[-1]
        sleeps.at += timedelta(hours=1)


@pytest.mark.parametrize(("answered", "left"), [(0, "the facets stay in the store"), (1, "the card is left")])
def test_a_card_that_could_not_be_written_is_said(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, answered: int, left: str
) -> None:
    """The cards of the sources go before the facets, whose cards link to them, and once more at the end."""
    write, asked = cycle_module.card_and_clear, list[object]()

    def away(*args: Any, **kwargs: Any) -> Any:
        asked.append(args)
        if len(asked) > answered:
            raise TransientError("the Hub did not answer: ConnectError")
        return write(*args, **kwargs)

    world = World(tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr(cycle_module, "card_and_clear", away)
        assert world.run() == 0
    said = f"publish: the Hub cannot be reached: {left} for the next run"
    assert world.states(GOOD, PUBLISH_ROW)[PUBLISH_ROW].reason == said
    assert world.run(AT + timedelta(hours=1)) == 0 and PUBLISH_ROW not in world.states(GOOD)


def test_facets_kept_back_by_a_lost_connection_are_not_put_down_to_a_429(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def reset(*_: object, **__: object) -> Any:
        raise ConnectionError("reset")

    world, sleeps = World(tmp_path), Sleeps()
    monkeypatch.setattr(cycle_module, "publish_facets", reset)
    world.run(clock=lambda: sleeps.at, sleep=sleeps)
    said = "publish: the Hub cannot be reached: the facets stay in the store for the next run"
    assert world.states(GOOD)[PUBLISH_ROW].reason == said and "429" not in "\n".join(world.lines)


def test_a_server_that_hangs_past_the_cap_and_gives_nothing_is_failing(tmp_path: Path) -> None:
    clock = [AT]

    class Hanging(Publishers):
        def get(self, url: str, params: Any = None, **kw: Any) -> Any:
            clock[0] += timedelta(hours=1)
            raise transient()

    world = World(tmp_path, publishers=Hanging())
    for day in range(4):
        clock[0] = AT + timedelta(days=day)
        world.run(clock=lambda: clock[0])
    state = world.states(GOOD, at=clock[0])[GOOD]
    assert (state.state, state.needs_person, state.is_listed) == ("failing", True, True)


def test_a_name_that_is_not_in_the_catalogue_is_refused(tmp_path: Path) -> None:
    code, output = _cli(World(tmp_path), "run", "--offline", "--accept", "au_qld_minoc")
    assert code == 2 and "au_qld_minoc" in output


def test_the_command_publishes_nothing_without_a_token(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def no_hub(*_: object) -> Any:
        return NoPublisher()

    def has_room(*_: object) -> bool:
        return True

    world = World(tmp_path)
    _asks(monkeypatch, world.publishers)
    monkeypatch.setattr("minetl.runner.__main__._hub", no_hub)
    monkeypatch.setattr(cycle_module, "trim", has_room)  # the disk of the tests may be small
    monkeypatch.delenv("HF_TOKEN", raising=False)
    work = "--work", str(world.work)
    code, output = _cli(world, "run", GOOD, "--no-publish", *work)
    assert code == 0 and cycle_module.UNPUBLISHED in output, output
    for other in ("--offline", "--rehearse", "--dry-run"):
        code, output = _cli(world, "run", "--no-publish", other, *work)
        assert code == 2 and "--no-publish" in output, output


def _hashes(folder: Path) -> dict[str, str]:
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.rglob("*") if p.is_file()}


def test_a_rehearsal_and_a_dry_run_leave_the_store_as_it_was(tmp_path: Path) -> None:
    world = World(tmp_path, GOOD, BAD)
    world.run(sources=(GOOD,))
    before = _hashes(tmp_path / "store"), _hashes(world.work)
    lines = asyncio.run(plan(world.url, world.work, world.catalog, (), now=AT + WEEK))
    assert any(GOOD in line and line.endswith("watermark first") for line in lines)
    assert any(BAD in line and line.endswith("whole fetch") for line in lines)

    with rehearsal() as trial:
        assert rehearse(world.url, world.catalog, trial, log=world.lines.append)
        assert (trial.folder / "minetl-facets" / "HEAD").is_file()
    assert not trial.folder.exists()
    assert (_hashes(tmp_path / "store"), _hashes(world.work)) == before


def test_a_second_run_says_one_is_working_and_does_nothing(tmp_path: Path) -> None:
    args = ["run", "--offline", "--store", f"file://{tmp_path / 'store'}", "--work", str(tmp_path / "work")]
    with only_run(tmp_path / "store") as is_ours:
        assert is_ours
        result = CliRunner().invoke(app, args)
    assert result.exit_code == 1, "a timer has to hear of it"
    assert re.fullmatch(r"another run has been working since \d{4}-\d\d-\d\dT\d\d:\d\dZ; nothing done\n", result.output)
    assert [p.name for p in (tmp_path / "store").iterdir()] == ["fill.lock"] and not (tmp_path / "work").exists()


def test_every_source_has_one_state(tmp_path: Path) -> None:
    listed = {"kind": "arcgis", "url": "https://example.test/x/MapServer/1", "country": "AU", "cadence": "weekly"}
    extra = {
        f"au_x_{name}": {**listed, **more}
        for name, more in {
            "filled_never": {"not_filled": "no dataset"},
            "no_reader": {"kind": "html"},
            "held": {},
            "failing": {},
            "due": {},
            "live": {},
            "stored": {"redistribute": False},
        }.items()
    }
    world = World(tmp_path, GOOD, LISTING, FILES)
    catalogue(world.catalog, LISTING, FILES, extra=extra)

    def row(name: str, status: str, **more: Any) -> None:
        record(world.root, RunRow(f"au_x_{name}", "r", "run", AT.isoformat(), AT.isoformat(), status, **more))

    row("held", "held", message="held: smaller")
    row("failing", "failed", error_class="transient")
    for name in ("live", "stored"):
        row(name, "ok")

        async def landed(source: str) -> str:
            raw = StoreRaw(FsFiles(world.url))

            async def chunks() -> AsyncIterator[bytes]:
                yield b"{}"

            sha, size = await raw.put(source, chunks(), "json")
            unit = UnitRecord(f"{source}/data/page:0", sha, size, "landed", "data", "data", "application/json", "json")
            identity = snapshot_id(source, [(unit.unit_id, sha)], {}, None)
            await raw.commit(Snapshot(identity, source, None, Watermark(None), AT.isoformat(), True, {}, (unit,)))
            return identity

        identity = asyncio.run(landed(f"au_x_{name}"))
        if name == "live":
            kept = tmp_path / "snapshot.json"
            kept.write_text("{}")
            world.source_repo.commit(None, {snapshot_path(f"au_x_{name}", identity): kept}, (), "one")
    found = world.states(*extra, FILES)
    assert {s: f.state for s, f in found.items()} == {
        "au_x_filled_never": "not filled",
        "au_x_no_reader": "no reader",
        "au_x_held": "held",
        "au_x_failing": "failing",
        "au_x_due": "due",
        "au_x_live": "live",
        "au_x_stored": "stored",
        FILES: "waiting",
    }
    assert found[FILES].reason == f"waiting on {LISTING}" and found["au_x_filled_never"].reason == "no dataset"
    head, *rest = summary(list(found.values()))
    assert head == "live 1   stored 1   due 1   waiting 1   failing 1   held 1   not filled 1   no reader 1"
    assert [line.split()[:2] for line in rest] == [["held", "au_x_held"]]


class Refuses:
    """Every step of the ladder refuses: the plain request and the browser."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    def plain(self, req: urllib.request.Request, timeout: float) -> Any:
        self.asked.append("plain")
        raise urllib.error.HTTPError(req.full_url, 403, "no", Message(), None)

    def answers(self, host: str) -> bool:
        return False

    def fetch(self, url: str, **_: Any) -> bytes:
        self.asked.append("browser")
        raise RefusedError("the browser was refused too")


def _tables(world: World) -> dict[str, str]:
    return _hashes(world.root / "tables" / GOOD)


def test_a_source_refused_at_every_step_keeps_what_it_had_and_is_left_for_the_run(tmp_path: Path) -> None:
    world = World(tmp_path)
    assert world.run() == 0
    tables, snapshots, published = _tables(world), _hashes(world.root / "snapshots"), _data(world)
    rows = len(history(world.root))

    refuses = Refuses()
    client_ = Client(opener=refuses.plain, session=cast("Any", refuses), sleep=lambda _: None)
    world.publishers = cast("Publishers", client_)
    world.run(AT + WEEK)

    (row,) = history(world.root)[rows:]
    assert (row.status, row.error_class, row.snapshot_id) == ("failed", "refused", None)
    assert refuses.asked == ["plain", "browser"], "asked once, at each step"
    assert tables and (_tables(world), _hashes(world.root / "snapshots"), _data(world)) == (
        tables,
        snapshots,
        published,
    )


class Portal(Web):
    """A CKAN portal that answers some of its requests with a web page."""

    pages_from: int | None = None  # the least `rows` that is answered so; None: no request

    def _ckan(self, q: dict[str, str]) -> bytes:
        if self.pages_from is not None and int(q.get("rows", 10)) >= self.pages_from:
            return b"<!DOCTYPE html><title>Please wait</title>"
        return super()._ckan(q)


@pytest.mark.parametrize("pages_from", [0, 2], ids=["every answer", "the pages alone"])
def test_a_ckan_portal_that_answers_with_a_web_page_leaves_the_old_tables_until_a_whole_fetch(
    tmp_path: Path, pages_from: int
) -> None:
    """Also when the entry's requests are not those of the last fetch, so that its marker keeps nothing."""
    portal = Portal(reports(3).packages)
    world = World(tmp_path, LISTING, publishers=Publishers(portal))
    assert world.run() == 0, world.lines

    def held() -> tuple[dict[str, Any], ...]:
        # rows and not bytes: a table's footer names the entry's options, which change here
        rows = {str(p): pq.read_table(p).to_pylist() for p in (world.root / "tables").rglob("*.parquet")}
        return rows, _hashes(world.root / "snapshots"), _data(world)

    before = held()
    options = {**ENTRIES[LISTING]["options"], "page_size": 50}
    catalogue(world.catalog, extra={LISTING: {**ENTRIES[LISTING], "options": options}})
    portal.packages = [{**p, "title": f"{p['title']}, revised"} for p in portal.packages]
    portal.pages_from = pages_from
    world.run(AT + WEEK)
    assert history(world.root)[-1].status == "failed" and before[0]
    assert held() == before

    portal.pages_from = None
    assert world.run(AT + WEEK + timedelta(days=1)) == 0, world.lines
    assert all(now != old for now, old in zip(held(), before, strict=True)), "the whole new fetch replaces them"


def _capped(world: World) -> None:
    catalogue(world.catalog, GOOD, extra={GOOD: {**ENTRIES[GOOD], "limits": {"max_scratch_bytes": 5}}})


def _asks(monkeypatch: pytest.MonkeyPatch, publishers: Any) -> None:
    """The commands that make their own client get this one."""

    def client_(*_: object) -> Any:
        return publishers

    monkeypatch.setattr("minetl.runner.__main__._client", client_)


class Held(Publishers):
    """Holds a body to the caller's cap, as the shared client does."""

    def get(self, url: str, params: Any = None, **kw: Any) -> Any:
        reply = super().get(url, params, **kw)
        cap = kw.get("max_bytes")
        if cap is not None and len(reply.body) > cap:
            raise UpstreamError(f"body is over {cap} bytes", status=413)
        return reply


def test_check_land_and_run_follow_the_entrys_scratch_cap(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = World(tmp_path, publishers=Held())
    _capped(world)
    _asks(monkeypatch, world.publishers)
    code, output = _cli(world, "check", GOOD, "--work", str(world.work))
    assert code == 1 and f"{GOOD}: resource " in output, output

    args = [
        "land",
        GOOD,
        "--units",
        "1",
        "--store",
        world.url,
        "--catalog",
        str(world.catalog),
        "--work",
        str(world.work),
    ]
    landed = CliRunner().invoke(app, args)
    assert landed.exception is not None and classify(landed.exception) == ErrorClass.RESOURCE, landed.output

    world.run()
    (row,) = [r for r in history(world.root) if r.source == GOOD]
    assert (row.status, row.error_class) == ("failed", "resource")


class Silent(Publishers):
    def get(self, url: str, params: Any = None, **kw: Any) -> Any:
        self.asked.append(url)
        raise transient()


class Flaky(Silent):
    """Down until `is_up`."""

    is_up = False

    def get(self, url: str, params: Any = None, **kw: Any) -> Any:
        return Publishers.get(self, url, params, **kw) if self.is_up else super().get(url, params, **kw)


COMMANDS = {"check": ("check",), "record": ("check", "--record", "pin"), "land": ("land", "--units", "1")}


def _ask(world: World, command: str, source: str) -> tuple[int, str]:
    name, *options = COMMANDS[command]
    return _cli(world, name, source, *options, "--work", str(world.work))


@pytest.mark.parametrize("command", COMMANDS)
def test_commands_leave_a_host_alone_that_failed_three_times_for_any_of_its_sources(
    command: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = World(tmp_path, GOOD, BAD, publishers=Silent())  # two sources of one host
    monkeypatch.chdir(tmp_path)
    _asks(monkeypatch, world.publishers)
    for source in (GOOD, BAD, GOOD):
        assert _ask(world, command, source)[0] != 0
    asked = len(world.publishers.asked)
    code, output = _ask(world, command, BAD)
    assert code == 1 and "spatial-gis.information.qld.gov.au failed 3 times" in output, output
    assert len(world.publishers.asked) == asked
    assert history(world.root) == [], "no run was made"


@pytest.mark.parametrize("command", ["check", "land"])
def test_an_answer_resets_the_count_of_a_hosts_failures(
    command: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    publishers = Flaky()
    world = World(tmp_path, publishers=publishers)
    _asks(monkeypatch, publishers)
    for is_up in (False, False, True, False, False):
        publishers.is_up = is_up
        assert (_ask(world, command, GOOD)[0] == 0) == is_up
    asked = len(publishers.asked)
    _ask(world, command, GOOD)
    assert len(publishers.asked) > asked, "two failures since the answer: still asked"
    assert history(world.root) == []


def test_check_needs_no_folder_for_its_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = World(tmp_path)
    _asks(monkeypatch, world.publishers)
    code, output = _cli(world, "check", GOOD, "--work", str(world.work), store="memory://checked")
    assert code == 0, output


def test_every_client_of_a_run_shares_one_pace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    made: list[Any] = []

    async def cycle_(*_: Any, http: Callable[[Backoff], Any], **__: Any) -> int:
        made.extend(http(Backoff()) for _ in range(2))
        return 0

    monkeypatch.setattr("minetl.runner.__main__.cycle", cycle_)
    monkeypatch.setenv("HF_TOKEN", "")
    world = World(tmp_path)
    shutil.copy(CATALOG / "minetl" / "fetch.yaml", world.catalog / "minetl" / "fetch.yaml")
    code, output = _cli(world, "run", "--offline")
    assert code == 0 and made[0] is not made[1] and made[0].pace is made[1].pace, output


def test_a_source_marked_not_filled_is_not_asked(tmp_path: Path) -> None:
    world = World(tmp_path)
    entries = {GOOD: {**ENTRIES[GOOD], "not_filled": "terms"}}
    (world.catalog / "sources" / "au.yaml").write_text(yaml.safe_dump(entries))
    assert world.run() == 0 and world.publishers.asked == [] and world.states(GOOD)[GOOD].state == "not filled"


def test_a_changed_source_that_reaches_the_cap_goes_on_in_the_same_run(tmp_path: Path) -> None:
    """Its units replace those of the last fetch, so what tells that it is coming in is when, not how many."""
    clock = [AT]

    class Slow(FakeArcgis):
        def get(self, url: str, params: Any = None, **kw: Any) -> Any:
            if "resultOffset" in (params or {}):
                clock[0] += timedelta(hours=1)  # a page takes longer than the cap
            return super().get(url, params, **kw)

    world = World(tmp_path)
    layer = world.publishers.layer = Slow()
    layer.max_per_page = 2
    for n in range(2):
        layer.layer = {**layer.layer, "editingInfo": {"lastEditDate": 1_750_000_000_000 + n}}
        layer.calls.clear()
        clock[0] += WEEK
        assert world.run(clock=lambda: clock[0]) == 0, world.lines
        rows = [r for r in history(world.root) if r.source == GOOD and r.kind == "run"][-3:]
        assert [r.message == CAPPED for r in rows] == [True, True, False], [r.message for r in rows]
        assert [offset for offset, _ in layer.page_calls] == [0, 2, 4], "each page once"


def test_transient_files_are_trimmed_oldest_first_until_the_floor_is_met(tmp_path: Path) -> None:
    for n, name in enumerate(("base/a", "fetch/b", "decode/c")):
        (tmp_path / name).mkdir(parents=True)
        os.utime(tmp_path / name, (n, n))
    (tmp_path / "runs.jsonl").touch()
    left = lambda: [p for p in ("base/a", "fetch/b", "decode/c") if (tmp_path / p).exists()]  # noqa: E731
    assert trim(tmp_path, 2, free=lambda _: 3 - len(left()))
    assert left() == ["decode/c"] and (tmp_path / "runs.jsonl").is_file()
    assert not trim(tmp_path, FLOOR_BYTES, free=lambda _: 0) and left() == []


class _Soon(datetime):
    """The commands' clock: the hour after the runs, whatever day the tests are run on."""

    @classmethod
    def now(cls, tz: tzinfo | None = None) -> datetime:
        return AT + timedelta(hours=1)


def _cli(world: World, *args: str, store: str = "") -> tuple[int, str]:
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("minetl.runner.__main__.datetime", _Soon)
        out = CliRunner().invoke(app, [*args, "--store", store or world.url, "--catalog", str(world.catalog)])
    return out.exit_code, out.output


def test_status_and_a_dry_run_print_the_same_from_any_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = World(tmp_path, GOOD, BAD)
    world.run()
    said: list[list[tuple[int, str]]] = []
    for name in ("here", "there"):
        (tmp_path / name).mkdir()
        monkeypatch.chdir(tmp_path / name)
        said.append([_cli(world, "status", "--offline", "--all"), _cli(world, "run", "--dry-run")])
    assert said[0] == said[1] and "never fetched" not in said[0][0][1] and "stored" in said[0][0][1]


def _written(folder: Path) -> dict[str, tuple[str, int]]:
    """Each file's hash and when it was last written."""
    return {path: (digest, Path(path).stat().st_mtime_ns) for path, digest in _hashes(folder).items()}


def test_a_lost_work_folder_costs_no_fetch_and_no_commit(tmp_path: Path) -> None:
    world = World(tmp_path, GOOD, LISTING, FILES, publishers=Publishers(reports(2)))
    assert world.run() == 0, world.lines
    before = world.source_repo.head(), world.facets_repo.head()
    decoded = _written(world.root / "tables")
    shutil.rmtree(world.work)
    world.publishers.asked.clear()
    assert world.run(AT + timedelta(hours=1)) == 0, world.lines
    assert world.publishers.asked == [] and (world.source_repo.head(), world.facets_repo.head()) == before
    assert decoded and _written(world.root / "tables") == decoded, "no decode output is written again"


def test_a_rehearsal_command_changes_no_content_file_of_the_store(tmp_path: Path) -> None:
    world = World(tmp_path)
    world.run()

    def content() -> dict[str, str]:
        return {p: h for p, h in _hashes(world.root).items() if not p.endswith("fill.lock")}

    before = content()
    code, output = _cli(world, "run", "--rehearse", "--work", str(tmp_path / "other"))
    assert code == 0 and "rehearsal passed" in output and content() == before, output


def test_a_store_that_is_not_a_folder_is_refused_by_name(tmp_path: Path) -> None:
    world = World(tmp_path)
    for command in (("status", "--offline"), ("run", "--offline")):
        code, output = _cli(world, *command, store="memory://store")
        assert code == 2 and "file://" in output, output


def test_a_stored_source_with_no_record_is_said_so_and_not_fetched_unawares(tmp_path: Path) -> None:
    world = World(tmp_path)
    world.run()
    (world.root / "runs.jsonl").unlink()
    shutil.rmtree(world.work)  # with the records of the fetch, from which it would go on
    found = world.states(GOOD)[GOOD]
    stored = f"stored {AT:%Y-%m-%d}, no fetch recorded: the next run fetches what its work folder does not hold"
    assert (found.state, found.reason, found.is_listed, found.needs_person) == ("due", stored, True, False)
    code, output = _cli(world, "status", "--offline")
    assert code == 0 and stored in output, output
    world.lines.clear()
    assert world.run(AT + timedelta(hours=1)) == 0
    assert f"{GOOD}: stored {AT:%Y-%m-%d}, no fetch recorded: fetching it whole" in world.lines
    assert world.states(GOOD)[GOOD].state == "live"


def test_a_stored_source_whose_fetch_is_recorded_goes_on_without_its_run_history(tmp_path: Path) -> None:
    world = World(tmp_path)
    world.run()
    (world.root / "runs.jsonl").unlink()
    world.publishers.layer.calls.clear()
    assert world.run(AT + timedelta(hours=1)) == 0 and world.publishers.layer.page_calls == []


def test_status_says_first_that_a_run_is_working(tmp_path: Path) -> None:
    world = World(tmp_path)
    world.run()
    with only_run(world.root):
        code, output = _cli(world, "status", "--offline")
    assert code == 0 and output.splitlines()[0].startswith("a run has been working since 20")
    assert "working" not in _cli(world, "status", "--offline")[1]


def test_check_is_offered_for_a_decode_failure_only(tmp_path: Path) -> None:
    world = World(tmp_path)
    at = AT.isoformat()
    record(world.root, RunRow(GOOD, "r", "check", at, at, "failed", "error", "publish: the dataset holds other bytes"))
    found = world.states(GOOD)[GOOD]
    assert (found.state, found.command, found.needs_person) == ("failing", "", True)
    assert found.reason.endswith("publish: the dataset holds other bytes  next try: the next run")


def test_land_without_units_is_refused_before_anything_is_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def asked(*_: Any, **__: Any) -> Any:
        raise AssertionError("a request was prepared")

    monkeypatch.setattr("minetl.runner.__main__.adapter_of", asked)
    world = World(tmp_path)
    code, output = _cli(world, "land", GOOD)
    assert code == 2 and "--units" in output and not world.root.exists(), output


@pytest.mark.parametrize(("size", "limit"), [({"page_size": 50}, 150), ({}, 6000)])  # 2000: the connector's own
def test_land_counts_pages_by_the_connectors_own_size(
    size: dict[str, int], limit: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[int] = []

    def seen(*_: Any, limit: int, **__: Any) -> Any:
        asked.append(limit)
        raise UpstreamError("enough is known")

    world = World(tmp_path)
    options = {k: v for k, v in ENTRIES[GOOD]["options"].items() if k != "page_size"} | size
    catalogue(world.catalog, GOOD, extra={GOOD: {**ENTRIES[GOOD], "options": options}})
    _asks(monkeypatch, world.publishers)
    monkeypatch.setattr("minetl.runner.__main__.adapter_of", seen)
    code, _ = _cli(world, "land", GOOD, "--units", "3", "--work", str(world.work))
    assert code == 1 and asked == [limit]


def test_land_fetches_the_first_files_of_a_collection_and_a_run_asks_for_none_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    portal = reports(2)
    world = World(tmp_path, GOOD, LISTING, FILES, publishers=Publishers(portal))
    _asks(monkeypatch, world.publishers)

    def asked() -> list[str]:
        return [url for url in world.publishers.asked if url in portal.routes]

    assert world.run(sources=(GOOD, LISTING)) == 0 and asked() == [], world.lines
    code, output = _ask(world, "land", FILES)
    assert code == 0 and "listed=1 held=0 fetched=1" in output, output
    assert len(asked()) == 1
    assert world.run(AT + timedelta(hours=1)) == 0, world.lines
    assert sorted(asked()) == sorted(portal.routes), "the run asks for the other file only"

    world.publishers.asked.clear()
    code, output = _ask(world, "land", FILES)
    assert code == 0 and "listed=1 held=1 fetched=0" in output, output
    assert world.run(AT + WEEK) == 0, world.lines
    assert asked() == [], "what is held stays known"


@pytest.mark.parametrize("source", [GOOD, FILES])
def test_land_does_nothing_while_a_run_is_working(source: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = World(tmp_path, GOOD, LISTING, FILES, publishers=Publishers(reports(1)))
    assert world.run(sources=(GOOD, LISTING)) == 0, world.lines
    _asks(monkeypatch, world.publishers)
    world.publishers.asked.clear()
    with only_run(world.root):
        code, output = _ask(world, "land", source)
    assert code == 1 and "another run has been working since 20" in output, output
    assert world.publishers.asked == []


def test_land_fails_when_a_file_of_a_collection_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = World(tmp_path, GOOD, LISTING, FILES, publishers=Publishers(reports(1)))
    assert world.run(sources=(GOOD, LISTING)) == 0, world.lines
    _asks(monkeypatch, Silent())
    code, output = _ask(world, "land", FILES)
    assert code == 1 and "fetched=0 errors={'transient': 1}" in output, output


class Counting(FilePublisher):
    def __init__(self, folder: Path, repo_id: str) -> None:
        super().__init__(folder, repo_id)
        self.asked: list[str] = []

    def ensure(self) -> None:
        self.asked.append("ensure")
        super().ensure()

    def head(self) -> str | None:
        self.asked.append("head")
        return super().head()

    def tree(self) -> Any:
        self.asked.append("tree")
        return super().tree()


def test_a_run_with_nothing_to_send_reads_the_dataset_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = World(tmp_path, GOOD, LISTING, FILES, publishers=Publishers(reports(2)))
    assert world.run() == 0, world.lines
    world.source_repo = repo = Counting(tmp_path / "source-repo", SOURCE_REPO)
    loads: list[Path] = []
    real = cycle_module.load_source_infos

    def load(catalog: Path, *on_bad: Any) -> Any:
        loads.append(catalog)
        return real(catalog, *on_bad)

    for module in ("cycle", "publish", "publish_facets"):
        monkeypatch.setattr(f"minetl.runner.{module}.load_source_infos", load)
    sent: list[list[str]] = []
    publish = cycle_module.publish

    def counted(url: str, catalog: Path, to: Any, sources: list[str], **kw: Any) -> Any:
        sent.append(list(sources))
        return publish(url, catalog, to, sources, **kw)

    monkeypatch.setattr(cycle_module, "publish", counted)
    assert world.run(AT + timedelta(hours=1)) == 0, world.lines
    assert repo.asked == ["ensure", "head", "tree"]
    assert sent == [sorted((GOOD, LISTING, FILES))] and len(loads) == 1


def test_one_source_whose_publish_fails_does_not_stop_the_others(tmp_path: Path) -> None:
    world = World(tmp_path, GOOD, LISTING, FILES, publishers=Publishers(reports(2)))

    class Cut(FilePublisher):
        def commit(self, parent: str | None, add: Mapping[str, Path], delete: Any, message: str) -> str:
            if any(f"/{GOOD}/" in path for path in add):
                raise ValueError("refused")  # this source's files, whatever else the commit holds
            return super().commit(parent, add, delete, message)

    world.run(is_offline=True)  # nothing stored yet
    assert world.run() == 0, world.lines
    shutil.rmtree(tmp_path / "source-repo")
    world.source_repo = Cut(tmp_path / "source-repo", SOURCE_REPO)
    world.run(AT + timedelta(hours=1))
    published = set(world.source_repo.tree())
    assert any(LISTING in p for p in published) and not any(f"/{GOOD}/" in p for p in published)
    found = world.states(GOOD, LISTING)
    assert found[GOOD].state == "failing" and "publish:" in found[GOOD].reason and not found[GOOD].command
    assert found[LISTING].state == "live"


def test_sites_that_would_not_fit_in_memory_are_refused_before_they_are_loaded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = World(tmp_path)
    assert world.run() == 0
    before = _data(world)
    loads: list[str] = []
    real = run_module.unstamp

    def read(*args: Any, **kw: Any) -> Any:
        loads.append("read")
        return real(*args, **kw)

    monkeypatch.setattr(run_module, "unstamp", read)
    monkeypatch.setattr(run_module, "_memory_limit", lambda: 100)
    rows = pq.read_metadata(world.root / facet_path("statement", GOOD, 0)).num_rows
    assert world.run(AT + timedelta(hours=1)) == 1, world.lines
    assert not loads and _data(world) == before
    site = world.states(GOOD)["site"]
    assert site.needs_person and site.reason.startswith("resource since")
    need = f"{rows * run_module.BYTES_A_STATEMENT / 1e6:,.1f} MB"
    assert f"joining {rows:,} statements into sites needs about {need}" in site.line
    assert "allows 0.0 MB" in site.line
    code, output = _cli(world, "status", "--offline")
    assert code == 1 and need in output, output


CLONES = tuple(f"au_x_copy{n}" for n in range(6))  # the layer again, with no mapping: nothing but to fetch and send


def _many(tmp: Path, **kw: Any) -> World:
    world = World(tmp, **kw)
    catalogue(world.catalog, extra={name: ENTRIES[GOOD] for name in CLONES})
    (world.catalog / "sources" / "au.yaml").write_text(yaml.safe_dump({name: ENTRIES[GOOD] for name in CLONES}))
    return world


class Limited(FilePublisher):
    """Answers 429 to the first `refusals` commits."""

    def __init__(self, folder: Path, repo_id: str, refusals: int, retry_after: float | None = 120) -> None:
        super().__init__(folder, repo_id)
        self.refusals, self.retry_after = refusals, retry_after
        self.tried = 0

    def commit(self, parent: str | None, add: Mapping[str, Path], delete: Any, message: str) -> str:
        self.tried += 1
        if self.tried <= self.refusals:
            raise RateLimited("429", retry_after=self.retry_after)
        return super().commit(parent, add, delete, message)


class Sleeps:
    """A clock that only a sleep moves."""

    def __init__(self) -> None:
        self.at, self.slept = AT, list[float]()

    async def __call__(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.at += timedelta(seconds=seconds)


def _data_commits(repo: FilePublisher, messages: list[str]) -> list[str]:
    return [m for m in messages if m != CARDS_MESSAGE]


class Recording(FilePublisher):
    def __init__(self, folder: Path, repo_id: str) -> None:
        super().__init__(folder, repo_id)
        self.messages: list[str] = []

    def commit(self, parent: str | None, add: Mapping[str, Path], delete: Any, message: str) -> str:
        made = super().commit(parent, add, delete, message)
        self.messages.append(message)
        return made


def test_a_pass_over_several_sources_sends_them_in_one_commit(tmp_path: Path) -> None:
    world = _many(tmp_path)
    world.source_repo = repo = Recording(tmp_path / "source-repo", SOURCE_REPO)
    assert world.run() == 0, world.lines
    (sent,) = _data_commits(repo, repo.messages)
    assert sent.startswith("6 sources: ") and all(f"\n{name}: " in sent for name in CLONES)
    assert {world.states(name)[name].state for name in CLONES} == {"live"}


def test_a_source_that_has_waited_ten_minutes_is_sent_before_the_pass_ends(tmp_path: Path) -> None:
    clock = [AT]

    def later() -> datetime:
        clock[0] += timedelta(minutes=2)  # time goes by at every step
        return clock[0]

    world = _many(tmp_path)
    world.source_repo = repo = Recording(tmp_path / "source-repo", SOURCE_REPO)
    assert world.run(clock=later) == 0, world.lines
    assert 1 < len(_data_commits(repo, repo.messages)) < len(CLONES), repo.messages


def test_the_clock_sends_what_waits_while_a_fetch_is_still_going(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cycle_module, "TICK_S", 0.01)
    clock = [AT]
    repo = Recording(tmp_path / "source-repo", SOURCE_REPO)
    seen: list[int] = []

    class Stuck(Publishers):
        layers = 0

        def get(self, url: str, params: Any = None, **kw: Any) -> Any:
            self.layers += url.endswith("/12")
            if self.layers == 4 and not seen:  # a later source: earlier ones wait, and nothing finishes
                deadline = time.monotonic() + 20
                while not repo.messages and time.monotonic() < deadline:
                    clock[0] += timedelta(minutes=1)
                    time.sleep(0.05)
                seen.append(len(repo.messages))
            return super().get(url, params, **kw)

    world = _many(tmp_path, publishers=Stuck())
    world.source_repo = repo
    assert world.run(clock=lambda: clock[0]) == 0, world.lines
    assert seen == [1], world.lines


def test_one_429_loses_nothing_fails_no_source_and_is_asked_once_more(tmp_path: Path) -> None:
    world, clock = _many(tmp_path), Sleeps()
    world.source_repo = repo = Limited(tmp_path / "source-repo", SOURCE_REPO, refusals=1)
    assert world.run(clock=lambda: clock.at, sleep=clock) == 0, world.lines
    assert clock.slept == [120] and repo.tried == 3, "the refused commit, the same one again, and the card"
    assert {world.states(name)[name].state for name in CLONES} == {"live"}
    assert not [r for r in history(world.root) if r.status == "failed"]


def test_a_429_every_time_leaves_everything_stored_for_the_next_run(tmp_path: Path) -> None:
    world, clock = _many(tmp_path), Sleeps()
    world.source_repo = repo = Limited(tmp_path / "source-repo", SOURCE_REPO, refusals=100, retry_after=None)
    assert world.run(clock=lambda: clock.at, sleep=clock) == 0, world.lines
    assert repo.tried == 2 and clock.slept == [600] and repo.head() is None
    assert not [r for r in history(world.root) if r.status == "failed" and r.source != "publish"]
    said = "publish: the Hub answered 429: 6 sources stay in the store for the next run"
    code, output = _cli(world, "status", "--offline")
    assert code == 0 and output.count(said) == 1 and output.count("429") == 1, output

    world.source_repo = FilePublisher(tmp_path / "source-repo", SOURCE_REPO)
    world.publishers.asked.clear()
    assert world.run(AT + timedelta(hours=1)) == 0 and world.publishers.asked == [], world.lines
    assert {world.states(name)[name].state for name in CLONES} == {"live"}
    assert said not in _cli(world, "status", "--offline")[1]


@pytest.mark.parametrize("status", [503, 400])
def test_the_row_and_status_name_what_the_hub_answered(tmp_path: Path, status: int) -> None:
    class Answering(FilePublisher):
        def commit(self, parent: str | None, add: Mapping[str, Path], delete: Any, message: str) -> str:
            raise TransientError("the body, and a token", status=status)

    world = World(tmp_path)
    world.source_repo = Answering(tmp_path / "source-repo", SOURCE_REPO)
    world.run()
    said = f"publish: the Hub answered {status} (TransientError)"
    if status == 503:  # the Hub's own trouble, so not the source's: it waits
        said = f"publish: the Hub answered 503: {GOOD} stays in the store for the next run"
    source = PUBLISH_ROW if status == 503 else GOOD
    assert [r.message for r in history(world.root) if r.source == source and r.kind == "check"] == [said]
    assert status != 503 or not [r for r in history(world.root) if r.source == GOOD and r.kind == "check"]
    assert world.facets_repo.head() is not None, "the facets do not wait for a source"
    output = _cli(world, "status", "--all", "--offline")[1]
    assert said in output and "token" not in output, output


ROWS = 5_000  # in each source: enough that a stage's own memory shows beside the interpreter and its libraries
STAGES_MEASURED = ("fetch", "decode")  # `fill`, which fetches and decodes as a run does; then decoding alone
GROWTH = 1.2  # the peak with ten sources, over the peak with one


class Sites:
    """`ROWS` features of source `n`, each made when its page is asked for: the publisher must not be what fills the
    measured process."""

    def __init__(self, n: int) -> None:
        self.n, self.first = n, recorded_features()[0]

    def __len__(self) -> int:
        return ROWS

    def __getitem__(self, page: slice) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for i in range(ROWS)[page]:
            x, y = 140 + (i // 100) / 100, -27 + self.n + (i % 100) / 100
            own = {"objectid": i + 1, "site_no": i + 1, "occur_name": f"SITE {self.n}-{i}"}
            attributes = {**self.first["attributes"], **own, "longitude": x, "latitude": y}
            out.append({"attributes": attributes, "geometry": {"x": x, "y": y}})
        return out


class Layers:
    """One MINOCC-shaped layer on a host of its own for each source, with sites no other source has."""

    def __init__(self) -> None:
        self.layers: dict[str, FakeArcgis] = {}

    def get(self, url: str, params: Any = None, **kw: Any) -> Any:
        host = url.split("/")[2]
        if host not in self.layers:
            layer = self.layers[host] = FakeArcgis([])
            layer.features = cast("Any", Sites(int(host.removeprefix("layer").partition(".")[0])))
            layer.layer = {**layer.layer, "editingInfo": {"lastEditDate": 1_750_000_000_000}}
        return self.layers[host].get(url, params, **kw)

    def stats(self) -> Mapping[str, Any]:
        return {}


def _sized(tmp: Path, count: int) -> list[str]:
    """A catalogue of `count` sources of one size, each on a host of its own, so `fill` asks them side by side."""
    names = [f"au_x_size{n}" for n in range(count)]
    entry = ENTRIES[GOOD]
    catalogue(tmp / "catalog")
    entries = {
        name: {**entry, "url": entry["url"].replace("spatial-gis.information.qld.gov.au", f"layer{n}.test")}
        for n, name in enumerate(names)
    }
    (tmp / "catalog" / "sources" / "au.yaml").write_text(yaml.safe_dump(entries, sort_keys=False))
    return names


def _peak_bytes() -> int:
    status = Path("/proc/self/status")
    if status.is_file():  # Linux carries the parent's peak into `ru_maxrss`
        line = next(x for x in status.read_text().splitlines() if x.startswith("VmHWM"))
        return int(line.split()[1]) * 1024
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss  # bytes on macOS


def _stage(tmp: Path, stage: str, names: list[str]) -> None:
    """One stage over `names`, then this process's peak resident size."""
    catalog, work = tmp / "catalog", tmp / "work"
    store = FsFiles(f"file://{tmp / 'store'}")
    raw = StoreRaw(store, work / "scratch")
    staging = LocalObjectStore(tmp / "staged")
    if stage == "fetch":
        layers: Any = Layers()
        rows = asyncio.run(
            fill(
                store, raw, work, catalog, names, http=lambda _: layers, staging=staging, run_id="urn:minetl:run:run/m"
            )
        )
        assert sorted((r.source, r.status, r.row_count) for r in rows) == sorted(
            (name, "ok", ROWS) for name in names
        ), rows
    else:
        shutil.rmtree(tmp / "store" / "tables")
        shutil.rmtree(work)
        for name in names:  # as a run does: one source at a time, in one process
            report = asyncio.run(run_module.run(store, raw, work, catalog, [name], stages=("tables",)))
            assert report.failure is None and report.table_rows == ROWS, report.failure
    print(_peak_bytes())


def _peaks(tmp: Path, count: int) -> dict[str, int]:
    """Each stage in a fresh process: its peak resident size, in bytes."""
    names = _sized(tmp, count)
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(p for p in sys.path if p)}
    out: dict[str, int] = {}
    for stage in STAGES_MEASURED:
        args = [sys.executable, __file__, str(tmp), stage, *names]
        done = subprocess.run(args, env=env, capture_output=True, text=True, timeout=1200)
        assert done.returncode == 0, f"{stage}: {done.stderr[-4000:]}"
        out[stage] = int(done.stdout.split()[-1])
    return out


@pytest.fixture(scope="module")
def peaks(tmp_path_factory: pytest.TempPathFactory) -> tuple[dict[str, int], dict[str, int]]:
    """Each stage's peak with one source and with ten."""
    one, ten = (_peaks(tmp_path_factory.mktemp(f"sources{n}"), n) for n in (1, 10))
    for stage in one:
        print(f"{stage}: {one[stage] / 1e6:,.0f} MB -> {ten[stage] / 1e6:,.0f} MB ({ten[stage] / one[stage] - 1:+.0%})")
    return one, ten


@pytest.mark.slow
def test_decoding_memory_does_not_grow_with_the_number_of_sources(
    peaks: tuple[dict[str, int], dict[str, int]],
) -> None:
    one, ten = peaks
    assert ten["decode"] < one["decode"] * GROWTH, (one, ten)


@pytest.mark.slow
def test_fetching_memory_does_not_grow_with_the_number_of_sources(
    peaks: tuple[dict[str, int], dict[str, int]],
) -> None:
    one, ten = peaks
    assert ten["fetch"] < one["fetch"] * GROWTH, (one, ten)


if __name__ == "__main__":
    _stage(Path(sys.argv[1]), sys.argv[2], sys.argv[3:])


SPOILED = (b'{"source": "au_x', b'{"\xff": 1}', b"[]", b"3", b'{"source": "au_x"}')


def test_a_spoiled_line_of_the_history_is_left_out_counted_and_ends_nothing(tmp_path: Path) -> None:
    world = World(tmp_path, GOOD, BAD)
    world.run()
    file = world.root / "runs.jsonl"
    said = json.loads(file.read_bytes().splitlines()[0])
    spoiled = [*SPOILED, *(json.dumps(said | wrong).encode() for wrong in (
        {"ended_at": "2026-13-45"}, {"ended_at": "2026-12-23T00:00:00"}, {"started_at": None}, {"status": "o"},
        {"kind": 1}, {"failed_units": 3},
    ))]  # fmt: skip
    whole = history(world.root)
    file.write_bytes(b"\n".join([*spoiled, b"", file.read_bytes()]))
    assert history(world.root) == whole
    code, text = _cli(world, "status", "--offline", "--all")
    assert code in (0, 1) and f"run history: left out {len(spoiled)} lines that cannot be read" in text
    world.lines.clear()
    assert world.run(AT + WEEK) in (0, 1) and any(line.startswith("run history: ") for line in world.lines)


def test_a_source_whose_snapshot_is_cut_needs_a_person_and_the_others_are_as_they_were(tmp_path: Path) -> None:
    world = World(tmp_path, GOOD, LISTING, FILES, publishers=Publishers(reports(2)))
    world.run()
    before = world.states(GOOD, LISTING, FILES)
    (cut, *_) = (world.root / "snapshots" / GOOD).rglob("*.json")
    cut.write_bytes(cut.read_bytes()[:40])
    after = world.states(GOOD, LISTING, FILES)
    assert (after[GOOD].state, after[GOOD].needs_person, after[GOOD].is_listed) == ("failing", True, True)
    assert "could not be read" in after[GOOD].reason
    assert {s: after[s] for s in (LISTING, FILES)} == {s: before[s] for s in (LISTING, FILES)}
    for command in (("status", "--offline"), ("run", "--dry-run")):
        code, text = _cli(world, *command)
        assert code in (0, 1) and GOOD in text and "failing" in text


def test_a_collection_whose_listing_is_cut_costs_a_dry_run_its_own_line_only(tmp_path: Path) -> None:
    world = World(tmp_path, GOOD, LISTING, FILES, publishers=Publishers(reports(2)))
    world.run()
    for table in (world.root / "tables" / LISTING).rglob("*.parquet"):
        table.write_bytes(b"PAR1")
    lines = asyncio.run(plan(world.url, world.work, world.catalog, (), now=AT + WEEK))
    (mine,) = [line for line in lines if FILES in line]
    assert "cannot be read" in mine and any(GOOD in line and line.endswith("watermark first") for line in lines)


def test_a_damaged_file_nobody_lists_is_left_out_named_and_needs_a_person_until_it_is_put_back(tmp_path: Path) -> None:
    portal = reports(3)
    world = World(tmp_path, GOOD, LISTING, FILES, publishers=Publishers(portal))
    assert world.run() == 0, world.lines
    (pack,) = (world.root / "raw" / FILES).rglob("*.parquet")
    whole = pack.read_bytes()

    def read_again() -> None:
        for folder in (world.root / "tables" / FILES, world.work / "decode"):
            shutil.rmtree(folder)

    def texts() -> list[str]:
        found = sorted((world.root / "tables" / FILES / "ocr_text").glob("*.parquet"))
        return sorted(str(t) for p in found for t in pq.read_table(p)["text"].to_pylist())

    everything = texts()
    held = sorted(packed(whole))
    spoil_alone(pack, held[0])
    read_again()
    assert world.run(is_offline=True) == 1
    left = texts()
    assert len(left) == 2 and set(left) < set(everything), "the others keep their rows"
    state = world.states(FILES)[FILES]
    assert (state.state, state.needs_person, state.is_listed) == ("failing", True, True)
    assert f"{FILES}/ocr_text/id:" in state.reason and "1 stored file is damaged" in state.reason
    assert state.command == f"run --accept {FILES}"

    rows, decoded = len(history(world.root)), _written(world.root / "tables" / FILES)
    assert world.run(is_offline=True) == 1
    assert (len(history(world.root)), _written(world.root / "tables" / FILES)) == (rows, decoded), "nothing twice"

    spoil_all = bytearray(whole)
    spoil_all[-12:-8] = b"\xff" * 4
    pack.write_bytes(spoil_all)
    read_again()
    assert world.run(is_offline=True) == 1 and texts() == []
    assert "3 stored files are damaged" in world.states(FILES)[FILES].reason

    pack.write_bytes(whole)  # as a person puts the published copy back
    assert world.run(is_offline=True) == 0, world.lines
    assert texts() == everything and not world.states(FILES)[FILES].needs_person


def test_a_damaged_file_that_is_still_listed_is_asked_for_again_when_a_person_says_so(tmp_path: Path) -> None:
    world = World(tmp_path, GOOD, LISTING, FILES, publishers=Publishers(reports(2)))
    assert world.run() == 0, world.lines
    (pack,) = (world.root / "raw" / FILES).rglob("*.parquet")
    whole = pack.read_bytes()
    spoil_alone(pack, sorted(packed(whole))[0])
    for folder in (world.root / "tables" / FILES, world.work / "decode"):
        shutil.rmtree(folder)
    assert world.run(is_offline=True) == 1
    assert world.run(accept=(FILES,)) == 0, world.lines
    assert pack.read_bytes() == whole and world.states(FILES)[FILES].state == "live"
