"""The usage ledger: append-only Parquet in the private `minetl-ops` bucket (ARCHITECTURE section 14).

Events are buffered and written as one new part file per flush, `ledger/<day>/<run>-<n>.parquet`, never rewritten.
The ledger prices events from the price book as it writes them; `reprice` writes corrected parts as a new
price-book version without touching the old ones (a roll-up reads the latest price of each event id).
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pyarrow as pa

from minetl.core.arrow import parquet_bytes, read_parquet_bytes
from minetl.core.objects import ObjectStore
from minetl.core.paths import LEDGER_PREFIX, ledger_part
from minetl.core.telemetry import UsageEvent
from minetl.usage.pricebook import PriceBook

PREFIX = LEDGER_PREFIX
SCHEMA = pa.schema(
    [
        ("event_id", pa.string()),
        ("at", pa.timestamp("us", tz="UTC")),
        ("trace_id", pa.string()),
        ("span_id", pa.string()),
        ("request", pa.string()),
        ("root_request", pa.string()),
        ("meter", pa.string()),
        ("quantity", pa.float64()),
        ("unit", pa.string()),
        ("model", pa.string()),
        ("price_book", pa.string()),
        ("cost", pa.decimal128(24, 10)),
        ("currency", pa.string()),
        ("consumer", pa.string()),
        ("targets", pa.list_(pa.string())),
        ("source_id", pa.string()),
        ("handler", pa.string()),
        ("facet", pa.string()),
        ("edition", pa.string()),
        ("artifact", pa.string()),
        ("cache", pa.string()),
    ]
)


def _row(e: UsageEvent) -> dict[str, Any]:
    a = e.attribution
    return {
        "event_id": e.event_id,
        "at": e.at,
        "trace_id": e.trace_id,
        "span_id": e.span_id,
        "request": a.request,
        "root_request": a.root_request or a.request,
        "meter": e.meter,
        "quantity": e.quantity,
        "unit": e.unit,
        "model": e.model,
        "price_book": e.price_book,
        "cost": None if e.cost is None else Decimal(e.cost),
        "currency": e.currency,
        "consumer": a.consumer,
        "targets": list(a.targets),
        "source_id": a.source_id,
        "handler": a.handler,
        "facet": a.facet,
        "edition": a.edition,
        "artifact": a.artifact,
        "cache": a.cache,
    }


class UsageLedger:
    """Implements `core.telemetry.UsageSink`. Thread-safe: an HTTP call may record from a worker thread."""

    def __init__(
        self,
        store: ObjectStore,
        prices: PriceBook,
        *,
        run_id: str,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._store, self._prices, self._run, self._now = store, prices, run_id, now
        self._buffer: list[UsageEvent] = []
        self._written: list[UsageEvent] = []
        self._parts = 0
        self._lock = threading.Lock()

    @property
    def prices(self) -> PriceBook:
        return self._prices

    def record(self, event: UsageEvent) -> None:
        cost = self._prices.cost(event.meter, event.quantity, event.model)
        priced = event.model_copy(
            update={
                "price_book": self._prices.version,
                "cost": None if cost is None else format(cost, "f"),
                "currency": self._prices.currency if cost is not None else None,
            }
        )
        with self._lock:
            self._buffer.append(priced)

    def spent(self, root_request: str) -> Decimal:
        """Priced spend so far of a request and its sub-requests, including events not yet flushed."""
        with self._lock:
            events = [*self._written, *self._buffer]
        return sum(
            (
                Decimal(e.cost)
                for e in events
                if e.cost is not None and (e.attribution.root_request or e.attribution.request) == root_request
            ),
            Decimal(0),
        )

    def spent_total(self, consumer: str | None, month: str | None) -> Decimal:
        """Priced spend recorded in this run (written or not), optionally of one consumer and one `YYYY-MM`."""
        with self._lock:
            events = [*self._written, *self._buffer]
        return sum(
            (
                Decimal(e.cost)
                for e in events
                if e.cost is not None
                and (consumer is None or e.attribution.consumer == consumer)
                and (month is None or f"{e.at:%Y-%m}" == month)
            ),
            Decimal(0),
        )

    def flush(self) -> str | None:
        """Write the buffer as one new part. Returns its path, or None when there was nothing to write."""
        with self._lock:
            events, self._buffer = self._buffer, []
            if not events:
                return None
            self._parts += 1
            part = self._parts
            self._written.extend(events)
        table = pa.Table.from_pylist([_row(e) for e in events], schema=SCHEMA)
        path = ledger_part(f"{self._now():%Y-%m-%d}", self._run, part)
        self._store.put(path, parquet_bytes(table, {}))  # a reused run id writes different bytes: StoreConflictError
        return path


def read_ledger(store: ObjectStore) -> pa.Table:
    """Every event of every part, the latest pricing of each event id winning. Empty table when there are none."""
    tables: list[pa.Table] = []
    for path in store.list(PREFIX):
        data = store.get(path)
        if data is not None:
            tables.append(read_parquet_bytes(data, SCHEMA))
    if not tables:
        return SCHEMA.empty_table()
    return pa.concat_tables(tables)


def events_of(ledger: UsageLedger, root_request: str) -> list[UsageEvent]:
    """The events of a request and its sub-requests recorded in this run (written or not yet)."""
    with ledger._lock:  # pyright: ignore[reportPrivateUsage]
        events = [*ledger._written, *ledger._buffer]  # pyright: ignore[reportPrivateUsage]
    return [e for e in events if (e.attribution.root_request or e.attribution.request) == root_request]
