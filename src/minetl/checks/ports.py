from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from minetl.core.ids import Urn
from minetl.core.status import Finding


class Check(Protocol):
    """A read-only test at admission, schema or edition level.

    Contract: examine the subject and return findings. Invariants: read-only. Errors: a finding is
    `pass`, `warn` or `fail`; a `fail` quarantines the item or holds the edition, so a check reports
    rather than raises. Versioning: versioned with the catalogue.
    """

    @property
    def urn(self) -> Urn: ...

    def run(self, subject: Urn) -> Sequence[Finding]: ...
