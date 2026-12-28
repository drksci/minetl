"""`withdraw`: delete the files of one source from both public datasets, for a publisher who objects or a licence that
requires it.

It reads the two datasets and the catalogue, never the local store, and writes no file: what goes is what the datasets
hold under the source's own paths, in one commit to each. So it cannot put old rows over new ones, and running it
again finishes what a stop left. The tables made from several sources are the next `run`'s, which makes them without
a source that is marked.

Earlier commits on the Hub still hold all of it. Removing them is a step of its own, which the owner approves.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, cast

from minetl.contracts import raw_prefix, snapshot_prefix, source_card_path, tables_prefix
from minetl.contracts.paths import FACETS
from minetl.contracts.states import NotFilled
from minetl.core.remote import RemoteFile
from minetl.runner.catalogue import Catalogue, is_withdrawn
from minetl.store.ports import Publisher, Stale

TRIES = 5  # against other writers of the same dataset
SHARED = (
    "The tables made from several sources, the lists and the cards of the facets still hold what it said until the "
    "next `run` has made them without it."
)
STILL_THERE = (
    "Earlier commits of the datasets still hold all of it, for anyone who names one. Removing that history is a step "
    "of its own, which only the owner approves."
)


class NotMarkedError(ValueError):
    """The next run would publish the source again."""


def files_of(source: str, paths: Iterable[str]) -> list[str]:
    """Those of the paths that are of this source and no other: its files in the source dataset, and its partitions
    in the facets dataset, whose card of it is the catalogue's and stays."""
    folders = (raw_prefix(source), tables_prefix(source), snapshot_prefix(source))
    return [
        p
        for p in paths
        if p.startswith(folders)
        or p == source_card_path(source)
        or (p.startswith(FACETS) and p.split("/")[2:3] == [source])
    ]


def facet_files(paths: Iterable[str]) -> set[str]:
    return {p for p in paths if p.startswith(FACETS)}


def marked(catalog: Path, source: str) -> list[str]:
    """The source and those whose files it lists, which go together. Raises `NotMarkedError`."""
    catalogue = Catalogue(catalog)

    def lists(entry: Mapping[str, Any]) -> bool:
        options: Any = entry.get("options")
        return isinstance(options, dict) and cast("dict[str, Any]", options).get("from") == source

    found = [source, *sorted(s for s, entry in catalogue.entries.items() if s != source and lists(entry))]
    for one in found:
        if not is_withdrawn(catalogue.raw_entry(one)):
            what = f"{one}, whose files {source} lists," if one != source else one
            raise NotMarkedError(
                f"the next run would publish {what} again: first set `redistribute: no` and "
                f"`not_filled: {NotFilled.TERMS}` in catalog/sources/{one.split('_', 1)[0]}.yaml"
            )
    return found


def _found(repo: Publisher, sources: Sequence[str], *, is_facets: bool) -> tuple[str | None, dict[str, RemoteFile]]:
    """The newest commit, and the files of the sources in it."""
    head = repo.head()
    tree: Mapping[str, RemoteFile] = repo.tree() if head else {}
    paths: Collection[str] = facet_files(tree) if is_facets else tree
    return head, {p: tree[p] for source in sources for p in files_of(source, paths)}


def _lines(repo: Publisher, files: Mapping[str, RemoteFile], sources: Sequence[str]) -> list[str]:
    """What the files are, as counts and the folders they are in."""

    def folder(path: str) -> str:
        inside = next((f"/{s}/" for s in sources if f"/{s}/" in path), None)
        return path[: path.index(inside)] + inside if inside else path

    out = [f"{repo.repo_id}: files={len(files)} bytes={sum(f.size for f in files.values())}"]
    return out + [f"  {name}  files={n}" for name, n in sorted(Counter(map(folder, files)).items())]


def _take(repo: Publisher, sources: Sequence[str], message: str | None, *, is_facets: bool) -> dict[str, RemoteFile]:
    """Delete the sources' files in one commit and return them; without a message, only return them. What another
    writer commits meanwhile is read before it is tried again."""
    for left in reversed(range(TRIES)):
        head, files = _found(repo, sources, is_facets=is_facets)
        if not files or message is None:
            return files
        try:
            repo.commit(parent=head, add={}, delete=sorted(files), message=message)
            return files
        except Stale:
            if not left:
                raise
    raise AssertionError("unreachable")


def withdraw(
    source_repo: Publisher,
    facets_repo: Publisher,
    sources: Sequence[str],
    reason: str,
    *,
    is_confirmed: bool,
    log: Callable[[str], None] = lambda _: None,
) -> bool:
    """Take these sources down, or only say what would go. Whether nothing of them is left to take."""
    message = f"withdraw {', '.join(sources)}: {' '.join(reason.split())}" if is_confirmed else None
    repos = ((facets_repo, True), (source_repo, False))  # the facets first: they name the source's files
    count = 0
    for repo, is_facets in repos:
        files = _take(repo, sources, message, is_facets=is_facets)
        count += len(files)
        for line in _lines(repo, files, sources) if files else ():
            log(line)
        if files and is_confirmed:
            log(f"{repo.repo_id}: these are removed")
    if not count:
        log("nothing of it is public: no commit was made")
        return True
    left = 0
    if is_confirmed:
        for repo, is_facets in repos:
            found = _found(repo, sources, is_facets=is_facets)[1]
            left += len(found)
            log(f"{repo.repo_id}: read again, {len(found)} of its files are left")
    log(SHARED)
    log(STILL_THERE)
    return not left
