"""The source health sweep (`minetl probe`): does each catalogued source answer today?

One cheap look per source through the existing ports: the connector's `probe()` where the entry's kind has a connector,
else one plain GET of the entry's URL (`method` says which; an answering page is not a working connector). It asks
plainly: the access ladder of D83 is not climbed (`ladder=()`), so a refusal is reported as `refused` for the ladder to
take up later. Hosts are worked in parallel and the sources of one host one after another, through the one client.
Nothing is extracted, stored or published beyond the report.
"""

from __future__ import annotations

import csv
import json
import re
import threading
import time
import urllib.parse
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import pyarrow.parquet as pq

from minetl.connectors import registry
from minetl.connectors.ports import ConnectorContext, ConnectorSpec, Probe
from minetl.core.errors import ChangedShapeError, RefusedError, TransientError, UpstreamError
from minetl.core.http import FetchConfig, HostStats, HttpClient, HttpResponse, Validators
from minetl.core.objects import ObjectStore
from minetl.publish.stores import LocalObjectStore
from minetl.services.http import Client, Opener
from minetl.sources.catalogue import load_raw_entries

MAX_BYTES = 4 * 1024 * 1024  # a probe is cheap: a body past this shows the source answers, and is not read further
WORKERS = 8  # hosts asked at once
RASTER_CELL = (140, -21)  # south-west corner of a land tile, for asking a tiled raster grid for one real file
STATUSES = ("ok", "unreadable", "refused", "down", "timeout")
RETRIED = frozenset({"down", "timeout"})  # a refusal is not asked again, and an unreadable answer will not change


@dataclass(frozen=True)
class Target:
    id: str
    catalogue: str  # `sources` or `enrich`
    country: str
    admin1: str
    kind: str
    url: str
    crs: str | None
    options: Mapping[str, Any]
    licence: str
    redistribute: str


@dataclass(frozen=True)
class Result:
    id: str
    catalogue: str
    country: str
    admin1: str
    kind: str
    host: str
    method: str  # `connector` (its probe) or `url` (a plain GET of the entry's URL)
    status: str  # one of STATUSES
    reachable: bool
    error_class: str  # "" when ok
    detail: str
    http_status: int | None
    change_signal: str  # lastEditDate, metadata_modified, ETag, Last-Modified or none
    count: int | None
    latency_s: float
    licence: str
    redistribute: str
    attempts: int
    checked_at: str


def targets(catalog: Path, *, country: str | None, enrich: bool) -> list[Target]:
    """The catalogue entries to ask; `country` is an iso2 code, None for every country."""
    out: list[Target] = []
    for catalogue, folder in (("sources", "sources"), ("enrich", "enrich/sources")):
        if catalogue == "enrich" and not enrich:
            continue
        for source_id, body in load_raw_entries(catalog, folder).items():
            # YAML 1.1 reads Norway's unquoted `country: NO` as false
            code = "NO" if body.get("country") is False else str(body.get("country", ""))
            if country and code.lower() != country.lower():
                continue
            redistribute = body.get("redistribute")
            out.append(
                Target(
                    id=source_id,
                    catalogue=catalogue,
                    country=code,
                    admin1=str(body.get("admin1") or ""),
                    kind=str(body.get("kind", "")),
                    url=str(body.get("url", "")),
                    crs=str(body["crs"]) if body.get("crs") else None,
                    options=cast("dict[str, Any]", body.get("options") or {}),
                    licence=str(body.get("licence") or ""),
                    redistribute=str(redistribute).lower()
                    if isinstance(redistribute, bool)
                    else str(redistribute or ""),
                )
            )
    return out


class _Seen(threading.local):
    """What the client saw while the current thread asked one source."""

    def __init__(self) -> None:
        self.requests = 0
        self.status: int | None = None
        self.headers: Mapping[str, str] = {}  # of the first answer: the metadata or the document itself
        self.slept = 0.0
        self.api_error: int | None = None
        self.challenge = False

    def reset(self) -> None:
        self.__init__()


class _Capped:
    """The client a connector is handed here: the shared one, with every body capped and error bodies noticed."""

    def __init__(self, inner: HttpClient, seen: _Seen) -> None:
        self._inner, self._seen = inner, seen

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
        self._seen.requests += 1
        reply = self._inner.get(
            url,
            params,
            validators=validators,
            retries=0,
            max_bytes=min(max_bytes or MAX_BYTES, MAX_BYTES),
            alternates=alternates,
            byte_range=byte_range,
        )
        self._notice(reply.body)
        return reply

    def post(self, url: str, body: bytes, headers: Mapping[str, str]) -> HttpResponse:
        self._seen.requests += 1
        reply = self._inner.post(url, body, headers)
        self._notice(reply.body)
        return reply

    def stats(self) -> Mapping[str, HostStats]:
        return self._inner.stats()

    def _notice(self, body: bytes) -> None:
        """A refusal or an error served with status 200: a bot check page, or ArcGIS's `{"error": {"code": …}}`."""
        head = body[:4096]
        if b"<title>Just a moment" in head or (len(body) < 4096 and b"_Incapsula_Resource" in head):
            self._seen.challenge = True
        if head.lstrip()[:1] == b"{" and b'"error"' in head[:200]:
            try:
                error = cast("dict[str, Any]", json.loads(body)).get("error")
                self._seen.api_error = int(cast("dict[str, Any]", error)["code"]) if isinstance(error, dict) else None
            except (ValueError, KeyError, TypeError):
                pass


def _signal(kind: str, probe: Probe | None, headers: Mapping[str, str]) -> str:
    if probe is not None and probe.modified_at is not None:
        return "metadata_modified" if kind == "ckan" else "lastEditDate"
    if kind == "arcgis":
        return "none"  # ArcGIS etags change on every request (connectors/arcgis.py)
    if headers.get("etag"):
        return "ETag"
    return "Last-Modified" if headers.get("last-modified") else "none"


def _count(probe: Probe | None) -> int | None:
    found = re.findall(r"(?:count|rows)=(\d+)", (probe.fingerprint or "") if probe else "")
    return sum(int(n) for n in found) if found else None


def _transport_class(message: str) -> str:
    lower = message.lower()
    for needle, name in (
        ("timed out", "timeout"),
        ("timeout", "timeout"),
        ("certificate_verify_failed", "tls_certificate"),
        ("nodename nor servname", "dns"),
        ("name or service not known", "dns"),
        ("no address associated", "dns"),
        ("connection refused", "connection_refused"),
        ("connection reset", "connection_reset"),
        ("remotedisconnected", "connection_closed"),
        ("incompleteread", "cut_short"),
        ("ssl", "tls"),
    ):
        if needle in lower:
            return name
    return "network"


def classify(
    exc: BaseException | None, seen_status: int | None, api_error: int | None, challenge: bool
) -> tuple[str, str]:
    """(status, error class) of one look at a source."""
    if challenge:
        return "refused", "bot_challenge"
    if api_error in (401, 403, 498, 499):
        return "refused", f"token_required_{api_error}"
    if exc is None:
        return ("unreadable", f"api_error_{api_error}") if api_error else ("ok", "")
    message = str(exc)
    http = re.search(r"HTTP (\d{3})", message)
    if isinstance(exc, RefusedError):
        if "bot challenge" in message:
            return "refused", "bot_challenge"
        if "only from runtime" in message:
            return "refused", "runtime_only"
        return "refused", f"http_{http.group(1)}" if http else "refused"
    if isinstance(exc, TransientError):
        if http:
            return "down", f"http_{http.group(1)}"
        name = _transport_class(message)
        if name == "network" and seen_status is not None and seen_status < 300:
            return "unreadable", "not_json"  # the server answered, with something its connector cannot parse
        return ("timeout" if name == "timeout" else "down"), name
    if isinstance(exc, UpstreamError):
        status = exc.status
        if "redirect error" in message:
            return "down", "redirect_loop"
        # the body passed the cap, or a server ignored a byte range: either way it answered with the document
        if status in (200, 413) and seen_status is not None and seen_status < 300:
            return "ok", ""
        if status in (400, 405, 406, 415):
            return "unreadable", f"http_{status}"
        return "down", f"http_{status}" if status else _transport_class(message)
    if seen_status is not None and seen_status < 300:
        return "unreadable", f"api_error_{api_error}" if api_error else "changed_shape"
    return "down", type(exc).__name__


class _Sweep:
    def __init__(self, http: HttpClient, staging: ObjectStore, seen: _Seen) -> None:
        self.seen = seen
        self.http = _Capped(http, seen)
        self.staging = staging
        self._local = threading.local()

    @property
    def method(self) -> str:
        return cast("str", getattr(self._local, "method", "url"))

    @method.setter
    def method(self, value: str) -> None:
        self._local.method = value

    def look(self, target: Target) -> tuple[str, Probe | None]:
        """Ask once; returns the method used and the connector's probe, raising what the client or connector raised."""
        self.method = "url"
        if target.kind in registry.kinds() and "staged" not in target.options:
            try:
                connector = registry.build(
                    ConnectorSpec(
                        source_id=target.id, kind=target.kind, url=target.url, crs=target.crs, options=target.options
                    ),
                    ConnectorContext(http=self.http, staging=self.staging),
                )
            except ChangedShapeError:
                pass  # the entry does not describe the source well enough for its connector (planned entries)
            else:
                self.method = "connector"
                probe = connector.probe()
                if self.seen.requests:
                    return "connector", probe
                file_url = getattr(connector, "file_url", None)  # a tiled grid: ask for one tile
                if file_url is not None:
                    self.http.get(file_url(*RASTER_CELL), byte_range=(0, 1023))
                else:
                    self.http.get(target.url)
                self.method = "url"
                return "url", None
        self.http.get(target.url, {"f": "json"} if target.kind == "arcgis" else None)
        return "url", None

    def one(self, target: Target) -> Result:
        self.seen.reset()
        self.method, probe, failure = "url", None, None
        start = time.monotonic()
        templated = "{" in target.url  # a URL pattern (one file a month): there is no one address to ask
        try:
            if not templated:
                _, probe = self.look(target)
        except Exception as exc:  # a sweep reports every failure of every source and never stops at one
            failure = exc
        latency = max(0.0, time.monotonic() - start - self.seen.slept)
        status, error_class = classify(failure, self.seen.status, self.seen.api_error, self.seen.challenge)
        if templated:
            status, error_class = "unreadable", "templated_url"
        answered = self.seen.status is not None and self.seen.status < 500
        refused_status = re.fullmatch(r"http_(\d{3})", error_class)
        return Result(
            id=target.id,
            catalogue=target.catalogue,
            country=target.country,
            admin1=target.admin1,
            kind=target.kind,
            host=urllib.parse.urlsplit(target.url).netloc,
            method=self.method,
            status=status,
            reachable=status in ("ok", "unreadable") and answered,
            error_class=error_class,
            detail="" if failure is None else f"{type(failure).__name__}: {failure}"[:300],
            http_status=int(refused_status.group(1)) if refused_status else self.seen.status,
            change_signal=_signal(target.kind, probe, self.seen.headers) if status == "ok" else "none",
            count=_count(probe),
            latency_s=round(latency, 3),
            licence=target.licence,
            redistribute=target.redistribute,
            attempts=1,
            checked_at=datetime.now(UTC).isoformat(timespec="seconds"),
        )


def sweep(
    entries: Sequence[Target],
    *,
    config: FetchConfig,
    staging_root: Path,
    timeout: float = 30.0,
    retry_delay: float | None = 120.0,
    runtime: str | None = None,
    opener: Opener | None = None,
    sleep: Callable[[float], None] = time.sleep,
    log: Callable[[str], None] = lambda _: None,
) -> list[Result]:
    """Every entry's result, in the order given. The `down` and `timeout` ones are asked once more after `retry_delay`
    seconds (None: not at all)."""
    seen = _Seen()

    def paced(seconds: float) -> None:
        seen.slept += seconds
        sleep(seconds)

    def answered(status: int, headers: Mapping[str, str]) -> None:
        if seen.status is None or seen.status >= 300:
            seen.headers = headers
        seen.status = status

    kwargs: dict[str, Any] = {} if opener is None else {"opener": opener}
    client = Client(
        config=config.model_copy(update={"ladder": ()}),  # plain requests only: refusals are reported, not worked round
        timeout=timeout,
        retries=0,
        runtime=runtime,
        sleep=paced,
        on_response=answered,
        **kwargs,
    )
    run = _Sweep(client, LocalObjectStore(staging_root), seen)

    def by_host(items: Iterable[Target]) -> list[Result]:
        hosts: dict[str, list[Target]] = {}
        for item in items:
            hosts.setdefault(urllib.parse.urlsplit(item.url).netloc, []).append(item)

        def work(group: list[Target]) -> list[Result]:
            out = [run.one(t) for t in group]
            log(f"  {urllib.parse.urlsplit(group[0].url).netloc}: {sum(r.status == 'ok' for r in out)}/{len(out)} ok")
            return out

        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            return [r for group in pool.map(work, hosts.values()) for r in group]

    results = {(r.catalogue, r.id): r for r in by_host(entries)}
    again = [t for t in entries if results[(t.catalogue, t.id)].status in RETRIED]
    if again and retry_delay is not None:
        log(f"asking {len(again)} failed sources once more in {retry_delay:.0f}s")
        sleep(retry_delay)
        for r in by_host(again):
            results[(r.catalogue, r.id)] = replace(r, attempts=2)
    return [results[(t.catalogue, t.id)] for t in entries]


def write_report(results: Sequence[Result], folder: Path, name: str) -> tuple[Path, Path]:
    """`<folder>/<name>.parquet` and `.csv`, one row a source."""
    folder.mkdir(parents=True, exist_ok=True)
    rows = [asdict(r) for r in results]
    columns = list(Result.__dataclass_fields__)
    types = {
        "reachable": pa.bool_(),
        "http_status": pa.int32(),
        "count": pa.int64(),
        "latency_s": pa.float64(),
        "attempts": pa.int32(),
    }
    schema = pa.schema([(c, types.get(c, pa.string())) for c in columns])
    parquet, table = folder / f"{name}.parquet", folder / f"{name}.csv"
    pq.write_table(pa.Table.from_pylist(rows, schema=schema), parquet)  # pyright: ignore[reportUnknownMemberType]
    with table.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
    return parquet, table


def summary(results: Sequence[Result]) -> list[str]:
    """Counts by status, overall and by country and kind."""

    def line(label: str, rows: Sequence[Result]) -> str:
        counts = "  ".join(f"{s}={sum(r.status == s for r in rows)}" for s in STATUSES)
        return f"{label:<14} n={len(rows):<4} {counts}"

    out = [line("all", results)]
    for field in ("catalogue", "country", "kind"):
        out.append(f"-- by {field}")
        for value in sorted({str(getattr(r, field)) for r in results}):
            out.append(line(value, [r for r in results if getattr(r, field) == value]))
    return out


def run_probe(
    *,
    catalog: Path,
    root: Path,
    country: str | None,
    enrich: bool,
    timeout: float,
    retry_delay: float | None,
    runtime: str | None,
    log: Callable[[str], None],
) -> tuple[list[Result], Path]:
    """The command: sweep, write the report under `<root>/probe/`, return the results and the Parquet path."""
    from minetl.jobs.wiring import load_fetch_config

    results = sweep(
        targets(catalog, country=country, enrich=enrich),
        config=load_fetch_config(catalog),
        staging_root=root / "blobs" / "ops",
        timeout=timeout,
        retry_delay=retry_delay,
        runtime=runtime,
        log=log,
    )
    name = f"{datetime.now(UTC).strftime('%Y-%m-%dt%H%M%Sz')}-{country.lower() if country else 'all'}"
    parquet, _ = write_report(results, root / "probe", name)
    return results, parquet
