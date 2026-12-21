from __future__ import annotations

from typing import Protocol

from minetl.core.ids import Urn
from minetl.core.status import RunRecord


class Job(Protocol):
    """An entry point that composes the other abstractions, publishes one edition, writes one run record.

    Contract: `run()` takes the lease, does its work and returns the run record. Invariants:
    idempotent, so a rerun with no upstream change publishes nothing. Errors: ends `ok`, `degraded`,
    `held` or `failed`; one source failing degrades the run and never aborts it. Versioning: the hash
    of the code bundle is recorded in each edition.
    """

    @property
    def urn(self) -> Urn: ...

    def run(self) -> RunRecord: ...
