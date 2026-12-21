"""Paths of the generated files every repository carries. Shared by the publisher and the card generator."""

from __future__ import annotations

from typing import NamedTuple

from minetl.core.ids import Urn
from minetl.core.status import Destination

README = "README.md"
CHANGELOG = "CHANGELOG.md"
STATUS = "manifest/status.json"  # in the registry; the file the Worker reads for the status page
CURRENT = "editions/current.json"  # in the registry; moves last
# The last scheduled run, on its own branch of the registry: a commit there moves neither `main` (so no pointer) nor
# anything an edition publish lists or deletes.
JOBS_STATUS_BRANCH = "status"
JOBS_STATUS = "status/jobs.json"


def card_path(urn: Urn) -> str:
    """Where the Job writes the card data of a thing in the registry: `cards/<urn>.json`, unversioned
    (the Worker reads it at the current commit). The same rule as `cardPath` in apps/minetl/src/lib/ids.ts."""
    return f"cards/{urn.model_copy(update={'edition': None})}.json"


def staged_path(product: str, table: str, sha256: str, suffix: str) -> str:
    """Where a staged input lives in an object store (`minetl-ops`, or a local root): by product, table and hash."""
    return f"staged/{product}/{table}/{sha256}{suffix}"


# -- objects: the one place a bucket path is built (PLATFORM invariant 5). Buckets are named by role; `publish.yaml`
# -- says which Hub bucket each role is (`originals` is `drksci/minetl`, `ops` is `drksci/minetl-ops`).
ORIGINALS = "originals"
OPS = "ops"
SOURCES = "sources"
DERIVED = "derived"


class ObjectLocation(NamedTuple):
    bucket: str
    path: str


def original_location(destination: Destination, product: str, sha256: str, ext: str) -> ObjectLocation:
    """Public originals are `originals/<product>/<sha256>.<ext>`; a withheld one is the same path under `private/`
    in ops."""
    return _placed(destination, f"originals/{product}/{sha256}.{ext}")


def rendition_location(destination: Destination, product: str, sha256: str, version: str, ext: str) -> ObjectLocation:
    return _placed(destination, f"renditions/{product}/{sha256}.v{version}.{ext}")


def _placed(destination: Destination, path: str) -> ObjectLocation:
    if destination is Destination.PUBLIC:
        return ObjectLocation(ORIGINALS, path)
    if destination is Destination.WITHHELD:
        return ObjectLocation(OPS, f"private/{path}")
    raise ValueError("a link-only item has no stored location")


def prov_sidecar(path: str) -> str:
    """`<sha>.prov.json` beside `<sha>.<ext>`."""
    return path.rsplit(".", 1)[0] + ".prov.json"


def artifact_pointer(sha256: str) -> str:
    return f"artifacts/{sha256}.json"


def request_path(urn: Urn) -> str:
    return f"requests/{urn.id}.json"


REQUESTS_PREFIX = "requests/"
REQUESTS_INDEX = "index/requests.parquet"
LEDGER_PREFIX = "ledger/"
TRACES_PREFIX = "traces/"


def job_last(job: str) -> str:
    """The record of a scheduled job's latest run, in ops."""
    return f"jobs/{job}/last.json"


def job_failure(job: str, stamp: str) -> str:
    """The record of one failed run, with the end of its log, in ops."""
    return f"jobs/{job}/failures/{stamp}.json"


def fetched_path(urn: Urn) -> str:
    """The private record of one fetch of a document file."""
    return f"fetched/{urn.id}.json"


def fetched_url_path(url_sha256: str) -> str:
    """The private record of one fetch of a URL (`url.fetch`), by the SHA-256 of the URL."""
    return f"fetched/by-url/{url_sha256}.json"


def staged_url_path(url_sha256: str) -> str:
    """A copy of one URL the owner pinned (rung four of the access ladder, D83), by the SHA-256 of the URL."""
    return f"staged/by-url/{url_sha256}"


def ledger_part(day: str, run: str, part: int) -> str:
    return f"{LEDGER_PREFIX}{day}/{run}-{part:04d}.parquet"


def trace_part(day: str, run: str, part: int) -> str:
    return f"{TRACES_PREFIX}{day}/{run}-{part:04d}.parquet"


def source_table(source_id: str, name: str) -> str:
    """A named source-layer table of a source: `source/<source_id>/<name>.parquet` in the `sources` dataset."""
    return f"source/{source_id}/{name}.parquet"


def facet_table(group: str, facet: str) -> str:
    """The output table of a facet: `facets/<group>/<facet>.parquet` in the `derived` dataset."""
    return f"facets/{group}/{facet}.parquet"
