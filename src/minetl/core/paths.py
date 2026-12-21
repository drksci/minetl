"""Paths of the generated files every repository carries. Shared by the publisher and the card generator."""

from __future__ import annotations

from minetl.core.ids import Urn

README = "README.md"
CHANGELOG = "CHANGELOG.md"
STATUS = "manifest/status.json"  # in the registry; the file the Worker reads for the status page
CURRENT = "editions/current.json"  # in the registry; moves last


def card_path(urn: Urn) -> str:
    """Where the Job writes the card data of a thing in the registry: `cards/<urn>.json`, unversioned
    (the Worker reads it at the current commit). The same rule as `cardPath` in apps/minetl/src/lib/ids.ts."""
    return f"cards/{urn.model_copy(update={'edition': None})}.json"


def staged_path(product: str, table: str, sha256: str, suffix: str) -> str:
    """Where a staged input lives in an object store (`minetl-ops`, or a local root): by product, table and hash."""
    return f"staged/{product}/{table}/{sha256}{suffix}"
