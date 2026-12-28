"""`withdraw`: one source leaves both datasets, which are folders here, in one commit each."""

from __future__ import annotations

import io
import shutil
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml
from typer.testing import CliRunner

from minetl.contracts import facet_card_path, facet_path, raw_prefix, snapshot_prefix, source_card_path, tables_prefix
from minetl.core.errors import TransientError
from minetl.landing.raw import SOURCE_REPO
from minetl.runner import __main__ as cli
from minetl.runner.fill import only_run
from minetl.runner.publish_facets import FACETS_REPO
from minetl.store.publisher import FilePublisher
from rebuild.test_cycle import AT, ENTRIES, FILES, GOOD, LISTING, WEEK, World, catalogue

OTHER = "au_qld_third"
GONE = "au_qld_second"  # the minocc layer again under another name: every site is both's
REASON = "the publisher asked us to"
MARKED = {"redistribute": False, "not_filled": "terms"}


def command(world: World, *args: str) -> tuple[int, str]:
    out = CliRunner().invoke(cli.app, [*args, "--store", world.url, "--catalog", str(world.catalog)])
    return out.exit_code, out.output


class Told(FilePublisher):
    """Remembers its commits and, when told to, is away for the next one."""

    def __init__(self, folder: Path, repo_id: str) -> None:
        super().__init__(folder, repo_id)
        self.made: list[tuple[str, int]] = []
        self.is_away = False

    def commit(self, parent: str | None, add: Mapping[str, Path], delete: Any, message: str) -> str:
        if self.is_away:
            self.is_away = False
            raise TransientError("away")
        out = super().commit(parent, add, delete, message)
        self.made.append((message, len(list(delete))))
        return out


class Pair(World):
    """Two sources or more, all published."""

    source_repo: Told
    facets_repo: Told

    def __init__(self, tmp: Path, monkeypatch: pytest.MonkeyPatch, *others: str) -> None:
        super().__init__(tmp)
        self.source_repo, self.facets_repo = Told(tmp / "s", SOURCE_REPO), Told(tmp / "f", FACETS_REPO)
        self.others = others
        self.mark({})
        for name in (GONE, *others):
            shutil.copy(self.catalog / "mappings" / f"{GOOD}.yaml", self.catalog / "mappings" / f"{name}.yaml")
        assert self.run() == 0, self.lines
        assert self.of(GONE) and self.of(GOOD)
        self.source_repo.made.clear()
        self.facets_repo.made.clear()
        repos = {SOURCE_REPO: self.source_repo, FACETS_REPO: self.facets_repo}
        monkeypatch.setattr(cli, "_hub", lambda repo_id, token: repos[repo_id])  # type: ignore[arg-type]
        monkeypatch.setenv("HF_TOKEN", "a-token")

    def mark(self, fields: Mapping[str, Any]) -> None:
        others = {name: ENTRIES[GOOD] for name in self.others}
        catalogue(self.catalog, GOOD, extra={GONE: {**ENTRIES[GOOD], **fields}, **others})

    def of(self, source: str) -> set[str]:
        """The published files that are this source's alone, but for its card among the facets."""
        found = {p for p in self.source_repo.tree() if f"/{source}/" in p or p == source_card_path(source)}
        return found | {p for p in self.facets_repo.tree() if f"/{source}/" in p}

    def ask(self, *more: str) -> tuple[int, str]:
        return command(self, "withdraw", GONE, "--reason", REASON, "--work", str(self.work), *more)

    @property
    def heads(self) -> tuple[str | None, str | None]:
        return self.source_repo.head(), self.facets_repo.head()


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Pair:
    return Pair(tmp_path, monkeypatch)


@pytest.mark.parametrize("fields", [{}, {"redistribute": False}, {"not_filled": "terms"}])
def test_it_is_refused_while_the_next_run_would_publish_the_source_again(world: Pair, fields: dict[str, Any]) -> None:
    world.mark(fields)
    before = world.heads
    code, said = world.ask("--confirm")
    assert code == 1 and "redistribute: no" in said and "not_filled: terms" in said
    assert world.heads == before


def test_without_confirmation_it_says_what_would_go_and_does_nothing(world: Pair) -> None:
    world.mark(MARKED)
    before, stored = world.heads, {p: p.stat().st_mtime_ns for p in world.root.rglob("*") if p.is_file()}
    code, said = world.ask()
    assert code == 0 and "nothing was done" in said
    for prefix in (raw_prefix(GONE), tables_prefix(GONE), snapshot_prefix(GONE), source_card_path(GONE)):
        found = sum(p.startswith(prefix) for p in world.source_repo.tree())
        assert f"{prefix}  files={found}" in said, said
    assert f"facets/statement/{GONE}/  files=1" in said
    assert "Earlier commits" in said
    assert world.heads == before
    assert {p: p.stat().st_mtime_ns for p in world.root.rglob("*") if p.is_file()} == stored


def _drawn_on(repo: FilePublisher, ids: set[str]) -> list[str]:
    """The published shared tables with a cell that holds one of these statement ids, or that say they read `GONE`."""
    out: list[str] = []
    for path in sorted(p for p in repo.tree() if p.endswith(".parquet") and "/all/" in p):
        name = path.split("/")[1]
        if name != "run" and not name.startswith("catalog_"):
            table = pq.read_table(io.BytesIO(repo.read(path)))
            text = str(table.to_pylist()) + str(table.schema.metadata)
            out += [name] if GONE in text or any(one in text for one in ids) else []
    return out


def _statements(world: Pair) -> set[str]:
    table = pq.read_table(world.root / facet_path("statement", GONE, 0), columns=["id"])
    return {str(one) for one in table["id"].to_pylist()}


def test_it_takes_one_commit_a_dataset_and_no_later_run_brings_it_back(world: Pair) -> None:
    ids = _statements(world)
    assert "site" in _drawn_on(world.facets_repo, ids), "the shared tables are made from it before"
    kept, stored = world.of(GOOD), {p for p in world.root.rglob("*") if f"/{GONE}/" in p.as_posix()}
    files = sum(p.startswith((raw_prefix(GONE), tables_prefix(GONE), snapshot_prefix(GONE))) for p in world.of(GONE))
    world.mark(MARKED)
    code, said = world.ask("--confirm")
    assert code == 0, said
    message = f"withdraw {GONE}: {REASON}"
    assert world.source_repo.made == [(message, files + 1)]  # with its card
    assert [m for m, _ in world.facets_repo.made] == [message]
    assert world.of(GONE) == set() and world.of(GOOD) == kept
    assert _drawn_on(world.facets_repo, ids) == []
    assert GONE not in world.source_repo.read("README.md").decode()
    assert {p for p in world.root.rglob("*") if f"/{GONE}/" in p.as_posix()} == stored, "the store keeps what it has"

    assert world.run(AT + WEEK) == 0, world.lines
    assert world.of(GONE) == set() and world.of(GOOD) == kept
    heads = world.heads
    assert world.ask("--confirm")[0] == 0 and world.heads == heads, "nothing was left to take down"


def test_stopped_between_the_two_it_names_no_missing_file_and_goes_on(world: Pair) -> None:
    world.mark(MARKED)
    before = world.source_repo.head()
    world.source_repo.is_away = True
    code, said = world.ask("--confirm")
    assert code == 2 and "run it again" in said
    assert world.source_repo.head() == before
    assert _drawn_on(world.facets_repo, _statements(world)) == [], "the shared tables went first"
    assert world.ask("--confirm")[0] == 0 and world.of(GONE) == set()


@pytest.mark.parametrize("missing", ["all of it", "its statements", "its last snapshot", "its last statements"])
def test_a_store_that_is_not_level_with_another_source_takes_nothing_down(
    missing: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = Pair(tmp_path, monkeypatch, OTHER)
    world.mark(MARKED)
    statements = world.root / facet_path("statement", OTHER, 0)
    if missing == "its last statements":
        shutil.copy(world.root / facet_path("statement", GOOD, 0), statements)
    elif missing != "its last snapshot":
        statements.unlink()
    if missing in ("all of it", "its last snapshot"):
        shutil.rmtree(world.root / snapshot_prefix(OTHER))
    before, kept = world.heads, world.of(OTHER)
    for more in ((), ("--confirm",)):
        code, said = world.ask(*more)
        assert code == 1 and "refused" in said and OTHER in said, said
    assert world.heads == before and world.of(OTHER) == kept


@pytest.mark.parametrize("source", [GOOD, GONE])
def test_only_a_site_that_the_source_named_goes_with_it(world: Pair, tmp_path: Path, source: str) -> None:
    path, repo = facet_path("site", "all", 0), world.facets_repo
    sites = pq.read_table(io.BytesIO(repo.read(path)))
    rows = sites.to_pylist()
    extra = {**rows[0], "id": "a-site-of-its-own", "site_id": "a-site-of-its-own", "sources": [source]}
    pq.write_table(pa.Table.from_pylist([*rows, extra], schema=sites.schema), tmp_path / "sites.parquet")
    repo.commit(repo.head(), {path: tmp_path / "sites.parquet"}, (), "a site this store does not know")
    world.mark(MARKED)
    before = world.source_repo.head()
    assert f"{int(source == GONE)} of {len(rows) + 1} sites" in world.ask()[1]
    code, said = world.ask("--confirm")
    if source == GONE:
        assert code == 0 and world.of(GONE) == set(), said
    else:
        assert code == 1 and "1 site" in said and world.source_repo.head() == before


def test_the_card_of_a_facet_that_only_the_source_had_is_named_and_goes(world: Pair, tmp_path: Path) -> None:
    (tmp_path / "a-file").write_text("x")
    alone = {f"facets/of_one/{GONE}/part-00000.parquet", facet_card_path("of_one")}
    world.facets_repo.commit(world.facets_repo.head(), dict.fromkeys(alone, tmp_path / "a-file"), (), "a facet of one")
    world.mark(MARKED)
    said = world.ask()[1]
    assert f"facets/of_one/{GONE}/  files=1" in said and f"{facet_card_path('of_one')}  files=1" in said
    code, said = world.ask("--confirm")
    assert code == 0 and not alone & world.facets_repo.tree().keys(), said


def test_when_the_shared_tables_cannot_be_made_without_it_nothing_goes(world: Pair) -> None:
    world.mark(MARKED)
    entries = {name: {**ENTRIES[GOOD], **MARKED} for name in (GOOD, GONE)}  # no source is left to make a site from
    (world.catalog / "sources" / "au.yaml").write_text(yaml.safe_dump(entries))
    before = world.heads
    code, said = world.ask("--confirm")
    assert code == 1 and "refused" in said and world.heads == before


def test_a_listing_is_not_withdrawn_before_the_files_it_lists(world: Pair) -> None:
    catalogue(world.catalog, GOOD, FILES, extra={LISTING: {**ENTRIES[LISTING], **MARKED}})
    code, said = command(world, "withdraw", LISTING, "--reason", REASON)
    assert code == 1 and FILES in said


def test_it_needs_a_reason_a_token_and_the_store_to_itself(world: Pair, monkeypatch: pytest.MonkeyPatch) -> None:
    world.mark(MARKED)
    before = world.heads
    assert command(world, "withdraw", GONE)[0] == 2
    assert command(world, "withdraw", GONE, "--reason", " ", "--confirm", "--work", str(world.work))[0] == 1
    assert command(world, "withdraw", "au_qld_nothing", "--reason", REASON)[0] == 2
    with only_run(world.root) as is_ours:
        assert is_ours and world.ask("--confirm")[0] == 1
    monkeypatch.delenv("HF_TOKEN")
    assert world.ask("--confirm")[0] == 2
    assert world.heads == before
