"""What a declared producer is given to read (`Reader`) and how it is declared (`Registered`).

A step's input hash is made of what it reads: the content hashes of the published files (`Reader.content`), the hashes
of the catalogue files that hold its parameters, and the licences it stamps. Nothing is read from a local record.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

import pyarrow as pa

from minetl.contracts.records import RunRow
from minetl.engine.app import Step
from minetl.producers.spec import ProducerSpec
from minetl.runner.catalogue import Catalogue


class Reader(Protocol):
    """What a producer may read: files already published in the store, and the catalogue."""

    @property
    def catalogue(self) -> Catalogue: ...

    async def facet(self, name: str) -> Mapping[str, Sequence[str]]:
        """Partition -> its files' paths, in part order."""
        ...

    async def tables(self, source: str, table: str) -> Sequence[str]:
        """A source's table: a path a part, in part order."""
        ...

    async def content(self, path: str) -> str:
        """A published file's content hash, from its footer alone."""
        ...

    async def table(self, path: str, columns: Sequence[str] | None = None) -> pa.Table:
        """A published file, or only the named columns of it."""
        ...

    async def history(self) -> Sequence[RunRow]:
        """The run history: the one thing read that is not published. It grows as a run works, so a step made of it
        is not to be keyed by it (`history.py`)."""
        ...


@dataclass(frozen=True)
class Registered:
    spec: ProducerSpec
    after: tuple[str, ...]  # producers whose facets it reads: `statement`, `site` or an earlier entry
    steps: Callable[[Reader], Awaitable[Sequence[Step]]]  # its steps for what is published now
