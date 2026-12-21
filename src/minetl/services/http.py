"""The one HTTP client for every connector: polite, retrying, honest about errors (SPEC-PIPELINE 3.3, D83 rung 1).

Ported from AMA's `acquire/client.py` (branch `claude/sources-robust`, 915a488) and owned here. What it does,
so a connector does not have to:

- one request at a time per host (a lock per host) and a pause between requests to the same host;
- retries with exponential backoff and jitter on HTTP 408, 425, 429, 5xx and Cloudflare 52x, on a connection
  reset, refused or timed out, a TLS handshake timeout, and a response cut short; `Retry-After` (seconds or
  an HTTP date) is honoured up to a cap;
- conditional requests: `validators` send `If-None-Match` / `If-Modified-Since`, and a 304 is returned;
- counts of requests, bytes, retries and 304s per host, for the run record.

Errors once the retries are spent: `TransientError`, `RefusedError` (401, 403, 451: climb the access ladder,
never call a source blocked untried), `UpstreamError` (any other status). TLS is always verified; D70's one
pinned host (Northern Territory) is not needed by any source yet and is added by the slice that needs it.
The User-Agent names the project and its repository, nothing personal.
"""

from __future__ import annotations

import email.utils
import http.client
import random
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from typing import Any, Protocol, cast

from minetl import __version__
from minetl.core.errors import RefusedError, TransientError, UpstreamError
from minetl.core.http import HostStats, HttpResponse, Validators

USER_AGENT = f"minetl/{__version__} (+https://github.com/drksci/minetl)"
TRANSIENT_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504, 520, 521, 522, 523, 524})
REFUSED_STATUS = frozenset({401, 403, 451})


def _stderr(message: str) -> None:
    print(message, file=sys.stderr)


class _Reply(Protocol):
    """The part of a `urlopen` response the client reads."""

    status: int
    headers: Any

    def read(self) -> bytes: ...


Opener = Callable[[urllib.request.Request, float], AbstractContextManager[_Reply]]


def retry_after_seconds(value: str | None, now: float | None = None) -> float | None:
    """`Retry-After` as seconds: a number or an HTTP date (RFC 9110 10.2.3). None when absent or unreadable."""
    if not value:
        return None
    value = value.strip()
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        when = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    return max(0.0, when.timestamp() - (time.time() if now is None else now))


def _is_transient_exc(exc: BaseException) -> bool:
    if isinstance(exc, urllib.error.HTTPError):
        return exc.code in TRANSIENT_STATUS
    if isinstance(exc, urllib.error.URLError):
        reason = cast(object, exc.reason)
        if isinstance(reason, ssl.SSLCertVerificationError):
            return False  # a certificate that does not verify is not fixed by waiting
        return isinstance(reason, OSError | TimeoutError | str)
    if isinstance(exc, ssl.SSLCertVerificationError):
        return False
    return isinstance(exc, TimeoutError | ConnectionError | http.client.HTTPException | ssl.SSLError | OSError)


def _describe(exc: BaseException) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        return f"HTTP {exc.code} {exc.reason}"
    if isinstance(exc, urllib.error.URLError):
        return f"URLError: {cast(object, exc.reason)}"
    return f"{type(exc).__name__}: {exc}"


def _urlopen(req: urllib.request.Request, timeout: float) -> AbstractContextManager[_Reply]:
    return cast("AbstractContextManager[_Reply]", urllib.request.urlopen(req, timeout=timeout))


class Client:
    """Implements `connectors.ports.HttpClient`."""

    def __init__(
        self,
        *,
        retries: int = 5,
        backoff: float = 2.0,
        max_backoff: float = 120.0,
        retry_after_cap: float = 600.0,
        timeout: float = 120.0,
        pause: float = 0.5,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        rand: Callable[[], float] = random.random,
        opener: Opener = _urlopen,
        log: Callable[[str], None] | None = None,
    ) -> None:
        self.retries, self.backoff, self.max_backoff = retries, backoff, max_backoff
        self.retry_after_cap, self.timeout, self.pause = retry_after_cap, timeout, pause
        self._sleep, self._clock, self._rand, self._opener = sleep, clock, rand, opener
        self._log = log or _stderr
        self._locks: dict[str, threading.Lock] = {}
        self._last: dict[str, float] = {}
        self._guard = threading.Lock()
        self._stats: dict[str, dict[str, int]] = {}

    def stats(self) -> Mapping[str, HostStats]:
        with self._guard:
            return {host: HostStats(**counts) for host, counts in self._stats.items()}

    def delay(self, attempt: int, retry_after: float | None = None) -> float:
        """Exponential backoff with jitter (half fixed, half random), or the server's `Retry-After` when longer."""
        base = min(self.max_backoff, self.backoff * 2**attempt)
        wait = base / 2 + self._rand() * base / 2
        if retry_after is not None:
            wait = max(wait, min(retry_after, self.retry_after_cap))
        return wait

    def _count(self, host: str, key: str, n: int = 1) -> None:
        with self._guard:
            counts = self._stats.setdefault(host, {"requests": 0, "bytes": 0, "retries": 0, "not_modified": 0})
            counts[key] += n

    def _host_lock(self, host: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(host, threading.Lock())

    def get(
        self,
        url: str,
        params: Mapping[str, str | int] | None = None,
        *,
        validators: Validators | None = None,
        retries: int | None = None,
    ) -> HttpResponse:
        if params:
            url = f"{url}{'&' if '?' in url else '?'}{urllib.parse.urlencode(params)}"
        host = urllib.parse.urlsplit(url).netloc
        headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "identity"}
        if validators and validators.etag:
            headers["If-None-Match"] = validators.etag
        if validators and validators.last_modified:
            headers["If-Modified-Since"] = validators.last_modified
        tries = (self.retries if retries is None else retries) + 1
        for attempt in range(tries):
            retry_after: float | None = None
            failure: BaseException
            with self._host_lock(host):
                wait = self._last.get(host, -1e18) + self.pause - self._clock()
                if wait > 0:
                    self._sleep(wait)
                try:
                    with self._opener(urllib.request.Request(url, headers=headers), self.timeout) as reply:
                        body = reply.read()
                        status = reply.status
                        reply_headers = {k.lower(): v for k, v in cast("dict[str, str]", dict(reply.headers)).items()}
                    self._count(host, "requests")
                    self._count(host, "bytes", len(body))
                    return HttpResponse(status, reply_headers, body)
                except urllib.error.HTTPError as exc:
                    self._count(host, "requests")
                    if exc.code == 304 and validators:
                        self._count(host, "not_modified")
                        return HttpResponse(304, {k.lower(): v for k, v in exc.headers.items()}, b"")
                    failure = exc
                    retry_after = retry_after_seconds(exc.headers.get("Retry-After") if exc.headers else None)
                except Exception as exc:
                    self._count(host, "requests")
                    failure = exc
                finally:
                    self._last[host] = self._clock()
            transient = _is_transient_exc(failure)
            if not transient or attempt == tries - 1:
                raise _typed(failure, host, transient) from None
            wait_s = self.delay(attempt, retry_after)
            self._count(host, "retries")
            self._log(f"  retry {attempt + 1}/{tries - 1} after {_describe(failure)}, in {wait_s:.0f}s")
            self._sleep(wait_s)
        raise AssertionError("unreachable")


def _typed(failure: BaseException, host: str, transient: bool) -> Exception:
    message = f"{_describe(failure)} ({host})"
    status = failure.code if isinstance(failure, urllib.error.HTTPError) else None
    if transient:
        return TransientError(message)
    if status in REFUSED_STATUS:
        return RefusedError(message)
    return UpstreamError(message, status=status)
