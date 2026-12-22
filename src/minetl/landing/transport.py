"""The transport seam: every request of a connector goes through one `HttpClient`.

Retry with backoff, the pause per host, conditional requests and the access ladder (D83) are the existing client's
(`services/http.Client`); `Backoff` is how a source sets them, and a source overrides only what it needs. Two thin
wrappers make any connector replayable from stored bytes: `Recording` keeps the body of every request a connector
makes while it lists, and `Replay` answers the same requests from those bodies and refuses anything else.

Places left for later policies, each a change to this file and to no connector: a circuit breaker per host (S7, from
the run rows), one in-flight call per identical request, a scratch cap for large bodies (S2).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from minetl.contracts import jcs, sha256_hex
from minetl.core.http import HostStats, HttpClient, HttpResponse, Validators


@dataclass(frozen=True)
class Backoff:
    """How hard to try a publisher. The defaults suit a public government server; `options.backoff` of a catalogue
    entry overrides single values. A refusal or a changed shape is never retried."""

    attempts: int = 5
    first_delay_s: float = 2.0
    max_delay_s: float = 120.0
    retry_after_cap_s: float = 600.0  # a server's Retry-After is honoured up to this
    timeout_s: float = 120.0
    pause_s: float = 0.5  # between two requests to one host
    breaker_after: int = 3  # failed runs in a row before a source is tried less often (S7)
    breaker_max_wait_s: float = 86_400.0

    @staticmethod
    def of(overrides: Mapping[str, Any] | None) -> Backoff:
        return Backoff(**dict(overrides or {}))

    def client_arguments(self) -> dict[str, Any]:
        """The keyword arguments of `services.http.Client` that say the same thing."""
        return {
            "retries": self.attempts,
            "backoff": self.first_delay_s,
            "max_backoff": self.max_delay_s,
            "retry_after_cap": self.retry_after_cap_s,
            "timeout": self.timeout_s,
            "pause": self.pause_s,
        }


def request_key(
    url: str, params: Mapping[str, str | int] | None, byte_range: tuple[int, int] | None = None
) -> str:
    """One name for one request: the same URL, parameters and range give the same key, in any order."""
    return sha256_hex(
        jcs({"url": url, "params": {k: str(v) for k, v in (params or {}).items()}, "range": list(byte_range or ())})
    )


class Recording:
    """An `HttpClient` that passes every call on and remembers the body of each successful GET, by request key."""

    def __init__(self, inner: HttpClient) -> None:
        self._inner = inner
        self.bodies: dict[str, bytes] = {}
        self.byte_count = 0
        self.request_count = 0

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
    ) -> HttpResponse:
        extra: dict[str, Any] = {"byte_range": byte_range} if byte_range is not None else {}
        reply = self._inner.get(
            url, params, validators=validators, retries=retries, max_bytes=max_bytes, alternates=alternates, **extra
        )
        self.request_count += 1
        self.byte_count += len(reply.body)
        if reply.status in (200, 206):
            self.bodies[request_key(url, params, byte_range)] = reply.body
        return reply

    def post(self, url: str, body: bytes, headers: Mapping[str, str]) -> HttpResponse:
        return self._inner.post(url, body, headers)

    def stats(self) -> Mapping[str, HostStats]:
        return self._inner.stats()

    def forget(self, body: bytes) -> None:
        """Drop a remembered body that is being kept as a page anyway."""
        for key in [k for k, v in self.bodies.items() if v is body or v == body]:
            del self.bodies[key]


class Replay:
    """An `HttpClient` that answers only from stored bodies. Anything else is a request a parse must not make."""

    def __init__(self, bodies: Mapping[str, bytes]) -> None:
        self._bodies = bodies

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
    ) -> HttpResponse:
        body = self._bodies.get(request_key(url, params, byte_range))
        if body is None:
            raise RuntimeError("parse asked for a request that was not stored when the source was fetched")
        return HttpResponse(206 if byte_range else 200, {}, body)

    def post(self, url: str, body: bytes, headers: Mapping[str, str]) -> HttpResponse:
        raise RuntimeError("parse tried to send a request")

    def stats(self) -> Mapping[str, HostStats]:
        return {}
