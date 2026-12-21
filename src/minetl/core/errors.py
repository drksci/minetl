"""Typed errors shared across minetl. Each names a recovery, so callers never catch `Exception`."""

from __future__ import annotations


class MinetlError(Exception):
    """Base of every error minetl raises on purpose."""


class IdError(MinetlError, ValueError):
    """A URN or machine id is outside the grammar of docs/minetl/IDENTIFIERS.md."""


class TransientError(MinetlError):
    """An upstream failure worth retrying later (timeout, 5xx, a server that is down)."""


class RefusedError(MinetlError):
    """An upstream refused a plain request: climb the access ladder (D83), never call it blocked untried."""


class ChangedShapeError(MinetlError):
    """An upstream answered with a shape the source entry does not describe: quarantine, keep last good."""


class StoreConflictError(MinetlError):
    """A write would replace different content at an existing address. Conflicts are errors, never merges."""


class FacetFailedError(MinetlError):
    """A facet produced no output; the message is the reason row. A facet never writes a partial result."""
