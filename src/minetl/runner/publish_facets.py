"""`publish-facets`: the facets in the local store to the public facets dataset, as one edition (NAMING.md section 2).

An edition is one commit: the facet files that changed, `editions/<edition>.json` that lists every file of it,
`current.json` that names it, and the card. A reader never sees half of one, and the commit is refused when the
dataset moved meanwhile. Nothing is sent when no facet file changed.

It refuses, and sends nothing, when a source the rows came from may not be redistributed, when `site` was not built
from exactly the statements beside it, or when more than `MAX_GONE` of the published sites would lose their id with no
alias to say where they went.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pyarrow.parquet as pq

from minetl.contracts import edition_path, facet_partition, facet_path, facet_prefix, tables_prefix
from minetl.contracts.paths import CURRENT, EDITIONS, FACETS
from minetl.core.remote import RemoteFile
from minetl.engine.app import META_CONTENT
from minetl.producers.site import SITE
from minetl.producers.spec import Output
from minetl.producers.statement import STATEMENT
from minetl.runner import facet_card
from minetl.runner.publish import README, hold_reason
from minetl.runner.run import ALL, META_SNAPSHOT, META_SOURCES
from minetl.services.hf import HfRepo
from minetl.sources.catalogue import load_source_infos

FACETS_REPO = "drksci/minetl-facets"
MAX_GONE = 0.01  # of the published site ids; more is a source that failed quietly, not publishers' withdrawals
PARQUET = "application/vnd.apache.parquet"


class RefusedError(ValueError):
    """What is in the store must not be published; the message says why."""


@dataclass
class FacetReport:
    edition: str | None = None  # None: nothing changed
    uploaded: int = 0
    byte_count: int = 0
    rows: dict[str, int] = field(default_factory=dict[str, int])
    gone: int = 0  # published site ids the new list has neither as a site nor as an alias


def _sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _footer(path: Path) -> tuple[dict[str, str], int]:
    footer: Any = cast("Any", pq).read_metadata(path)
    raw = cast("dict[bytes, bytes]", footer.metadata or {})
    return {k.decode(): v.decode() for k, v in raw.items() if k != b"ARROW:schema"}, int(footer.num_rows)


def _partitions(root: Path, output: Output) -> dict[str, Path]:
    prefix = facet_prefix(output.name, output.version)
    found = sorted((root / prefix).glob("*/*.parquet"))
    return {facet_partition(p.relative_to(root).as_posix()): p for p in found}


def _ids(path: Path) -> set[str]:
    return set(cast("list[str]", cast("Any", pq).read_table(path, columns=["id"])["id"].to_pylist()))


def _snapshots(root: Path, sources: list[str]) -> dict[str, str]:
    """The snapshot each source's tables were decoded from; a source whose tables came another way has none."""
    out: dict[str, str] = {}
    for source in sources:
        for path in sorted((root / tables_prefix(source)).rglob("*.parquet")):
            if found := _footer(path)[0].get(META_SNAPSHOT):
                out[source] = max(found, out.get(source, ""))
    return out


def _next_edition(tree: dict[str, RemoteFile], now: datetime) -> str:
    day = now.astimezone(UTC).strftime("%Y-%m-%d")
    names = [Path(p).name.removesuffix(".json") for p in tree if p.startswith(f"{EDITIONS}{day}.")]
    return f"{day}.{max((int(n.rsplit('.', 1)[1]) for n in names), default=0) + 1}"


def _code() -> str:
    """The commit this code is at, with `+` when the checkout has changes of its own."""
    here = Path(__file__).parent

    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=here, capture_output=True, text=True, check=True).stdout.strip()

    return git("rev-parse", "HEAD") + ("+" if git("status", "--porcelain", "--untracked-files=no") else "")


def _catalog_hash(catalog: Path) -> str:
    """The parts of the catalogue a facet depends on: source entries, mappings, crosswalks and the ontology."""
    lines = [
        f"{p.relative_to(catalog).as_posix()}={_sha256(p)}\n"
        for folder in ("sources", "mappings", "crosswalks", "ontology")
        for p in sorted((catalog / folder).rglob("*"))
        if p.is_file()
    ]
    return hashlib.sha256("".join(lines).encode()).hexdigest()


def publish_facets(
    root: Path,
    catalog: Path,
    repo: HfRepo,
    *,
    dry_run: bool = False,
    accept_gone: bool = False,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    log: Callable[[str], None] = lambda _: None,
) -> FacetReport:
    infos = load_source_infos(catalog)
    statements = _partitions(root, STATEMENT.output("statement"))
    if held := {s: why for s in statements if (why := hold_reason(infos.get(s)))}:
        raise RefusedError(f"not redistributable: {'; '.join(f'{s}: {why}' for s, why in sorted(held.items()))}")
    files: dict[str, Path] = {p.relative_to(root).as_posix(): p for p in statements.values()}
    inputs = {s: _footer(p)[0].get(META_CONTENT) for s, p in statements.items()}
    for output in SITE.outputs:
        path = root / facet_path(output.name, output.version, ALL, 0)
        if not path.is_file():
            raise RefusedError(f"{output.name} is not in the store")
        if json.loads(_footer(path)[0].get(META_SOURCES, "{}")) != inputs:
            raise RefusedError(f"{output.name} was not built from the statements in the store; run the sources first")
        files[path.relative_to(root).as_posix()] = path

    report = FacetReport()
    if not dry_run:
        repo.ensure()
    head = repo.head() if not dry_run or repo.exists() else None
    tree = repo.tree(head) if head else {}
    hashes = {p: _sha256(path) for p, path in files.items()}
    changed = [p for p in files if p not in tree or tree[p].lfs_sha256 != hashes[p]]
    stale = [p for p in tree if p.startswith(FACETS) and p not in files]

    site = SITE.output("site")
    site_path = facet_path(site.name, site.version, ALL, 0)
    if head and site_path in tree and site_path in changed:
        with tempfile.TemporaryDirectory(prefix="minetl-facets-") as tmp:
            before = _ids(repo.fetch(site_path, head, Path(tmp)))
        alias = SITE.output("site_alias")
        report.gone = len(before - _ids(files[site_path]) - _ids(files[facet_path(alias.name, alias.version, ALL, 0)]))
        if report.gone > MAX_GONE * len(before) and not accept_gone:
            raise RefusedError(f"{report.gone} of {len(before)} published site ids would be gone with no alias")

    entries: list[dict[str, Any]] = []
    for path in sorted(files):
        _, rows = _footer(files[path])
        partition, facet = facet_partition(path), path.split("/")[1]
        sources = list(statements) if partition == ALL else [partition]
        report.rows[facet] = report.rows.get(facet, 0) + rows
        entries.append(
            {
                "path": path,
                "media_type": PARQUET,
                "sha256": hashes[path],
                "byte_count": files[path].stat().st_size,
                "row_count": rows,
                "partition": partition,
                "licence": " AND ".join(sorted({str(infos[s].licence) for s in sources})),
                "bbox": None,
            }
        )
    log(f"changed={len(changed)} removed={len(stale)} rows={report.rows} ids_gone={report.gone}")
    if not changed and not stale:
        return report

    at = now()
    report.edition = _next_edition(tree, at)
    report.uploaded, report.byte_count = len(changed), sum(files[p].stat().st_size for p in changed)
    if dry_run:
        return report
    assert head is not None
    current = repo.read(CURRENT, head)
    outputs = (*STATEMENT.outputs, *SITE.outputs)
    edition = {
        "edition": report.edition,
        "parent": json.loads(current)["edition"] if current else None,
        "code": _code(),
        "catalog_hash": _catalog_hash(catalog),
        "facets": {o.name: o.version for o in outputs},
        "snapshots": _snapshots(root, list(statements)),
        "files": entries,
    }
    card = facet_card.render(repo.repo_id, report.edition, outputs, files, [infos[s] for s in statements])
    pointer = {"edition": report.edition, "published_at": at.astimezone(UTC).isoformat(timespec="seconds")}
    repo.commit(
        add={
            **{p: files[p] for p in changed},
            edition_path(report.edition): (json.dumps(edition, indent=1, sort_keys=True) + "\n").encode(),
            CURRENT: (json.dumps(pointer, sort_keys=True) + "\n").encode(),
            README: card.encode(),
        },
        delete=stale,
        message=f"edition {report.edition}",
        parent=head,
    )
    return report


def verify_facets(repo: HfRepo) -> tuple[str, dict[str, int]]:
    """Read the current edition back as any reader would (`repo` is anonymous): every file it lists is fetched, and its
    bytes and rows are what the edition says. Returns the edition and its rows by facet."""
    head = repo.head()
    current = repo.read(CURRENT, head) if head else None
    if head is None or current is None:
        raise RefusedError(f"{repo.repo_id} has no current edition")
    name = str(json.loads(current)["edition"])
    record = repo.read(edition_path(name), head)
    if record is None:
        raise RefusedError(f"edition {name} has no record")
    rows: dict[str, int] = {}
    for entry in json.loads(record)["files"]:
        path = str(entry["path"])
        with tempfile.TemporaryDirectory(prefix="minetl-facets-") as tmp:
            got = repo.fetch(path, head, Path(tmp))
            if _sha256(got) != entry["sha256"] or _footer(got)[1] != entry["row_count"]:
                raise RefusedError(f"{path} is not what edition {name} lists")
        facet = path.split("/")[1]
        rows[facet] = rows.get(facet, 0) + int(entry["row_count"])
    return name, rows
