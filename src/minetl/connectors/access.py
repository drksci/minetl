"""The `access` connector (D163): every table of a Microsoft Access database, exported with mdbtools, into the
`source/` layer as deterministic Parquet, one file a table, as a memoised CocoIndex component.

Layout under a local root (the same shape the Hub datasets and bucket take later):

    staged/<product>/<sha256>.zip         the pinned input (connectors/staged.py)
    source/<source_id>/<table>.parquet    one file a table; the original table name is in the file's metadata
    runs/<run id>.json                    the run record
    state/                                CocoIndex's database (memo keys, target state)

Schema fidelity: every Parquet field carries the Access type (`access_type`, e.g. "Numeric (6, 0)") and whether it
was required, in its metadata; types map to the nearest exact Arrow type (see `arrow_type`). NULL stays null and ""
stays ""; a day-zero date Access allows (1900-01-00) is null and counted in the file and the run record.
The connector rejects, rather than repairs, a table whose rows differ from `mdb-count`.
Determinism: rows in the tool's order, fixed row-group size, zstd, no timestamps in the file; the same database and
the same pyarrow and mdbtools versions give the same bytes (a run record says which).
"""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false, reportUnknownLambdaType=false, reportMissingTypeStubs=false
# (pyarrow and cocoindex ship partial types)
import hashlib
import io
import json
import pathlib
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

import cocoindex as coco
import pyarrow as pa
import pyarrow.parquet as pq
from cocoindex.connectors import localfs
from pydantic import BaseModel, ConfigDict, Field

from minetl.connectors import mdbtools
from minetl.connectors.mdbtools import Column
from minetl.connectors.staged import StagedFile, member_names, unpack_access
from minetl.core.errors import ChangedShapeError
from minetl.core.status import Outcome

VERSION = 1  # bump when the files made from the same database would differ: it is part of every memo key
ROW_GROUP = 50_000
_SLUG_RE = re.compile(r"[^a-z0-9]+")

# ---------------------------------------------------------------------------------------------------------------
# types and values


def arrow_type(access_type: str) -> pa.DataType:
    """The Arrow type that holds an Access column's values exactly. Anything unrecognised is kept as text, so a
    value is never lost to a wrong guess (the Access type stays in the field metadata either way)."""
    t = access_type.lower().strip()
    m = re.match(r"(?:numeric|decimal)\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)", t)
    if m:
        precision, scale = int(m.group(1)), int(m.group(2))
        if scale == 0 and precision <= 18:
            return pa.int64()
        if precision <= 38:
            return pa.decimal128(precision, scale)
        return pa.string()
    if t.startswith(("boolean", "bit", "yes/no")):
        return pa.bool_()
    if t.startswith(("byte", "integer", "long integer", "autonumber")):
        return pa.int64()
    if t.startswith("single"):
        return pa.float32()
    if t.startswith(("double", "real", "float")):
        return pa.float64()
    if t.startswith("currency"):
        return pa.decimal128(19, 4)
    if t.startswith(("datetime", "date", "time")):
        return pa.timestamp("s")
    if t.startswith(("ole", "binary", "long binary")):
        return pa.binary()
    return pa.string()  # text, memo, hyperlink, replication id


def _converter(typ: pa.DataType) -> Callable[[str], object]:
    if pa.types.is_boolean(typ):
        return lambda v: v not in ("0", "")
    if pa.types.is_integer(typ):
        return int
    if pa.types.is_floating(typ):
        return float
    if pa.types.is_decimal(typ):
        return Decimal
    if pa.types.is_timestamp(typ):
        return lambda v: datetime.strptime(v, mdbtools.DATE_FORMAT)
    if pa.types.is_binary(typ):
        return bytes.fromhex
    return lambda v: v


def table_schema(name: str, columns: list[str], declared: list[Column] | None) -> pa.Schema:
    by_name = {c.name: c for c in declared or []}
    fields = []
    for c in columns:
        d = by_name.get(c)
        meta = (
            {b"access_type": d.access_type.encode(), b"access_required": b"true" if d.required else b"false"}
            if d
            else {}
        )
        fields.append(pa.field(c, arrow_type(d.access_type) if d else pa.string(), metadata=meta))
    return pa.schema(
        fields, metadata={b"access_table": name.encode(), b"minetl_connector": f"access/{VERSION}".encode()}
    )


def slugs(names: list[str]) -> dict[str, str]:
    """A file name per table: lower case, `_` for anything else; a clash adds a short hash of the original name."""
    base = {n: _SLUG_RE.sub("_", n.lower()).strip("_") or "table" for n in names}
    seen: dict[str, int] = {}
    for s in base.values():
        seen[s] = seen.get(s, 0) + 1
    return {n: (s if seen[s] == 1 else f"{s}_{hashlib.sha256(n.encode()).hexdigest()[:8]}") for n, s in base.items()}


# ---------------------------------------------------------------------------------------------------------------
# one table to one Parquet file


@dataclass(frozen=True)
class Exported:
    table: str
    rows: int
    expected_rows: int
    data: bytes


def export_table(path: pathlib.Path, table: str, declared: list[Column] | None) -> Exported:
    """Export one table to Parquet bytes. Raises `ChangedShapeError` when the rows read differ from `mdb-count`."""
    expected = mdbtools.count(path, table)
    buf = io.BytesIO()
    writer: pq.ParquetWriter | None = None
    schema: pa.Schema | None = None
    converters: list[Callable[[str], object]] = []
    batch: list[list[object]] = []
    n = 0
    unrepresentable: dict[str, int] = {}

    def flush() -> None:
        nonlocal batch
        if batch and writer is not None and schema is not None:
            cols = [pa.array([r[i] for r in batch], type=f.type) for i, f in enumerate(schema)]
            writer.write_table(pa.Table.from_arrays(cols, schema=schema), row_group_size=ROW_GROUP)
        batch = []

    names = [c.name for c in declared] if declared else None
    for columns, values in mdbtools.rows(path, table, names):
        if writer is None:
            schema = sch = table_schema(table, columns, declared)
            converters = [_converter(sch.field(i).type) for i in range(len(columns))]
            writer = pq.ParquetWriter(buf, sch, compression="zstd", compression_level=3, version="2.6")
        row: list[object] = []
        for i, (cv, v) in enumerate(zip(converters, values, strict=True)):
            try:
                row.append(None if v is None else cv(v))
            except (ValueError, ArithmeticError) as e:
                if schema is not None and pa.types.is_timestamp(schema.field(i).type):
                    # Access keeps day-zero dates such as 1900-01-00 that no calendar holds: null, counted in the file
                    row.append(None)
                    name = schema.field(i).name
                    unrepresentable[name] = unrepresentable.get(name, 0) + 1
                    continue
                raise ChangedShapeError(f"{table}: a value does not fit its Access type ({type(e).__name__})") from None
        batch.append(row)
        n += 1
        if len(batch) >= ROW_GROUP:
            flush()
    if writer is None:  # no header, no rows: an empty table from its declared schema
        schema = table_schema(table, [c.name for c in declared or []], declared)
        writer = pq.ParquetWriter(buf, schema, compression="zstd", compression_level=3, version="2.6")
    flush()
    writer.add_key_value_metadata({"minetl_unrepresentable_dates": json.dumps(unrepresentable, sort_keys=True)})
    writer.close()
    if n != expected:
        raise ChangedShapeError(f"{table}: read {n} rows, mdb-count says {expected}")
    return Exported(table, n, expected, buf.getvalue())


# ---------------------------------------------------------------------------------------------------------------
# the CocoIndex component

MDB_PATH = coco.ContextKey[pathlib.Path]("minetl_access_mdb")
OUT_DIR = coco.ContextKey[pathlib.Path]("minetl_access_out")
SCHEMA_TEXT = coco.ContextKey[str]("minetl_access_schema")

# Per-process call log: tests read it to see which tables a run really exported.
EXPORTED: list[str] = []


@coco.fn(memo=True)
async def export_component(sha256: str, table: str, slug: str, version: int, target: localfs.DirTarget) -> None:
    """Memoised on the database hash, the table and the connector version: an unchanged database exports nothing."""
    path = coco.use_context(MDB_PATH)
    declared = mdbtools.parse_schema(coco.use_context(SCHEMA_TEXT)).get(table)
    out = export_table(path, table, declared)
    EXPORTED.append(table)
    target.declare_file(filename=pathlib.PurePath(f"{slug}.parquet"), content=out.data, create_parent_dirs=True)


@coco.fn
async def main(sha256: str, tables: dict[str, str]) -> None:
    target = await localfs.mount_dir_target(OUT_DIR)
    for table, slug in tables.items():
        await coco.mount(coco.component_subpath("table", slug), export_component, sha256, table, slug, VERSION, target)


# ---------------------------------------------------------------------------------------------------------------
# run record and driver


class TableRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    table: str
    file: str
    rows: int
    expected_rows: int
    columns: int
    bytes: int
    sha256: str
    unrepresentable_dates: dict[str, int] = Field(default_factory=dict)  # column -> day-zero dates written as null


class AccessRunRecord(BaseModel):
    """What one run of the connector did, read back from the files it left (so a memoised run reports the same)."""

    model_config = ConfigDict(frozen=True)

    source_id: str
    outcome: Outcome
    input_sha256: str
    input_bytes: int
    database: str  # the member's name inside the zip
    started_at: datetime
    seconds: float
    mdbtools: str
    pyarrow: str
    connector: str
    exported_this_run: int
    tables: list[TableRecord] = Field(default_factory=list)

    @property
    def total_rows(self) -> int:
        return sum(t.rows for t in self.tables)

    @property
    def total_bytes(self) -> int:
        return sum(t.bytes for t in self.tables)


def _record_table(out: pathlib.Path, table: str, slug: str, expected: dict[str, int]) -> TableRecord:
    p = out / f"{slug}.parquet"
    meta = pq.read_metadata(p)
    return TableRecord(
        table=table,
        file=p.name,
        rows=meta.num_rows,
        expected_rows=expected[table],
        columns=meta.num_columns,
        bytes=p.stat().st_size,
        sha256=hashlib.sha256(p.read_bytes()).hexdigest(),
        unrepresentable_dates=json.loads((meta.metadata or {}).get(b"minetl_unrepresentable_dates", b"{}")),
    )


def run_access(root: pathlib.Path, source_id: str, staged: StagedFile, *, member: int = 0) -> AccessRunRecord:
    """Export every table of the `member`-th Access database in the staged zip into `<root>/source/<source_id>/`."""
    started = datetime.now(UTC)
    t0 = time.monotonic()
    mdb = unpack_access(staged, root)[member]
    names = mdbtools.table_names(mdb)
    schema_text = mdbtools.schema_text(mdb)
    tables = slugs(names)
    out = root / "source" / source_id
    EXPORTED.clear()

    builder = coco.EnvironmentBuilder()
    builder.provide(MDB_PATH, mdb)
    builder.provide(OUT_DIR, out)
    builder.provide(SCHEMA_TEXT, schema_text)
    state = root / "state" / source_id
    state.mkdir(parents=True, exist_ok=True)
    env = coco.Environment(
        coco.Settings(db_path=state),
        name=f"access-{source_id}",
        context_provider=builder._context_provider,  # pyright: ignore[reportPrivateUsage]
    )
    try:
        coco.App(coco.AppConfig(name=source_id, environment=env), main, staged.sha256, tables).update_blocking()
    finally:
        env.close()

    expected = {n: mdbtools.count(mdb, n) for n in names}
    present = {n: s for n, s in tables.items() if (out / f"{s}.parquet").is_file()}  # a failed table left no file
    records = [_record_table(out, n, s, expected) for n, s in present.items()]
    bad = [r.table for r in records if r.rows != r.expected_rows]
    rec = AccessRunRecord(
        source_id=source_id,
        outcome=Outcome.FAILED if bad or len(present) != len(tables) else Outcome.OK,
        input_sha256=staged.sha256,
        input_bytes=staged.bytes,
        database=member_names(staged)[member],
        started_at=started,
        seconds=round(time.monotonic() - t0, 3),
        mdbtools=mdbtools.version(),
        pyarrow=pa.__version__,
        connector=f"access/{VERSION}",
        exported_this_run=len(EXPORTED),
        tables=records,
    )
    runs = root / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    (runs / f"{source_id}-{started:%Y%m%dT%H%M%S%f}.json").write_text(
        json.dumps(rec.model_dump(mode="json"), indent=1, sort_keys=True)
    )
    return rec


def _cli() -> None:  # python -m minetl.connectors.access <source_id> <zip> [--expect-sha256 H]
    import argparse

    from minetl.connectors.staged import default_root, stage

    ap = argparse.ArgumentParser(
        description="Stage a zip holding an Access database and export every table to source/."
    )
    ap.add_argument("source_id")
    ap.add_argument("zip", type=pathlib.Path)
    ap.add_argument("--expect-sha256")
    ap.add_argument("--root", type=pathlib.Path, default=default_root())
    a = ap.parse_args()
    rec = run_access(a.root, a.source_id, stage(a.root, a.source_id, a.zip, expect_sha256=a.expect_sha256))
    print(
        f"{rec.outcome}: {len(rec.tables)} tables, {rec.total_rows} rows, {rec.total_bytes} bytes, "
        f"{rec.seconds}s, {rec.exported_this_run} exported"
    )


if __name__ == "__main__":
    _cli()
