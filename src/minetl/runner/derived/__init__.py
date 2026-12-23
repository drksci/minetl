"""The derived producers `run` builds after the sites, declared here and nowhere else (design of s4-document-text).

A producer is a pure function in `producers/`, a module here with its `steps`, and one entry in `REGISTRY` (with its
module's name on the import below the classes). `run` builds the entries in order, `publish_facets` publishes their
facets, and the cards describe them. Its facets and their columns are described, as every facet is, in
`catalog/minetl/rebuild/facets.yaml`; without that nothing is published.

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


from minetl.runner.derived import history, links, text  # noqa: E402  # below the classes their modules import

REGISTRY: tuple[Registered, ...] = (  # in build order; `run` stays last: it is made when anything before it changed
    Registered(links.EXTENT, (), links.extent_steps),
    Registered(links.RESOLVE, ("statement", "site"), links.link_steps),
    Registered(text.READ_TEXT, (), text.document_steps),
    Registered(text.CHUNK_TEXT, (text.READ_TEXT.id,), text.chunk_steps),
    Registered(history.RUN, (), history.run_steps),
)
