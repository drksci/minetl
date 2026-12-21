"""The HTTP client of the mirror (`ama.fetch`): one request at a time per host, retries with backoff, honest errors.

What it does, so a fetcher does not have to:
  - one request at a time per host (a lock per host) and a short pause between requests to the same host;
  - retries on transient failures (HTTP 408, 425, 429, 5xx, Cloudflare 52x; connection reset, refused, timed out,
    TLS handshake timeout, a response cut short, a JSON body that does not parse), with exponential backoff and
    jitter, honouring `Retry-After` (seconds or an HTTP date) up to a cap;
  - a per-request timeout (seconds per socket operation, as urllib means it);
  - conditional requests: `get(url, validators=...)` sends `If-None-Match` / `If-Modified-Since` and returns the
    304 to the caller;
  - counts requests, bytes and retries per host for the run summary.

Errors are `FetchError` with `.status` (HTTP status or None) and `.transient` (True when trying again later, or with a
smaller page, may succeed). A caller that can change the request (a pager that halves its page size) asks for fewer
retries with `retries=` and handles the `FetchError` itself.

TLS is always verified (`config.tls_context` adds a pinned intermediate for the one host of D70); the User-Agent
names the project and its repository, nothing personal (`acquire.UA`).
"""
from __future__ import annotations

import email.utils
import http.client
import json
import random
import socket
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable, NamedTuple

from .. import config
from . import UA

TRANSIENT_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504, 520, 521, 522, 523, 524})


class FetchError(Exception):
    def __init__(self, message: str, *, status: int | None = None, transient: bool = False, reason: str = "http"):
        super().__init__(message)
        self.status, self.transient, self.reason = status, transient, reason


class Response(NamedTuple):
    status: int
    headers: dict
    body: bytes


def retry_after_seconds(value: str | None, now: float | None = None) -> float | None:
    """`Retry-After` as seconds: a number of seconds, or an HTTP date (RFC 9110 10.2.3). None when absent or unreadable."""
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
    if when is None:
        return None
    return max(0.0, when.timestamp() - (time.time() if now is None else now))


def _is_transient_exc(e: BaseException) -> bool:
    if isinstance(e, urllib.error.HTTPError):
        return e.code in TRANSIENT_STATUS
    if isinstance(e, urllib.error.URLError):
        r = e.reason
        if isinstance(r, ssl.SSLCertVerificationError):
            return False  # a certificate that does not verify is not fixed by waiting (D70)
        return isinstance(r, (OSError, socket.timeout, TimeoutError, str))
    if isinstance(e, ssl.SSLCertVerificationError):
        return False
    return isinstance(e, (TimeoutError, socket.timeout, ConnectionError, http.client.IncompleteRead,
                          http.client.RemoteDisconnected, http.client.BadStatusLine, ssl.SSLError, OSError))


def _describe(e: BaseException) -> str:
    if isinstance(e, urllib.error.HTTPError):
        return f"HTTP {e.code} {e.reason}"
    if isinstance(e, urllib.error.URLError):
        return f"URLError: {e.reason}"
    return f"{type(e).__name__}: {e}"


class Client:
    def __init__(self, *, retries: int = 5, backoff: float = 2.0, max_backoff: float = 120.0, retry_after_cap: float = 600.0,
                 timeout: float = 120.0, pause: float = 0.5, sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic, rand: Callable[[], float] = random.random,
                 opener: Callable | None = None, log: Callable[[str], None] | None = None):
        self.retries, self.backoff, self.max_backoff, self.retry_after_cap = retries, backoff, max_backoff, retry_after_cap
        self.timeout, self.pause = timeout, pause
        self._sleep, self._clock, self._rand = sleep, clock, rand
        self._opener = opener or self._urlopen
        self._log = log or (lambda m: print(m, file=sys.stderr))
        self._locks: dict[str, threading.Lock] = {}
        self._last: dict[str, float] = {}
        self._guard = threading.Lock()
        self.stats: dict[str, dict[str, int]] = {}

    # -- plumbing ---------------------------------------------------------------------------------------------------

    @staticmethod
    def _urlopen(req: urllib.request.Request, timeout: float):
        return urllib.request.urlopen(req, timeout=timeout, context=config.tls_context(req.full_url))

    def _host_lock(self, host: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(host, threading.Lock())

    def _count(self, host: str, key: str, n: int = 1) -> None:
        s = self.stats.setdefault(host, {"requests": 0, "bytes": 0, "retries": 0, "not_modified": 0})
        s[key] += n

    def delay(self, attempt: int, retry_after: float | None = None) -> float:
        """Exponential backoff with jitter (half fixed, half random), or the server's `Retry-After` when it is longer."""
        base = min(self.max_backoff, self.backoff * 2**attempt)
        d = base / 2 + self._rand() * base / 2
        if retry_after is not None:
            d = max(d, min(retry_after, self.retry_after_cap))
        return d

    # -- requests ---------------------------------------------------------------------------------------------------

    def get(self, url: str, *, headers: dict | None = None, validators: dict | None = None, timeout: float | None = None,
            retries: int | None = None) -> Response:
        """A 200 (or 206), or a 304 when `validators` ({"etag", "last_modified"}) are given and the server agrees
        nothing changed. Anything else raises `FetchError` after the retries."""
        host = urllib.parse.urlsplit(url).netloc
        hdrs = {"User-Agent": UA, "Accept-Encoding": "identity", **(headers or {})}
        if validators:
            if validators.get("etag"):
                hdrs["If-None-Match"] = validators["etag"]
            if validators.get("last_modified"):
                hdrs["If-Modified-Since"] = validators["last_modified"]
        tries = (self.retries if retries is None else retries) + 1
        for attempt in range(tries):
            retry_after = None
            with self._host_lock(host):
                wait = self._last.get(host, -1e18) + self.pause - self._clock()
                if wait > 0:
                    self._sleep(wait)
                try:
                    req = urllib.request.Request(url, headers=hdrs)
                    with self._opener(req, timeout or self.timeout) as r:
                        body = r.read()
                        status = getattr(r, "status", 200)
                        rh = dict(r.headers.items()) if hasattr(r.headers, "items") else dict(r.headers)
                    self._count(host, "requests")
                    self._count(host, "bytes", len(body))
                    return Response(status, rh, body)
                except urllib.error.HTTPError as e:
                    self._count(host, "requests")
                    if e.code == 304 and validators:
                        self._count(host, "not_modified")
                        return Response(304, dict(e.headers.items()) if e.headers else {}, b"")
                    err, transient = e, e.code in TRANSIENT_STATUS
                    retry_after = retry_after_seconds(e.headers.get("Retry-After") if e.headers else None)
                except Exception as e:  # noqa: BLE001 - classified below; anything unknown is not retried
                    self._count(host, "requests")
                    err, transient = e, _is_transient_exc(e)
                finally:
                    self._last[host] = self._clock()
            status = err.code if isinstance(err, urllib.error.HTTPError) else None
            if not transient or attempt == tries - 1:
                raise FetchError(f"{_describe(err)} ({host})", status=status, transient=transient,
                                 reason="timeout" if _is_timeout(err) else "http") from None
            d = self.delay(attempt, retry_after)
            self._count(host, "retries")
            self._log(f"  retry {attempt + 1}/{tries - 1} after {_describe(err)}, in {d:.0f}s")
            self._sleep(d)
        raise AssertionError("unreachable")

    def get_json(self, url: str, **kw) -> dict:
        """`get` and parse JSON. A body that does not parse (a page cut short, an HTML error page from a proxy) is
        retried like a transient failure."""
        retries = self.retries if kw.get("retries") is None else kw["retries"]
        kw = {k: v for k, v in kw.items() if k != "retries"}
        for attempt in range(retries + 1):
            r = self.get(url, retries=retries, **kw)
            try:
                return json.loads(r.body)
            except ValueError as e:
                if attempt == retries:
                    raise FetchError(f"response is not JSON ({len(r.body)} bytes): {e}", status=r.status, transient=True,
                                     reason="bad_json") from None
                d = self.delay(attempt)
                self._log(f"  retry {attempt + 1}/{retries} after a body that is not JSON, in {d:.0f}s")
                self._sleep(d)
        raise AssertionError("unreachable")


def _is_timeout(e: BaseException) -> bool:
    if isinstance(e, urllib.error.HTTPError):
        return e.code in (408, 504, 524)
    if isinstance(e, urllib.error.URLError):
        e = e.reason if isinstance(e.reason, BaseException) else e
    return isinstance(e, (TimeoutError, socket.timeout)) or "timed out" in str(e).lower()
