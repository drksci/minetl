"""The one HTTP client for every connector: polite, retrying, honest about errors (PIPELINE 3.3, D83 rung 1).

Ported from AMA's `acquire/client.py` (branch `claude/sources-robust`, 915a488) and owned here. What it does,
so a connector does not have to:

- one request at a time per host and a pause between requests to the same host, between all the clients that share
  a `Pace`;
- retries with exponential backoff and jitter on HTTP 408, 425, 429, 5xx and Cloudflare 52x, on a connection
  reset, refused or timed out, a TLS handshake timeout, and a response cut short; `Retry-After` (seconds or
  an HTTP date) is honoured: no client that shares the `Pace` asks the host before then, and a time over the cap
  ends the request instead of being waited for;
- conditional requests: `validators` send `If-None-Match` / `If-Modified-Since`, and a 304 is returned;
- counts of requests, bytes, retries and 304s per host, for the run record.

Errors once the retries are spent: `TransientError` (`HostAwayError` when no other request to the host would do better
now), `RefusedError` (401, 403, 451: climb the access ladder,
never call a source blocked untried), `UpstreamError` (any other status). TLS is always verified against the system
roots, plus any `ca_files` the caller adds. A host in `config.host_ca` does not send its intermediate certificate: the
one listed completes the chain of that host alone, a redirect's host being another (D70, D179).
The User-Agent names the project and its repository, nothing personal.
"""

from __future__ import annotations

import email.utils
import hashlib
import http.client
import math
import random
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from typing import Any, Protocol, cast

import certifi

from minetl import __version__
from minetl.core.errors import (
    CertificateError,
    HostAwayError,
    NotAskedError,
    RefusedError,
    TransientError,
    UpstreamError,
)
from minetl.core.http import FetchConfig, HostStats, HttpResponse, Validators
from minetl.core.objects import ObjectStore
from minetl.core.paths import staged_url_path
from minetl.core.telemetry import emit, span

USER_AGENT = f"minetl/{__version__} (+https://github.com/drksci/minetl)"
TRANSIENT_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504, 520, 521, 522, 523, 524})
REFUSED_STATUS = frozenset({401, 403, 451})
_CHUNK = 1 << 20


def _stderr(message: str) -> None:
    print(message, file=sys.stderr)


class _Reply(Protocol):
    """The part of a `urlopen` response the client reads."""

    status: int
    headers: Any

    def read(self, amt: int = -1, /) -> bytes: ...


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


class _TrustByHost(urllib.request.HTTPSHandler):
    """Opens each connection with the context of the host it goes to. A redirect is a new connection."""

    def __init__(self, context_of: Callable[[str], ssl.SSLContext | None]) -> None:
        super().__init__()
        self._context_of = context_of

    def https_open(self, req: urllib.request.Request) -> http.client.HTTPResponse:
        host = urllib.parse.urlsplit(req.full_url).netloc  # `req.host` is the proxy's when there is one
        return self.do_open(http.client.HTTPSConnection, req, context=self._context_of(host))


class BrowserFetcher(Protocol):
    """Ladder rung three: a real headless browser fetches the URL and lets the site's own check run. Contract: the
    file's bytes, or `RefusedError`; never solves a CAPTCHA, logs in or takes credentials. Adapter:
    `services/browser.py`."""

    def fetch(self, url: str, *, max_bytes: int) -> bytes: ...


class BrowserSession(Protocol):
    """Ladder rung three with one browser session for each host in a run. `fetch` returns the body as served for the
    whole URL (with `to`, writes it there and returns nothing) and raises the client's own errors; the client keeps the
    host's pause. `answers` says it has given a file from a host. Adapter: `services/browser.py`."""

    def answers(self, host: str) -> bool: ...

    def fetch(self, url: str, *, max_bytes: int, to: Path | None = None) -> bytes: ...


class Pace:
    """The lock of each host and when its last request ended. Clients that share one keep a host's pause between
    them, whichever of them asked last."""

    def __init__(self) -> None:
        self._guard = threading.Lock()
        self._locks: dict[str, threading.Lock] = {}
        self._last: dict[str, float] = {}
        self._not_before: dict[str, float] = {}  # by host, what its `Retry-After` named

    def rest(self, host: str, until: float) -> None:
        """No request to `host` before `until`, by any client."""
        with self._guard:
            self._not_before[host] = max(until, self._not_before.get(host, until))

    def left(self, host: str, now: float) -> float:
        """The seconds that `host` is still to be left alone."""
        with self._guard:
            return max(0.0, self._not_before.get(host, now) - now)

    @contextmanager
    def turn(
        self,
        host: str,
        interval_s: float,
        clock: Callable[[], float],
        sleep: Callable[[float], None],
        longest_s: float = math.inf,
    ) -> Generator[None]:
        """One request to `host`: alone, `interval_s` after the one before and not before the time it named. A time
        more than `longest_s` off is not waited for."""
        with self._guard:
            lock = self._locks.setdefault(host, threading.Lock())
        with lock:
            now = clock()
            if (left := self.left(host, now)) > longest_s:
                raise HostAwayError(f"{host} asked for no request for {left:.0f}s more", host=host, retry_after=left)
            wait = max(self._last.get(host, -1e18) + interval_s - now, left)
            if wait > 0:
                sleep(wait)
            try:
                yield
            finally:
                self._last[host] = clock()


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
        config: FetchConfig | None = None,
        browser: BrowserFetcher | None = None,
        session: BrowserSession | None = None,
        pinned: ObjectStore | None = None,
        runtime: str | None = None,
        ca_files: Sequence[str] = (),
        pace: Pace | None = None,
    ) -> None:
        self.pace = pace or Pace()
        self.config = config or FetchConfig()
        self.runtime = runtime  # the named runtime this process runs on (`MINETL_RUNTIME`), or None
        self._configured = config is not None
        self._ca_files = tuple(ca_files)
        self._browser, self._pinned = browser, pinned
        self._session = session  # takes the browser rung's place when given
        self.retries, self.backoff, self.max_backoff = retries, backoff, max_backoff
        self.retry_after_cap, self.timeout, self.pause = retry_after_cap, timeout, pause
        self._sleep, self._clock, self._rand, self._opener = sleep, clock, rand, opener
        self._log = log or _stderr
        self._guard = threading.Lock()
        self._stats: dict[str, dict[str, int]] = {}
        self._contexts: dict[str, ssl.SSLContext] = {}
        self._director: urllib.request.OpenerDirector | None = None

    def _open(self, req: urllib.request.Request) -> AbstractContextManager[_Reply]:
        if self._opener is not _urlopen or not (self._ca_files or self.config.host_ca):
            return self._opener(req, self.timeout)
        if self._director is None:
            self._director = urllib.request.build_opener(_TrustByHost(self._context))
        return cast("AbstractContextManager[_Reply]", self._director.open(req, timeout=self.timeout))

    def _context(self, host: str) -> ssl.SSLContext | None:
        """What a connection to `host` trusts beside the system roots: `ca_files`, and the intermediate listed for it.
        None: nothing more."""
        pem = self.config.host_ca.get(host)
        # a machine's own store can lack the root such a chain ends at, so a listed host has certifi's roots too
        extra = [*self._ca_files, *([certifi.where(), pem] if pem else [])]
        if not extra:
            return None
        key = host if pem else ""
        if key not in self._contexts:
            context = ssl.create_default_context()
            for cafile in extra:
                context.load_verify_locations(cafile=cafile)
            if pem:  # it completes a chain, which must still end at a root
                context.verify_flags &= ~ssl.VERIFY_X509_PARTIAL_CHAIN
            self._contexts[key] = context
        return self._contexts[key]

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

    def _tries(self, retries: int | None) -> int:
        """The most times one request is sent: a call may ask for fewer retries than the client's, never more."""
        return (self.retries if retries is None else min(retries, self.retries)) + 1

    def turn(self, host: str) -> AbstractContextManager[None]:
        """One request to `host`, after its pause."""
        return self.pace.turn(host, self.interval(host), self._clock, self._sleep, self.retry_after_cap)

    def interval(self, host: str) -> float:
        """The pause before a request to `host`: from fetch.yaml when configured, else the constructor's `pause`."""
        if not self._configured:
            return self.pause
        return self.config.host_interval_s.get(host, self.config.default_interval_s)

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
        time_left: Callable[[], float] | None = None,
    ) -> HttpResponse:
        """One GET, through the access ladder of D83 when the server refuses it (401, 403, 451, a bot challenge):
        rung two
        tries `alternates` (other official URLs of the same file), rung three the headless `browser`, rung four a copy
        staged in `minetl-ops/staged/` by the SHA-256 of the URL. The rung that answered is in the `x-minetl-rung`
        header, the URL in `x-minetl-url`, earlier refusals in `x-minetl-ladder`. A body over `max_bytes` is 413.
        With a `session` it is the browser rung: it is asked for the URL with its query, and once it has answered for a
        host, later GETs to that host go straight to it (byte ranges and posts stay plain).
        Never solves a CAPTCHA, logs in or takes credentials. With `byte_range` only the plain rung is climbed and
        the answer must be that part of the file (206); no more than the range's length is read of any answer, and the
        `UpstreamError` of another one carries its status and headers. With `to` the body is written there
        as it arrives, the reply's own body is empty, and the file is there only when the whole body is; a retry
        starts it again. Once `time_left` says no seconds are left, no retry is sent and no further rung is climbed."""
        log: list[str] = []
        parts = urllib.parse.urlsplit(url)
        rule = self.config.hosts.get(parts.netloc)
        if (
            rule
            and rule.runtime
            and rule.runtime != self.runtime
            and (not rule.runtime_paths or parts.path.startswith(rule.runtime_paths))
        ):
            raise RefusedError(
                f"{url}: this host answers only from runtime {rule.runtime!r} (fetch.yaml hosts); "
                f"run the Job there with `minetl run-on {rule.runtime}` (this process runs on {self.runtime!r})"
            )
        if byte_range is not None:
            part = {"Range": f"bytes={byte_range[0]}-{byte_range[1]}"}
            length = byte_range[1] - byte_range[0] + 1
            reply = self._attempt(
                "GET", url, None, params, validators, retries, max_bytes, part, length=length, time_left=time_left
            )
            if reply.status != 206:
                raise UpstreamError(
                    f"{parts.netloc} did not serve the byte range asked", status=reply.status, headers=reply.headers
                )
            return self._tag(reply, "plain", url, log)
        is_browsed = self._session is not None and self._session.answers(parts.netloc)
        if is_browsed:
            log.append("plain: not asked; the browser answers for this host")
        else:
            try:
                reply = self._attempt(
                    "GET", url, None, params, validators, retries, max_bytes, to=to, time_left=time_left
                )
                return self._tag(reply, "plain", url, log)
            except RefusedError as exc:
                log.append(f"plain: {exc}")
        for rung in self.config.ladder:
            if not is_browsed:  # nothing was refused yet: the browser itself is asked whether there is time
                _in_time(time_left, parts.netloc)
            if is_browsed and rung == "alternate_url":
                continue
            if rung == "alternate_url":
                for alt in alternates:
                    _in_time(time_left, parts.netloc)
                    try:
                        reply = self._attempt(
                            "GET", alt, None, None, None, retries, max_bytes, to=to, time_left=time_left
                        )
                        return self._tag(reply, rung, alt, log)
                    except RefusedError as exc:
                        log.append(f"alternate_url: {exc}")
            elif rung == "browser" and self._session is not None:
                try:
                    reply = self._browse(self._session, with_query(url, params), retries, max_bytes, to, time_left)
                    return self._tag(reply, rung, url, log)
                except RefusedError as exc:
                    log.append(f"browser: {exc}")
            elif rung == "browser":
                if self._browser is None:
                    log.append("browser: not available")
                    continue
                try:
                    with span("fetch browser", **{"minetl.rung": "browser"}):
                        body = self._browser.fetch(url, max_bytes=max_bytes or self.config.max_bytes)
                    return self._tag(self._whole(body, to), rung, url, log)
                except RefusedError as exc:
                    log.append(f"browser: {exc}")
            elif rung == "pinned":
                kept = (
                    self._pinned.get(staged_url_path(hashlib.sha256(url.encode()).hexdigest()))
                    if self._pinned
                    else None
                )
                if kept is None:
                    log.append("pinned: none staged")
                    continue
                return self._tag(self._whole(kept, to), rung, url, log)
        raise RefusedError(f"{url}: no rung of the ladder gave the file. " + "; ".join(log))

    def _browse(
        self,
        session: BrowserSession,
        url: str,
        retries: int | None,
        max_bytes: int | None,
        to: Path | None,
        time_left: Callable[[], float] | None = None,
    ) -> HttpResponse:
        """One GET by the browser session, with the shared retries of a transient failure, counted like any other."""
        host = urllib.parse.urlsplit(url).netloc
        tries = self._tries(retries)
        for attempt in range(tries):
            try:
                with self.turn(host), span("fetch browser", **{"minetl.rung": "browser"}):
                    _in_time(time_left, host)
                    self._count(host, "requests")
                    emit("http.request", 1, "request", host=host)
                    body = session.fetch(url, max_bytes=max_bytes or self.config.max_bytes, to=to)
            except NotAskedError:
                raise
            except TransientError as exc:
                is_left_alone = self.pace.left(host, self._clock()) > self.retry_after_cap
                if is_left_alone or attempt == tries - 1:
                    raise
                wait_s = self.delay(attempt)
                self._count(host, "retries")
                self._log(f"  retry {attempt + 1}/{tries - 1} after {exc}, in {wait_s:.0f}s")
                if not self._wait(wait_s, time_left):
                    raise
                continue
            size = len(body) if to is None else to.stat().st_size
            self._count(host, "bytes", size)
            emit("http.bytes", size, "byte", host=host)
            return HttpResponse(200, {}, body)
        raise AssertionError("unreachable")

    @staticmethod
    def _whole(body: bytes, to: Path | None) -> HttpResponse:
        """The reply for a body a later rung gave whole."""
        if to is None:
            return HttpResponse(200, {}, body)
        to.write_bytes(body)
        return HttpResponse(200, {}, b"")

    @staticmethod
    def _tag(reply: HttpResponse, rung: str, url: str, log: list[str]) -> HttpResponse:
        extra = {"x-minetl-rung": rung, "x-minetl-url": url, "x-minetl-ladder": " | ".join(log)}
        return HttpResponse(reply.status, {**reply.headers, **extra}, reply.body)

    def post(self, url: str, body: bytes, headers: Mapping[str, str]) -> HttpResponse:
        """One POST with the shared retries and pacing; a 4xx other than a refusal is an `UpstreamError` for
        the caller."""
        return self._attempt("POST", url, (body, dict(headers)), None, None, None, None)

    def _attempt(
        self,
        method: str,
        url: str,
        data: tuple[bytes, dict[str, str]] | None,
        params: Mapping[str, str | int] | None,
        validators: Validators | None,
        retries: int | None,
        max_bytes: int | None,
        extra: Mapping[str, str] | None = None,
        to: Path | None = None,
        *,
        length: int | None = None,
        time_left: Callable[[], float] | None = None,
    ) -> HttpResponse:
        """One request with retries. Every call is a span with `http.*` attributes and records `http.request` and
        `http.bytes` usage against the current scope, a refused call too."""
        host = urllib.parse.urlsplit(url).netloc
        response: HttpResponse | None = None
        size = 0
        try:
            with span(
                f"HTTP {method}",
                **{"http.request.method": method, "server.address": host, "url.full": url.split("?")[0]},
            ) as s:
                response, size = self._get(
                    url,
                    params,
                    validators,
                    retries,
                    max_bytes,
                    method,
                    data,
                    extra,
                    to,
                    length=length,
                    time_left=time_left,
                )
                s.set_attribute("http.response.status_code", response.status)
                s.set_attribute("http.response.body.size", size)
        finally:
            emit("http.request", 1, "request", host=host)
            if response is not None:
                emit("http.bytes", size, "byte", host=host)
        assert response is not None  # set unless `_get` raised
        if "x-amzn-waf-action" in response.headers:
            raise RefusedError(f"{host} answered with a bot challenge (HTTP {response.status}); not attempted further")
        return response

    def _get(
        self,
        url: str,
        params: Mapping[str, str | int] | None,
        validators: Validators | None,
        retries: int | None,
        max_bytes: int | None,
        method: str = "GET",
        data: tuple[bytes, dict[str, str]] | None = None,
        extra: Mapping[str, str] | None = None,
        to: Path | None = None,
        *,
        length: int | None = None,
        time_left: Callable[[], float] | None = None,
    ) -> tuple[HttpResponse, int]:
        """The reply and the bytes received (those of `to` when the body went there). `length` is all that is read of
        the body, whatever is sent."""
        url = with_query(url, params)
        host = urllib.parse.urlsplit(url).netloc
        headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "identity"}
        rule = self.config.hosts.get(host)
        if rule:
            headers.update(rule.headers)
        if data is not None:
            headers.update(data[1])
        headers.update(extra or {})
        if validators and validators.etag:
            headers["If-None-Match"] = validators.etag
        if validators and validators.last_modified:
            headers["If-Modified-Since"] = validators.last_modified
        tries = self._tries(retries)
        if not url.isascii():  # a service named in its own script; `urllib` sends ASCII alone, and `%` is kept as it is
            url = urllib.parse.quote(url, safe="%/:=&?~#+!$,;'@()*[]")
        for attempt in range(tries):
            retry_after: float | None = None
            failure: BaseException
            with self.turn(host):
                _in_time(time_left, host)
                try:
                    with self._open(
                        urllib.request.Request(url, data=data[0] if data else None, headers=headers, method=method)
                    ) as reply:
                        if length is not None:
                            body = _first(reply, length if max_bytes is None else min(length, max_bytes + 1))
                            size = len(body)
                        elif to is None:
                            body = reply.read() if max_bytes is None else _first(reply, max_bytes + 1)
                            size = len(body)
                        else:
                            body, size = b"", _receive(reply, to, max_bytes)
                        if max_bytes is not None and size > max_bytes:
                            raise _TooLarge(f"body is over {max_bytes} bytes ({host})")
                        status = reply.status
                        reply_headers = {k.lower(): v for k, v in cast("dict[str, str]", dict(reply.headers)).items()}
                    self._count(host, "requests")
                    self._count(host, "bytes", size)
                    return HttpResponse(status, reply_headers, body), size
                except _TooLarge as exc:
                    self._count(host, "requests")
                    raise UpstreamError(str(exc), status=413) from None
                except urllib.error.HTTPError as exc:
                    self._count(host, "requests")
                    if exc.code == 304 and validators:
                        self._count(host, "not_modified")
                        return HttpResponse(304, {k.lower(): v for k, v in exc.headers.items()}, b""), 0
                    failure = exc
                    retry_after = retry_after_seconds(exc.headers.get("Retry-After") if exc.headers else None)
                    if retry_after is not None and exc.code in TRANSIENT_STATUS:  # still alone with the host
                        self.pace.rest(host, self._clock() + retry_after)
                except _LocalWriteError as exc:
                    self._count(host, "requests")
                    raise exc.cause from None  # this machine's disk, not the publisher: no retry
                except Exception as exc:
                    self._count(host, "requests")
                    failure = exc
            transient = _is_transient_exc(failure)
            is_too_long = transient and retry_after is not None and retry_after > self.retry_after_cap
            if not transient or is_too_long or attempt == tries - 1:
                raise _typed(failure, host, transient, retry_after, is_too_long=is_too_long) from None
            wait_s = self.delay(attempt, retry_after)
            self._count(host, "retries")
            self._log(f"  retry {attempt + 1}/{tries - 1} after {_describe(failure)}, in {wait_s:.0f}s")
            if not self._wait(wait_s, time_left):
                raise _typed(failure, host, transient, retry_after) from None
        raise AssertionError("unreachable")

    def _wait(self, wait_s: float, time_left: Callable[[], float] | None) -> bool:
        """Sleep before a retry, no longer than the time that is left. Whether there is time to send it."""
        if time_left is None:
            self._sleep(wait_s)
            return True
        self._sleep(max(0.0, min(wait_s, time_left())))
        return time_left() > 0


def _in_time(time_left: Callable[[], float] | None, host: str) -> None:
    """Asked just before a request is sent, the host's pause over. A caller that gives no `time_left` has the time."""
    if time_left is not None and time_left() <= 0:
        raise NotAskedError(f"{host}: no time was left to ask")


def with_query(url: str, params: Mapping[str, str | int] | None) -> str:
    """The address that is asked for."""
    return f"{url}{'&' if '?' in url else '?'}{urllib.parse.urlencode(params)}" if params else url


class _TooLarge(Exception):
    """A response body past the caller's cap; never retried."""


class _LocalWriteError(Exception):
    def __init__(self, cause: OSError) -> None:
        super().__init__(str(cause))
        self.cause = cause


def _first(reply: _Reply, length: int) -> bytes:
    """The first `length` bytes of the body, and the connection dropped before them is an error, as `read()` has it."""
    said = reply.headers.get("Content-Length")
    body = reply.read(length)
    if said is not None and len(body) < min(length, int(said)):  # `read(n)` ends quietly
        raise http.client.IncompleteRead(body, min(length, int(said)) - len(body))
    return body


def _receive(reply: _Reply, to: Path, max_bytes: int | None) -> int:
    """Write the body to `to` as it arrives and return its length; `to` appears only when the body is whole."""
    part = to.with_name(f"{to.name}.part")
    length = reply.headers.get("Content-Length")
    size = 0
    try:
        with part.open("wb") as file:
            while chunk := reply.read(_CHUNK):
                size += len(chunk)
                if max_bytes is not None and size > max_bytes:
                    raise _TooLarge(f"body is over {max_bytes} bytes")
                try:
                    file.write(chunk)
                except OSError as exc:
                    raise _LocalWriteError(exc) from exc
        if length is not None and size < int(length):  # `read(n)` ends quietly when the connection drops
            raise http.client.IncompleteRead(b"", int(length) - size)
        part.replace(to)
    finally:
        part.unlink(missing_ok=True)
    return size


def _typed(
    failure: BaseException, host: str, transient: bool, retry_after: float | None, *, is_too_long: bool = False
) -> Exception:
    message = f"{_describe(failure)} ({host})"
    status = failure.code if isinstance(failure, urllib.error.HTTPError) else None
    if transient:
        is_unsent = isinstance(failure, urllib.error.URLError) and status is None  # raised before any answer is awaited
        if is_unsent or status == 429 or is_too_long:
            return HostAwayError(message, host=host, status=status, retry_after=retry_after)
        return TransientError(message, status=status)
    if status in REFUSED_STATUS:
        return RefusedError(message)
    reason = cast(object, failure.reason) if isinstance(failure, urllib.error.URLError) else failure
    if isinstance(reason, ssl.SSLCertVerificationError):
        return CertificateError(message)
    return UpstreamError(message, status=status)
