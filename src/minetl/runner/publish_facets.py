"""The facets stage of publishing: the local store's facets to the public facets dataset, in one commit (NAMING.md
section 2).

The commit is the version. It holds the facet files that changed (the `catalog_*` tables among them),
`manifest.json` that lists every facet file with its hash, the cards, `docs.json` and their schemas. A reader never sees
half of one, and the commit is refused when the dataset moved meanwhile. Nothing is sent when none of them changed.

It refuses, and sends nothing, when a source the rows came from may not be redistributed, when `site` was not built
from exactly the statements beside it, or when more than `MAX_GONE` of the published sites would lose their id with no
alias to say where they went.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import subprocess
import tempfile
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import jsonschema
import pyarrow.parquet as pq

from minetl.contracts import (
    docs_path,
    facet_card_path,
    facet_partition,
    facet_path,
    facet_prefix,
    source_card_path,
    tables_prefix,
)
from minetl.contracts.columns import NOT_STATED_LICENCE
from minetl.contracts.metadata import META_CONTENT, META_SNAPSHOT, META_SOURCES
from minetl.contracts.paths import ALL, CARDS, FACETS, MANIFEST, SCHEMAS
from minetl.contracts.records import SCHEMA_FOLDER, RunRow
from minetl.core.remote import RemoteFile, same_content
from minetl.core.sourceinfo import SourceInfo
from minetl.landing.raw import StoreRaw
from minetl.producers.site import SITE
from minetl.producers.spec import Output
from minetl.producers.statement import STATEMENT
from minetl.runner import derived, docs_json, facet_card
from minetl.runner.catalog_tables import CatalogueError, catalog_bytes, catalog_tables
from minetl.runner.catalogue import Catalogue, is_withdrawn, licence_id
from minetl.runner.holds import hold_reason
from minetl.runner.publish import README
from minetl.runner.runlog import history
from minetl.runner.status import State, states
from minetl.sources.catalogue import load_source_infos
from minetl.store.files import FsFiles
from minetl.store.ports import Publisher, Stale

FACETS_REPO = "drksci/minetl-facets"
MAX_GONE = 0.01  # of the published site ids; more is a source that failed quietly, not publishers' withdrawals
PARQUET = "application/vnd.apache.parquet"
MANIFEST_SCHEMA = SCHEMA_FOLDER / "manifest.json"


class RefusedError(ValueError):
    """What is in the store must not be published; the message says why."""


class GoneError(RefusedError):
    """More published site ids would go than `MAX_GONE`: held until a person accepts it (`run --accept site`)."""


@dataclass
class FacetReport:
    commit: str | None = None  # None: nothing was sent
    uploaded: int = 0
    byte_count: int = 0
    rows: dict[str, int] = field(default_factory=dict[str, int])
    gone: int = 0  # published site ids the new list has neither as a site nor as an alias


def file_sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _footer(path: Path) -> tuple[dict[str, str], int]:
    footer: Any = cast("Any", pq).read_metadata(path)
    raw = cast("dict[bytes, bytes]", footer.metadata or {})
    return {k.decode(): v.decode() for k, v in raw.items() if k != b"ARROW:schema"}, int(footer.num_rows)


def _partitions(root: Path, output: Output) -> dict[str, Path]:
    prefix = facet_prefix(output.name)
    found = sorted((root / prefix).glob("*/*.parquet"))
    return {facet_partition(p.relative_to(root).as_posix()): p for p in found}


def _ids(path: Path) -> set[str]:
    return set(cast("list[str]", cast("Any", pq).read_table(path, columns=["id"])["id"].to_pylist()))


def site_sources(path: Path) -> dict[str, list[str]]:
    """The sources that name each site, by its id."""
    table = cast("Any", pq).read_table(path, columns=["id", "sources"])
    return dict(zip(table["id"].to_pylist(), table["sources"].to_pylist(), strict=True))


def facets_of(source: str, tree: Mapping[str, RemoteFile]) -> dict[str, RemoteFile]:
    """The files of the facets dataset that hold this source's rows alone, and the cards of facets with no others."""
    facets = {p for p in tree if p.startswith(FACETS)}
    own = {p for p in facets if facet_partition(p) == source}
    left = {p.split("/")[1] for p in facets - own}
    cards = {facet_card_path(name) for name in {p.split("/")[1] for p in own} - left}
    return {p: tree[p] for p in sorted(own | (cards & tree.keys()))}


def _licences(path: Path) -> set[str]:
    """The licences the rows of a file carry."""
    found = cast(
        "list[str | None]", cast("Any", pq).read_table(path, columns=["licence"])["licence"].unique().to_pylist()
    )
    return {one for value in found if value for one in value.split(" AND ")} or {NOT_STATED_LICENCE}


def _snapshots(root: Path, sources: list[str]) -> dict[str, str]:
    """The snapshot each source's tables were decoded from; a source whose tables came another way has none."""
    out: dict[str, str] = {}
    for source in sources:
        for path in sorted((root / tables_prefix(source)).rglob("*.parquet")):
            if found := _footer(path)[0].get(META_SNAPSHOT):
                out[source] = max(found, out.get(source, ""))
    return out


def _code() -> str:
    """The commit this code is at, with `+` when the checkout has changes of its own."""
    here = Path(__file__).parent

    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=here, capture_output=True, text=True, check=True).stdout.strip()

    return git("rev-parse", "HEAD") + ("+" if git("status", "--porcelain", "--untracked-files=no") else "")


def _catalog_hash(catalog: Path) -> str:
    """The parts of the catalogue a facet depends on: source entries, mappings, crosswalks and the ontology."""
    lines = [
        f"{p.relative_to(catalog).as_posix()}={file_sha256(p)}\n"
        for folder in ("sources", "mappings", "crosswalks", "ontology", "minetl/rebuild")
        for p in sorted((catalog / folder).rglob("*"))
        if p.is_file()
    ]
    return hashlib.sha256("".join(lines).encode()).hexdigest()


def _states(
    root: Path, catalog: Path, sources: Sequence[str], published: Collection[str] | None, attempts: Sequence[RunRow]
) -> dict[str, State]:
    """What `status` says of each source as of the newest attempt on any, not of the clock: so that time alone, with
    nothing asked, changes no published byte."""
    newest = max((datetime.fromisoformat(r.ended_at) for r in attempts), default=datetime.min.replace(tzinfo=UTC))
    store = FsFiles(root.resolve().as_uri())
    found = asyncio.run(states(store, StoreRaw(store), catalog, sources, published, newest))
    return {s.source: s for s in found}


def publish_facets(
    root: Path,
    catalog: Path,
    repo: Publisher,
    *,
    infos: dict[str, SourceInfo] | None = None,
    accept_gone: bool = False,
    held: frozenset[str] = frozenset(),
    log: Callable[[str], None] = lambda _: None,
    published: Collection[str] | None = None,
    leaving: str | None = None,
    message: str | None = None,
) -> FacetReport:
    """`published` is the paths the source dataset holds, for the states the catalogue says; None: not asked.
    `held` sources have statements from an earlier snapshot than their tables, so the manifest names none. `infos`
    is the catalogue's, when the caller has loaded it. `leaving` is a source that is taken down: its sites may go
    however many they are, and nothing else may. `message` is the commit's, where the count of its files is not what
    there is to say.

    A dataset that moved meanwhile is read again and re-planned once."""
    infos = load_source_infos(catalog) if infos is None else infos
    try:
        return _publish_once(
            root,
            catalog,
            repo,
            infos,
            accept_gone=accept_gone,
            held=held,
            log=log,
            published=published,
            leaving=leaving,
            message=message,
        )
    except Stale:
        return _publish_once(
            root,
            catalog,
            repo,
            infos,
            accept_gone=accept_gone,
            held=held,
            log=log,
            published=published,
            leaving=leaving,
            message=message,
        )


def _publish_once(
    root: Path,
    catalog: Path,
    repo: Publisher,
    infos: dict[str, SourceInfo],
    *,
    accept_gone: bool,
    held: frozenset[str],
    log: Callable[[str], None],
    published: Collection[str] | None,
    leaving: str | None,
    message: str | None,
) -> FacetReport:
    catalogue = Catalogue(catalog)

    def goes(partition: str) -> bool:
        """What the store has of a source that is withdrawn stays there; the sites are checked to be made without it."""
        return not is_withdrawn(catalogue.raw_entry(partition))

    statements = {s: p for s, p in _partitions(root, STATEMENT.output("statement")).items() if goes(s)}
    declared = [o for entry in derived.REGISTRY for o in entry.spec.outputs]
    # a declared producer's facet may have several parts a partition, or none yet when it has not been built
    built = {
        p.relative_to(root).as_posix(): p
        for o in declared
        for p in sorted((root / facet_prefix(o.name)).rglob("*.parquet"))
        if goes(facet_partition(p.relative_to(root).as_posix()))
    }
    sources = sorted({*statements, *(facet_partition(p) for p in built)} - {ALL})  # whose rows are in this commit
    if barred := {s: why for s in sources if (why := hold_reason(infos.get(s)))}:
        raise RefusedError(f"not redistributable: {'; '.join(f'{s}: {why}' for s, why in sorted(barred.items()))}")
    files: dict[str, Path] = {p.relative_to(root).as_posix(): p for p in statements.values()} | built
    inputs = {s: _footer(p)[0].get(META_CONTENT) for s, p in statements.items()}
    for output in SITE.outputs:
        path = root / facet_path(output.name, ALL, 0)
        if not path.is_file():
            raise RefusedError(f"{output.name} is not in the store")
        if json.loads(_footer(path)[0].get(META_SOURCES, "{}")) != inputs:
            raise RefusedError(f"{output.name} was not built from the statements in the store; run the sources first")
        files[path.relative_to(root).as_posix()] = path

    report = FacetReport()
    repo.ensure()
    head = repo.head()
    tree: Mapping[str, RemoteFile] = repo.tree() if head else {}
    with tempfile.TemporaryDirectory(prefix="minetl-facets-") as tmp:
        folder = Path(tmp)

        def written(path: str, data: bytes) -> Path:
            (folder / path).parent.mkdir(parents=True, exist_ok=True)
            (folder / path).write_bytes(data)
            return folder / path

        specs = (STATEMENT, SITE, *(entry.spec for entry in derived.REGISTRY))
        producers = {o.name: spec for spec in specs for o in spec.outputs}
        attempts = history(root)
        found = _states(root, catalog, sorted(infos), published, attempts)
        listing = facet_path("catalog_source", ALL, 0)
        # whether every facet of the commit is what the dataset holds
        is_quiet = all(p in tree and tree[p].lfs_sha256 == file_sha256(path) for p, path in files.items())
        before_rows: dict[str, dict[str, Any]] = {}
        if is_quiet and listing in tree:
            table = cast("Any", pq).read_table(repo.fetch(listing, folder / "published"))
            before_rows = {str(r["id"]): r for r in table.to_pylist()}
        try:
            tables = catalog_tables(
                catalog, producers, files, infos, states=found, history=attempts, published=before_rows
            )
        except CatalogueError as exc:
            raise RefusedError(str(exc)) from None
        for name, table in tables.items():
            path = facet_path(name, ALL, 0)
            files[path] = written(path, catalog_bytes(table))
        texts = {README: facet_card.render_readme(repo.repo_id, tables)}
        for source in sorted(infos):
            texts[source_card_path(source)] = facet_card.render_source_card(
                repo.repo_id, tables, source, has_source_card=source_card_path(source) in (published or ())
            )
        for facet in sorted({path.split("/")[1] for path in files} - set(tables)):
            texts[facet_card_path(facet)] = facet_card.render_facet_card(repo.repo_id, tables, facet)
        for name, table in tables.items():
            texts[facet_card_path(name)] = facet_card.render_catalog_card(repo.repo_id, name, table)
        texts |= docs_json.documents(repo.repo_id, tables)
        small = {name: written(name, text.encode()) for name, text in texts.items()}

        hashes = {p: file_sha256(path) for p, path in files.items()}
        changed = [p for p in files if p not in tree or tree[p].lfs_sha256 != hashes[p]]
        rewritten = [p for p, path in small.items() if not same_content(tree.get(p), path.read_bytes())]
        stale = [p for p in tree if p.startswith((FACETS, CARDS, SCHEMAS)) and p not in files and p not in small]

        if leaving is not None and (others := sorted(set(stale) - set(facets_of(leaving, tree)))):
            raise RefusedError(f"files that are not {leaving}'s would go too, such as {others[0]}: run first")

        site = SITE.output("site")
        site_path = facet_path(site.name, ALL, 0)
        if head and site_path in tree and site_path in changed:
            before = site_sources(repo.fetch(site_path, folder / "before"))
            alias = SITE.output("site_alias")
            gone = before.keys() - _ids(files[site_path]) - _ids(files[facet_path(alias.name, ALL, 0)])
            report.gone = len(gone)
            if leaving is not None:
                if others := sum(leaving not in before[one] for one in gone):
                    raise RefusedError(f"{others} site{'s' * (others > 1)} that {leaving} does not name would go too")
            elif report.gone > MAX_GONE * len(before) and not accept_gone:
                raise GoneError(f"{report.gone} of {len(before)} published site ids would be gone with no alias")

        entries: list[dict[str, Any]] = []
        for path in sorted(files):
            _, rows = _footer(files[path])
            partition, facet = facet_partition(path), path.split("/")[1]
            if partition != ALL:
                licences = {licence_id(infos[partition].licence)}
            elif facet in {o.name for o in declared}:  # a join of its own: its rows say which licences they draw on
                licences = _licences(files[path])
            else:
                licences = {licence_id(infos[s].licence) for s in statements}
            report.rows[facet] = report.rows.get(facet, 0) + rows
            entries.append(
                {
                    "path": path,
                    "media_type": PARQUET,
                    "sha256": hashes[path],
                    "byte_count": files[path].stat().st_size,
                    "row_count": rows,
                    "partition": partition,
                    "licence": " AND ".join(sorted(licences)),
                    "bbox": None,
                }
            )
        log(f"changed={len(changed)} removed={len(stale)} rows={report.rows} ids_gone={report.gone}")
        if not changed and not rewritten and not stale:
            return report

        report.uploaded, report.byte_count = len(changed), sum(files[p].stat().st_size for p in changed)
        manifest = {
            "code": _code(),
            "catalog_hash": _catalog_hash(catalog),
            "snapshots": _snapshots(root, [s for s in sources if s not in held]),
            "files": entries,
        }
        jsonschema.validate(manifest, json.loads(MANIFEST_SCHEMA.read_text()))
        record = written(MANIFEST, (json.dumps(manifest, indent=1, sort_keys=True) + "\n").encode())
        report.commit = repo.commit(
            add={**{p: files[p] for p in changed}, **{p: small[p] for p in rewritten}, MANIFEST: record},
            delete=stale,
            message=message or f"facets: {len(changed)} files",
            parent=head,
        )
    return report


def _verify_docs(repo: Publisher, head: str, facets: set[str]) -> None:
    try:
        found = docs_json.check(repo.read(docs_path()))
    except FileNotFoundError:
        raise RefusedError(f"{repo.repo_id} has no {docs_path()} at {head}: the next publish writes it") from None
    except (ValueError, jsonschema.ValidationError):
        raise RefusedError(f"{docs_path()} at {head} is not what its schema says") from None
    if unnamed := facets - {f["name"] for f in found["facets"]}:
        raise RefusedError(f"{docs_path()} at {head} does not name {', '.join(sorted(unnamed))}")


def verify_facets(repo: Publisher) -> tuple[str, dict[str, int]]:
    """Read the dataset back as any reader would (`repo` is anonymous): every file its manifest lists is fetched, and
    its bytes and rows are what the manifest says; `docs.json` fits its schema and names every facet the manifest
    does. Returns the commit and its rows by facet."""
    head = repo.head()
    try:
        record = repo.read(MANIFEST) if head else None
    except FileNotFoundError:
        record = None
    if head is None or record is None:
        raise RefusedError(f"{repo.repo_id} has no manifest")
    _verify_docs(repo, head, {str(e["path"]).split("/")[1] for e in json.loads(record)["files"]})
    rows: dict[str, int] = {}
    for entry in json.loads(record)["files"]:
        path = str(entry["path"])
        with tempfile.TemporaryDirectory(prefix="minetl-facets-") as tmp:
            got = repo.fetch(path, Path(tmp))
            if file_sha256(got) != entry["sha256"] or _footer(got)[1] != entry["row_count"]:
                raise RefusedError(f"{path} is not what the manifest at {head} lists")
        facet = path.split("/")[1]
        rows[facet] = rows.get(facet, 0) + int(entry["row_count"])
    return head, rows
