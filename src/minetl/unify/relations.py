"""Which columns of a source say again what another column says, measured by joins before anything is asked.

The `relations` producer: one row for each column that is set aside, naming the column that says it, and up to three for
a column that nearly equals others or goes one to one with them, as evidence. Rows hold names and counts, never a value.
A column wrongly set aside is a fact lost with nobody told, and one that is missed costs a question, so every bound here
errs to asking. Columns that a reader added are left out: nobody asks about them, so nothing may be set aside for one.
"""

from __future__ import annotations

import json
import re
import tempfile
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from itertools import batched, combinations
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from minetl.connectors.ports import FIELD_CODES
from minetl.contracts import Origin, input_hash
from minetl.contracts.keys import params_hash
from minetl.contracts.metadata import META_CONTENT
from minetl.core.arrow import is_added
from minetl.engine.app import Step
from minetl.producers.spec import Output, ProducerSpec
from minetl.unify.names import Relation

FACET = "relations"
RELATIONS = ProducerSpec(
    id="relations", version=5, outputs=(Output(FACET, id=("relation_id",), origin=Origin.DERIVED),)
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
        ("equal", pa.int64()),  # those on which the other column says the same; null: not equal, but one to one
        ("most_apart", pa.float64()),  # of two measures: their greatest difference on the rows that have both
    ]
)
REPEATS = 20  # different values that have to agree: fewer agree under a false join too
PAIRS = 10  # different pairs of a code and its label; of declared ones, those whose code says something else
CODES = 400  # more different values than this are names or numbers of records, not codes
KEY_SHARE = 0.9  # of a column's values that a key has to hold, for the two to be joined
RUN = 0.5  # of the steps between the ends of a column of whole numbers that it holds: so full a count joins any other
TAIL = 0.05  # of the values at each end that are left out of that: one odd number does not hide a count
APART = 0.01  # of a measure's range: two that never differ by more are shown as near
SHOWN = 3  # near columns kept of one column
DIGITS = 9  # significant ones, that two numbers are compared to: a publisher rounds one number in several ways
MOST = 1_000_000  # a column with more different values is not compared
_AT_ONCE = 40  # pairs counted in one query
_WHOLE = {"TINYINT", "SMALLINT", "INTEGER", "BIGINT", "HUGEINT", "UTINYINT", "USMALLINT", "UINTEGER", "UBIGINT"}
_AS_TEXT = ("DATE", "TIME", "BOOLEAN")
_NOT_A_CODE = r"[+-]?\d+[.,]\d+|\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}.*"  # a decimal, or a date
_WORDS = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+")
# what publishers add to a name to say that a column holds a code, or its label
_CODE_WORDS = {"code", "codes", "cod", "codigo", "kod", "cd"}
_LABEL_WORDS = {
    *("name", "label", "desc", "description", "text", "txt", "nombre", "nome", "nom", "nazev", "descripcion"),
    *("descricao", "libelle", "popis"),
}


@dataclass(frozen=True, order=True)
class _Column:
    table: str
    name: str
    at: int  # among all the columns of the source
    text: str  # SQL: the value as text, alike for equal text and for equal numbers
    is_float: bool
    is_plain: bool  # text or a whole number: what a key or a code is written as
    is_run: bool  # whole numbers, most of them one step after another: an object id, a year, a count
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
    alone: int  # rows on which one of the two holds something and the other nothing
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
            f" ELSE printf('%.{DIGITS}g', {number}) END"
        )
    return None


class _Source:
    """The stored tables of one source, open in DuckDB."""

    def __init__(self, con: duckdb.DuckDBPyConnection, tables: Mapping[str, Sequence[Path]]) -> None:
        self._con, self._views = con, {t: f"t{n}" for n, t in enumerate(sorted(tables))}
        self.rows: dict[str, int] = {}
        self.columns: list[_Column] = []
        self.codes: dict[_Column, dict[str, str]] = {}  # what the publisher declares that values mean
        con.execute("CREATE TABLE held (col INTEGER, value UBIGINT)")
        for table, view in self._views.items():
            files = [str(p) for p in tables[table]]
            con.read_parquet(files, union_by_name=True).create_view(view)
            self.rows[table] = self._one(f"SELECT count(*) FROM {view}")[0]
            theirs = _publishers(tables[table])
            for name, kind, *_ in con.execute(f"DESCRIBE {view}").fetchall():
                if name in theirs and (text := _text(str(name), str(kind))) is not None:
                    self._measure(table, str(name), str(kind), text)
                    if theirs[name]:
                        self.codes[self.columns[-1]] = theirs[name]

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
        numbers = (  # no more digits than a 64-bit id has, as HUGEINT: what lies between two of them can be counted
            f"(SELECT DISTINCT CAST(v AS HUGEINT) AS n FROM (SELECT {text} AS v FROM {view})"
            f" WHERE regexp_full_match(v, '[+-]?\\d{{1,20}}'))"
        )
        # the step is the greatest common divisor of how far the numbers lie apart: ids in tens count like ids in ones
        wholes, held, width, step = self._one(
            f"SELECT count(n), count(n) FILTER (n BETWEEN least AND most), any_value(most - least),"
            f" list_reduce(list(n - least) FILTER (n BETWEEN least AND most), lambda a, b: gcd(a, b)) FROM {numbers},"
            f" (SELECT quantile_disc(n, {TAIL}) AS least, quantile_disc(n, {1 - TAIL}) AS most FROM {numbers})"
        )
        is_run = 2 * wholes > distinct > 1 and held >= RUN * (int(width) // int(step or 1) + 1)
        self.columns.append(
            _Column(table, name, at, text, is_float, is_plain, is_run, filled, distinct, length or 0, low, high)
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
            for (a, b), (equal, values, alone, apart) in zip(some, batched(found, 4), strict=True):
                out.append(_Pair(a, b, equal, values, alone, apart))
        return out

    @staticmethod
    def _count(a: _Column, b: _Column) -> str:
        same, apart = f"FILTER (c{a.at} = c{b.at})", "NULL"
        if a.is_float and b.is_float:
            apart = f"max(abs(CAST(c{a.at} AS DOUBLE) - CAST(c{b.at} AS DOUBLE)))"
        alone = f"count(*) FILTER ((c{a.at} IS NULL) <> (c{b.at} IS NULL))"
        return f"count(*) {same}, count(DISTINCT c{a.at}) {same}, {alone}, {apart}"

    def is_one_to_one(self, a: _Column, b: _Column) -> bool:
        """Whether each value of one goes with one value of the other, both are filled on the same rows, and at least
        half of the pairs are on more than one row."""
        pairs, again, same = self._one(
            f"SELECT count(*), count(*) FILTER (n > 1), count(*) FILTER (a = b) FROM"
            f" (SELECT {a.text} AS a, {b.text} AS b, count(*) AS n FROM {self._views[a.table]} GROUP BY ALL"
            f" HAVING a IS NOT NULL OR b IS NOT NULL)"
        )
        return pairs == a.distinct == b.distinct and again * 2 >= pairs and same < pairs

    def is_declared(self, code: _Column, label: _Column) -> bool:
        """Whether the label is, on every row, what the publisher declares that the code means, over enough codes to
        tell. A code that is its own label shows nothing: any column with the same words would pass."""
        if not (codes := self.codes.get(code)):
            return False
        pairs = self._con.execute(
            f"SELECT DISTINCT {code.text} AS a, {label.text} AS b FROM {self._views[code.table]}"
            f" WHERE a IS NOT NULL OR b IS NOT NULL LIMIT {len(codes) + 1}"
        ).fetchall()
        is_as_declared = len(pairs) <= len(codes) and all(b is not None and codes.get(a) == b for a, b in pairs)
        return is_as_declared and sum(a != b for a, b in pairs) >= PAIRS


def _publishers(paths: Sequence[Path]) -> dict[str, dict[str, str]]:
    """The columns that are the publisher's own, each with the codes that it declares."""
    out: dict[str, dict[str, str]] = {}
    for field in (f for p in paths for f in pq.read_schema(p)):
        if not is_added(field):
            said = (field.metadata or {}).get(FIELD_CODES.encode())
            out.setdefault(field.name, {}).update(
                {str(c["code"]).strip(): str(c["name"]).strip() for c in json.loads(said or "[]")}
            )
    return out


def _words(name: str) -> list[str]:
    return [w.lower() for w in _WORDS.findall(name)]


def _is_code_by_name(code: str, label: str) -> bool:
    """Whether a column is named as the code of another: `STATUS_CODE` of `STATUS` or of `STATUS_NAME`. The words that
    say code or label are taken out, one of the first at least, and the same words have to be left."""
    of_code, of_label = _words(code), _words(label)
    left = [w for w in of_code if w not in _CODE_WORDS]
    if len(left) == len(of_code) or set(of_label) & _CODE_WORDS:
        return False
    return bool(left) and left == [w for w in of_label if w not in _LABEL_WORDS]


def _is_near_in_range(a: _Column, b: _Column) -> bool:
    if not (a.is_float and b.is_float) or None in (a.low, a.high, b.low, b.high):
        return False
    assert a.low is not None and a.high is not None and b.low is not None and b.high is not None
    # the ends of the first lie inside the second, or nearly so: what joins may be a part of the other table
    spare = (b.high - b.low) * APART
    return b.high > b.low and a.low >= b.low - spare and a.high <= b.high + spare


def _joins(
    source: _Source, shared: Mapping[tuple[int, int], int], least: int = REPEATS
) -> Iterable[tuple[_Column, _Column]]:
    """Each column of at least `least` values with a key of another table that holds nearly all of them."""
    keys = [c for c in source.columns if c.is_plain and not c.is_run and c.distinct == source.rows[c.table] >= REPEATS]
    for column in source.columns:
        if not column.is_plain or column.is_run or column.distinct < least:
            continue
        for key in keys:
            if key.table != column.table and shared.get((column.at, key.at), 0) >= KEY_SHARE * column.distinct:
                yield column, key


def _is_classifying(column: _Column, joined: Collection[_Column]) -> bool:
    """Whether a column can be a code: it sorts rows into a few classes. A key or a column that is nearly one, with
    hardly two rows a value, identifies its records, and so does a column that tables are joined on."""
    return column not in joined and PAIRS <= column.distinct <= CODES and 2 * column.distinct <= column.filled


@dataclass
class _Found:
    pairs: list[_Pair]
    codes: list[tuple[_Column, _Column]]  # each code with its label
    together: list[tuple[_Column, _Column]]  # one to one, and nothing says that one is the code of the other
    links: set[_Column]  # the columns that tables are joined on: without them no repeat could be followed


def _measured(source: _Source) -> _Found:
    """Every pair that was compared, each code with its label, and what the tables were joined on. Two tables are
    joined on one key: the one that shows the most repeats, then the shorter, as a number is beside a name."""
    shared, tables = source.shared(), dict[str, list[_Column]]()
    joined = {c for pair in _joins(source, shared, PAIRS) for c in pair}
    counts = [c for c in source.columns if c.is_run]  # two that hold the same numbers may be a key and its reference
    joined |= {
        c
        for c in counts
        for k in counts
        if k.table != c.table
        and k.distinct == source.rows[k.table] >= REPEATS
        and shared.get((c.at, k.at), 0) >= KEY_SHARE * max(c.distinct, k.distinct)
    }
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
        [p for _, _, pairs in best.values() for p in pairs], [], [], {c for worth, c, _ in best.values() if worth[0]}
    )
    for columns in tables.values():
        asked = [(a, b) for x, y in combinations(columns, 2) for a, b in ((x, y), (y, x)) if may_be_near(a, b)]
        found.pairs += source.compared(asked, None)
        for a, b in combinations(columns, 2):
            either = [(x, y) for x, y in ((a, b), (b, a)) if _is_classifying(x, joined)]
            if declared := [(x, y) for x, y in either if source.is_declared(x, y)]:
                found.codes.append(declared[0])
                continue
            alike = a.distinct == b.distinct and a.filled == b.filled and PAIRS <= a.distinct <= CODES
            if alike and a.is_plain and b.is_plain and source.is_one_to_one(a, b):
                named = [(x, y) for x, y in either if _is_code_by_name(x.name, y.name)]
                found.codes += named
                found.together += [] if named else [(a, b), (b, a)]
    return found


def _is_repeat(pair: _Pair) -> bool:
    a, b = pair.column, pair.other
    is_whole = pair.equal == a.filled and not pair.alone  # a blank says something too
    return a.table != b.table and not a.is_run and is_whole and pair.values == a.distinct >= REPEATS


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
    near: dict[_Column, list[tuple[_Column, int | None, float | None]]] = {}
    for pair in sorted(found.pairs, key=lambda p: (-p.equal, p.apart or 0, p.other)):
        if _is_near(pair):
            near.setdefault(pair.column, []).append((pair.other, pair.equal, pair.apart))
    for column, other in found.together:
        near.setdefault(column, []).append((other, None, None))
    for column, some in sorted(near.items()):
        if column not in aside:
            for other, equal, apart in [s for s in some if s[0] not in aside][:SHOWN]:
                add(column, other, Relation.NEAR, equal, apart)
    return pa.Table.from_pylist(out, schema=SCHEMA)


def relations_step(source: str, tables: Mapping[str, Sequence[Path]], licence: str | None) -> Step:
    """The step of one source. Its input is the content of all its stored tables."""
    contents = {
        f"{table}/{n:05d}": (pq.read_schema(p).metadata or {})[META_CONTENT.encode()].decode()
        for table, paths in tables.items()
        for n, p in enumerate(paths)
    }
    said = {f"{table}.{name}": codes for table, paths in tables.items() for name, codes in _publishers(paths).items()}

    async def load() -> None:
        return None

    return Step(
        RELATIONS,
        source,
        input_hash({**contents, "stated": params_hash(said)}, {}),
        load,
        lambda _: {FACET: relations_of(source, tables)},
        source=source,
        licence=licence,
    )


def listed_keys(
    tables: Mapping[str, Mapping[str, Sequence[Path]]], spaces: Mapping[str, str]
) -> dict[tuple[str, str, str], list[dict[str, Any]]]:
    """By column (source, table, name), the listed key spaces whose own source tells its rows apart by most of the
    values that the column holds. `spaces` is each key space's own source, in the order the key spaces joined: a
    source that has one is shown only those that joined before it, or two would each name the other's. A run of whole
    numbers is not compared, as any two counts share their values."""
    keys: dict[str, list[set[int]]] = {}
    asked: list[tuple[tuple[str, str, str], set[int]]] = []
    for source, stored in sorted(tables.items()):
        with tempfile.TemporaryDirectory() as spill, duckdb.connect() as con:
            con.execute("SET memory_limit = '1500MB'")
            con.execute("SET temp_directory = $1", [spill])
            of = _Source(con, stored)
            for column in of.columns:
                if not column.is_plain or column.is_run or not REPEATS <= column.distinct <= MOST:
                    continue
                values = {v for (v,) in con.execute("SELECT value FROM held WHERE col = $1", [column.at]).fetchall()}
                asked.append(((source, column.table, column.name), values))
                if column.distinct == of.rows[column.table]:
                    keys.setdefault(source, []).append(values)
    order = list(spaces)
    by_source: dict[str, list[str]] = {}
    for space, source in spaces.items():
        by_source.setdefault(source, []).append(space)
    out: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for at, values in asked:
        own = min((order.index(s) for s in by_source.get(at[0], ())), default=len(order))
        for source, named in by_source.items():
            held = max((len(values & k) for k in keys.get(source, ())), default=0)
            if source == at[0] or 2 * held <= len(values):
                continue
            share = int(100 * held / len(values)) / 100  # never rounded up: 1.0 is every one of them
            for space in [source] if source in named else named:
                if order.index(space) < own:
                    out.setdefault(at, []).append({"key_space": space, "source": source, "share_found": share})
    return out
