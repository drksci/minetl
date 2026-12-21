"""The ingest Job against the Hub fake: generic dispatch, tables by convention, lease, no-op rerun, hold."""

from __future__ import annotations

import io
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from hub_fake import Add, Delete, FakeHub

from minetl.core.errors import ChangedShapeError
from minetl.core.status import Outcome, SourceState, SourceStatus
from minetl.jobs import minetl_ingest as ingest
from minetl.jobs.harmonise import HarmoniseOutcome
from minetl.jobs.minetl_ingest import IngestContext, run_ingest, tables_of
from minetl.publish.config import CardText, PublishConfig, ResultsConfig
from minetl.publish.ops import LeaseHeldError, lease
from minetl.publish.stores import LocalObjectStore
from minetl.services.hf import HfRepo

ROOT = Path(__file__).resolve().parents[2]
CONFIG = PublishConfig(
    schema_version=1,
    datasets={"registry": "drksci/minetl", "sources": "drksci/minetl-sources"},
    ops_bucket="drksci/minetl-ops",
    job="minetl-ingest",
    kinds={"registry": "materialised", "sources": "raw"},
    sources=("au_qld_minocc",),
    cards={
        "registry": CardText(title="minetl registry", about="One record a site."),
        "sources": CardText(title="minetl sources", about="As served."),
    },
)
T0 = datetime(2026, 12, 22, 3, 0, tzinfo=UTC)


def write(path: Path, rows: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.BytesIO()
    pq.write_table(pa.table({"id": list(range(rows))}), buf)  # pyright: ignore[reportUnknownMemberType]
    path.write_bytes(buf.getvalue())


class Rows:
    n = 10


@pytest.fixture(autouse=True)
def fakes(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    def extract(ctx: IngestContext, entries: list[Any]) -> list[SourceStatus]:
        write(ctx.home / "source" / "au_qld_minocc" / "data.parquet", Rows.n)
        return [
            SourceStatus(
                source_id=e.source_id, connector_kind=e.kind, state=SourceState.OK, attempted_at=T0, rows=Rows.n
            )
            for e in entries
        ]

    def harmonise(*, out_dir: Path, source_ids: Sequence[str], **_: Any) -> HarmoniseOutcome:
        assert list(source_ids) == ["au_qld_minocc"]
        write(out_dir / "harmonised" / "au_qld_minocc" / "statements.parquet", Rows.n * 3)
        write(out_dir / "registry" / "sites.parquet", Rows.n)
        write(out_dir / "ids" / "aliases.parquet", 2)
        return HarmoniseOutcome(Outcome.OK, [], {}, 0.0, None)

    monkeypatch.setitem(ingest.EXTRACTORS, "arcgis", extract)
    monkeypatch.setattr(ingest, "run_harmonise", harmonise)
    Rows.n = 10
    yield


def context(tmp_path: Path, hub: FakeHub, *, now: datetime = T0, owner: str = "run-1") -> IngestContext:
    repos = {d: HfRepo(hub, rid, add_op=Add, delete_op=Delete) for d, rid in CONFIG.datasets.items()}
    for repo in repos.values():
        repo.ensure()
    return IngestContext(
        home=tmp_path / "home",
        catalog=ROOT / "catalog",
        config=CONFIG,
        ops=LocalObjectStore(tmp_path / "ops"),
        repos=repos,
        http=None,  # pyright: ignore[reportArgumentType]
        code_version="sha256:test",
        now=lambda: now,
        owner=owner,
    )


def test_first_run_publishes_and_second_run_publishes_nothing(tmp_path: Path) -> None:
    hub = FakeHub()
    first = run_ingest(context(tmp_path, hub))
    assert first.outcome is Outcome.OK and first.published and first.edition == "2026-12-22.1"
    registry = hub.files("drksci/minetl")
    assert {"editions/current.json", "manifest/status.json", "README.md", "CHANGELOG.md"} <= set(registry)
    assert "registry/aliases/part-00000.parquet" in registry and "registry/sites/part-00000.parquet" in registry
    sources = hub.files("drksci/minetl-sources")
    assert {"source/au_qld_minocc/part-00000.parquet", "harmonised/au_qld_minocc/part-00000.parquet"} <= set(sources)
    commits = {r: hub.commit_count(r) for r in CONFIG.datasets.values()}

    second = run_ingest(context(tmp_path, hub, now=T0 + timedelta(days=7), owner="run-2"))
    assert second.outcome is Outcome.OK and not second.published
    assert {r: hub.commit_count(r) for r in CONFIG.datasets.values()} == commits  # nothing written


def test_a_big_row_drop_holds_the_edition(tmp_path: Path) -> None:
    hub = FakeHub()
    run_ingest(context(tmp_path, hub))
    Rows.n = 2
    out = run_ingest(context(tmp_path, hub, now=T0 + timedelta(days=7), owner="run-2"))
    assert out.outcome is Outcome.HELD and not out.published
    assert out.release is not None and out.release.published is not None and out.release.published.held
    assert hub.files("drksci/minetl")["editions/current.json"].count(b"2026-12-22.1") == 1  # still the old one


def test_lease_refuses_a_second_holder_and_frees_after_expiry(tmp_path: Path) -> None:
    ops = LocalObjectStore(tmp_path)
    with (
        lease(ops, "j", owner="a", now=lambda: T0),
        pytest.raises(LeaseHeldError),
        lease(ops, "j", owner="b", now=lambda: T0 + timedelta(minutes=5)),
    ):
        pass
    assert b'"owner": null' in (ops.get("lease/j.json") or b"")  # released: ownerless and expired
    ops.put("lease/j.json", b'{"owner": "a", "taken": "x", "expires": "2026-12-22T01:00:00+00:00"}', overwrite=True)
    with lease(ops, "j", owner="b", now=lambda: T0):  # a's lease expired: taken over
        pass


def test_a_published_result_table_is_an_edition_table_only_when_materialised(tmp_path: Path) -> None:
    scene, dossier = "derived/terrain/site-scene-enhanced", "derived/dossier/site-dossier"
    results = ResultsConfig(store="blobs", tables=(scene, dossier), publish=(dossier,))
    config = CONFIG.model_copy(update={"results": results})
    assert tables_of(tmp_path, config, {}) == []
    write(tmp_path / "derived" / "terrain" / "site_scene_enhanced" / "site_scene_enhanced.parquet", 2)
    write(tmp_path / "derived" / "dossier" / "site_dossier" / "site_dossier.parquet", 2)
    [found] = tables_of(tmp_path, config, {})
    assert (str(found.table), found.path) == (
        f"urn:minetl:table:{dossier}",
        "facets/dossier/site-dossier/part-00000.parquet",
    )
    assert found.source_ids == CONFIG.sources


def test_a_published_result_table_must_be_one_the_job_reads() -> None:
    with pytest.raises(ValueError, match="derived/dossier/site-dossier"):
        ResultsConfig(store="blobs", tables=(), publish=("derived/dossier/site-dossier",))


def test_a_database_gives_one_table_per_file(tmp_path: Path) -> None:
    config = CONFIG.model_copy(update={"sources": ("au_qld_minocc_db",)})
    write(tmp_path / "source" / "au_qld_minocc_db" / "location.parquet", 3)
    write(tmp_path / "source" / "au_qld_minocc_db" / "text_notes.parquet", 4)
    found = {str(t.table).rpartition("/")[2]: t.path for t in tables_of(tmp_path, config, {})}
    assert found == {
        "location": "source/au_qld_minocc_db/location/part-00000.parquet",
        "text-notes": "source/au_qld_minocc_db/text-notes/part-00000.parquet",
    }


def test_an_unknown_connector_kind_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delitem(ingest.EXTRACTORS, "arcgis")
    with pytest.raises(ChangedShapeError, match="no extractor"):
        run_ingest(context(tmp_path, FakeHub()))


def test_the_job_declares_every_configured_source_of_a_kind(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The extractor of a kind gets all configured sources of that kind, never a subset (CocoIndex deletes the rest)."""
    config = CONFIG.model_copy(update={"sources": ("au_qld_minocc", "au_nt_modat")})
    seen: list[list[str]] = []

    def spy(ctx: IngestContext, entries: list[Any]) -> list[SourceStatus]:
        seen.append([e.source_id for e in entries])
        return []

    monkeypatch.setitem(ingest.EXTRACTORS, "arcgis", spy)
    monkeypatch.setitem(ingest.EXTRACTORS, "file", spy)
    ctx = context(tmp_path, FakeHub())
    ctx.config = config
    run_ingest(ctx)
    assert sorted(map(tuple, seen)) == [("au_nt_modat",), ("au_qld_minocc",)]


def test_a_sampled_run_touches_neither_the_ops_store_nor_the_hub(tmp_path: Path) -> None:
    hub = FakeHub()
    ctx = context(tmp_path, hub)
    ctx.limit = 5
    out = run_ingest(ctx)
    assert out.record.sampled == 5 and not out.published and out.release is None
    assert not (tmp_path / "ops").exists()  # no lease, no state saved
    assert all(hub.commit_count(r) == 0 for r in CONFIG.datasets.values())


def test_the_status_thread_is_told_once_per_change_of_outcome(tmp_path: Path) -> None:
    seen: list[tuple[tuple[int, str] | None, str]] = []

    def announce(previous: tuple[int, str] | None, outcome: str, line: str) -> tuple[int, bool]:
        seen.append((previous, outcome))
        return 7, previous is None or previous[1] != outcome

    hub = FakeHub()
    ctx = context(tmp_path, hub)
    ctx.announce = announce
    run_ingest(ctx)
    run_ingest(ctx)
    assert seen == [(None, "ok"), ((7, "ok"), "ok")]  # the second run is told what the first said
