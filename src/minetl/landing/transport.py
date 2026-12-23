"""The transport seam: every request of a connector goes through one `HttpClient`.

Retry with backoff, the pause per host, conditional requests and the access ladder (D83) are the existing client's
(`services/http.Client`); `Backoff` is how a source sets them, and a source overrides only what it needs. Three thin
wrappers make any connector replayable from stored bytes: `Recording` remembers the body of every request a
connector makes, `Needed` finds which of them a decode reads, and `Replay` answers those from stored bodies and
refuses anything else.

Places left for later policies, each a change to this file and to no connector: a circuit breaker per host and the
automatic tuning of `Limits` (S7, from the run rows), one in-flight call per identical request, and resuming a large
download by range after a break (S4; a broken one starts again now; resume matters more than parallel parts). Uploads to
Hugging Face are left to `huggingface_hub`, which already chunks, de-duplicates and runs in parallel.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import certifi

from minetl.contracts import jcs, sha256_hex
from minetl.contracts.states import Named
from minetl.core.errors import UpstreamError
from minetl.core.http import HostStats, HttpClient, HttpResponse, Validators
from minetl.landing.ports import ScratchFullError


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
            # some publishers chain to roots a machine's own store lacks (D173); added to it, never in its place
            "ca_files": (certifi.where(),),
        }


@dataclass(frozen=True)
class Limits:
    """How much of a publisher and of this machine a source may use at once. `None` means automatic: the base starts
    from the server's stated limit and a polite default and, from S7, tunes within the ceilings from the run rows.
    A value set in the catalogue (`options.limits`) turns tuning off for that option only. No connector sets its own.
    """

    requests_per_host: int | None = None  # concurrent requests; automatic starts at DEFAULT_REQUESTS_PER_HOST
    page_rows: int | None = None  # rows a request; a unit may take several requests, so this never moves a boundary
    buffer_units: int = 2  # units waiting between fetch and store: the bound on bodies held in memory
    max_scratch_bytes: int = 2 * 1024**3  # on disk for what waits to be stored; past it, error class `resource`
    cpu_workers: int | None = None

    @staticmethod
    def of(overrides: Mapping[str, Any] | None) -> Limits:
        return Limits(**dict(overrides or {}))


DEFAULT_REQUESTS_PER_HOST = 2
MAX_REQUESTS_PER_HOST = 4  # across every source on one host: many share one government server


def request_key(url: str, params: Mapping[str, str | int] | None, byte_range: tuple[int, int] | None = None) -> str:
    """One name for one request: the same URL, parameters and range give the same key, in any order."""
    return sha256_hex(
        jcs({"url": url, "params": {k: str(v) for k, v in (params or {}).items()}, "range": list(byte_range or ())})
    )


class Rung(Named):
    """The step of the access ladder the rebuild tells apart: the plain request, which is not recorded."""

    PLAIN = "plain"


def note_step(steps: set[str], reply: HttpResponse) -> None:
    """Add the step of the access ladder (D83) that gave `reply`, when it was not the plain request."""
    if (step := reply.headers.get("x-minetl-rung", Rung.PLAIN)) != Rung.PLAIN:
        steps.add(step)


class Recording:
    """An `HttpClient` that passes every call on and remembers the body of each successful GET, by request key."""

    def __init__(self, inner: HttpClient, max_scratch_bytes: int | None = None) -> None:
        self._inner = inner
        self._cap = max_scratch_bytes
        self.max_file_bytes: int | None = None  # the source's scratch cap, for a body written to a file
        self.bodies: dict[str, bytes] = {}
        self.byte_count = 0
        self.request_count = 0
        self.steps: set[str] = set()  # of the access ladder, other than the plain request, that answered
        self.is_closed = False  # set when nobody waits for the answers any more: a listing left behind stops here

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
    ) -> HttpResponse:
        if self.is_closed:
            raise RuntimeError("the listing was left; no more requests are made for it")
        extra: dict[str, Any] = {"byte_range": byte_range} if byte_range is not None else {}
        if to is not None:
            extra["to"] = to
        held = min((c for c in (self._cap, self.max_file_bytes if to else None) if c is not None), default=None)
        cap = min((c for c in (max_bytes, held) if c is not None), default=None)
        try:
            reply = self._inner.get(
                url, params, validators=validators, retries=retries, max_bytes=cap, alternates=alternates, **extra
            )
        except UpstreamError as exc:
            if exc.status == 413 and cap == held and cap != max_bytes:
                raise ScratchFullError(f"a body is over the {cap} bytes of scratch") from None
            raise
        self.request_count += 1
        note_step(self.steps, reply)
        self.byte_count += to.stat().st_size if to is not None and reply.status == 200 else len(reply.body)
        if to is None and reply.status in (200, 206):  # a body written to a file is kept as that file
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


class Needed:
    """An `HttpClient` for a trial decode: it answers from what was recorded, fetches what was not, and notes each
    request, so only the bodies a decode really reads are kept beside the pages."""

    def __init__(self, recording: Recording) -> None:
        self._recording = recording
        self.keys: set[str] = set()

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
    ) -> HttpResponse:
        if to is not None:
            raise RuntimeError("a decode tried to download a file")
        key = request_key(url, params, byte_range)
        self.keys.add(key)
        body = self._recording.bodies.get(key)
        if body is not None:
            return HttpResponse(206 if byte_range else 200, {}, body)
        return self._recording.get(url, params, retries=retries, max_bytes=max_bytes, byte_range=byte_range)

    def post(self, url: str, body: bytes, headers: Mapping[str, str]) -> HttpResponse:
        raise RuntimeError("a decode tried to send a request")

    def stats(self) -> Mapping[str, HostStats]:
        return self._recording.stats()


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
        to: Path | None = None,
    ) -> HttpResponse:
        if to is not None:
            raise RuntimeError("parse tried to download a file")
        body = self._bodies.get(request_key(url, params, byte_range))
        if body is None:
            raise RuntimeError("parse asked for a request that was not stored when the source was fetched")
        return HttpResponse(206 if byte_range else 200, {}, body)

    def post(self, url: str, body: bytes, headers: Mapping[str, str]) -> HttpResponse:
        raise RuntimeError("parse tried to send a request")

    def stats(self) -> Mapping[str, HostStats]:
        return {}
