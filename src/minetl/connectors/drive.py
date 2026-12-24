"""What a kind's listing is made of, the client it asks through, and the one loop that drives it.

`walk` is the loop: list the units, fetch each, go on to the next one `fetch` names. `landing` drives a kind with it,
and so does the frozen pipeline's bridge (`bridge.py`), so the two send the same requests in the same order. The plain
data is here, below `kind.py`, only so that the loop and the bridge need not import the class they serve.
"""

from __future__ import annotations

import json
import urllib.parse
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol, cast

import pyarrow as pa

from minetl.connectors.mirrored import Part
from minetl.connectors.ports import Page, PageCache, Probe
from minetl.connectors.staged import sha256_of
from minetl.core.canon import sha256_hex
from minetl.core.errors import ChangedShapeError, TransientError
from minetl.core.http import HttpClient, HttpResponse, Validators

if TYPE_CHECKING:
    from minetl.connectors.kind import Kind, Paged

AUX = "aux"  # the part of a body that is no page of a table: an answer `parse` reads beside the pages


class Params(Mapping[str, "str | int"]):
    """A request's parameters, in the order they are sent: a mapping nothing changes, so that an `Ask` can be
    hashed."""

    __slots__ = ("_held",)

    def __init__(self, params: Mapping[str, str | int]) -> None:
        self._held = dict(params)

    def __getitem__(self, name: str) -> str | int:
        return self._held[name]

    def __iter__(self) -> Iterator[str]:
        return iter(self._held)

    def __len__(self) -> int:
        return len(self._held)

    def __hash__(self) -> int:
        return hash(frozenset(self._held.items()))  # as equality: the order of the pairs is not part of it

    def __repr__(self) -> str:
        return repr(self._held)


@dataclass(frozen=True)
class Ask:
    """One request, as data: the address, its parameters and the publisher's other official addresses."""

    url: str
    params: Mapping[str, str | int] | None = None
    alternates: tuple[str, ...] = ()
    validators: Validators | None = None
    retries: int | None = None
    max_bytes: int | None = None
    byte_range: tuple[int, int] | None = None
    hold: bool = False  # one answer serves the whole run (metadata, a count, a whole document): asked once

    def __post_init__(self) -> None:
        if self.params is not None:
            object.__setattr__(self, "params", Params(self.params))


@dataclass(frozen=True)
class Unit:
    """One thing to fetch."""

    table: str  # the publisher's name for the table
    key: str  # what it is within the table; a page: its position. Also its name in the resume cache
    ask: Ask
    media_type: str
    part: str = Part.ROWS
    version: str | None = None  # of this unit; None: the table's
    size_bytes: int | None = None  # as the listing declares it
    cached: bool = False  # an interrupted fetch resumes from the pages it kept
    at: Any = None  # frozen data of the kind's own: what `after` needs beside the body
    stored: tuple[str, int] | None = None  # hash and length of the body the store holds, which a 304 stands for


@dataclass(frozen=True)
class Fetched:
    """What fetching a unit gave."""

    bodies: Iterable[bytes | Path] = ()  # as served; none: the server has nothing here
    next: Unit | None = None
    answer: bytes | None = None  # the response itself, kept so that a resumed fetch need not ask again
    etag: str | None = None  # of a file of a collection, sent when it is asked for again


@dataclass(frozen=True)
class Body:
    """One body handed to `parse`."""

    table: str  # for an `AUX` body, the name `Kind.aux` gave its request
    data: bytes | Path
    part: str = Part.ROWS
    media_type: str = ""
    key: str = ""  # of a file of a collection
    sha256: str = ""  # of a file of a collection

    def read(self) -> bytes:
        return self.data if isinstance(self.data, bytes) else self.data.read_bytes()


def json_answer(body: bytes, what: str) -> Any:
    """The JSON of an answer. One that does not parse was cut short on the way, or is a proxy's page in its place, and
    is worth another try."""
    try:
        return json.loads(body)
    except ValueError:
        raise TransientError(f"{what} ({len(body)} bytes)") from None


def same_host(found: str, asked: str, what: str) -> str:
    """`found`, an address a publisher's answer gives, when it is on the host and scheme of `asked`: an answer does not
    send us to another server."""
    there = urllib.parse.urlsplit(found)
    if there[:2] != urllib.parse.urlsplit(asked)[:2]:
        raise ChangedShapeError(f"{what} is on another host: {there.netloc}")
    return found


def _of(ask: Ask) -> tuple[str, tuple[tuple[str, str], ...]]:
    """What makes two asks one request: the address and the parameters."""
    return ask.url, tuple(sorted((k, str(v)) for k, v in (ask.params or {}).items()))


class Held:
    """One answer kept for the run. Its digest is taken as it arrives: a downloaded file is moved into the store
    before the run is over."""

    def __init__(self, reply: HttpResponse, path: Path | None) -> None:
        self.reply, self.path = reply, path
        self.digest = sha256_hex(reply.body) if path is None else sha256_of(path)


class Get(Protocol):
    """The shared client behind one call. It is the only way a kind asks a publisher for a listing or a unit."""

    def __call__(self, ask: Ask, to: Path | None = None, *, fresh: bool = False) -> HttpResponse: ...

    def spool(self, name: str) -> Path | None: ...

    def held(self, ask: Ask) -> Held | None: ...


class Getter:
    """`Get` over an `HttpClient`, for one run of one source. It keeps the answers to asks that say `hold`, which is
    what a kind, keeping nothing itself, would otherwise ask for twice."""

    def __init__(self, http: HttpClient) -> None:
        self._http = http
        self._held: dict[tuple[str, tuple[tuple[str, str], ...]], Held] = {}
        self.folder: Path | None = None  # set to download whole documents to files

    def __call__(self, ask: Ask, to: Path | None = None, *, fresh: bool = False) -> HttpResponse:
        """`fresh` sends the request even when its answer is held (a change marker is read from the publisher)."""
        held = self.held(ask) if ask.hold and not fresh else None
        if held and (held.path is None or held.path.is_file()):  # a file that has gone is asked for again
            return held.reply
        said: dict[str, Any] = {
            "validators": ask.validators,
            "retries": ask.retries,
            "max_bytes": ask.max_bytes,
            "byte_range": ask.byte_range,
            "alternates": ask.alternates or None,
            "to": to,
        }
        reply = self._http.get(ask.url, ask.params, **{k: v for k, v in said.items() if v is not None})
        if ask.hold and reply.status == 200:
            self._held[_of(ask)] = Held(reply, to)
        return reply

    def spool(self, name: str) -> Path | None:
        return self.folder / name if self.folder else None

    def held(self, ask: Ask) -> Held | None:
        return self._held.get(_of(ask))


@dataclass(frozen=True)
class Want:
    """What a driver is told of one pass over a source. `walk` reads the first two; the rest is what a driver that
    resumes knows a unit by."""

    cache: PageCache | None = None
    cap: int | None = None  # a sample's: that many bodies of each table and part, and no further request for it
    request: str = ""  # a hash of everything that decides what is asked
    version: str = ""  # the source's, for a table that has none of its own
    versions: Mapping[str, str] = field(default_factory=lambda: {})  # table -> its change marker
    weak: frozenset[str] = frozenset()  # the versions of a marker that can stay equal while the data changes
    may_be_empty: bool = True


def walk(kind: Kind, get: Get, want: Want | None = None) -> Iterator[Page]:
    """Every body of a source as a page, in order."""
    want = want or Want()
    cache, cap = want.cache, want.cap
    index = 0
    seen: dict[tuple[str, str], int] = {}
    for first in kind.units(get):
        unit: Unit | None = first
        while unit is not None:
            of = (unit.table, unit.part)
            if cap is not None and seen.get(of, 0) >= cap:
                break
            fetched = _fetched(kind, unit, get, cache)
            for data in fetched.bodies:
                seen[of] = seen.get(of, 0) + 1
                if cap is None or seen[of] <= cap:
                    held = data if isinstance(data, Path) else None
                    yield Page(
                        index=index,
                        body=b"" if isinstance(data, Path) else data,
                        path=held,
                        media_type=unit.media_type,
                        table=unit.table,
                        part=unit.part,
                    )
                    index += 1
                if cap is not None and seen[of] >= cap:
                    break
            unit = fetched.next


def aux_bodies(kind: Kind, get: Get) -> Iterator[Body]:
    """The answers `parse` reads beside the pages, each asked for as it is taken."""
    for name, ask in kind.aux().items():
        yield Body(table=name, data=kind.answer(name, ask, get), part=AUX)


def combined(marks: Mapping[str, Probe]) -> Probe:
    """The one change marker of a source, from the marker of each of its tables."""
    if not marks:
        return Probe()
    if len(marks) == 1:
        return next(iter(marks.values()))
    modified = [p.modified_at for p in marks.values() if p.modified_at is not None]
    return Probe(
        fingerprint=";".join(f"{n}={p.fingerprint}" for n, p in sorted(marks.items())),
        modified_at=max(modified) if modified else None,
        strong=all(p.strong for p in marks.values()),
    )


def sample_cap(kind: Kind, limit: int, *, to_end: bool = False) -> int:
    """The pages of each table a sample of `limit` rows reads: `options.page_size` rows a page, else one row a page.
    With `to_end` one more, so that a source that fits in a page is read to where its paging ends: a last page the
    reader cannot take is found by a check, not first by the fetch."""
    per_page = max(1, int(getattr(kind.options, "page_size", 1) or 1))
    return -(-limit // per_page) + to_end


def cut(tables: Mapping[str, pa.Table], limit: int) -> Mapping[str, pa.Table]:
    """The first `limit` rows of each table."""
    return {name: table.slice(0, limit) for name, table in tables.items()}


def _fetched(kind: Kind, unit: Unit, get: Get, cache: PageCache | None) -> Fetched:
    if not unit.cached or cache is None:
        return kind.fetch(unit, get)
    if (body := cache.get(unit.key)) is not None:
        return cast("Paged", kind).answered(unit, body)
    fetched = kind.fetch(unit, get)
    if fetched.answer is not None:
        cache.put(unit.key, fetched.answer)
    return fetched
