"""Which columns of a source say again what another column says, measured by joins before anything is asked.

The `relations` producer: one row for each column that is set aside, naming the column that says it, and up to three for
a column that nearly equals others, as evidence. Rows hold names and counts, never a value. A column wrongly set aside
is a fact lost with nobody told, and one that is missed costs a question, so every bound here errs to asking.
"""

from __future__ import annotations

import tempfile
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from itertools import batched, combinations
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from minetl.contracts import Origin, input_hash
from minetl.contracts.metadata import META_CONTENT
from minetl.engine.app import Step
from minetl.producers.spec import Output, ProducerSpec
from minetl.unify.names import Relation

FACET = "relations"
RELATIONS = ProducerSpec(
    id="relations", version=1, outputs=(Output(FACET, id=("relation_id",), origin=Origin.DERIVED),)
)  # fmt: skip
SCHEMA = pa.schema(
    [
        ("relation_id", pa.string()),  # `<source>:<table>.<column>=<table>.<column>`
        ("table", pa.string()),
        ("column", pa.string()),
        ("relation", pa.string()),
        ("of_table", pa.string()),
        ("of_column", pa.string()),
        ("filled", pa.int64()),  # rows of the column that hold something
        ("equal", pa.int64()),  # those on which the other column says the same
        ("most_apart", pa.float64()),  # of two measures: their greatest difference on the rows that have both
    ]
)
REPEATS = 20  # different values that have to agree: fewer agree under a false join too
PAIRS = 10  # different pairs of a code and its label
CODES = 400  # more different values than this are names or numbers of records, not codes
KEY_SHARE = 0.9  # of a column's values that a key has to hold, for the two to be joined
APART = 0.01  # of a measure's range: two that never differ by more are shown as near
SHOWN = 3  # near columns kept of one column
MOST = 1_000_000  # a column with more different values is not compared
_AT_ONCE = 40  # pairs counted in one query
_WHOLE = {"TINYINT", "SMALLINT", "INTEGER", "BIGINT", "HUGEINT", "UTINYINT", "USMALLINT", "UINTEGER", "UBIGINT"}
_AS_TEXT = ("DATE", "TIME", "BOOLEAN")
_NOT_A_CODE = r"[+-]?\d+[.,]\d+|\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}.*"  # a decimal, or a date


@dataclass(frozen=True, order=True)
class _Column:
    table: str
    name: str
    at: int  # among all the columns of the source
    text: str  # SQL: the value as text, alike for equal text and for equal numbers
    is_float: bool
    is_plain: bool  # text or a whole number: what a key or a code is written as
    filled: int
    distinct: int
    length: float
    low: float | None
    high: float | None


@dataclass(frozen=True)
class _Pair:
    """One column beside another, under one join."""

    column: _Column
    other: _Column
    equal: int
    values: int  # different values among the equal ones
    apart: float | None


def _quoted(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _text(name: str, kind: str) -> str | None:
    """SQL that gives a value as text, or None for a type that is not compared."""
    column = _quoted(name)
    if kind == "VARCHAR":
        return f"nullif(trim({column}), '')"
    if kind in _WHOLE or kind.startswith(_AS_TEXT):
        return f"CAST({column} AS VARCHAR)"
    if kind in ("FLOAT", "DOUBLE") or kind.startswith("DECIMAL"):
        number = f"CAST({column} AS DOUBLE)"
        whole = f"{number} = trunc({number}) AND abs({number}) < 1e15"
        return (
            f"CASE WHEN NOT isfinite({number}) THEN NULL WHEN {whole} THEN CAST(CAST({number} AS BIGINT) AS VARCHAR)"
            f" ELSE CAST({number} AS VARCHAR) END"
        )
    return None


class _Source:
    """The stored tables of one source, open in DuckDB."""

    def __init__(self, con: duckdb.DuckDBPyConnection, tables: Mapping[str, Sequence[Path]]) -> None:
        self._con, self._views = con, {t: f"t{n}" for n, t in enumerate(sorted(tables))}
        self.rows: dict[str, int] = {}
        self.columns: list[_Column] = []
        con.execute("CREATE TABLE held (col INTEGER, value UBIGINT)")
        for table, view in self._views.items():
            files = [str(p) for p in tables[table]]
            con.read_parquet(files, union_by_name=True).create_view(view)
            self.rows[table] = self._one(f"SELECT count(*) FROM {view}")[0]
            for name, kind, *_ in con.execute(f"DESCRIBE {view}").fetchall():
                if (text := _text(str(name), str(kind))) is not None:
                    self._measure(table, str(name), str(kind), text)

    def _one(self, sql: str) -> tuple[Any, ...]:
        return self._con.execute(sql).fetchall()[0]  # all of it: an unfinished result blocks the next query

    def _measure(self, table: str, name: str, kind: str, text: str) -> None:
        view, at = self._views[table], len(self.columns)
        is_float = kind in ("FLOAT", "DOUBLE") or kind.startswith("DECIMAL")
        bounds = "min(TRY_CAST(v AS DOUBLE)), max(TRY_CAST(v AS DOUBLE))" if is_float else "NULL, NULL"
        filled, distinct, length, odd, low, high = self._one(
            f"SELECT count(v), count(DISTINCT v), avg(length(v)),"
            f" coalesce(bool_or(regexp_full_match(v, '{_NOT_A_CODE}')), false), {bounds}"
            f" FROM (SELECT {text} AS v FROM {view})"
        )
        is_plain = (kind == "VARCHAR" or kind in _WHOLE) and not odd
        self.columns.append(
            _Column(table, name, at, text, is_float, is_plain, filled, distinct, length or 0, low, high)
        )
        if 1 < distinct <= MOST:
            self._con.execute(
                f"INSERT INTO held SELECT DISTINCT {at}, hash(v) FROM (SELECT {text} AS v FROM {view})"
                " WHERE v IS NOT NULL"
            )

    def shared(self) -> dict[tuple[int, int], int]:
        """How many different values each two columns have in common."""
        found = self._con.execute(
            "SELECT a.col, b.col, count(*) FROM held a JOIN held b ON a.value = b.value AND a.col <> b.col GROUP BY ALL"
        ).fetchall()
        return {(int(a), int(b)): int(n) for a, b, n in found}

    def compared(self, pairs: Sequence[tuple[_Column, _Column]], on: tuple[_Column, _Column] | None) -> list[_Pair]:
        """Count how far columns of one table equal columns of another, joined on a key, or of the same table."""
        out: list[_Pair] = []
        for some in batched(pairs, _AT_ONCE):
            mine, theirs = {a for a, _ in some}, {b for _, b in some}
            if on is None:
                every = ", ".join(f"{c.text} AS c{c.at}" for c in sorted(mine | theirs))
                rows = f"(SELECT {every} FROM {self._views[some[0][0].table]})"
            else:
                left = ", ".join(f"{c.text} AS c{c.at}" for c in sorted(mine | {on[0]}))
                right = ", ".join(f"{c.text} AS c{c.at}" for c in sorted(theirs | {on[1]}))
                rows = (
                    f"(SELECT {left} FROM {self._views[on[0].table]}) a LEFT JOIN"
                    f" (SELECT {right} FROM {self._views[on[1].table]}) b ON a.c{on[0].at} = b.c{on[1].at}"
                )
            asked = ", ".join(self._count(a, b) for a, b in some)
            found = self._one(f"SELECT {asked} FROM {rows}")
            for (a, b), (equal, values, apart) in zip(some, batched(found, 3), strict=True):
                out.append(_Pair(a, b, equal, values, apart))
        return out

    @staticmethod
    def _count(a: _Column, b: _Column) -> str:
        same, apart = f"FILTER (c{a.at} = c{b.at})", "NULL"
        if a.is_float and b.is_float:
            apart = f"max(abs(CAST(c{a.at} AS DOUBLE) - CAST(c{b.at} AS DOUBLE)))"
        return f"count(*) {same}, count(DISTINCT c{a.at}) {same}, {apart}"

    def is_one_to_one(self, a: _Column, b: _Column) -> bool:
        """Whether each value of one goes with one value of the other, both are filled on the same rows, and at least
        half of the pairs are on more than one row."""
        pairs, again, same = self._one(
            f"SELECT count(*), count(*) FILTER (n > 1), count(*) FILTER (a = b) FROM"
            f" (SELECT {a.text} AS a, {b.text} AS b, count(*) AS n FROM {self._views[a.table]} GROUP BY ALL"
            f" HAVING a IS NOT NULL OR b IS NOT NULL)"
        )
        return pairs == a.distinct == b.distinct and again * 2 >= pairs and same < pairs


def _is_near_in_range(a: _Column, b: _Column) -> bool:
    if not (a.is_float and b.is_float) or None in (a.low, a.high, b.low, b.high):
        return False
    assert a.low is not None and a.high is not None and b.low is not None and b.high is not None
    # the ends of the first lie inside the second, or nearly so: what joins may be a part of the other table
    spare = (b.high - b.low) * APART
    return b.high > b.low and a.low >= b.low - spare and a.high <= b.high + spare


def _joins(source: _Source, shared: Mapping[tuple[int, int], int]) -> Iterable[tuple[_Column, _Column]]:
    """Each column with a key of another table that holds nearly all its values."""
    keys = [c for c in source.columns if c.is_plain and c.distinct == source.rows[c.table] >= REPEATS]
    for column in source.columns:
        if not column.is_plain or column.distinct < REPEATS:
            continue
        for key in keys:
            if key.table != column.table and shared.get((column.at, key.at), 0) >= KEY_SHARE * column.distinct:
                yield column, key


@dataclass
class _Found:
    pairs: list[_Pair]
    codes: list[tuple[_Column, _Column]]  # each code with its label
    links: set[_Column]  # the columns that tables are joined on: without them no repeat could be followed


def _measured(source: _Source) -> _Found:
    """Every pair that was compared, each code with its label, and what the tables were joined on. Two tables are
    joined on one key: the one that shows the most repeats, then the shorter, as a number is beside a name."""
    shared, tables = source.shared(), dict[str, list[_Column]]()
    for column in source.columns:
        if column.distinct > 1:
            tables.setdefault(column.table, []).append(column)

    def may_be_near(a: _Column, b: _Column) -> bool:
        return shared.get((a.at, b.at), 0) * 2 > a.distinct or _is_near_in_range(a, b)

    best: dict[tuple[str, str], tuple[tuple[float, ...], _Column, list[_Pair]]] = {}
    for column, key in _joins(source, shared):
        asked = [
            (a, b)
            for a in tables[column.table]
            for b in tables[key.table]
            if a != column and b != key and may_be_near(a, b)
        ]
        pairs = source.compared(asked, (column, key))
        worth = (sum(map(_is_repeat, pairs)), sum(p.equal for p in pairs), -column.length, -column.at)
        at = (column.table, key.table)
        if pairs and (at not in best or worth > best[at][0]):
            best[at] = worth, column, pairs
    found = _Found(
        [p for _, _, pairs in best.values() for p in pairs], [], {c for worth, c, _ in best.values() if worth[0]}
    )
    for columns in tables.values():
        asked = [(a, b) for x, y in combinations(columns, 2) for a, b in ((x, y), (y, x)) if may_be_near(a, b)]
        found.pairs += source.compared(asked, None)
        for a, b in combinations(columns, 2):
            alike = a.distinct == b.distinct and a.filled == b.filled and PAIRS <= a.distinct <= CODES
            if alike and a.is_plain and b.is_plain and source.is_one_to_one(a, b):
                code, label = sorted((a, b), key=lambda c: (c.length, c.name))
                found.codes.append((code, label))
    return found


def _is_repeat(pair: _Pair) -> bool:
    a, b = pair.column, pair.other
    return a.table != b.table and pair.equal == a.filled and pair.values == a.distinct >= REPEATS


def _set_aside(found: _Found, columns: Sequence[_Column]) -> dict[_Column, _Column]:
    """Each column that another says already, with that one, which is never itself set aside. Of two that repeat each
    other the one in the table with more columns is kept, and a column that joins tables always is."""
    width = Counter(c.table for c in columns)

    def last(column: _Column) -> tuple[int, _Column]:
        return -width[column.table], column

    says: dict[_Column, list[_Column]] = {}
    for pair in found.pairs:
        if _is_repeat(pair):
            says.setdefault(pair.column, []).append(pair.other)
    for code, label in found.codes:
        says.setdefault(code, []).append(label)
    kept: dict[_Column, _Column] = {}

    def root(column: _Column) -> _Column:
        while column in kept:
            column = kept[column]
        return column

    for column in sorted(says.keys() - found.links, key=last, reverse=True):
        if others := sorted({r for o in says[column] if (r := root(o)) != column}, key=last):
            kept[column] = others[0]
    return {column: root(column) for column in kept}


def _is_near(pair: _Pair) -> bool:
    a, b = pair.column, pair.other
    if pair.equal * 2 > a.filled:
        return True
    return pair.apart is not None and _is_near_in_range(a, b) and pair.apart <= ((b.high or 0) - (b.low or 0)) * APART


def relations_of(source: str, tables: Mapping[str, Sequence[Path]]) -> pa.Table:
    """The relations of the columns of one source's stored tables."""
    with tempfile.TemporaryDirectory() as spill, duckdb.connect() as con:
        con.execute("SET memory_limit = '1500MB'")
        con.execute("SET temp_directory = $1", [spill])
        stored = _Source(con, tables)
        found = _measured(stored)
    aside, labels = _set_aside(found, stored.columns), dict(found.codes)
    out: list[dict[str, Any]] = []

    def add(a: _Column, b: _Column, relation: Relation, equal: int | None, apart: float | None) -> None:
        out.append(
            {
                "relation_id": f"{source}:{a.table}.{a.name}={b.table}.{b.name}",
                "table": a.table,
                "column": a.name,
                "relation": relation,
                "of_table": b.table,
                "of_column": b.name,
                "filled": a.filled,
                "equal": equal,
                "most_apart": apart,
            }
        )

    repeats = {p.column for p in found.pairs if _is_repeat(p)}
    for column, other in sorted(aside.items()):
        is_repeat = column in repeats and not (column in labels and other.table == column.table)
        add(column, other, Relation.REPEATED if is_repeat else Relation.CODE_OF, None, None)
    near: dict[_Column, list[_Pair]] = {}
    for pair in found.pairs:
        if pair.column not in aside and pair.other not in aside and _is_near(pair):
            near.setdefault(pair.column, []).append(pair)
    for _, some in sorted(near.items()):
        for pair in sorted(some, key=lambda p: (-p.equal, p.apart or 0, p.other))[:SHOWN]:
            add(pair.column, pair.other, Relation.NEAR, pair.equal, pair.apart)
    return pa.Table.from_pylist(out, schema=SCHEMA)


def relations_step(source: str, tables: Mapping[str, Sequence[Path]], licence: str | None) -> Step:
    """The step of one source. Its input is the content of all its stored tables."""
    contents = {
        f"{table}/{n:05d}": (pq.read_schema(p).metadata or {})[META_CONTENT.encode()].decode()
        for table, paths in tables.items()
        for n, p in enumerate(paths)
    }

    async def load() -> None:
        return None

    return Step(
        RELATIONS,
        source,
        input_hash(contents, {}),
        load,
        lambda _: {FACET: relations_of(source, tables)},
        source=source,
        licence=licence,
    )
