"""The HTTP port every connector is given. The adapter is `services/http.py`; tests pass a fake."""

from __future__ import annotations

from collections.abc import Mapping
from typing import NamedTuple, Protocol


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


class HttpClient(Protocol):
    """The shared polite client (`services/http.py`): one request at a time per host with a pause,
    retries with backoff on transient failures, conditional requests, counts per host.

    Errors, once its retries are spent: `TransientError` (timeouts, 408/425/429/5xx, resets),
    `RefusedError` (401, 403, 451: the access ladder, D83), `UpstreamError` (any other status).
    A caller that can change the request (a pager that halves its page) asks for fewer `retries`.
    """

    def get(
        self,
        url: str,
        params: Mapping[str, str | int] | None = None,
        *,
        validators: Validators | None = None,
        retries: int | None = None,
    ) -> HttpResponse: ...

    def stats(self) -> Mapping[str, HostStats]: ...
