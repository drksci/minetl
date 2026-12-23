"""The publisher, one scenario each: add only, repair by rerun, licence hold, secret scan, clear, verify, card."""

from __future__ import annotations

import asyncio
import hashlib
import io
import types
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from hub_fake import Add, Delete, FakeHub
from typer.testing import CliRunner

from minetl.contracts import UnitStatus, raw_path, raw_prefix, sizes, snapshot_id, snapshot_path, table_path
from minetl.core.errors import StoreConflictError
from minetl.landing import raw as raw_module
from minetl.landing.ports import Snapshot, UnitRecord, Watermark
from minetl.landing.raw import SOURCE_REPO, StoreRaw
from minetl.runner import card
from minetl.runner import publish as pub
from minetl.runner.__main__ import app
from minetl.services.hf import HfRepo
from minetl.sources.catalogue import load_source_infos
from minetl.store.files import FsFiles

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
  redistribute: unclear
"""


class Hub(FakeHub):
    """The shared fake, plus what publishing needs: paths as content, LFS hashes for Parquet, a record of order."""

    def __init__(self) -> None:
        super().__init__()
        self.sent: list[list[str]] = []
        self.messages: list[str] = []
        self.fail_commit: int | None = None

    def repo_exists(self, repo_id: str, *, repo_type: str | None = None) -> bool:
        return repo_id in self.repos

    def list_repo_tree(self, repo_id: str, **kw: Any) -> Any:
        for f in super().list_repo_tree(repo_id, **kw):
            if f.path.endswith(".parquet"):
                data = self.repos[repo_id].commits[self.repos[repo_id].resolve(kw.get("revision"))][f.path]
                f.lfs = types.SimpleNamespace(sha256=hashlib.sha256(data).hexdigest())
                f.blob_id = "pointer"
            yield f

    def open(self, path: str, mode: str, *, block_size: int) -> io.BytesIO:
        """The `HfFileSystem` side of the Hub: `datasets/<owner>/<name>@<revision>/<path>`."""
        owner, rest = path.removeprefix("datasets/").split("/", 1)
        name, rest = rest.split("@", 1)
        revision, file = rest.split("/", 1)
        return io.BytesIO(self.files(f"{owner}/{name}", revision)[file])

    def create_commit(self, repo_id: str, operations: list[Any], **kw: Any) -> Any:
        if self.fail_commit == len(self.sent) + 1:
            self.fail_commit = None
            raise ConnectionError("cut")
        for op in operations:
            if isinstance(op, Add) and isinstance(op.path_or_fileobj, Path):
                op.path_or_fileobj = op.path_or_fileobj.read_bytes()
        made = super().create_commit(repo_id, operations, **kw)
        self.sent.append([op.path_in_repo for op in operations])
        self.messages.append(kw["commit_message"])
        return made


async def chunked(body: bytes) -> AsyncIterator[bytes]:
    yield body


class World:
    def __init__(self, tmp: Path) -> None:
        self.root = tmp / "store"
        self.url = f"file://{self.root}"
        self.catalog = tmp / "catalog"
        (self.catalog / "sources").mkdir(parents=True)
        (self.catalog / "countries.yaml").write_text("AU:\n  name: Australia\n")
        (self.catalog / "sources" / "au.yaml").write_text(CATALOGUE)
        self.raw = StoreRaw(FsFiles(self.url), tmp / "scratch")
        self.hub = Hub()
        self.repo = HfRepo(self.hub, REPO, add_op=Add, delete_op=Delete, filesystem=self.hub)

    def fetch(
        self,
        source: str,
        *bodies: bytes,
        parent: str | None = None,
        watermark: str = "count=1",
        day: int = 1,
        rows: int = 2,
    ) -> Snapshot:
        units = []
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
    ) -> str:
        """A table decoded from snapshot `of`, by default one the store has."""
        path = table_path(source, "data", 1, part)
        (self.root / path).parent.mkdir(parents=True, exist_ok=True)
        of = of or next((self.root / "snapshots" / source).glob("*.json")).stem
        meta = {"minetl.content_hash": content or str(rows), "minetl.snapshot": of, "note": note}
        pq.write_table(pa.table({"n": list(range(rows))}).replace_schema_metadata(meta), self.root / path)
        return path

    def publish(self, *sources: str, **kw: Any) -> pub.Report:
        return pub.publish(self.url, self.catalog, self.repo, sources, **kw)

    def remote(self) -> dict[str, bytes]:
        return self.hub.files(REPO)

    def raw_files(self, source: str) -> list[str]:
        return pub.Buffer(self.url).files(raw_prefix(source))


def _move_branch(hub: FakeHub, repo_id: str) -> None:
    repo = hub.repos[repo_id]
    repo.branches["main"] = repo.new(repo.commits[repo.branches["main"]], "other writer")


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
    assert order == ["raw", "raw", "tables", "snapshots", "README.md"]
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
    assert report.removed == 1 and {first, second} in [set(batch) for batch in world.hub.sent[-2:]]
    assert second not in world.remote() and "| 3 |" in world.remote()["README.md"].decode()

    world.table(OPEN, 1, of="a" * 26)  # decoded from a sample: the whole table stays as published
    assert world.publish().uploaded == 0 and world.publish().removed == 0

    (world.root / first).unlink()  # a table this machine lacks is left as published
    assert world.publish().removed == 0 and first in world.remote()

    before = dict(world.remote())
    path = max(world.raw_files(OPEN), key=lambda p: (world.root / p).suffix == ".json")
    (world.root / path).write_bytes(_big(b"z"))
    assert path in world.publish().failed[OPEN] and world.remote() == before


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

    def once(hub: FakeHub, repo_id: str) -> None:
        hub.before_commit = None
        _move_branch(hub, repo_id)

    world.fetch(OPEN, b"other", day=2)
    world.hub.before_commit = once
    assert not world.publish().failed
    world.fetch(OPEN, b"third", day=3)
    world.hub.before_commit = _move_branch
    with pytest.raises(StoreConflictError):
        world.publish()


def test_without_a_clear_licence_only_the_record_is_published_and_nothing_is_cleared(world: World) -> None:
    world.fetch(CLOSED, b"secretive")
    report = world.publish(buffer_bytes=0)
    assert list(report.held) == [CLOSED] and report.cleared == 0 and world.raw_files(CLOSED)
    assert {p.split("/")[0] for p in world.remote()} == {"snapshots", "README.md"}
    text = world.remote()["README.md"].decode()
    assert "record only" in text and "https://example.org/closed" in text
    for licence in (None, "unknown", "Per item", "CC-BY-4.0 (per dataset)", "terms, to confirm"):
        info = types.SimpleNamespace(redistribute=True, licence=licence, licence_evidence="confirmed")
        assert pub.hold_reason(info)  # type: ignore[arg-type]
    inferred = types.SimpleNamespace(redistribute=True, licence="CC-BY-4.0", licence_evidence="inferred")
    assert pub.hold_reason(inferred)  # type: ignore[arg-type]
    assert pub.hold_reason(None)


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
    dry = world.publish(dry_run=True, buffer_bytes=0)
    assert dry.uploaded == 6 and not world.hub.repos  # nothing sent, no repository needed
    buffer, infos = pub.Buffer(world.url), load_source_infos(world.catalog)
    assert pub.clear(buffer, infos, {}, 0) == 0 and len(world.raw_files(OPEN)) == 3  # nothing is remote yet
    assert world.publish().cleared == 0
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
    repo = world.hub.repos[REPO]
    files = repo.commits[repo.branches["main"]]
    for path in [p for p in files if p.startswith("raw/")]:
        files[path] = b"rubbish"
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
    row = card.Source("b", "B|b", "p", None, None, None, None, "2026-12-01", None, 1, "published")
    other = card.Source("a", "A", "p", "CC0-1.0", None, None, None, "2026-12-01", 2, 1, "published")
    assert card.render(REPO, [row, other], []) == card.render(REPO, [other, row], [])
    many = [table_path(f"au_qld_s{n:03d}", "r", 1, 0) for n in range(60)]
    assert len(card.configs(many)) == card.MAX_CONFIGS
    monkeypatch.delenv("HF_TOKEN", raising=False)
    result = CliRunner().invoke(app, ["publish"])
    assert result.exit_code == 2 and "HF_TOKEN is not set" in result.output
