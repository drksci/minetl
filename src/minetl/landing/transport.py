"""The transport seam: every request of a connector goes through one `HttpClient`.

Retry with backoff, the pause per host, conditional requests and the access ladder (D83) are the existing client's
(`services/http.Client`); `connectors.ports.Backoff` is how a source sets them, and a source overrides only what it
needs. Two thin wrappers go round the client: `Recording` caps the bodies of a source, and
`Replay` answers from stored bodies and refuses anything else. A pin (`pins.py`) is what a `Recording` kept,
answered again by a `Replay`.

Places left for later policies, each a change to this file and to no connector: a circuit breaker per host (S7, from
the run rows), one in-flight call per identical request, and resuming a large
download by range after a break (S4; a broken one starts again now; resume matters more than parallel parts). Uploads to
Hugging Face are left to `huggingface_hub`, which already chunks, de-duplicates and runs in parallel.
"""

from __future__ import annotations

import asyncio
import contextlib
import math
import urllib.parse
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from minetl.contracts import jcs, sha256_hex
from minetl.contracts.states import Named
from minetl.core.errors import NotAskedError, UpstreamError
from minetl.core.http import HostStats, HttpClient, HttpResponse, Validators
from minetl.landing.ports import ScratchFullError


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


async def to_its_end[**P, T](close: Callable[[], None], work: Callable[P, T], *args: P.args, **kw: P.kwargs) -> T:
    """`work` on a thread. A caller who is cancelled still waits for it, after `close` has told it to stop asking: what
    it holds is not opened again, nor its host given on, while a request of it is under way."""
    task = asyncio.ensure_future(asyncio.to_thread(work, *args, **kw))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        close()
        while not task.done():
            with contextlib.suppress(asyncio.CancelledError):
                await asyncio.wait({task})
        raise


class Recording:
    """An `HttpClient` that passes every call on, notes what came back and caps a body at the source's scratch."""

    def __init__(
        self,
        inner: HttpClient,
        max_scratch_bytes: int | None = None,
        *,
        keep: bool = False,
        deadline: datetime | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        """`keep` keeps every answer by its request, for a pin. After `deadline` nothing more is asked,
        though the first request always is, so that every attempt gets somewhere."""
        self._deadline, self._now, self._has_asked = deadline, now, False
        self._inner = inner
        self.answers: dict[str, HttpResponse] | None = {} if keep else None
        self._cap = max_scratch_bytes
        self.max_file_bytes: int | None = None  # the source's scratch cap, for a body written to a file
        self.steps: set[str] = set()  # of the access ladder, other than the plain request, that answered
        self.is_closed = False  # set when nobody waits for the answers any more: a listing left behind stops here

    @property
    def is_over(self) -> bool:
        """Whether the time is up."""
        return self._deadline is not None and self._has_asked and self._now() >= self._deadline

    def _until_deadline(self) -> Callable[[], float]:
        """What the client asks before it sends anything. Its first question about the first request is answered yes."""
        spared = iter(() if self._has_asked else (math.inf,))
        return lambda: next(spared, None) or self._time_left()

    def _time_left(self) -> float:
        if self.is_closed or self._deadline is None:
            return 0.0
        return (self._deadline - self._now()).total_seconds()

    def close(self) -> None:
        self.is_closed = True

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
            raise NotAskedError("the source was left; no more requests are made for it")
        if self.is_over:
            raise NotAskedError("the source's time cap has passed; no more requests are made for it")
        extra: dict[str, Any] = {"byte_range": byte_range} if byte_range is not None else {}
        if to is not None:
            extra["to"] = to
        if self._deadline is not None:  # so that the client sends nothing after it either, a retry or after a pause
            extra["time_left"] = self._until_deadline()
        self._has_asked = True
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
        key = request_key(url, params, byte_range)
        if self.answers is not None and (reply.status != 304 or key not in self.answers):  # a 304 has no body
            self.answers[key] = reply._replace(body=to.read_bytes()) if to and reply.status == 200 else reply
        note_step(self.steps, reply)
        return reply

    def post(self, url: str, body: bytes, headers: Mapping[str, str]) -> HttpResponse:
        return self._inner.post(url, body, headers)

    def stats(self) -> Mapping[str, HostStats]:
        return self._inner.stats()


class Replay:
    """An `HttpClient` that answers only from stored bodies. Anything else is a request that must not be made. With a
    pin's `answers`, the status and headers each request got, a download is written to its file."""

    def __init__(
        self, bodies: Mapping[str, bytes], answers: Mapping[str, tuple[int, Mapping[str, str]]] | None = None
    ) -> None:
        self._bodies, self._answers = bodies, answers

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
        if to is not None and self._answers is None:
            raise RuntimeError("parse tried to download a file")
        key = request_key(url, params, byte_range)
        body = self._bodies.get(key)
        if body is None:
            host = urllib.parse.urlsplit(url).netloc
            raise RuntimeError(f"a request to {host} that was not stored when the source was fetched")
        said: tuple[int, Mapping[str, str]] = (206 if byte_range else 200, {})
        status, headers = said if self._answers is None else self._answers[key]
        if to is None:
            return HttpResponse(status, headers, body)
        to.write_bytes(body)
        return HttpResponse(status, headers, b"")

    def post(self, url: str, body: bytes, headers: Mapping[str, str]) -> HttpResponse:
        raise RuntimeError("parse tried to send a request")

    def stats(self) -> Mapping[str, HostStats]:
        return {}
