"""Errors an executor raises that the runner understands."""

from __future__ import annotations

from minetl.core.errors import FacetFailedError


class FacetPendingError(FacetFailedError):
    """The facet asked a model and is waiting for answers (`ai/requests.jsonl`); it has no output yet."""
