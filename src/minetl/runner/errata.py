"""`errata`: what would become of each correction in the list, against the tables stored now. Reads, writes nothing.

A list is taken whole or not at all: each row meets `erratum.json`, no id is repeated and no pair is both linked and
unlinked, or the list is refused by the id and column of every fault. A guard is compared with the publisher's value
as decoded, never with what another erratum made of it, so the order of the rows means nothing. No message holds a
publisher's value; only `draft` shows one, the guard it is asked for.
"""

from __future__ import annotations

import csv
import io
import json
import uuid
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import astuple, dataclass, fields, replace
from datetime import date
from typing import Any, cast

import jsonschema
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import shapely

from minetl.connectors.file_tables import csv_table
from minetl.connectors.ports import DATA
from minetl.contracts import ContractError, jcs, plain, sha256_hex, table_resource, tables_prefix
from minetl.contracts.columns import FILE_ID
from minetl.contracts.paths import ERRATA_SOURCE
from minetl.contracts.records import SCHEMA_FOLDER, Erratum
from minetl.contracts.types import ErratumOp, ErratumState
from minetl.core.errors import ChangedShapeError
from minetl.store.files import Files

COLUMNS = tuple(f.name for f in fields(Erratum))
LONGEST = 200  # a longer text is given in a guard as its hash
HASHED = "sha256:"
SETTLED = (ErratumState.APPLIED, ErratumState.RECORDED)  # nothing for a person to do


class ErrataError(ValueError):
    """The list, or what a draft was asked for, cannot be used: a line for each fault, none with a publisher's value."""


@dataclass(frozen=True)
class Outcome:
    id: str
    state: ErratumState
    found: int  # how many records its key finds
    reason: str = ""  # why it is unmatched

    @property
    def needs_person(self) -> bool:
        return self.state not in SETTLED

    @property
    def line(self) -> str:
        return "  ".join(p for p in (f"{self.state:<9}", self.id, f"records={self.found}", self.reason) if p)


def count_line(outcomes: Sequence[Outcome]) -> str:
    counts = Counter(o.state for o in outcomes)
    return "   ".join(f"{state} {counts[state]}" for state in ErratumState if counts[state]) or "no errata"


# The list


def _faults(row: Mapping[str, str], schema: jsonschema.Draft202012Validator) -> Iterator[str]:
    """What is wrong with a row, by column. The validator's own messages are not used: they hold the value."""
    for error in cast("Iterator[Any]", schema.iter_errors(row)):  # pyright: ignore[reportUnknownMemberType]
        if error.validator == "required":
            yield from (f"{c} is missing" for c in error.validator_value if c not in row)
        elif error.validator == "enum":
            yield f"{error.path[0]} is not one of {', '.join(error.validator_value)}"
        elif error.validator == "maxLength":  # 0, the only one
            yield f"{error.path[0]} has to be blank for this op"
        else:
            yield f"{error.path[0]} is not in the form it has to have"


def _pair(e: Erratum) -> tuple[str | None, frozenset[str | None]]:
    return e.column, frozenset((f"{e.source}:{e.key}", e.value))


def errata_of(table: pa.Table) -> list[Erratum]:
    """The rows of a list, or `ErrataError` with every fault in it."""
    if set(table.column_names) != set(COLUMNS):
        raise ErrataError(f"the header has to be {','.join(COLUMNS)}")
    schema = jsonschema.Draft202012Validator(
        json.loads((SCHEMA_FOLDER / "erratum.json").read_text()),
        format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER,
    )
    rows = cast("list[dict[str, str | None]]", table.to_pylist())
    wrong = [
        f"{row['id'] or f'row {n}'}: {fault}"
        for n, row in enumerate(rows, 1)
        for fault in _faults({c: v for c, v in row.items() if v is not None}, schema)
    ]
    if wrong:
        raise ErrataError("\n".join(wrong))
    errata = [Erratum(**cast("dict[str, Any]", row)) for row in rows]
    wrong = [f"{i}: id is repeated" for i, n in Counter(e.id for e in errata).items() if n > 1]
    unlinked = {_pair(e): e.id for e in errata if e.op == ErratumOp.UNLINK}
    wrong += [
        f"{e.id}: value is the pair that {unlinked[_pair(e)]} unlinks"
        for e in errata
        if e.op == ErratumOp.LINK and _pair(e) in unlinked
    ]
    if wrong:
        raise ErrataError("\n".join(wrong))
    return errata


def read_list(body: bytes) -> list[Erratum]:
    """The errata of a CSV, as the connector would decode it."""
    try:
        return errata_of(csv_table(body))
    except (ChangedShapeError, csv.Error) as exc:
        raise ErrataError(str(exc)) from None
    except UnicodeDecodeError:
        raise ErrataError("the file is not UTF-8 text") from None


async def stored_list(store: Files) -> list[Erratum] | None:
    """The errata of the list in use, or None when none was ever landed: never the same as an empty one."""
    parts = await _parts(store, ERRATA_SOURCE, DATA)
    return errata_of(pa.concat_tables([p.read() for p in parts])) if parts else None


# The stored tables


async def _parts(store: Files, source: str, table: str) -> list[pq.ParquetFile]:
    paths = sorted(p for p in await store.list(tables_prefix(source)) if p.endswith(".parquet"))
    return [
        pq.ParquetFile(store.local_path(p) or io.BytesIO(await store.read(p)))
        for p in paths
        if table_resource(p) == table
    ]


class _Stored:
    """A source's stored table, read a column at a time and each once."""

    def __init__(self, parts: Sequence[pq.ParquetFile]) -> None:
        self.parts = parts
        self._schema = pa.unify_schemas([p.schema_arrow for p in parts], promote_options="permissive")
        self._columns: dict[str, pa.ChunkedArray] = {}

    def type_of(self, column: str) -> pa.DataType | None:
        return self._schema.field(column).type if column in self._schema.names else None

    def column(self, name: str) -> pa.ChunkedArray:
        """Its cells over every part; a part from before the column came has none."""
        if name not in self._columns:
            tables = [
                p.read(columns=[name]).select([name])
                if name in p.schema_arrow.names
                else pa.table({name: pa.nulls(p.metadata.num_rows)})
                for p in self.parts
            ]
            self._columns[name] = pa.concat_tables(tables, promote_options="permissive")[name]
        return self._columns[name]

    def rows(self, column: str, key: pa.Scalar) -> list[int]:
        """Where a column holds a value. A file of a collection that was fetched again is in more than one part, and
        only the rows of the last part that has it count (NAMING.md, "Collections")."""
        found = cast("list[int]", pc.indices_nonzero(pc.equal(self.column(column), key)).to_pylist())
        if len(found) < 2 or len(self.parts) == 1 or self.type_of(FILE_ID) is None:
            return found
        files = self.column(FILE_ID)
        part_of = [n for n, p in enumerate(self.parts) for _ in range(p.metadata.num_rows)]
        last: dict[Any, int] = {}
        for row, file in enumerate(files.to_pylist()):
            last[file] = part_of[row]
        return [row for row in found if part_of[row] == last[files[row].as_py()]]


def _text(cell: pa.Scalar) -> str:
    """A cell as the text a guard or a value gives it by: a geometry as WKT, an empty one as nothing."""
    value: Any = cell.as_py()
    if value is None:
        return ""
    if isinstance(value, bytes):
        try:
            return shapely.to_wkt(shapely.from_wkb(value), rounding_precision=-1)
        except shapely.errors.GEOSException:
            return value.hex()
    if pa.types.is_nested(cell.type):
        return jcs(plain(value)).decode()
    return str(cell.cast(pa.string()).as_py())


def _read(text: str, kind: pa.DataType) -> pa.Scalar | None:
    """A text as a value of a column's type, or None when it is not one."""
    try:
        if pa.types.is_binary(kind) or pa.types.is_large_binary(kind):
            return pa.scalar(shapely.to_wkb(shapely.from_wkt(text)), kind)
        return pa.scalar(text, pa.string()).cast(kind)
    except (pa.ArrowInvalid, pa.ArrowNotImplementedError, shapely.errors.GEOSException):
        return None


def _hashed(cell: pa.Scalar) -> str:
    """A long value as a guard gives it. A geometry is hashed as stored, so a new version of shapely changes none."""
    value: Any = cell.as_py()
    return HASHED + sha256_hex(value if isinstance(value, bytes) else _text(cell).encode())


def _is(cell: pa.Scalar, text: str) -> bool:
    """Whether a cell holds what a text says, both in the column's own type: 2015 is 2015.0 where it is a double."""
    said = _read(text, cell.type) if text else None
    return _text(cell) == (text if said is None else _text(said)) or (text.startswith(HASHED) and text == _hashed(cell))


# What becomes of an erratum


def _find(stored: _Stored | None, key_column: str, key: str, *others: str | None) -> tuple[list[int], str]:
    """The rows a key finds, and why they are not the one record wanted, if they are not."""
    if stored is None:
        return [], "no such table is stored"
    if (kind := stored.type_of(key_column)) is None:
        return [], f"no column {key_column}"
    wanted = _read(key, kind)
    found = [] if wanted is None else stored.rows(key_column, wanted)
    if len(found) != 1:
        return found, "the key finds more than one record" if found else "the key finds no record"
    missing = [c for c in others if c and stored.type_of(c) is None]
    return found, f"no column {missing[0]}" if missing else ""


def _look(e: Erratum, stored: _Stored | None) -> tuple[Outcome, int | None]:
    """An erratum on its own, and the row it is about: whether it conflicts with another is not yet known."""
    column = None if e.op in (ErratumOp.LINK, ErratumOp.UNLINK) else e.column  # theirs names a relation
    found, why = _find(stored, e.key_column, e.key, column, e.match_column)
    if why or stored is None:
        return Outcome(e.id, ErratumState.UNMATCHED, len(found), why), None
    row = found[0]

    def is_now(name: str, text: str | None) -> bool:
        return _is(stored.column(name)[row], text or "")

    if e.op == ErratumOp.REPLACE and column and e.value:
        kind = stored.type_of(column)
        if kind is None or _read(e.value, kind) is None:
            return Outcome(e.id, ErratumState.UNMATCHED, 1, f"value is not a {kind}"), None
    if e.op in (ErratumOp.REPLACE, ErratumOp.CLEAR) and column and is_now(column, e.value):
        return Outcome(e.id, ErratumState.ADOPTED, 1), None
    guard = e.match_column or column
    if guard is None or not is_now(guard, e.match_value):
        return Outcome(e.id, ErratumState.STALE, 1), None
    return Outcome(e.id, ErratumState.RECORDED if e.op == ErratumOp.NOTE else ErratumState.APPLIED, 1), row


async def _stored(store: Files, source: str, table: str) -> _Stored | None:
    parts = await _parts(store, source, table)
    return _Stored(parts) if parts else None


def _conflicts(used: Sequence[tuple[Erratum, int]]) -> set[str]:
    """The ids of the errata that would be used and get in one another's way, each with the row it is about, so that
    a record named by two different columns is one record."""
    cells = Counter((row, e.column) for e, row in used)
    records = Counter(row for _, row in used)
    excluded = {row for e, row in used if e.op == ErratumOp.EXCLUDE and records[row] > 1}
    return {e.id for e, row in used if row in excluded or cells[row, e.column] > 1}


async def check(errata: Sequence[Erratum], store: Files) -> list[Outcome]:
    """What would become of each erratum, in the order given."""
    out: dict[str, Outcome] = {}
    for at in sorted({(e.source, e.table) for e in errata}):  # one table in memory at a time
        stored = await _stored(store, *at)
        used: list[tuple[Erratum, int]] = []
        for e in errata:
            if (e.source, e.table) == at:
                out[e.id], row = _look(e, stored)
                if row is not None and e.op != ErratumOp.NOTE:
                    used.append((e, row))
        out |= {i: replace(out[i], state=ErratumState.CONFLICT) for i in _conflicts(used)}
    return [out[e.id] for e in errata]


async def draft(
    store: Files,
    source: str,
    table: str,
    key_column: str,
    key: str,
    column: str,
    reason: str,
    author: str,
    today: date,
) -> str:
    """A `note` on one cell as a CSV row of the list, its guard the publisher's value of now."""
    try:
        stored = await _stored(store, source, table)
    except ContractError as exc:
        raise ErrataError(str(exc)) from None
    found, why = _find(stored, key_column, key, column)
    if why or stored is None:
        raise ErrataError(why)
    cell = stored.column(column)[found[0]]
    text = _text(cell)
    erratum = Erratum(
        id=uuid.uuid4().hex[:12],  # not made from the key, which is a publisher's value: `errata` prints ids
        source=source,
        table=table,
        key_column=key_column,
        key=key,
        column=column,
        op=ErratumOp.NOTE,
        match_column=None,
        match_value=(_hashed(cell) if len(text) > LONGEST else text) or None,
        value=None,
        reason=reason,
        evidence=f"{source}:{key}",
        author=author,
        written_on=today.isoformat(),
    )
    out = io.StringIO()
    csv.writer(out).writerow(astuple(erratum))
    row = out.getvalue().removesuffix("\r\n")
    read_list(f"{','.join(COLUMNS)}\n{row}\n".encode())  # a blank reason or author is refused here
    return row
