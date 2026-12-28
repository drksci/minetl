"""`withdraw`: take everything of one source out of both public datasets, for a publisher who objects or a licence that
requires it.

The shared tables go first, made again without the source and sent in one commit; then the source's raw files, tables,
snapshots and card, in one commit with the dataset's card. So no record names a file that is gone, whenever it stops,
and running it again does what is left. What this machine stores of the source stays.

Earlier commits on the Hub still hold all of it. Removing them is a step of its own, which the owner approves.
"""

from __future__ import annotations

import asyncio
import tempfile
from collections import Counter
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from minetl.contracts import (
    facet_partition,
    facet_path,
    facet_prefix,
    raw_prefix,
    snapshot_prefix,
    source_card_path,
    tables_prefix,
)
from minetl.contracts.paths import ALL, FACETS, SNAPSHOTS
from minetl.contracts.states import BuildStage, NotFilled
from minetl.core.remote import RemoteFile
from minetl.landing.raw import FETCH, StoreRaw
from minetl.producers.site import SITE
from minetl.runner import card, derived
from minetl.runner.catalogue import Catalogue, is_withdrawn
from minetl.runner.derived.history import RUN
from minetl.runner.holds import column_held
from minetl.runner.publish import README, Buffer, card_rows, on_demand_sources
from minetl.runner.publish_facets import RefusedError, facets_of, file_sha256, publish_facets, site_sources
from minetl.runner.run import run
from minetl.sources.catalogue import load_source_infos
from minetl.store.files import FsFiles
from minetl.store.ports import Publisher, Stale

STILL_THERE = (
    "Earlier commits of the datasets still hold all of it, for anyone who names one. Removing that history is a step "
    "of its own, which only the owner approves."
)


def refusal(catalog: Path, source: str) -> str | None:
    """Why the source may not be taken down yet, or None: the next run would publish it again."""
    catalogue = Catalogue(catalog)
    entry = catalogue.raw_entry(source)
    if not entry:
        return "not in the catalogue: its entry has to stay, to say why nothing of it is read"
    if not is_withdrawn(entry):
        return (
            f"the next run would publish it again: first set `redistribute: no` and `not_filled: {NotFilled.TERMS}` in "
            f"catalog/sources/{source.split('_', 1)[0]}.yaml"
        )
    for other in load_source_infos(catalog):
        body = catalogue.raw_entry(other)
        options: Mapping[str, Any] = body.get("options") or {}
        if options.get("from") == source and not is_withdrawn(body):
            return f"{other} is a set of files that it lists: withdraw that first"
    return None


def files_of(source: str, tree: Mapping[str, RemoteFile]) -> dict[str, RemoteFile]:
    """The files of the source dataset that are this source's."""
    prefixes = (raw_prefix(source), tables_prefix(source), snapshot_prefix(source))
    return {p: f for p, f in tree.items() if p.startswith(prefixes) or p == source_card_path(source)}


def not_level(root: Path, source: str, source_repo: Publisher, facets_repo: Publisher) -> str | None:
    """How this store differs from the datasets in what is not the source's, or None. What is sent is made from the
    store, so from an older one, or one that lacks a source, more would go than the source."""
    tree = _tree(source_repo)
    mine = files_of(source, tree)
    lacking = [p for p in tree if p.startswith(SNAPSHOTS) and p not in mine and not (root / p).is_file()]
    differ = [
        p
        for p, f in _tree(facets_repo).items()
        if p.startswith(FACETS)
        and facet_partition(p) not in (ALL, source)
        and not ((root / p).is_file() and file_sha256(root / p) == f.lfs_sha256)
    ]
    if found := sorted(lacking) + sorted(differ):
        return (
            f"the store here is not level with the datasets: {len(found)} files of other sources are missing or "
            f"differ, such as {found[0]}. Do a `run` on the store they are published from first"
        )
    return None


def _tree(repo: Publisher) -> Mapping[str, RemoteFile]:
    return repo.tree() if repo.head() else {}


def preview(url: str, source_repo: Publisher, facets_repo: Publisher, source: str) -> list[str]:
    """What would go, as counts and the folders it is in. Nothing is written."""
    root = Buffer(url).root
    found, facets = files_of(source, _tree(source_repo)), facets_of(source, _tree(facets_repo))
    out: list[str] = []
    site = facet_path(SITE.output("site").name, ALL, 0)
    for repo, files in ((source_repo, found), (facets_repo, facets)):
        size = sum(f.size for f in files.values())
        out.append(f"{repo.repo_id}: files={len(files)} bytes={size}")
        inside = f"/{source}/"  # a card is said by its own path
        folders = Counter(p[: p.index(inside)] + inside if inside in p else p for p in files)
        out += [f"  {folder}  files={count}" for folder, count in sorted(folders.items())]
    if site in _tree(facets_repo):
        with tempfile.TemporaryDirectory(prefix="minetl-withdraw-") as tmp:
            named = site_sources(facets_repo.fetch(site, Path(tmp))).values()
        alone = sum(set(sources) == {source} for sources in named)
        out.append(f"{facets_repo.repo_id}: {alone} of {len(named)} sites are named by no other source and go")
    out.append(f"{facets_repo.repo_id}: the tables made from several sources are made again without it")
    if lacking := sum(p.startswith(raw_prefix(source)) and not (root / p).is_file() for p in found):
        out.append(f"{lacking} of its raw files are no longer stored here: the public copy is the only one")
    return [*out, STILL_THERE]


def _remake(url: str, work: Path, catalog: Path, log: Callable[[str], None]) -> None:
    """Make the tables of several sources again in the store, without what is withdrawn. None may be left as it was."""
    store = FsFiles(url)
    report = asyncio.run(
        run(store, StoreRaw(store, work / FETCH), work, catalog, [], stages=(BuildStage.DERIVED,), log=log)
    )
    if report.failure is not None:
        why = ", ".join(report.failed) or type(report.failure).__name__
        raise RefusedError(f"the shared tables could not be made without it ({why}); nothing was taken down")
    made = {stage.name for stage in report.stages}
    root = Buffer(url).root
    for entry in derived.REGISTRY:
        if entry.spec.id in made or entry.spec.id == RUN.id:  # the run history has no row of a publisher's
            continue
        for output in entry.spec.outputs:
            if (root / facet_path(output.name, ALL, 0)).is_file():
                raise RefusedError(
                    f"{output.name} can no longer be made and is still in the store: remove "
                    f"{facet_prefix(output.name)} there first; nothing was taken down"
                )


def _once(
    url: str,
    work: Path,
    catalog: Path,
    source_repo: Publisher,
    facets_repo: Publisher,
    source: str,
    message: str,
    log: Callable[[str], None],
) -> None:
    store, buffer, infos = FsFiles(url), Buffer(url), load_source_infos(catalog)
    head, tree = source_repo.head(), _tree(source_repo)
    gone = files_of(source, tree)
    rest = {p: f for p, f in tree.items() if p not in gone}
    if why := not_level(buffer.root, source, source_repo, facets_repo):
        raise RefusedError(f"{why}; nothing was taken down")
    rows = card_rows(buffer, catalog, infos, on_demand_sources(catalog, infos), source_repo, rest)
    if facets_repo.head():
        _remake(url, work, catalog, log)
        held = asyncio.run(column_held(store, Catalogue(catalog), buffer.sources()))
        sent = publish_facets(
            buffer.root,
            catalog,
            facets_repo,
            infos=infos,
            held=held,
            log=log,
            published=set(rest),
            leaving=source,
            message=message,
        )
        log(f"{facets_repo.repo_id}: " + (f"commit {sent.commit}" if sent.commit else "nothing of it was left"))
    if not gone:
        log(f"{source_repo.repo_id}: nothing of it was left")
        return
    with tempfile.TemporaryDirectory(prefix="minetl-withdraw-") as tmp:
        readme = Path(tmp) / README
        readme.write_text(card.render(source_repo.repo_id, rows, list(rest)))
        commit = source_repo.commit(parent=head, add={README: readme}, delete=sorted(gone), message=message)
    log(f"{source_repo.repo_id}: commit {commit} removed files={len(gone)}")


def withdraw(
    url: str,
    work: Path,
    catalog: Path,
    source_repo: Publisher,
    facets_repo: Publisher,
    source: str,
    reason: str,
    *,
    log: Callable[[str], None] = lambda _: None,
) -> None:
    """Take the source down. The caller holds the store (`fill.only_run`). Raises `RefusedError`, with nothing taken
    down, when it may not be or the shared tables cannot be made without it."""
    if why := refusal(catalog, source):
        raise RefusedError(why)
    if not (said := " ".join(reason.split())):
        raise RefusedError("a reason is needed: it is the commit message")
    message = f"withdraw {source}: {said}"
    try:
        _once(url, work, catalog, source_repo, facets_repo, source, message, log)
    except Stale:  # another writer: read both again, once
        _once(url, work, catalog, source_repo, facets_repo, source, message, log)
