"""The contract of a connector kind: one subclass for each protocol.

A kind gives three things: `units` (what exists), `fetch` (one unit: its bodies and the next unit) and `parse` (tables
from stored bodies, with no request). `mark`, the change marker, is optional. Five properties hold, and
`tests/minetl/rebuild/test_connector_contract.py` has a test for each:

1. list, fetch one and parse are all a kind has to give;
2. a `Unit` is plain frozen data with a stable key and a version;
3. `fetch` returns the bodies and the next unit, so no kind has a page loop;
4. a kind keeps nothing on itself between calls: what the next request needs goes into the next unit, what was read
   before comes in as known state, and everything found out is a result;
5. a kind imports no engine, writes to no store and reads no `storage`.

`walk` (`drive.py`) is the loop over a kind. The other methods here have defaults, for a protocol that has no such
thing: `total`, `aux`, `key_column`, `crs`, `described`, `offered`, `left_out_of`, `remember` and `licences`.
"""

from __future__ import annotations

import sys
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Any, ClassVar
from uuid import uuid4

import pyarrow as pa
from pydantic import BaseModel, ConfigDict, Field

from minetl.connectors.bridge import Bridged
from minetl.connectors.drive import AUX, Ask, Body, Fetched, Get, Unit
from minetl.connectors.mirrored import Storage
from minetl.connectors.ports import (
    ConnectorContext,
    ConnectorSpec,
    Options,
    Probe,
)
from minetl.core.errors import TransientError

__all__ = [
    "AUX",
    "LISTED",
    "Answer",
    "Ask",
    "Body",
    "Collection",
    "CollectionOptions",
    "Fetched",
    "Get",
    "Kind",
    "Paged",
]
__all__ += ["LayerList", "PointsAt", "Select", "Traits", "Unit", "beside"]

LISTED = "tables"  # the key of `known` under which a collection is given its listing source's stored tables


def _stderr(message: str) -> None:
    print(message, file=sys.stderr)


class PointsAt(StrEnum):
    """What an address of a kind points at, which is how `add` drafts an entry from it."""

    SERVER = "server"  # a server that lists layers, one of which is named
    RECORD = "record"  # a catalogue's record of a dataset; what the entry reads are document records, with no mapping
    FILE = "file"  # one file, downloaded once and read from that copy
    LISTING = "listing"  # the publisher's own listing, drafted as it is; its rows are read without a mapping


class LayerList(StrEnum):
    """How a server lists its layers, which is how `discover` walks it."""

    REST_DIRECTORY = "rest_directory"  # folders, services and their layers, as ArcGIS REST gives them
    FEATURE_TYPES = "feature_types"  # the feature types of a capabilities document
    FEATURE_COLLECTIONS = "feature_collections"  # the collections of an OGC API


@dataclass(frozen=True)
class Answer:
    """What one request to an address gave, to tell the kind of what answered."""

    body: bytes  # without leading white space
    head: bytes  # its first 4 KiB, in lower case
    data: Mapping[str, Any] | None  # the body, when it is a JSON object
    content_type: str


@dataclass(frozen=True)
class Traits:
    """What code outside a kind has to know of it, declared by its class as `traits`, so that none of that code names
    a kind."""

    # the modes the kind supports, the first its default; a kind states them, with these names or `contracts`'
    storage: tuple[StrEnum, ...] = ()
    points_at: PointsAt | None = None  # None: `add` drafts nothing for this kind
    lists_layers: LayerList | None = None  # None: its server has no list of layers that `discover` walks
    # One layer's own address: a pattern over the address without its query, with a group `layer`, and a group
    # `server` when the server is walked from a shorter address than the layer's.
    layer_in_path: str = ""
    layer_in_query: tuple[str, ...] = ()  # or the query parameters that name the layer, in lower case
    # What an entry reads, so that two entries reading one thing are told: the option that lists several layers, the
    # address each has under the entry's, and otherwise the option that says which part of the address is read.
    layers_option: str = ""
    layer_path: str = ""
    part_option: str = "query_params"
    standard_crs: str = ""  # the CRS the protocol itself fixes for what names none
    keeps_validators: bool = False  # the reader's state is kept and handed back: its validators save the body
    gaps_option: str = ""  # the option of an entry whose server gives no geometry for some rows: they are counted
    reads_study_area: bool = False  # an entry may name a study area, read as the `envelopes` option
    is_listing: bool = False  # its units are the publisher's own listing: stored and parsed, by reference too
    needs_option: str = ""  # an option the kind cannot list without: an entry that does not set it waits
    # What `add` and `discover` recognise: a pattern over an address's path and query (of several kinds that match, the
    # one whose match ends last is the kind), and whether an answer is this kind's.
    address: str = ""
    answers: Callable[[Answer], bool] | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "storage", tuple(Storage(mode) for mode in self.storage))


class Kind(Bridged, ABC):
    """One protocol. Built from an entry's settings, its options and a context, of which a kind reads `known` (its
    state from the last run) and `staging` (the owner's pinned copies); it asks publishers through `get` alone."""

    Options: ClassVar[type[Options]]
    traits: ClassVar[Traits] = Traits()
    is_whole: ClassVar[bool] = True  # every unit, or no snapshot
    spools: ClassVar[bool] = False  # its bodies can be files on disk
    at_types: ClassVar[tuple[type, ...]] = ()  # the classes `Unit.at` is made of, so that a next unit can be kept
    describes_from_pages: ClassVar[bool] = False  # `described` reads the pages too, not the `aux` bodies alone
    lists_files: ClassVar[tuple[str, ...]] = ()  # the resources whose rows are files the publisher offers
    offered_columns: ClassVar[tuple[str, ...]] = ("url",)  # what `offered` reads of them

    def __init__(self, spec: ConnectorSpec, options: Any, context: ConnectorContext) -> None:
        self.spec, self.options, self.context = spec, options, context

    @abstractmethod
    def units(self, get: Get) -> Iterable[Unit]:
        """What exists, in a stable order. A paged table is named by its first page."""

    @abstractmethod
    def parse(self, bodies: Iterable[Body]) -> Mapping[str, pa.Table]:
        """The source's tables (geometry as the one column `geometry_wkb`), from bodies alone: no request."""

    def mark(self, get: Get) -> Mapping[str, Probe]:
        """Table -> its change marker, by a cheap request; none: the source has only its cadence."""
        return {}

    def fetch(self, unit: Unit, get: Get) -> Fetched:
        """The unit's bodies as served, and the next unit."""
        return Fetched((get(unit.ask).body,))

    def total(self, get: Get) -> int | None:
        """The number of records upstream, when the protocol can say."""
        return None

    def records(self, body: Body) -> int | frozenset[int] | None:
        """How many of the records `total` counts a page holds, or their ids where the server gives each its own, so
        that one that came twice does not stand for one that did not come. None: it cannot be told, and nothing is
        compared. A kind that has a count has this too."""
        return None

    def absent(self, get: Get, bodies: Iterable[Body]) -> tuple[str, ...]:
        """The records `total` counts that none of these pages holds, by the publisher's id; none: it cannot say.
        Asked only of a fetch that came short."""
        return ()

    def aux(self) -> Mapping[str, Ask]:
        """The requests whose answers `parse` reads beside the pages (a layer's metadata), by a name of the kind's."""
        return {}

    def answer(self, name: str, ask: Ask, get: Get) -> bytes:
        """The answer to the `aux` request of this name."""
        return get(ask).body

    def key_column(self, table: str, parsed: pa.Table | None, bodies: Sequence[Body]) -> str | None:
        """The column the service guarantees unique, for the duplicate check; `bodies` are the `aux` ones."""
        return None

    def crs(self, table: str, bodies: Iterable[Body]) -> str | None:
        """The CRS of the table's geometry: the entry's, else the protocol's; None: not known, or not one for all rows.
        A kind whose answers state it, and whose `parse` does not compare the two, refuses here one that differs."""
        return self.spec.crs or self.traits.standard_crs or None

    def described(self, table: str, bodies: Sequence[Body]) -> Mapping[str, Mapping[str, str]]:
        """Column -> what the publisher says of it (`ports.FIELD_*`), from the `aux` bodies, or with
        `describes_from_pages` from all of them."""
        return {}

    @classmethod
    def offered(cls, table: pa.Table) -> pa.Table:
        """`url` and `marker` of each address a table of `lists_files` offers a file at."""
        return pa.table({"url": table["url"].cast(pa.string()), "marker": pa.nulls(table.num_rows, pa.string())})

    @property
    def describes_late(self) -> bool:
        """Whether this source's answers may say something of its columns that its tables, decoded before the kind read
        it, do not carry (`late_descriptions`)."""
        return False

    def late_descriptions(self, bodies: Sequence[Body]) -> Mapping[str, Mapping[str, Mapping[str, str]]]:
        """Table -> `described` of it, where that says anything. A source for which this is empty is not decoded again;
        another is, once."""
        return {}

    def left_out_of(self, bodies: Sequence[Body]) -> Mapping[str, tuple[str, ...]]:
        """Table -> the publisher's fields it will not have, from the `aux` bodies."""
        return {}

    def remember(self, get: Get) -> Mapping[str, Any]:
        """What the next run is told as `known`, from what this one was told and the answers `get` holds."""
        return {}

    def licences(self, get: Get, page: Body | None) -> Iterable[str]:
        """The licence texts, as served, that the publisher's own answers state: those `get` holds or, given a page, the
        page's. Nothing is asked for."""
        return ()


class Paged(Kind):
    """A kind whose table comes a page at a time: the next page, and a smaller one after a failure, once."""

    retries_on: ClassVar[tuple[type[Exception], ...]] = (TransientError,)  # what `smaller` is asked about

    def __init__(
        self,
        spec: ConnectorSpec,
        options: Any,
        context: ConnectorContext,
        *,
        log: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(spec, options, context)
        self._log = log or _stderr

    def halved(self, unit: Unit, size_of: str) -> Unit | None:
        """The same page asked for at half the size, the parameter `size_of`; None at the entry's `min_page_size`."""
        params = dict(unit.ask.params or {})
        size = int(params[size_of]) // 2
        if size < self.options.min_page_size:
            return None
        return replace(unit, ask=replace(unit.ask, params=params | {size_of: size}))

    @abstractmethod
    def after(self, unit: Unit, body: bytes) -> Unit | None:
        """Check the page (raising for one that is no page) and name the next; None: it was the last."""

    def smaller(self, unit: Unit, error: Exception) -> Unit | None:
        """Another way to ask for the same page; None: give up."""
        return None

    def answered(self, unit: Unit, body: bytes) -> Fetched:
        """What the answer to a unit gives, whether it was just received or kept by an interrupted fetch."""
        return Fetched((body,), self.after(unit, body), body)

    def fetch(self, unit: Unit, get: Get) -> Fetched:
        while True:  # the tries of one page
            try:
                return self.answered(unit, get(unit.ask).body)
            except self.retries_on as error:
                other = self.smaller(unit, error)
                if other is None:
                    raise
                unit = other


class Select(BaseModel):
    """Which files are wanted and in what order: those nearest the points of a facet first."""

    model_config = ConfigDict(frozen=True, extra="forbid", use_attribute_docstrings=True)

    near: str
    """A facet in the store with `lon` and `lat`."""
    has: str | None = None
    """A column of it: only rows with a value above zero count; absent: every row."""
    within_km: float | None = None
    """Only files this near; absent: every file."""


class CollectionOptions(Options):
    from_source: str = Field(alias="from")
    """The source whose stored tables list the files."""
    max_bytes: int = 268_435_456
    """A larger file is recorded as failed, not truncated."""
    select: Select | None = None
    """Which files come first; absent: every file, in id order."""


class Collection(Kind):
    """A source that is many files, too many to be taken whole. Its units come from tables the store already holds,
    given as `known[LISTED]`, so nothing is asked of the publisher to list them; a unit is one file, named by its
    `key`, and `parse` is told each file's key and hash."""

    Options = CollectionOptions
    options: CollectionOptions
    is_whole = False
    spools = True
    inputs: ClassVar[Mapping[str, tuple[str, ...]]]  # resource -> the columns `units` reads
    parse_version: ClassVar[str]  # part of the decode's input hash: a change decodes the stored files again

    def fetch(self, unit: Unit, get: Get) -> Fetched:
        to = get.spool(uuid4().hex)  # not the key: that is the publisher's
        reply = get(unit.ask, to)
        etag = reply.headers.get("etag") if self.traits.keeps_validators else None
        if reply.status == 304 and unit.ask.validators:  # no body: the one the store holds is still the publisher's
            return Fetched(etag=etag or unit.ask.validators.etag)
        return Fetched((to or reply.body,), etag=etag)


def beside(bodies: Sequence[Body], name: str) -> bytes:
    """The stored answer to the `aux` request of this name."""
    for body in bodies:
        if body.part == AUX and body.table == name:
            return body.read()
    raise RuntimeError("parse asked for a request that was not stored when the source was fetched")
