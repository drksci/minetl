"""The transport seam: every request of a connector goes through one `HttpClient`.

Retry with backoff, the pause per host, conditional requests and the access ladder (D83) are the existing client's
(`services/http.Client`); `connectors.ports.Backoff` is how a source sets them, and a source overrides only what it
needs. Two thin wrappers go round the client: `Recording` counts the requests and caps the bodies of a source, and
`Replay` answers from stored bodies and refuses anything else.

Places left for later policies, each a change to this file and to no connector: a circuit breaker per host and the
automatic tuning of `Limits` (S7, from the run rows), one in-flight call per identical request, and resuming a large
download by range after a break (S4; a broken one starts again now; resume matters more than parallel parts). Uploads to
Hugging Face are left to `huggingface_hub`, which already chunks, de-duplicates and runs in parallel.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from minetl.contracts import jcs, sha256_hex
from minetl.contracts.states import Named
from minetl.core.errors import UpstreamError
from minetl.core.http import HostStats, HttpClient, HttpResponse, Validators
from minetl.landing.ports import ScratchFullError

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
    """An `HttpClient` that passes every call on, counts what came back and caps a body at the source's scratch."""

    def __init__(self, inner: HttpClient, max_scratch_bytes: int | None = None) -> None:
        self._inner = inner
        self._cap = max_scratch_bytes
        self.max_file_bytes: int | None = None  # the source's scratch cap, for a body written to a file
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
        return reply

    def post(self, url: str, body: bytes, headers: Mapping[str, str]) -> HttpResponse:
        return self._inner.post(url, body, headers)

    def stats(self) -> Mapping[str, HostStats]:
        return self._inner.stats()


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
