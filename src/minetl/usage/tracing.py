"""OpenTelemetry setup for a Job: spans exported to Parquet in the private ops bucket, no paid backend.

`install()` sets one global SDK tracer provider with a `ParquetSpanExporter`; `flush()` writes the finished spans of
the run as one part `traces/<day>/<run>-<n>.parquet`. Attribute names are the OpenTelemetry semantic conventions the
instrumented code sets (`http.*`, `gen_ai.*`); nothing here renames them.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Sequence
from datetime import UTC, datetime

import pyarrow as pa
from opentelemetry import trace
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult

from minetl.core.arrow import parquet_bytes
from minetl.core.objects import ObjectStore
from minetl.core.paths import trace_part

SCHEMA = pa.schema(
    [
        ("trace_id", pa.string()),
        ("span_id", pa.string()),
        ("parent_span_id", pa.string()),
        ("name", pa.string()),
        ("start", pa.timestamp("ns", tz="UTC")),
        ("end", pa.timestamp("ns", tz="UTC")),
        ("status", pa.string()),
        ("attributes", pa.string()),  # JSON text of the span's attributes
    ]
)


def _ns(value: int | None) -> datetime:
    return datetime.fromtimestamp((value or 0) / 1e9, tz=UTC)


class ParquetSpanExporter(SpanExporter):
    def __init__(
        self, store: ObjectStore, run_id: str, now: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        self._store, self._run, self._now = store, run_id, now
        self._rows: list[dict[str, object]] = []
        self._parts = 0
        self._lock = threading.Lock()

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        rows: list[dict[str, object]] = []
        for s in spans:
            ctx = s.get_span_context()
            if ctx is None:
                continue
            rows.append(
                {
                    "trace_id": format(ctx.trace_id, "032x"),
                    "span_id": format(ctx.span_id, "016x"),
                    "parent_span_id": format(s.parent.span_id, "016x") if s.parent else None,
                    "name": s.name,
                    "start": _ns(s.start_time),
                    "end": _ns(s.end_time),
                    "status": s.status.status_code.name,
                    "attributes": json.dumps(dict(s.attributes or {}), sort_keys=True, default=str),
                }
            )
        with self._lock:
            self._rows.extend(rows)
        return SpanExportResult.SUCCESS

    def flush(self) -> str | None:
        with self._lock:
            rows, self._rows = self._rows, []
            if not rows:
                return None
            self._parts += 1
            part = self._parts
        path = trace_part(f"{self._now():%Y-%m-%d}", self._run, part)
        self._store.put(path, parquet_bytes(pa.Table.from_pylist(rows, schema=SCHEMA), {}), overwrite=False)
        return path

    def shutdown(self) -> None:
        self.flush()

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return True


def install(store: ObjectStore, run_id: str) -> ParquetSpanExporter:
    """Set the global tracer provider once per process. Calling it again returns an exporter on the same provider."""
    exporter = ParquetSpanExporter(store, run_id)
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    trace.set_tracer_provider(provider)
    return exporter
