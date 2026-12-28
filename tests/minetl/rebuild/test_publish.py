"""The publisher, one scenario each: add only, repair by rerun, licence hold, secret scan, clear, verify, card."""

from __future__ import annotations

import asyncio
import hashlib
import shutil
import types
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml
from typer.testing import CliRunner

from minetl.contracts import (
    UnitStatus,
    raw_path,
    raw_prefix,
    sizes,
    snapshot_id,
    snapshot_path,
    source_card_path,
    table_path,
)
from minetl.core.errors import StoreConflictError
from minetl.landing import raw as raw_module
from minetl.landing.ports import Snapshot, UnitRecord, Watermark
from minetl.landing.raw import SOURCE_REPO, StoreRaw
from minetl.runner import card
from minetl.runner import publish as pub
from minetl.runner.__main__ import app
from minetl.runner.holds import hold_reason
from minetl.sources.catalogue import load_source_infos
from minetl.store.files import FsFiles
from minetl.store.publisher import FilePublisher

REPO = SOURCE_REPO
SMALL = 100
OPEN, CLOSED = "au_qld_open", "au_qld_closed"
CATALOGUE = f"""
{OPEN}:
  title: Open mines
  publisher: A Survey
  country: AU
  kind: arcgis
  url: https://example.org/open
  licence: CC-BY-4.0
  licence_url: https://creativecommons.org/licenses/by/4.0/
  attribution: (c) A Survey
  note: PRIVATE NOTE
  redistribute: true
  licence_evidence: confirmed
{CLOSED}:
  title: Closed mines
  publisher: B Survey
  country: AU
  kind: html
  url: https://example.org/closed
  licence: unknown
  redistribute: no
"""


async def chunked(body: bytes) -> AsyncIterator[bytes]:
    yield body


class Folder(FilePublisher):
    """The folder backend, recording what each commit sends, with a cut connection and another writer to order."""

    def __init__(self, folder: Path, repo_id: str) -> None:
        super().__init__(folder, repo_id)
        self.sent: list[list[str]] = []
        self.messages: list[str] = []
        self.fail_commit: int | None = None
        self.before_commit: Callable[[Folder], None] | None = None

    def commit(self, parent: str | None, add: Mapping[str, Path], delete: Sequence[str], message: str) -> str:
        if self.fail_commit == len(self.sent) + 1:
            self.fail_commit = None
            raise ConnectionError("cut")
        if self.before_commit:
            self.before_commit(self)
        made = super().commit(parent, add, delete, message)
        self.sent.append([*sorted(add), *sorted(delete)])
        self.messages.append(message)
        return made

    def files(self) -> dict[str, bytes]:
        return {path: self.read(path) for path in self.tree()}


class World:
    def __init__(self, tmp: Path) -> None:
        self.root = tmp / "store"
        self.url = f"file://{self.root}"
        self.catalog = tmp / "catalog"
        (self.catalog / "sources").mkdir(parents=True)
        (self.catalog / "countries.yaml").write_text("AU:\n  name: Australia\n")
        (self.catalog / "sources" / "au.yaml").write_text(CATALOGUE)
        self.raw = StoreRaw(FsFiles(self.url), tmp / "scratch")
        self.hub = self.repo = Folder(tmp / "remote", REPO)

    def fetch(
        self,
        source: str,
        *bodies: bytes,
        parent: str | None = None,
        watermark: str = "count=1",
        day: int = 1,
        rows: int = 2,
    ) -> Snapshot:
        units: list[UnitRecord] = []
        for n, body in enumerate(bodies):
            digest, _ = asyncio.run(self.raw.put(source, chunked(body), "json"))
            units.append(
                UnitRecord(f"{source}/data/page:{n}", digest, len(body), UnitStatus.LANDED, "data", "t", "a/j", "json")
            )
        snapshot = Snapshot(
            snapshot_id=snapshot_id(source, [(u.unit_id, u.sha256) for u in units], {}, parent),
            source=source,
            parent=parent,
            watermark=Watermark(watermark),
            fetched_at=datetime(2026, 12, day, tzinfo=UTC).isoformat(),
            is_complete=True,
            params={},
            units=tuple(units),
        )
        done = asyncio.run(self.raw.commit(snapshot))
        self.table(source, rows)
        return done

    def table(
        self,
        source: str,
        rows: int,
        part: int = 0,
        *,
        content: str | None = None,
        note: str = "",
        of: str | None = None,
        resource: str = "data",
        names: str = "",
    ) -> str:
        """A table decoded from snapshot `of`, by default one the store has."""
        path = table_path(source, resource, part)
        (self.root / path).parent.mkdir(parents=True, exist_ok=True)
        of = of or next((self.root / "snapshots" / source).glob("*.json")).stem
        meta = {"minetl.content_hash": content or str(rows), "minetl.snapshot": of, "note": note}
        if names:  # the tables the decode gave, as it writes them
            meta["minetl.tables"] = names
        pq.write_table(pa.table({"n": list(range(rows))}).replace_schema_metadata(meta), self.root / path)
        return path

    def publish(self, *sources: str, **kw: Any) -> pub.Report:
        return pub.publish(self.url, self.catalog, self.repo, sources, **kw)

    def remote(self) -> dict[str, bytes]:
        return self.hub.files()

    def raw_files(self, source: str) -> list[str]:
        return pub.Buffer(self.url).files(raw_prefix(source))


def _move_branch(hub: Folder) -> None:
    FilePublisher.commit(hub, hub.head(), {}, [], "other writer")


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> World:
    for module in (sizes, raw_module):  # a body of more than SMALL bytes is a file of its own, not packed
        monkeypatch.setattr(module, "TARGET_UNIT_BYTES", SMALL, raising=False)
    return World(tmp_path)


def _big(c: bytes) -> bytes:
    return c * (SMALL + 1)


def test_order_and_add_only_raw_files_while_a_table_folder_is_replaced_whole(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pub, "MAX_FILES", 1)
    snapshot = world.fetch(OPEN, b"small", _big(b"x"))
    report = world.publish()
    order = [p.split("/")[0] for batch in world.hub.sent for p in batch]
    assert order == ["raw", "raw", "tables", "snapshots", "cards", "README.md"]
    assert all(len(batch) == 1 for batch in world.hub.sent) and report.uploaded == 4 and not report.failed
    assert snapshot_path(OPEN, snapshot.snapshot_id) in world.remote()
    assert [m for m in world.hub.messages if snapshot.snapshot_id in m] == [world.hub.messages[3]]
    assert world.publish().commits == 0

    first, second = world.table(OPEN, 9), world.table(OPEN, 1, part=1)
    world.publish()
    assert {first, second} in [set(batch) for batch in world.hub.sent]  # one commit, whatever the limit
    assert world.remote()[second] == (world.root / second).read_bytes()

    world.table(OPEN, 9, note="other bytes, same content")
    assert world.publish().commits == 0

    (world.root / second).unlink()  # the table shrank: its stale part goes in the commit that replaces it
    world.table(OPEN, 3)
    report = world.publish()
    assert report.removed == 1 and {first, second} in [set(batch) for batch in world.hub.sent[-3:]]
    assert second not in world.remote() and "| 3 |" in world.remote()["README.md"].decode()

    world.table(OPEN, 1, of="a" * 26)  # decoded from a sample: the whole table stays as published
    assert world.publish().uploaded == 0 and world.publish().removed == 0

    (world.root / first).unlink()  # a table this machine lacks is left as published
    assert world.publish().removed == 0 and first in world.remote()

    before = dict(world.remote())
    path = max(world.raw_files(OPEN), key=lambda p: (world.root / p).suffix == ".json")
    (world.root / path).write_bytes(_big(b"z"))
    assert path in world.publish().failed[OPEN] and world.remote() == before


def test_a_table_its_source_no_longer_has_leaves_the_dataset_with_the_next_commit(world: World) -> None:
    world.fetch(OPEN, b"small")
    data = world.table(OPEN, 2, names="areas,data")
    areas = world.table(OPEN, 2, resource="areas", names="areas,data")
    world.publish()

    (world.root / areas).unlink()  # this machine only lacks it: its sibling still names it
    assert world.publish().removed == 0 and areas in world.remote()

    world.table(OPEN, 3, names="data")
    report = world.publish()
    assert report.removed == 1 and areas not in world.remote()
    assert set(world.hub.sent[-2]) >= {data, areas}, "the removal goes in the commit of what changed"
    assert world.publish().commits == 0


def test_a_crash_is_repaired_by_running_again_and_a_moved_branch_is_reread_once(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pub, "MAX_BYTES", 1)  # the byte limit alone also splits the commits
    world.fetch(OPEN, b"small")
    world.hub.fail_commit = 2
    with pytest.raises(ConnectionError):
        world.publish()
    assert [p.split("/")[0] for p in world.remote()] == ["raw"]  # no snapshot before what it names
    assert world.publish().uploaded == 2

    def once(hub: Folder) -> None:
        hub.before_commit = None
        _move_branch(hub)

    world.fetch(OPEN, b"other", day=2)
    world.hub.before_commit = once
    assert not world.publish().failed
    world.fetch(OPEN, b"third", day=3)
    world.hub.before_commit = _move_branch
    with pytest.raises(StoreConflictError):
        world.publish()


def test_a_source_that_may_not_be_redistributed_publishes_only_its_record_and_keeps_its_files(
    world: World,
) -> None:
    world.fetch(CLOSED, b"secretive")
    report = world.publish(buffer_bytes=0)
    assert list(report.held) == [CLOSED] and report.cleared == 0 and world.raw_files(CLOSED)
    assert {p.split("/")[0] for p in world.remote()} == {"snapshots", "cards", "README.md"}
    text = world.remote()["README.md"].decode()
    assert "record only" in text and "| not stated |" in text and "https://example.org/closed" in text
    of_source = world.remote()[source_card_path(CLOSED)].decode()
    assert "record only" in of_source and "only the record of each fetch is published" in of_source
    assert "raw/" not in of_source, "it points to nothing that is not there"
    for redistribute in (True, None):  # stated open, or nothing stated: neither holds, whatever the licence says
        info = types.SimpleNamespace(redistribute=redistribute, licence=None, licence_evidence=None)
        assert hold_reason(info) is None  # type: ignore[arg-type]
    assert hold_reason(None)


def test_a_credential_in_a_snapshot_stops_that_source_only(world: World) -> None:
    for query in ("?token=abc", "?x=1&X-Amz-Signature=ff", "?api_key=1"):
        assert pub.has_secret({"watermark": {"value": f"url=https://example.org/a{query}"}})
    assert not pub.has_secret({"value": "url=https://example.org/q?where=1%3D1&sortBy=key_no"})
    world.fetch(OPEN, b"small", watermark="url=https://user:hunter2@example.org/a")
    world.fetch(CLOSED, b"other")
    report = world.publish()
    assert "credential" in report.failed[OPEN] and "hunter2" not in report.failed[OPEN]
    assert not [p for p in world.remote() if OPEN in p]
    assert [p for p in world.remote() if CLOSED in p]


def test_only_raw_files_confirmed_remote_are_cleared_over_the_cap_and_are_then_read_from_the_dataset(
    world: World, tmp_path: Path
) -> None:
    first = world.fetch(OPEN, _big(b"a"))
    second = world.fetch(OPEN, _big(b"b"), b"small", parent=first.snapshot_id, day=2)
    buffer, infos = pub.Buffer(world.url), load_source_infos(world.catalog)
    assert pub.clear(buffer, infos, {}, 0) == 0 and len(world.raw_files(OPEN)) == 3  # nothing is remote yet
    sent = world.publish()
    assert (sent.uploaded, sent.cleared) == (6, 0)
    assert world.publish(buffer_bytes=buffer.size() - 1).cleared == 1
    assert raw_path(OPEN, hashlib.sha256(_big(b"a")).hexdigest(), "json") not in world.raw_files(OPEN)
    assert world.publish(buffer_bytes=0).cleared == 2
    assert {p.relative_to(world.root).parts[0] for p in world.root.rglob("*") if p.is_file()} == {"snapshots", "tables"}
    assert world.publish().commits == 0

    for path, data in world.remote().items():
        (tmp_path / "public" / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "public" / path).write_bytes(data)
    raw = StoreRaw(FsFiles(world.url), tmp_path / "scratch", public=FsFiles(f"file://{tmp_path / 'public'}"))
    bodies = [asyncio.run(raw.open(OPEN, unit)) for unit in second.units]
    assert bodies == [_big(b"b"), b"small"]


def test_verify_reads_every_body_and_table_back_and_finds_corruption(world: World) -> None:
    world.fetch(OPEN, b"small", _big(b"x"))
    world.publish()
    good = pub.verify(world.url, world.catalog, world.repo, OPEN)
    assert good.is_ok and good.bodies_ok == 2 and good.tables_ok == 1
    for path, file in world.hub.tree().items():
        if path.startswith("raw/"):
            (world.hub.folder / "objects" / str(file.lfs_sha256)).write_bytes(b"rubbish")
    bad = pub.verify(world.url, world.catalog, world.repo, OPEN)
    assert not bad.is_ok and bad.bodies_bad == 2 and bad.tables_ok == 1


def test_the_card_is_deterministic_and_public_and_publishing_needs_a_token(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    world.fetch(OPEN, b"small", rows=7)
    world.publish()
    text = world.remote()["README.md"].decode()
    assert "PRIVATE NOTE" not in text and "(c) A Survey" in text and "| 7 |" in text
    assert f"config_name: {OPEN}.data" in text and "safe, open or enterable" in text
    assert f"https://huggingface.co/datasets/{REPO}/resolve/<sha>/<path>" in text and 'revision="<sha>"' in text
    row = card.Source("au_qld_b", "B|b", "p", None, None, None, None, "2026-12-01", None, 1, "published")
    other = card.Source("au_qld_a", "A", "p", "CC0-1.0", None, None, None, "2026-12-01", 2, 1, "published")
    assert card.render(REPO, [row, other], []) == card.render(REPO, [other, row], [])
    many = [table_path(f"au_qld_s{n:03d}", "r", 0) for n in range(60)]
    assert len(card.configs(many)) == 60, "a table that is not named is not in the viewer and cannot be loaded by name"
    monkeypatch.delenv("HF_TOKEN", raising=False)
    result = CliRunner().invoke(app, ["run"])
    assert result.exit_code == 2 and "HF_TOKEN is not set" in result.output


def test_each_source_has_a_card_measured_from_its_tables_and_sent_only_when_it_changed(world: World) -> None:
    """The columns, their types and how full each is come from the footers; a part without a column holds none of it."""
    world.fetch(OPEN, b"small")
    snapshot = next((world.root / "snapshots" / OPEN).glob("*.json")).stem
    meta = {"minetl.content_hash": "1", "minetl.snapshot": snapshot}
    parts = [
        pa.table({"Name|1": ["a", None], "depth": [1.5, None], "tags": [["x"], []]}),
        pa.table({"Name|1": ["b", ""], "depth": pa.nulls(2, pa.float64())}),
    ]
    for n, part in enumerate(parts):
        pq.write_table(part.replace_schema_metadata(meta), world.root / table_path(OPEN, "data", n))
    world.publish()
    path = source_card_path(OPEN)
    text = world.remote()[path].decode()
    front = yaml.safe_load(text.split("---\n")[1])
    assert front["configs"] == [{"config_name": f"{OPEN}.data", "data_files": f"tables/{OPEN}/data/part-*.parquet"}]
    assert front["size_categories"] == ["n<1K"] and "source-data" in front["tags"]
    assert "4 rows in 2 files." in text and "| Rows | 4 |" in text
    assert "| `Name\\|1` | string | 75% |" in text and "| `depth` | double | 25% |" in text
    nested = next(line for line in text.splitlines() if line.startswith("| `tags` |"))
    assert nested.endswith("| - |"), "a nested column is not measured, and says so"
    assert f"`urn:minetl:source:{OPEN}@<commit>`" in text and "safe, open or enterable" in text
    assert f'load_dataset("{REPO}", "{OPEN}.data")' in text and f"]({path})" in world.remote()["README.md"].decode()
    headings = [line for line in text.splitlines() if line.startswith("## ")]
    assert headings == ["## At a glance", "## Columns", "## Reading it", "## Citation"]
    assert world.publish().commits == 0


@pytest.mark.parametrize("has_tables", [True, False])
def test_a_source_no_longer_in_the_catalogue_keeps_its_card_and_is_not_put_down_to_its_publishers_terms(
    world: World, has_tables: bool
) -> None:
    """The card it has still credits the publisher; one written for want of any says only what is so."""
    world.fetch(OPEN, b"small")
    if not has_tables:
        shutil.rmtree(world.root / "tables")
    world.publish()
    path = source_card_path(OPEN)
    before = world.remote()[path]
    (world.catalog / "sources" / "au.yaml").write_text("{}\n")
    pub.card_and_clear(world.url, world.catalog, world.repo)
    assert world.remote()[path] == before and "not in the catalogue" in world.remote()["README.md"].decode()
    FilePublisher.commit(world.hub, world.hub.head(), {}, [path], "another hand")
    pub.card_and_clear(world.url, world.catalog, world.repo)
    text = world.remote()[path].decode()
    assert "not in the catalogue" in text and "terms rule out" not in text


def test_a_card_is_left_while_its_tables_are_newer_here_and_says_so_when_there_was_none(world: World) -> None:
    """The card describes what the dataset holds, and only the stored tables can be measured."""
    world.fetch(OPEN, b"small")
    snapshot = next((world.root / "snapshots" / OPEN).glob("*.json")).stem

    def write(content: str, rows: int) -> None:
        meta = {"minetl.content_hash": content, "minetl.snapshot": snapshot}
        table = pa.table({"a": list(range(rows))}).replace_schema_metadata(meta)
        pq.write_table(table, world.root / table_path(OPEN, "data", 0))

    write("1", 2)
    world.publish()
    path = source_card_path(OPEN)
    before = world.remote()[path]
    write("2", 3)
    pub.card_and_clear(world.url, world.catalog, world.repo)
    assert world.remote()[path] == before
    FilePublisher.commit(world.hub, world.hub.head(), {}, [path], "another hand")
    pub.card_and_clear(world.url, world.catalog, world.repo)
    text = world.remote()[path].decode()
    assert f"Its tables are under `tables/{OPEN}/`" in text and "No table is published" not in text
    world.publish()
    assert "3 rows in 1 file." in world.remote()[path].decode()


def test_the_card_of_a_source_this_machine_lacks_stays_and_one_of_no_source_goes(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pub, "MAX_FILES", 1)  # cards are sent in commits of this many files, the dataset's own last
    for source in (OPEN, CLOSED):
        world.fetch(source, source.encode())
    world.publish()
    assert world.hub.sent[-1] == ["README.md"]
    shutil.rmtree(world.root / "snapshots" / CLOSED)
    orphan = world.root / "orphan.md"
    orphan.write_text("no source")
    FilePublisher.commit(world.hub, world.hub.head(), {source_card_path("au_qld_nobody"): orphan}, [], "other writer")
    orphan.unlink()
    world.publish()
    assert source_card_path(CLOSED) in world.remote() and source_card_path("au_qld_nobody") not in world.remote()


def _sources(world: World, count: int) -> list[str]:
    names = [f"au_qld_s{n:03d}" for n in range(count)]
    entry = "  title: T\n  publisher: P\n  country: AU\n  kind: arcgis\n  url: https://example.org/x\n"
    (world.catalog / "sources" / "au.yaml").write_text("".join(f"{n}:\n{entry}" for n in names))
    for name in names:
        world.fetch(name, name.encode())
    return names


def test_many_small_sources_share_few_commits(world: World) -> None:
    names = _sources(world, 170)
    report = world.publish()
    data = [m for m in world.hub.messages if m != pub.CARDS_MESSAGE]
    assert report.uploaded == 510 and len(data) == 6, "170 sources of three files, 99 files a commit"
    assert [len(batch) for batch in world.hub.sent[:6]] == [99] * 5 + [15], "no source is split"
    assert [len(batch) for batch in world.hub.sent[6:]] == [99, 72], "the cards of 170 sources and the dataset's own"
    sent, buffer = world.hub.tree(), pub.Buffer(world.url)
    assert all(snapshot_path(n, buffer.snapshots(n)[0].snapshot_id) in sent for n in names)


def test_a_source_that_cannot_be_sent_leaves_the_others_of_its_commit(world: World) -> None:
    names = _sources(world, 4)
    secret, conflict, refused = names[0], names[1], names[2]
    world.publish(conflict)
    (path,) = [p for p in world.raw_files(conflict)]
    (world.root / path).write_bytes(b"other bytes")
    world.fetch(secret, b"more", day=2, watermark="url=https://user:hunter2@example.org/a")

    def refuse(hub: Folder) -> None:
        raise ValueError("no")

    commit = world.hub.commit

    def picky(parent: str | None, add: Mapping[str, Path], delete: Sequence[str], message: str) -> str:
        if any(f"/{refused}/" in p for p in add):
            refuse(world.hub)
        return commit(parent, add, delete, message)

    world.hub.commit = picky  # type: ignore[method-assign]
    errors: dict[str, Exception] = {}
    report = world.publish(on_error=errors.__setitem__, is_carded=False)
    assert set(report.failed) == {secret, conflict} and set(errors) == {refused}
    sent = {p.split("/")[1] for p in world.remote() if p.startswith("snapshots/")}
    assert sent == {conflict, names[3]}, "what was there before, and the good one"


def test_a_429_is_raised_and_sending_again_finds_what_is_left(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pub, "MAX_FILES", 3)  # a commit a source
    _sources(world, 3)

    def limited(hub: Folder) -> None:
        if hub.sent:
            raise pub.RateLimited("429")

    world.hub.before_commit = limited
    errors: dict[str, Exception] = {}  # a 429 is not a source's failure
    with pytest.raises(pub.RateLimited):
        world.publish(on_error=errors.__setitem__, is_carded=False)
    assert not errors
    world.hub.before_commit = None
    assert world.publish(is_carded=False).commits == 2
