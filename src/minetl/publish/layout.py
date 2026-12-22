"""The deterministic file layout of the Hub estate: a URN is the only address, a path is derived from it.

    urn:minetl:table:registry/sites                      -> drksci/minetl         registry/sites/
    urn:minetl:table:sources/au/qld/minocc/source        -> drksci/minetl-sources source/au_qld_minocc/
    urn:minetl:table:sources/au/qld/minocc/harmonised    -> drksci/minetl-sources harmonised/au_qld_minocc/
    urn:minetl:table:derived/geo/places                  -> drksci/minetl-derived facets/geo/places/
    urn:minetl:edition:2026-12-21.1                      -> drksci/minetl         editions/2026-12-21.1.json

Plain folders, never `key=value` (D95, D113). The layout version is recorded in every edition manifest.
"""

from __future__ import annotations

import re
from typing import NamedTuple

from minetl.core.editions import LAYOUT_VERSION
from minetl.core.errors import EditionError
from minetl.core.ids import EDITION_RE, Kind, Urn, path_to_source_id, source_id_to_path
from minetl.core.paths import CHANGELOG, CURRENT, README, STATUS, card_path, staged_path

__all__ = [
    "CHANGELOG",
    "CURRENT",
    "LAYOUT_VERSION",
    "README",
    "RESULTS_PREFIX",
    "STATUS",
    "Location",
    "blob_path",
    "card_path",
    "edition_path",
    "is_managed",
    "result_manifest_path",
    "result_table_file",
    "result_table_path",
    "result_tables_folder",
    "staged_path",
    "store_location",
    "table_location",
    "table_urn_of_folder",
]

_SOURCE_LAYERS = ("source", "harmonised")
_PART_RE = re.compile(r"^part-\d{5}\.parquet$")


class Location(NamedTuple):
    dataset: str  # the `dataset` URN id: registry or sources
    folder: str  # a repository path, no trailing slash


def _split_sources(rest: str) -> tuple[str, str, str, str, str | None]:
    """`<country>/<region>/<dataset>/<layer>[/<table>]` -> (country, region, dataset, layer, table or None).
    A source of several tables of its own (a database) gives each one a table segment, so each is one viewer
    config; a source of one table has none."""
    parts = rest.split("/")
    if len(parts) not in (4, 5) or parts[3] not in _SOURCE_LAYERS:
        raise EditionError(
            f"a sources table is sources/<country>/<region>/<dataset>/<layer>[/<table>], got sources/{rest!r}"
        )
    return parts[0], parts[1], parts[2], parts[3], parts[4] if len(parts) == 5 else None


def table_location(urn: Urn) -> Location:
    """The repository and folder of a table URN."""
    if urn.kind is not Kind.TABLE:
        raise EditionError(f"{urn} is not a table")
    dataset, _, rest = urn.id.partition("/")
    if not rest:
        raise EditionError(f"table id needs a path after the dataset: {urn.id!r}")
    if dataset == "registry":
        return Location("registry", f"registry/{rest}")
    if dataset == "sources":
        *source_path, layer, table = _split_sources(rest)
        return Location(
            "sources", f"{layer}/{path_to_source_id('/'.join(source_path))}" + (f"/{table}" if table else "")
        )
    if dataset == "derived":
        group, _, facet = rest.partition("/")
        if not group or not facet or "/" in facet:
            raise EditionError(f"a derived table is derived/<group>/<facet>, got derived/{rest!r}")
        return Location("derived", f"facets/{group}/{facet}")
    raise EditionError(f"no layout for dataset {dataset!r} yet; add it with its first table")


def table_urn_of_folder(dataset: str, folder: str) -> Urn | None:
    """Inverse of `table_location`; None when the folder is not a table's."""
    if dataset == "registry" and folder.startswith("registry/") and len(folder) > len("registry/"):
        return Urn.parse(f"urn:minetl:table:registry/{folder[len('registry/') :]}")
    if dataset == "derived":
        head, _, rest = folder.partition("/")
        group, _, facet = rest.partition("/")
        if head == "facets" and group and facet and "/" not in facet:
            return Urn.parse(f"urn:minetl:table:derived/{group}/{facet}")
    if dataset == "sources":
        layer, _, rest = folder.partition("/")
        machine, _, table = rest.partition("/")
        if layer in _SOURCE_LAYERS and machine and "/" not in table:
            return Urn.parse(
                f"urn:minetl:table:sources/{source_id_to_path(machine)}/{layer}" + (f"/{table}" if table else "")
            )
    return None


def store_location(urn: Urn, part: int = 0) -> tuple[str, str]:
    """(dataset, repository path) of what a Store address names. A table is its first part file;
    an edition is its manifest. Other kinds are added with their first user."""
    if urn.kind is Kind.TABLE:
        loc = table_location(urn)
        return loc.dataset, f"{loc.folder}/part-{part:05d}.parquet"
    if urn.kind is Kind.EDITION:
        return "registry", edition_path(urn.id)
    raise EditionError(f"the store has no layout for {urn.kind.value} yet; add it with its first user")


_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_EXT = re.compile(r"^[a-z0-9]{1,5}$")


def blob_path(sha256: str, ext: str) -> str:
    """The path of a content-addressed file in the blob store: `blobs/<first two hex>/<sha256>.<ext>`."""
    if not _SHA256.match(sha256) or not _EXT.match(ext):
        raise EditionError(f"not a blob address: {sha256!r}.{ext!r}")
    return f"blobs/{sha256[:2]}/{sha256}.{ext}"


def edition_path(edition: str) -> str:
    if not EDITION_RE.match(edition):
        raise EditionError(f"not an edition id: {edition!r}")
    return f"editions/{edition}.json"


RESULTS_PREFIX = "results/"  # on-demand request outputs in the blob store; no edition publish touches them
_REQUEST_ID = re.compile(r"^[a-z0-9][a-z0-9._-]*$")


def is_managed(path: str) -> bool:
    """Files a publish may delete: everything but git's own, the edition manifests (immutable) and the request
    outputs (`results/`, which a request writes and no edition may drop)."""
    return not (path == ".gitattributes" or path.startswith(("editions/", RESULTS_PREFIX)))


def _request_id(request: Urn) -> str:
    if request.kind is not Kind.REQUEST or not _REQUEST_ID.match(request.id):
        raise EditionError(f"not a request id: {request}")
    return request.id


def _derived_folder(table: Urn) -> str:
    loc = table_location(table)
    if loc.dataset != "derived":
        raise EditionError(f"only a derived table can hold request outputs, not {table}")
    return loc.folder


def result_tables_folder(table: Urn) -> str:
    """The folder of a request-only table's outputs in the blob store: `results/<table folder>/`."""
    return f"{RESULTS_PREFIX}{_derived_folder(table)}/"


def result_table_path(table: Urn, request: Urn) -> str:
    """One request's rows of a table: `results/<table folder>/<request id>.parquet`."""
    return f"{result_tables_folder(table)}{_request_id(request)}.parquet"


def result_manifest_path(table: Urn, request: Urn) -> str:
    """The small manifest of one request's rows of one table: `results/manifests/<table folder>/<request id>.json`.
    One per table and request, so a request that writes two tables keeps both."""
    return f"{RESULTS_PREFIX}manifests/{_derived_folder(table)}/{_request_id(request)}.json"


def result_table_file(table: Urn) -> str:
    """Where a derived table's file lives under a working root: `derived/<group>/<facet>/<facet>.parquet`, the
    path a facet's output and a `table:` input both resolve to (facets/runner.py)."""
    _derived_folder(table)
    _, group, facet = table.id.split("/")
    facet = facet.replace("-", "_")  # a table id has hyphens; the facet's files keep its id's underscores
    return f"derived/{group}/{facet}/{facet}.parquet"


# -- the private ops bucket (keys, not repository paths) -------------------------------------------------------------

HOME_PREFIX = "home"  # the Job's working root, restored at the start of a run and saved at its end


def lease_key(job: str) -> str:
    return f"lease/{job}.json"
