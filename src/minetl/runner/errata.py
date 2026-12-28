"""`errata`: what would become of each correction in the list, against the tables stored now. Reads, writes nothing.

A list is taken whole or not at all (`contracts.rows`): it is refused by the id and column of every fault. A guard is
compared with the publisher's value as decoded, never with what another erratum made of it, so the order of the rows
means nothing. No message holds a publisher's value; only `draft` shows one, the guard it is asked for.
"""

from __future__ import annotations

import csv
import io
import re
import uuid
from collections import Counter
from collections.abc import Sequence
from dataclasses import astuple, dataclass, fields, replace
from datetime import date
from typing import Any, cast

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import shapely

from minetl.connectors.file_tables import csv_table
from minetl.connectors.ports import DATA
from minetl.contracts import ContractError, jcs, plain, sha256_hex
from minetl.contracts.columns import FILE_ID
from minetl.contracts.paths import ERRATA_SOURCE
from minetl.contracts.records import ERRATUM, Erratum
from minetl.contracts.rows import row_faults
from minetl.contracts.types import ErratumOp, ErratumState
from minetl.core.errors import ChangedShapeError
from minetl.store.files import Files
from minetl.store.tables import as_read, open_parts

COLUMNS = tuple(f.name for f in fields(Erratum))
LONGEST = 200  # a longer text is given in a guard as its hash
HASHED = "sha256:"
PAIRS = (ErratumOp.LINK, ErratumOp.UNLINK)  # these name a relation and a pair, not a column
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


def errata_of(table: pa.Table) -> list[Erratum]:
    """The rows of a list, or `ErrataError` with every fault in it."""
    rows: list[dict[str, Any]] = table.to_pylist()
    if faults := row_faults(ERRATUM, table.column_names, rows):
        raise ErrataError("\n".join(faults))
    return [Erratum(**row) for row in rows]


def why_undecoded(exc: Exception) -> str:
    """Why a list of ours cannot be decoded, in our words."""
    if isinstance(exc, UnicodeDecodeError):
        return "the file is not UTF-8 text"
    return str(exc) if isinstance(exc, (ChangedShapeError, csv.Error)) else type(exc).__name__


def read_list(body: bytes) -> list[Erratum]:
    """The errata of a CSV, as the connector would decode it."""
    try:
        return errata_of(csv_table(body))
    except (ChangedShapeError, csv.Error, UnicodeDecodeError) as exc:
        raise ErrataError(why_undecoded(exc)) from None


async def stored_list(store: Files) -> list[Erratum] | None:
    """The errata of the list in use, or None when none was ever landed: never the same as an empty one."""
    parts = await open_parts(store, ERRATA_SOURCE, DATA)
    return errata_of(as_read(pa.concat_tables([p.read() for p in parts]))) if parts else None


# The stored tables


class _Stored:
    """A source's stored table. The columns that find a record are read whole and each once; of any other, only the row
    group that holds the record, so a table's geometry is never in memory together."""

    def __init__(self, parts: Sequence[pq.ParquetFile]) -> None:
        self.parts = parts
        self._schema = pa.unify_schemas([p.schema_arrow for p in parts], promote_options="permissive")
        self._columns: dict[str, pa.ChunkedArray] = {}

    def type_of(self, column: str) -> pa.DataType | None:
        return self._schema.field(column).type if column in self._schema.names else None

    def _column(self, name: str) -> pa.ChunkedArray:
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

    def cell(self, name: str, row: int) -> pa.Scalar:
        """The cell of one row, counted over every part."""
        kind = self.type_of(name)
        for part in self.parts:
            for group in range(part.num_row_groups):
                count = part.metadata.row_group(group).num_rows
                if row < count:
                    if name not in part.schema_arrow.names:
                        return pa.scalar(None, kind)
                    cell = part.read_row_group(group, columns=[name])[name][row]
                    return cell if cell.type == kind else cell.cast(kind)
                row -= count
        raise IndexError(name)

    def rows(self, column: str, key: pa.Scalar) -> list[int]:
        """Where a column holds a value. A file of a collection that was fetched again is in more than one part, and
        only the rows of the last part that has it count (NAMING.md, "Collections")."""
        found = cast("list[int]", pc.indices_nonzero(pc.equal(self._column(column), key)).to_pylist())
        if not found or len(self.parts) == 1 or self.type_of(FILE_ID) is None:
            return found
        files = self._column(FILE_ID)
        part_of = [n for n, p in enumerate(self.parts) for _ in range(p.metadata.num_rows)]
        last: dict[Any, int] = {}
        for row, file in enumerate(files.to_pylist()):
            last[file] = part_of[row]
        return [row for row in found if part_of[row] == last[files[row].as_py()]]


def _bytes(cell: pa.Scalar) -> bytes | None:
    kind = cell.type
    is_bytes = pa.types.is_binary(kind) or pa.types.is_large_binary(kind) or pa.types.is_fixed_size_binary(kind)
    return cast("bytes | None", cell.as_py()) if is_bytes else None


def _text(cell: pa.Scalar) -> str:
    """A cell as the text a guard or a value gives it by: a geometry as WKT, an empty one as nothing. Arrow writes the
    text, because Python has no date past the year 9999."""
    if not cell.is_valid:
        return ""
    if (body := _bytes(cell)) is not None:
        try:
            return shapely.to_wkt(shapely.from_wkb(body), rounding_precision=-1)
        except shapely.errors.GEOSException:
            return body.hex()
    if pa.types.is_nested(cell.type):
        return jcs(plain(cell.as_py())).decode()
    return str(cell.cast(pa.string()).as_py())


def _read(text: str, kind: pa.DataType) -> pa.Scalar | None:
    """A text as a value of a column's type, or None when it is not one. 5.0 is a whole number, and a time that names
    no zone is in the column's."""
    if pa.types.is_integer(kind):
        text = re.sub(r"\.0+\Z", "", text)
    try:
        if pa.types.is_binary(kind) or pa.types.is_large_binary(kind):
            return pa.scalar(shapely.to_wkb(shapely.from_wkt(text)), kind)
        said = pa.scalar(text, pa.string())
        if pa.types.is_timestamp(kind) and kind.tz:
            try:
                return said.cast(kind)
            except pa.ArrowInvalid:
                local: Any = said.cast(pa.timestamp(kind.unit))
                return cast("pa.Scalar", pc.assume_timezone(local, kind.tz))
        return said.cast(kind)
    except (pa.ArrowInvalid, pa.ArrowNotImplementedError, shapely.errors.GEOSException):
        return None


def _hashed(cell: pa.Scalar) -> str:
    """A long value as a guard gives it. A geometry is hashed as stored, so a new version of shapely changes none."""
    body = _bytes(cell)
    return HASHED + sha256_hex(_text(cell).encode() if body is None else body)


def _is(cell: pa.Scalar, text: str) -> bool:
    """Whether a cell holds what a text says, both in the column's own type: 2015 is 2015.0 where it is a double."""
    said = _read(text, cell.type) if text else None
    return _text(cell) == (text if said is None else _text(said)) or (text.startswith(HASHED) and text == _hashed(cell))


# What becomes of an erratum


def _no_column(name: str) -> str:
    return f"no column {name if name.isprintable() else ascii(name)}"


def _find(stored: _Stored | None, key_column: str, key: str, *others: str | None) -> tuple[list[int], str]:
    """The rows a key finds, and why they are not the one record wanted, if they are not."""
    if stored is None:
        return [], "no such table is stored"
    if (kind := stored.type_of(key_column)) is None:
        return [], _no_column(key_column)
    wanted = _read(key, kind)
    found = [] if wanted is None else stored.rows(key_column, wanted)
    if len(found) != 1:
        return found, "the key finds more than one record" if found else "the key finds no record"
    missing = [c for c in others if c and stored.type_of(c) is None]
    return found, _no_column(missing[0]) if missing else ""


def _look(e: Erratum, stored: _Stored | None) -> tuple[Outcome, int | None]:
    """An erratum on its own, and the row it is about: whether it conflicts with another is not yet known."""
    column = None if e.op in PAIRS else e.column  # theirs names a relation
    found, why = _find(stored, e.key_column, e.key, column, e.match_column)
    if why or stored is None:
        return Outcome(e.id, ErratumState.UNMATCHED, len(found), why), None
    row = found[0]

    def is_now(name: str, text: str | None) -> bool:
        return _is(stored.cell(name, row), text or "")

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


def _failed(e: Erratum, exc: Exception) -> Outcome:
    """What cannot be compared is a state too: no erratum ends a run."""
    return Outcome(e.id, ErratumState.UNMATCHED, 0, f"the stored table cannot be compared: {type(exc).__name__}")


async def _stored(store: Files, source: str, table: str) -> _Stored | None:
    parts = await open_parts(store, source, table)
    return _Stored(parts) if parts else None


def _says(e: Erratum) -> tuple[str | None, str | None]:
    """What of a record at most one erratum may say: a cell, or for a `link` or `unlink` the pair it names."""
    return e.column, e.value if e.op in PAIRS else None


def _conflicts(used: Sequence[tuple[Erratum, int]]) -> set[str]:
    """The ids of the errata that would be used and get in one another's way, each with the row it is about, so that
    a record named by two different columns is one record."""
    said = Counter((row, _says(e)) for e, row in used)
    records = Counter(row for _, row in used)
    excluded = {row for e, row in used if e.op == ErratumOp.EXCLUDE and records[row] > 1}
    return {e.id for e, row in used if row in excluded or said[row, _says(e)] > 1}


async def check(errata: Sequence[Erratum], store: Files) -> list[Outcome]:
    """What would become of each erratum, in the order given."""
    out: dict[str, Outcome] = {}
    for at in sorted({(e.source, e.table) for e in errata}):  # one table in memory at a time
        mine = [e for e in errata if (e.source, e.table) == at]
        try:
            stored = await _stored(store, *at)
        except Exception as exc:
            out |= {e.id: _failed(e, exc) for e in mine}
            continue
        used: list[tuple[Erratum, int]] = []
        for e in mine:
            try:
                out[e.id], row = _look(e, stored)
            except Exception as exc:
                out[e.id], row = _failed(e, exc), None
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
    value: str | None = None,
) -> str:
    """A list of one erratum on one cell, its guard the publisher's value of now: a `replace` where a `value` is given,
    else a `note`."""
    try:
        stored = await _stored(store, source, table)
    except ContractError as exc:
        raise ErrataError(str(exc)) from None
    found, why = _find(stored, key_column, key, column)
    if why or stored is None:
        raise ErrataError(why)
    cell = stored.cell(column, found[0])
    try:
        text = _text(cell)
    except (ValueError, OverflowError) as exc:
        raise ErrataError(f"the cell cannot be given as text: {type(exc).__name__}") from None
    erratum = Erratum(
        id=uuid.uuid4().hex[:12],  # not made from the key, which is a publisher's value: `errata` prints ids
        source=source,
        table=table,
        key_column=key_column,
        key=key,
        column=column,
        op=ErratumOp.REPLACE if value else ErratumOp.NOTE,
        match_column=None,
        match_value=(_hashed(cell) if len(text) > LONGEST else text) or None,
        value=value or None,
        reason=reason,
        evidence=f"{source}:{key}",
        author=author,
        written_on=today.isoformat(),
    )
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows([COLUMNS, astuple(erratum)])
    read_list(out.getvalue().encode())  # a blank reason or author is refused here
    outcome, _ = _look(erratum, stored)
    if outcome.state == ErratumState.ADOPTED:
        raise ErrataError("the cell already holds that value")
    if outcome.needs_person:
        raise ErrataError(outcome.reason or outcome.state)
    return out.getvalue()
