"""What a kind's listing is made of, the client it asks through, and the one loop that drives it.

`walk` is the loop: list the units, fetch each, go on to the next one `fetch` names. `landing` drives a kind with it,
and so does the frozen pipeline's bridge (`bridge.py`), so the two send the same requests in the same order. The plain
data is here, below `kind.py`, only so that the loop and the bridge need not import the class they serve.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol, cast

from minetl.connectors.ports import Page, PageCache
from minetl.contracts import jcs, sha256_hex
from minetl.contracts.states import Part
from minetl.core.http import HttpClient, HttpResponse, Validators

if TYPE_CHECKING:
    from minetl.connectors.kind import Kind, Paged

AUX = "aux"  # the part of a body that is no page of a table: an answer `parse` reads beside the pages


def request_key(url: str, params: Mapping[str, str | int] | None, byte_range: tuple[int, int] | None = None) -> str:
    """One name for one request: the same URL, parameters and range give the same key, in any order."""
    return sha256_hex(
        jcs({"url": url, "params": {k: str(v) for k, v in (params or {}).items()}, "range": list(byte_range or ())})
    )


@dataclass(frozen=True)
class Ask:
    """One request, as data: the address, its parameters and the publisher's other official addresses."""

    url: str
    params: Mapping[str, str | int] | None = None
    alternates: tuple[str, ...] = ()
    validators: Validators | None = None
    retries: int | None = None
    max_bytes: int | None = None
    hold: bool = False  # one answer serves the whole run (metadata, a count, a whole document): asked once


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


@dataclass(frozen=True)
class Fetched:
    """What fetching a unit gave."""

    bodies: Iterable[bytes | Path] = ()  # as served; none: the server has nothing here
    next: Unit | None = None
    answer: bytes | None = None  # the response itself, kept so that a resumed fetch need not ask again


@dataclass(frozen=True)
class Body:
    """One body handed to `parse`."""

    table: str  # for an `AUX` body, the key of its request
    data: bytes | Path
    part: str = Part.ROWS
    media_type: str = ""
    key: str = ""  # of a file of a collection
    sha256: str = ""  # of a file of a collection


class Held:
    """One answer kept for the run. Its digest is taken as it arrives: a downloaded file is moved into the store
    before the run is over."""

    def __init__(self, reply: HttpResponse, path: Path | None) -> None:
        self.reply, self.path = reply, path
        if path is None:
            self.digest = hashlib.sha256(reply.body).hexdigest()
        else:
            with path.open("rb") as file:
                self.digest = hashlib.file_digest(file, "sha256").hexdigest()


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
        self._held: dict[str, Held] = {}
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
            "alternates": ask.alternates or None,
            "to": to,
        }
        reply = self._http.get(ask.url, ask.params, **{k: v for k, v in said.items() if v is not None})
        if ask.hold and reply.status == 200:
            self._held[request_key(ask.url, ask.params)] = Held(reply, to)
        return reply

    def spool(self, name: str) -> Path | None:
        return self.folder / name if self.folder else None

    def held(self, ask: Ask) -> Held | None:
        return self._held.get(request_key(ask.url, ask.params))


def walk(kind: Kind, get: Get, *, cache: PageCache | None = None, cap: int | None = None) -> Iterator[Page]:
    """Every body of a source as a page, in order. `cap` is a sample's: that many bodies of each table and part, and
    no further request for it from a kind that `stops_a_sample`."""
    index = 0
    seen: dict[tuple[str, str], int] = {}
    for first in kind.units(get):
        unit: Unit | None = first
        while unit is not None:
            of = (unit.table, unit.part)
            if cap is not None and kind.stops_a_sample and seen.get(of, 0) >= cap:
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
                if cap is not None and kind.stops_a_sample and seen[of] >= cap:
                    break
            unit = fetched.next


def _fetched(kind: Kind, unit: Unit, get: Get, cache: PageCache | None) -> Fetched:
    if not unit.cached or cache is None:
        return kind.fetch(unit, get)
    if (body := cache.get(unit.key)) is not None:
        return cast("Paged", kind).answered(unit, body)
    fetched = kind.fetch(unit, get)
    if fetched.answer is not None:
        cache.put(unit.key, fetched.answer)
    return fetched
