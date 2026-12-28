"""`withdraw`: the files of one source leave both datasets, which are folders here, and nothing else changes. The next
`run` makes the shared tables without it."""

from __future__ import annotations

import io
import json
import re
import shutil
from collections.abc import Callable, Mapping, Sequence
from fnmatch import fnmatch
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml
from typer.testing import CliRunner

from minetl.contracts import facet_path, raw_prefix, snapshot_prefix, source_card_path, table_path, tables_prefix
from minetl.core.errors import TransientError
from minetl.landing.raw import SOURCE_REPO
from minetl.runner import __main__ as cli
from minetl.runner.publish import publish
from minetl.runner.publish_facets import FACETS_REPO, publish_facets
from minetl.store.publisher import FilePublisher
from rebuild.test_cycle import AT, COLLECTION, ENTRIES, FILES, GOOD, LISTING, WEEK, World, catalogue

OTHER = "au_qld_third"
GONE = "au_qld_second"  # the minocc layer again under another name: every site is both's
REASON = "the publisher asked us to"
MARKED = {"redistribute": False, "not_filled": "terms"}
UNFINISHED = "withdrawal not finished"
SITES = facet_path("site", "all", 0)
WRITTEN = {f"{SOURCE_REPO}/README.md", f"{FACETS_REPO}/manifest.json"}  # what `withdraw` takes the source out of


def command(world: World, *args: str) -> tuple[int, str]:
    out = CliRunner().invoke(cli.app, [*args, "--catalog", str(world.catalog)])
    return out.exit_code, out.output


class Told(FilePublisher):
    """Remembers its commits, does what it is told just before the next one, and can be away for it."""

    def __init__(self, folder: Path, repo_id: str) -> None:
        super().__init__(folder, repo_id)
        self.made: list[tuple[str, list[str]]] = []
        self.is_away = False
        self.first: Callable[[], None] | None = None
        self.asked: Callable[[], None] | None = None

    def head(self) -> str | None:
        if asked := self.asked:
            self.asked = None
            asked()
        return super().head()

    def commit(self, parent: str | None, add: Mapping[str, Path], delete: Sequence[str], message: str) -> str:
        if self.is_away:
            self.is_away = False
            raise TransientError("away")
        if first := self.first:
            self.first = None
            first()
        out = super().commit(parent, add, delete, message)
        self.made.append((message, list(delete)))
        return out

    def put(self, path: str, source: Path) -> None:
        """What another writer commits."""
        super().commit(self.head(), {path: source}, (), "another writer")


class Pair(World):
    """Two sources or more, all published."""

    source_repo: Told
    facets_repo: Told

    def __init__(self, tmp: Path, monkeypatch: pytest.MonkeyPatch, *others: str) -> None:
        super().__init__(tmp)
        self.source_repo, self.facets_repo = Told(tmp / "s", SOURCE_REPO), Told(tmp / "f", FACETS_REPO)
        self.names = (GOOD, GONE, *others)
        self.mark()
        for name in self.names[1:]:
            shutil.copy(self.catalog / "mappings" / f"{GOOD}.yaml", self.catalog / "mappings" / f"{name}.yaml")
        assert self.run() == 0, self.lines
        assert all(self.of(name) for name in self.names)
        self.forget()
        repos = {SOURCE_REPO: self.source_repo, FACETS_REPO: self.facets_repo}
        monkeypatch.setattr(cli, "_hub", lambda repo_id, token: repos[repo_id])  # type: ignore[arg-type]
        monkeypatch.setenv("HF_TOKEN", "a-token")

    def forget(self) -> None:
        self.source_repo.made.clear()
        self.facets_repo.made.clear()

    def mark(self, *sources: str, fields: Mapping[str, Any] = MARKED) -> None:
        marked = {name: {**ENTRIES[GOOD], **(fields if name in sources else {})} for name in self.names}
        catalogue(self.catalog, extra=marked)

    def of(self, source: str) -> set[str]:
        """The published files that are this source's alone, but for its card among the facets."""
        found = {p for p in self.source_repo.tree() if f"/{source}/" in p or p == source_card_path(source)}
        return found | {p for p in self.facets_repo.tree() if f"/{source}/" in p}

    def ask(self, *more: str, source: str = GONE) -> tuple[int, str]:
        return command(self, "withdraw", source, "--reason", REASON, *more)

    @property
    def heads(self) -> tuple[str | None, str | None]:
        return self.source_repo.head(), self.facets_repo.head()

    @property
    def unowned(self) -> dict[str, str]:
        """What is published and has not `GONE` for its owner: path -> hash."""
        own = {p: FACETS_REPO if p.startswith("facets/") else SOURCE_REPO for p in self.of(GONE)}
        names = {f"{repo_id}/{p}" for p, repo_id in own.items()} | WRITTEN
        return {p: h for p, h in self.published.items() if p not in names}


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Pair:
    return Pair(tmp_path, monkeypatch)


@pytest.fixture
def a_file(tmp_path: Path) -> Path:
    (tmp_path / "a-file").write_text("x")
    return tmp_path / "a-file"


# -- what it refuses


@pytest.mark.parametrize("fields", [{}, {"redistribute": False}, {"not_filled": "terms"}])
def test_a_source_that_is_not_marked_is_refused(world: Pair, fields: dict[str, Any]) -> None:
    world.mark(GONE, fields=fields)
    before = world.heads
    for source in (GONE, "au_qld_nothing"):
        for more in ((), ("--confirm",)):
            code, said = world.ask(*more, source=source)
            assert code == 1 and "redistribute: no" in said and "not_filled: terms" in said, said
    assert world.heads == before


def test_it_needs_a_reason_and_a_token(world: Pair, monkeypatch: pytest.MonkeyPatch) -> None:
    world.mark(GONE)
    before = world.heads
    assert command(world, "withdraw", GONE)[0] == 2
    assert command(world, "withdraw", GONE, "--reason", " ", "--confirm")[0] == 2
    monkeypatch.delenv("HF_TOKEN")
    assert world.ask("--confirm")[0] == 2
    assert world.heads == before


def test_a_listing_goes_with_its_files_once_both_are_marked(world: Pair, a_file: Path) -> None:
    for source in (LISTING, FILES):
        world.source_repo.put(table_path(source, "data", 0), a_file)
        world.facets_repo.put(facet_path("document", source, 0), a_file)
    before = world.heads
    catalogue(world.catalog, GOOD, FILES, extra={LISTING: {**ENTRIES[LISTING], **MARKED}})
    code, said = world.ask("--confirm", source=LISTING)
    assert code == 1 and FILES in said and world.heads == before
    catalogue(world.catalog, GOOD, extra={LISTING: {**ENTRIES[LISTING], **MARKED}, FILES: {**COLLECTION, **MARKED}})
    code, said = world.ask("--confirm", source=LISTING)
    assert code == 0 and world.of(LISTING) == world.of(FILES) == set(), said
    assert len(world.source_repo.made) == len(world.facets_repo.made) == 1
    assert world.of(GOOD)


# -- what it removes


def test_it_deletes_the_sources_files_and_changes_no_other_file(world: Pair) -> None:
    world.mark(GONE)
    rest, own = world.unowned, world.of(GONE)
    for prefix in (raw_prefix(GONE), tables_prefix(GONE), snapshot_prefix(GONE), "facets/statement/"):
        assert any(p.startswith(prefix) for p in own)
    code, said = world.ask("--confirm")
    assert code == 0 and "until the next `run`" in said and "Earlier commits" in said, said
    assert world.unowned == rest and world.of(GONE) == set(), "nothing else went, came or changed"
    assert world.published.keys() == rest.keys() | WRITTEN
    message = f"withdraw {GONE}: {REASON}"
    made = world.source_repo.made + world.facets_repo.made
    assert [m for m, _ in made] == [message, message] and {p for _, gone in made for p in gone} == own

    heads = world.heads
    code, said = world.ask("--confirm")
    assert code == 0 and "nothing of it is public" in said and world.heads == heads


def test_a_source_whose_name_begins_the_same_is_left(world: Pair, a_file: Path) -> None:
    longer = f"{GONE}_more"
    for path in (f"{raw_prefix(longer)}aa/x.json", table_path(longer, "data", 0), source_card_path(longer)):
        world.source_repo.put(path, a_file)
    world.facets_repo.put(facet_path("statement", longer, 0), a_file)
    world.mark(GONE)
    kept = world.of(longer)
    assert world.ask("--confirm")[0] == 0
    assert world.of(GONE) == set() and world.of(longer) == kept and len(kept) == 4


@pytest.mark.parametrize("store", ["older", "absent"])
def test_the_store_is_never_read(store: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A store that is behind the datasets, or not there: no old row is written over a new one."""
    world = Pair(tmp_path, monkeypatch, OTHER)
    if store == "absent":
        shutil.rmtree(world.root)
    else:
        for path in (table_path(OTHER, "data", 0), facet_path("statement", OTHER, 0), SITES):
            table = pq.read_table(world.root / path)
            pq.write_table(table.slice(0, 1), world.root / path)
    world.mark(GONE)
    rest = world.unowned
    code, said = world.ask("--confirm")
    assert code == 0 and world.of(GONE) == set() and world.unowned == rest, said


@pytest.mark.parametrize("when", ["before the facets", "between the two", "before the source files"])
def test_what_another_writer_commits_meanwhile_stays(world: Pair, a_file: Path, when: str) -> None:
    """Another machine's newer rows are left as they are, and a file of the source that it brought goes too."""
    world.mark(GONE)
    newer, brought = table_path(GOOD, "data", 0), table_path(GONE, "more", 0)
    sites = {SITES, facet_path("statement", GOOD, 0)}

    def other() -> None:
        world.source_repo.put(newer, a_file)
        world.source_repo.put(brought, a_file)

    def other_facets() -> None:
        for path in sites:
            world.facets_repo.put(path, a_file)
        if when == "between the two":
            other()

    if when == "before the source files":
        world.source_repo.first = other
    else:
        world.facets_repo.first = other_facets
    code, said = world.ask("--confirm")
    assert code == 0 and world.of(GONE) == set(), said
    if when == "before the facets":
        assert {world.facets_repo.read(p) for p in sites} == {b"x"}
    else:
        assert world.source_repo.read(newer) == b"x"


def test_a_source_that_was_never_published_makes_no_commit(world: Pair) -> None:
    never = "au_qld_never"
    catalogue(world.catalog, GOOD, extra={never: {**ENTRIES[GOOD], **MARKED}})
    before = world.heads
    code, said = world.ask("--confirm", source=never)
    assert code == 0 and "nothing of it is public" in said and world.heads == before


def test_the_preview_counts_just_what_is_removed(world: Pair) -> None:
    world.mark(GONE)
    before, stored = world.heads, {p: p.stat().st_mtime_ns for p in world.root.rglob("*") if p.is_file()}
    trees = {repo.repo_id: repo.tree() for repo in (world.source_repo, world.facets_repo)}
    code, preview = world.ask()
    assert code == 0 and "nothing was done" in preview and world.heads == before
    assert {p: p.stat().st_mtime_ns for p in world.root.rglob("*") if p.is_file()} == stored
    assert world.ask("--confirm")[0] == 0
    for repo in (world.source_repo, world.facets_repo):
        ((_, gone),) = repo.made
        assert f"{repo.repo_id}: files={len(gone)} bytes={sum(trees[repo.repo_id][p].size for p in gone)}" in preview
    folders = dict(re.findall(r"^  (\S+)  files=(\d+)$", preview, re.M))
    removed = [p for repo in (world.source_repo, world.facets_repo) for _, gone in repo.made for p in gone]
    assert sum(map(int, folders.values())) == len(removed)
    assert all(int(n) == sum(p.startswith(folder) for p in removed) for folder, n in folders.items())


def test_stopped_between_the_two_status_and_run_say_so_and_it_is_finished_by_running_it_again(world: Pair) -> None:
    world.mark(GONE)
    world.source_repo.is_away = True
    code, said = world.ask("--confirm")
    assert code == 2 and "run it again" in said
    left = world.of(GONE)
    assert left and not any(p.startswith("facets/") for p in left), "the facets went first"

    code, said = command(world, "status", "--store", world.url)
    assert code == 1 and f"{UNFINISHED}: {len(left)} public files" in said and f"withdraw {GONE}" in said
    world.lines.clear()
    assert world.run(AT + WEEK) == 1 and any(UNFINISHED in line for line in world.lines)
    assert world.of(GONE), "a run deletes none of them"

    assert world.ask("--confirm")[0] == 0 and world.of(GONE) == set()
    world.lines.clear()
    assert world.run(AT + 2 * WEEK) == 0 and not any(UNFINISHED in line for line in world.lines), world.lines
    code, said = command(world, "status", "--store", world.url)
    assert code == 0 and UNFINISHED not in said


def _front(text: str) -> tuple[dict[str, Any], str]:
    front, _, body = text.removeprefix("---\n").partition("\n---\n")
    return yaml.safe_load(front), body


def test_the_other_sources_still_load_and_verify_reads_the_facets_back(world: Pair, tmp_path: Path) -> None:
    """The first source of the list goes. `datasets` takes its reader from the first table a README names."""
    before, body = _front(world.source_repo.read("README.md").decode())
    manifest = json.loads(world.facets_repo.read("manifest.json"))
    world.mark(GOOD)
    assert world.ask("--confirm", source=GOOD)[0] == 0
    after, still = _front(world.source_repo.read("README.md").decode())
    kept = [c for c in before["configs"] if not c["config_name"].startswith(f"{GOOD}.")]
    assert before["configs"][0] not in kept and after == {**before, "configs": kept} and still == body
    for repo in (world.source_repo, world.facets_repo):
        for config in _front(repo.read("README.md").decode())[0]["configs"]:
            if not config["data_files"].startswith("errata/"):
                assert any(fnmatch(p, config["data_files"]) for p in repo.tree()), config
    listed = json.loads(world.facets_repo.read("manifest.json"))
    files = [f for f in manifest["files"] if f["partition"] != GOOD]
    assert listed == {**manifest, "files": files, "snapshots": {GONE: manifest["snapshots"][GONE]}}
    code, said = command(world, "verify", "--store", world.url)
    assert code == 0 and "every file is as listed" in said, said
    code, said = command(world, "verify", GOOD, "--store", world.url)
    assert code == 0 and said.strip() == f"{GOOD}: withdrawn"

    datasets = pytest.importorskip("datasets")
    for path in world.source_repo.tree():
        world.source_repo.fetch(path, tmp_path / "read")
    read = datasets.load_dataset(str(tmp_path / "read"), kept[0]["config_name"], cache_dir=str(tmp_path / "cache"))
    assert read["train"].num_rows == 6


@pytest.mark.parametrize("when", ["it reads the dataset", "it commits"])
def test_a_run_that_is_sending_does_not_bring_a_source_back(world: Pair, tmp_path: Path, when: str) -> None:
    """The source is marked and withdrawn after `publish` began."""
    (tmp_path / "x").write_text("x")

    def to(repo_id: str) -> Told:
        repo = Told(tmp_path / when / repo_id, repo_id)
        repo.ensure()
        repo.put("x", tmp_path / "x")

        def meanwhile() -> None:
            world.mark(GONE)
            repo.put("y", tmp_path / "x")

        if when == "it commits":
            repo.first = meanwhile
        else:
            repo.asked = meanwhile
        return repo

    source_repo, facets_repo = to("s"), to("f")
    publish(world.url, world.catalog, source_repo, [GOOD, GONE], buffer_bytes=None)
    paths = set(source_repo.tree())
    assert any(f"/{GOOD}/" in p for p in paths) and not any(GONE in p for p in paths)
    world.mark()
    with pytest.raises(ValueError, match="run the sources first"):  # the next run makes the sites without it
        publish_facets(world.root, world.catalog, facets_repo)
    assert not any(f"/{GONE}/" in p for p in facets_repo.tree())


# -- the next run


def _statements(world: Pair, source: str) -> set[str]:
    table = pq.read_table(world.root / facet_path("statement", source, 0), columns=["id"])
    return {str(one) for one in table["id"].to_pylist()}


def _drawn_on(repo: FilePublisher, source: str, ids: set[str]) -> list[str]:
    """The published shared tables with a cell that holds one of these statement ids, or that name `source`."""
    out: list[str] = []
    for path in sorted(p for p in repo.tree() if p.endswith(".parquet") and "/all/" in p):
        name = path.split("/")[1]
        if name != "run" and not name.startswith("catalog_"):
            table = pq.read_table(io.BytesIO(repo.read(path)))
            text = str(table.to_pylist()) + str(table.schema.metadata)
            out += [name] if source in text or any(one in text for one in ids) else []
    return out


@pytest.mark.parametrize("by", [(GONE,), (OTHER,), (GONE, OTHER), (GOOD,), (GONE, GOOD)])
def test_the_next_run_makes_the_shared_tables_without_two_sources(
    by: tuple[str, ...], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Published sites that go hold the run, but for those that only the two had named."""
    world = Pair(tmp_path, monkeypatch, OTHER)
    ids = {name: _statements(world, name) for name in (GONE, OTHER)}
    assert all("site" in _drawn_on(world.facets_repo, name, found) for name, found in ids.items())
    table = pq.read_table(io.BytesIO(world.facets_repo.read(SITES)))
    first = table.to_pylist()[0]
    more = [{**first, "id": f"s{n}", "site_id": f"s{n}", "sources": list(by)} for n in range(table.num_rows)]
    pq.write_table(pa.Table.from_pylist([*table.to_pylist(), *more], schema=table.schema), tmp_path / "sites.parquet")
    world.facets_repo.put(SITES, tmp_path / "sites.parquet")

    world.mark(GONE, OTHER)
    for source in (GONE, OTHER):
        assert world.ask("--confirm", source=source)[0] == 0
    code = world.run(AT + WEEK)
    if GOOD in by:
        assert code == 1 and world.states(GOOD, at=AT + WEEK)["site"].state == "held", world.lines
        return
    assert code == 0, world.lines
    assert world.of(GONE) == world.of(OTHER) == set() and world.of(GOOD)
    assert not any(_drawn_on(world.facets_repo, name, found) for name, found in ids.items())
    assert GONE not in world.source_repo.read("README.md").decode()
    heads = world.heads
    assert world.run(AT + WEEK) == 0 and world.heads == heads


def test_a_run_before_the_withdrawal_leaves_the_files_to_it(world: Pair) -> None:
    ids, own = _statements(world, GONE), world.of(GONE)
    world.mark(GONE)
    assert world.run(AT + WEEK) == 1 and world.of(GONE) == own, world.lines
    assert _drawn_on(world.facets_repo, GONE, ids) == []
    assert world.ask("--confirm")[0] == 0 and world.of(GONE) == set()
    assert world.run(AT + 2 * WEEK) == 0, world.lines


def test_the_last_source_with_a_mapping_goes_too(world: Pair) -> None:
    ids = {name: _statements(world, name) for name in (GOOD, GONE)}
    world.mark(GOOD, GONE)
    for source in (GONE, GOOD):
        assert world.ask("--confirm", source=source)[0] == 0
    assert world.run(AT + WEEK) == 0, world.lines
    assert pq.read_table(io.BytesIO(world.facets_repo.read(SITES))).num_rows == 0
    assert not any(_drawn_on(world.facets_repo, name, found) for name, found in ids.items())
    assert world.of(GOOD) == world.of(GONE) == set()
    assert GOOD not in world.source_repo.read("README.md").decode()


def test_sites_that_others_name_keep_a_redirect_when_the_source_that_gave_their_ids_goes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = Pair(tmp_path, monkeypatch, OTHER)
    sites = pq.read_table(io.BytesIO(world.facets_repo.read(SITES))).to_pylist()
    assert all(s["anchor_uid"].startswith(f"{GOOD}:") and len(s["sources"]) == 3 for s in sites)
    world.mark(GOOD)
    assert world.ask("--confirm", source=GOOD)[0] == 0
    assert world.run(AT + WEEK) == 0, world.lines
    now = pq.read_table(io.BytesIO(world.facets_repo.read(SITES))).to_pylist()
    assert len(now) == len(sites) and all(set(s["sources"]) == {GONE, OTHER} for s in now)
    aliases = pq.read_table(io.BytesIO(world.facets_repo.read(facet_path("site_alias", "all", 0)))).to_pylist()
    to = {a["id"]: a["site_id"] for a in aliases if a["alias_kind"] == "retired"}
    assert to.keys() == {s["id"] for s in sites} and set(to.values()) == {s["id"] for s in now}
    names = {s["id"]: s["name"] for s in now}
    assert all(names[to[s["id"]]] == s["name"] for s in sites), "each leads to the same site"
