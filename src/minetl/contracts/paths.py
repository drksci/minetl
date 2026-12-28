"""Where things are (NAMING.md section 2). Every function returns a store-relative POSIX path and checks its parts."""

from __future__ import annotations

import re

from minetl.contracts.errors import ContractError
from minetl.contracts.names import (
    check_ext,
    check_name,
    check_partition,
    check_sha256,
    check_source_id,
)

ALL = "all"  # the one partition of a facet that is not cut by source or area
MANIFEST = "manifest.json"  # the facets dataset's list of its files, with their hashes; a version is a commit
FACETS = "facets/"  # every facet file is under it
DOCS = "docs.json"  # the documentation of the facets dataset as data, generated with each commit
TABLES = "tables"  # every table file is under it
SNAPSHOTS = "snapshots/"  # every snapshot is under it
CARDS = "cards/"  # the generated cards of either dataset
SCHEMAS = "schemas/"  # JSON Schema of the records published
ERRATA = "errata/errata.csv"  # the list of errata, in the facets dataset: written by people, never by a run
ERRATA_SOURCE = "xx_minetl_errata"  # the catalogue entry that reads that list
_PART = re.compile(r"part-([0-9]{5})\.parquet")  # the name `_part` writes


def _part(n: int, stem: str) -> str:
    if not 0 <= n <= 99999:
        raise ContractError(f"part number {n} is outside 0..99999")
    return f"{stem}-{n:05d}.parquet"


def part_number(path: str) -> int:
    """The part of a table or facet file: the `<n>` of `part-<n>.parquet`."""
    found = _PART.fullmatch(path.rsplit("/", 1)[-1])
    if not found:
        raise ContractError(f"{path!r} is not the path of a part")
    return int(found[1])


def _check_snapshot_id(snapshot_id: str) -> None:
    if not (len(snapshot_id) == 26 and snapshot_id.isalnum() and snapshot_id == snapshot_id.lower()):
        raise ContractError(f"snapshot id {snapshot_id!r} is not 26 lower-case base32 characters")


def raw_path(source: str, sha256: str, ext: str) -> str:
    """A large unit body as served, on its own: `raw/<source>/<aa>/<sha256>.<ext>`. Small ones are packed."""
    check_sha256(sha256)
    return f"raw/{check_source_id(source)}/{sha256[:2]}/{sha256}.{check_ext(ext)}"


def raw_pack_path(source: str, snapshot_id: str, part: int) -> str:
    """The small unit bodies first seen in one snapshot, packed: `raw/<source>/<snapshot_id>-<n>.parquet`. A few files
    per snapshot keep a dataset far below the file counts a repository of loose pages would reach."""
    _check_snapshot_id(snapshot_id)
    return f"raw/{check_source_id(source)}/{_part(part, snapshot_id)}"


def blob_path(sha256: str, ext: str) -> str:
    """A blob: `blobs/<aa>/<sha256>.<ext>`."""
    check_sha256(sha256)
    return f"blobs/{sha256[:2]}/{sha256}.{check_ext(ext)}"


def table_path(source: str, resource: str, part: int) -> str:
    """A table resource in the publisher's own columns: `tables/<source>/<resource>/part-<n>.parquet`."""
    return f"{TABLES}/{check_source_id(source)}/{check_name(resource, 'resource')}/{_part(part, 'part')}"


def tables_prefix(source: str) -> str:
    """The folder that holds a source's table resources."""
    return f"{TABLES}/{check_source_id(source)}/"


def raw_prefix(source: str) -> str:
    """The folder that holds a source's raw bodies and packs."""
    return f"raw/{check_source_id(source)}/"


def table_resource(path: str) -> str:
    """The resource a table path belongs to."""
    parts = path.split("/")
    if len(parts) != 4 or parts[0] != TABLES:
        raise ContractError(f"{path!r} is not a table path")
    return check_name(parts[2], "resource")


def facet_path(facet: str, partition: str, part: int) -> str:
    """Rows of a facet partition: `facets/<facet>/<partition>/part-<n>.parquet`."""
    return f"facets/{check_name(facet, 'facet')}/{check_partition(partition)}/{_part(part, 'part')}"


def facet_prefix(facet: str) -> str:
    """The folder that holds a facet's partitions."""
    return f"facets/{check_name(facet, 'facet')}/"


def facet_partition(path: str) -> str:
    """The partition a facet path belongs to."""
    parts = path.split("/")
    if len(parts) != 4 or parts[0] != "facets":
        raise ContractError(f"{path!r} is not a facet path")
    return check_partition(parts[2])


def source_card_path(source: str) -> str:
    """A source's card: `cards/sources/<source>.md`."""
    return f"{CARDS}sources/{check_source_id(source)}.md"


def facet_card_path(facet: str) -> str:
    """A facet's card: `cards/facets/<facet>.md`."""
    return f"{CARDS}facets/{check_name(facet, 'facet')}.md"


def docs_path() -> str:
    """The documentation as data: `docs.json`."""
    return DOCS


def schema_path(name: str) -> str:
    """The JSON Schema of a record: `schemas/<name>.json`."""
    return f"{SCHEMAS}{check_name(name, 'schema')}.json"


def staging_path(facet: str, partition: str, key: str) -> str:
    """A local, unpublished file of one component. `key` is a hash, so the path is safe on any filesystem."""
    check_sha256(key)
    return f"staging/{check_name(facet, 'facet')}/{check_partition(partition)}/{key}.parquet"


def table_staging_path(source: str, resource: str, key: str) -> str:
    """A local, unpublished file of one table resource. `tables` is never a facet name (facets are singular)."""
    check_sha256(key)
    return f"staging/{TABLES}/{check_source_id(source)}/{check_name(resource, 'resource')}/{key}.parquet"


def snapshot_prefix(source: str) -> str:
    """The folder that holds a source's snapshots."""
    return f"snapshots/{check_source_id(source)}/"


def snapshot_path(source: str, snapshot_id: str) -> str:
    """A snapshot: `snapshots/<source>/<snapshot_id>.json`."""
    _check_snapshot_id(snapshot_id)
    return f"snapshots/{check_source_id(source)}/{snapshot_id}.json"
