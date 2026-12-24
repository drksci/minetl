"""The HTTP port every connector is given. The adapter is `services/http.py`; tests pass a fake."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import NamedTuple, Protocol

from pydantic import BaseModel, ConfigDict


def is_html(body: bytes) -> bool:
    """Whether a body is a web page, as a block, an error or a challenge is served in place of data."""
    head = body[:4096].removeprefix(b"\xef\xbb\xbf").lstrip().lower()
    return head.startswith((b"<!doctype html", b"<html"))


class Validators(NamedTuple):
    """What a conditional request sends: the etag and/or last-modified date of an earlier response."""

    etag: str | None = None
    last_modified: str | None = None


class HttpResponse(NamedTuple):
    status: int  # 200, 206, or 304 when `validators` were sent and the server agreed nothing changed
    headers: Mapping[str, str]  # keys lower-cased
    body: bytes


class HostStats(NamedTuple):
    requests: int = 0
    bytes: int = 0
    retries: int = 0
    not_modified: int = 0


class HostRule(BaseModel):
    """How one host must be asked (`hosts:` in fetch.yaml): headers sent with every request to it, and the named runtime
    whose network it answers (a host that refuses this machine's network but serves another's, D83)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    headers: dict[str, str] = {}
    runtime: str | None = None
    runtime_paths: tuple[str, ...] = ()  # the runtime is needed only under these path prefixes; empty means every path


class Runtime(BaseModel):
    """A machine a Job can run on (`runtimes:` in fetch.yaml): reached by `ssh`, the repository synced under `dir`."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    ssh: str
    dir: str


class FetchConfig(BaseModel):
    """`catalog/minetl/fetch.yaml`: politeness, caps and the access ladder (D83) the one client applies to every
    request."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    evidence_bucket: str | None = None  # where pinned copies from before minetl are read from, once, to be staged
    # Where the pinned files sit in that bucket: `<product>/<table>/<sha>.<suffix>` at its top level, so "".
    evidence_root: str = "staged/"
    max_bytes: int = 268_435_456
    max_files_per_document: int = 20
    default_interval_s: float = 1.0
    host_interval_s: dict[str, float] = {}
    hosts: dict[str, HostRule] = {}
    runtimes: dict[str, Runtime] = {}
    ladder: tuple[str, ...] = ("plain", "alternate_url", "browser", "pinned")
    host_ca: dict[
        str, str
    ] = {}  # host -> PEM file of the intermediate it does not send (D70); trusted for that host only


class HttpClient(Protocol):
    """The shared polite client (`services/http.py`): one request at a time per host with a pause,
    retries with backoff on transient failures, conditional requests, counts per host.

    Errors, once its retries are spent: `TransientError` (timeouts, 408/425/429/5xx, resets),
    `RefusedError` (401, 403, 451: after the access ladder of D83 has been climbed, with `alternates` as rung two),
    `UpstreamError` (any other status). `max_bytes` caps a body (413). `post` sends a body once, without the ladder.
    A caller that can change the request (a pager that halves its page) asks for fewer `retries`. `byte_range`
    (first and last byte, inclusive) asks for part of a file (a Cloud-Optimised GeoTIFF's header or block): the answer
    is 206; a refusal is raised as it is, the ladder's other rungs serving whole files only. `to` writes a whole body
    to that file as it arrives, for one larger than memory; the reply's body is then empty. The client itself also takes
    `time_left`, the seconds in which a retry may still be sent; a caller gives it only when it has a deadline.
    """

    def get(
        self,
        url: str,
        params: Mapping[str, str | int] | None = None,
        *,
        validators: Validators | None = None,
        retries: int | None = None,
        max_bytes: int | None = None,
        alternates: Sequence[str] = (),
        byte_range: tuple[int, int] | None = None,
        to: Path | None = None,
    ) -> HttpResponse: ...

    def post(self, url: str, body: bytes, headers: Mapping[str, str]) -> HttpResponse: ...

    def stats(self) -> Mapping[str, HostStats]: ...
