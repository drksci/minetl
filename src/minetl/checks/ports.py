from __future__ import annotations

from typing import Protocol

from minetl.core.ids import Urn
from minetl.core.status import Finding


class Check[T](Protocol):
    """One check. Contract: `run(inputs)` returns findings about one subject and does nothing else.

    Invariants: read-only, pure in its inputs. Errors: none raised for a breach; a breach is a `fail`
    finding, and the caller quarantines or holds. Versioning: with the catalogue.
    """

    urn: Urn

    def run(self, inputs: T) -> list[Finding]: ...
