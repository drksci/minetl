"""The deterministic file layout of the Hub estate: a URN is the only address, a path is derived from it.

    urn:minetl:table:registry/sites                      -> drksci/minetl         registry/sites/
    urn:minetl:table:sources/au/qld/minocc/source        -> drksci/minetl-sources source/au_qld_minocc/
    urn:minetl:table:sources/au/qld/minocc/harmonised    -> drksci/minetl-sources harmonised/au_qld_minocc/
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
    "STATUS",
    "Location",
    "card_path",
    "edition_path",
    "is_managed",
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
        *source_path, layer = rest.split("/")
        if layer not in _SOURCE_LAYERS or len(source_path) != 3:
            raise EditionError(f"a sources table is sources/<country>/<region>/<dataset>/<layer>, got {urn.id!r}")
        return Location("sources", f"{layer}/{path_to_source_id('/'.join(source_path))}")
    raise EditionError(f"no layout for dataset {dataset!r} yet; add it with its first table")


def table_urn_of_folder(dataset: str, folder: str) -> Urn | None:
    """Inverse of `table_location`; None when the folder is not a table's."""
    if dataset == "registry" and folder.startswith("registry/") and len(folder) > len("registry/"):
        return Urn.parse(f"urn:minetl:table:registry/{folder[len('registry/') :]}")
    if dataset == "sources":
        layer, _, machine = folder.partition("/")
        if layer in _SOURCE_LAYERS and machine and "/" not in machine:
            return Urn.parse(f"urn:minetl:table:sources/{source_id_to_path(machine)}/{layer}")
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


def edition_path(edition: str) -> str:
    if not EDITION_RE.match(edition):
        raise EditionError(f"not an edition id: {edition!r}")
    return f"editions/{edition}.json"


def is_managed(path: str) -> bool:
    """Files a publish may delete: everything but git's own and the edition manifests (immutable)."""
    return not (path == ".gitattributes" or path.startswith("editions/"))
