"""What a mapping may say, as a closed list, and the loader of a source's mapping and its queries (design section 4).

A person's mapping of a source is `catalog/mappings/<source>/mapping.yaml`, table name to table, with the queries its
blocks name beside it."""

from __future__ import annotations

import csv
import json
import re
import tempfile
import threading
from collections import Counter
from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any, Literal, cast

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import yaml
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, TypeAdapter, model_validator

from minetl.contracts.types import MappingOrigin
from minetl.core.arrow import is_added
from minetl.unify.model import read_yaml
from minetl.unify.names import Aside, ColumnPart, FoundBy, ReaderName

FILE = "mapping.yaml"
VIEW = "T"  # the stored table, as a query sees it
ROW, ORD, ITEM = "_row", "_ord", "item"  # the row's hash, its number in file order, and which of a row's results
# SQL words for the time now, which parse as columns
_NOW = frozenset({"current_date", "current_time", "current_timestamp", "localtime", "localtimestamp"})
# the functions of which DuckDB records no overload that always gives one result, and the macros that call one
_UNSTABLE = """
WITH unstable AS (SELECT function_name AS name FROM duckdb_functions() WHERE stability IS NOT NULL
    GROUP BY 1 HAVING bool_and(stability <> 'CONSISTENT'))
SELECT name FROM unstable
UNION SELECT function_name FROM duckdb_functions(), unstable WHERE contains(macro_definition, name || '(')
"""
# with these off, a plan's scan of a table lists every column that the query reads
_UNPRUNED = "statistics_propagation,empty_result_pullup,filter_pushdown"
# for a query over no rows, as a draft's is tried: DuckDB still works out what is constant in it
SECONDS = 10.0
LIMITS = {"memory_limit": "1GB", "max_temp_directory_size": "1GB"}
# take one value, of whichever row is first
_BY_ORDER = frozenset({"first", "last", "any_value", "arbitrary", "first_value", "last_value"})
FIXED_TERM = re.compile(r"[a-z_]+\.[A-Za-z0-9_]+")  # a term written with its list; a bare `of` is a column


class MappingError(ValueError):
    pass


def _several(value: object) -> object:
    return [value] if isinstance(value, str) else value


Names = Annotated[list[str], BeforeValidator(_several)]  # one, or a list


class _Closed(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class To(_Closed):
    kind: str
    key_space: str


class Record(_Closed):
    kind: str
    key_space: str
    key: Names = Field(min_length=1)
    compiles: bool = False
    lists: bool = False  # this table lists the key space's things as its own source does


class Place(_Closed):
    of: str  # the term of the kind of place
    key_space: str


class ReaderRow(_Closed):
    """A reader of a column's texts, and what the source says to it. One written as a name alone is `{read: name}`."""

    read: ReaderName
    kinds: list[str] = []  # the publisher's kinds of text that it reads; none: every one
    places: dict[str, Place] = {}  # mining_field: by the publisher's kind of the text
    key_space: str | None = None  # old_tenure: the former titles' own
    districts: list[str] = []  # old_tenure: the letters that may follow a title's number after a space

    @model_validator(mode="before")
    @classmethod
    def _short(cls, row: object) -> object:
        return {"read": row} if isinstance(row, str) else row

    @model_validator(mode="after")
    def _is_told_enough(self) -> ReaderRow:
        if self.read == ReaderName.OLD_TENURE and self.key_space is None:
            raise ValueError(f"{self.read} needs a key_space")
        if self.read == ReaderName.MINING_FIELD and not self.places:
            raise ValueError(f"{self.read} needs places")
        return self


class ColumnRow(_Closed):
    """What one column means. A row written as a name alone is `{is: name}`."""

    is_: Names = Field(default=[], alias="is")
    of: str | None = None
    part: ColumnPart | None = None
    with_: str | None = Field(default=None, alias="with")
    names: str | None = None
    to: To | None = None
    by: FoundBy | None = None
    unit: str | None = None
    nothing: list[str | float] = []
    split: str | None = None
    readers: list[ReaderRow] = []
    codes: Names = []  # files of code rows, by stem, beside the mapping or in `catalog/crosswalks/`

    @model_validator(mode="before")
    @classmethod
    def _short(cls, row: object) -> object:
        return {"is": row} if isinstance(row, str) else row

    @model_validator(mode="after")
    def _says_something(self) -> ColumnRow:
        if self.part and not (self.with_ or self.is_):
            raise ValueError(f"part {self.part} is a part of nothing")
        if self.with_ and not self.part:
            raise ValueError("`with` needs a `part`")
        if not (self.is_ or self.part or self.names or self.by or self.of):
            raise ValueError("the row says nothing")
        if self.codes and not (self.is_ or self.by or self.names or self.part is ColumnPart.UNIT):
            raise ValueError("`codes` on a column that has no words to look up")
        return self


class Block(_Closed):
    query: str | None = Field(default=None, pattern=r"^[^/\\]+\.sql$")  # a file beside the mapping
    record: Record
    point_is: str | None = None
    constant: dict[str, str | float] = {}
    columns: dict[str, ColumnRow] = {}

    @model_validator(mode="after")
    def _nothing_is_dropped(self) -> Block:
        rows = self.columns.values()
        namers = Counter(r.names for r in rows if r.names)
        parts = Counter((r.with_, r.part) for r in rows if r.with_ and r.part)
        stating = {c for c, r in self.columns.items() if r.is_} | set(namers)
        if silent := ({w for w, _ in parts} - stating) | (set(namers) - set(self.columns)):
            raise ValueError(f"`with` or `names` a column that states nothing in its block: {sorted(silent)}")
        twice = [c for c, n in namers.items() if n > 1]
        twice += [f"{c} ({part})" for (c, part), n in parts.items() if n > 1 and part is not ColumnPart.NOTE]
        if twice:
            raise ValueError(f"said twice of one column: {twice}")
        return self


class TableMapping(_Closed):
    lang: str | None = None
    country: str | None = None
    distance_m: float | None = Field(default=None, ge=0)
    copied_m: float | None = Field(default=None, ge=0)
    aside: dict[str, Aside] | Literal[Aside.OUT_OF_SCOPE] = {}
    blocks: list[Block] = []

    @model_validator(mode="after")
    def _nothing_is_said_twice(self) -> TableMapping:
        """Blocks of one query and record share the ids of their statements, so no column is one property in two."""
        said: Counter[tuple[object, ...]] = Counter()
        for block in self.blocks:
            record = block.record
            of = (block.query, record.kind, record.key_space, str(record.key))
            said.update({(*of, column, p) for column, row in block.columns.items() for p in row.is_})
            said.update((*of, None, p) for p in block.constant)
        if twice := sorted(f"{column or 'constant'} as {p}" for (*_, column, p), n in said.items() if n > 1):
            raise ValueError(f"said twice in blocks of one query and record: {twice}")
        return self

    @model_validator(mode="after")
    def _scope_is_the_whole_table(self) -> TableMapping:
        if isinstance(self.aside, dict):
            if columns := [c for c, why in self.aside.items() if why == Aside.OUT_OF_SCOPE]:
                raise ValueError(f"{Aside.OUT_OF_SCOPE} is said of a whole table, never of a column: {columns}")
        elif self.blocks or self.lang or self.country or self.distance_m is not None or self.copied_m is not None:
            raise ValueError(f"a table that is {Aside.OUT_OF_SCOPE} says nothing else")
        return self


@dataclass(frozen=True)
class CodeRow:
    """One row of an SSSOM file: a publisher's word, and the term it is of which list."""

    value: str
    term: str | None  # None: judged to name nothing of the list (`sssom:NoTermFound`)
    vocabulary: str | None  # None: with no term
    confidence: float
    origin: MappingOrigin | None = None  # who gave it, where not the column's row did


@dataclass(frozen=True)
class SourceMapping:
    source: str  # the name of the folder
    tables: dict[str, TableMapping]
    queries: dict[str, str]  # the SQL of each file a block names
    codes: dict[str, tuple[CodeRow, ...]]  # the rows of each file a column names
    # who gave a column its meaning, where not a person, by (table, column); the column "" is a block's constants
    origins: dict[tuple[str, str], MappingOrigin] = field(default_factory=lambda: {})


_TABLES = TypeAdapter(dict[str, TableMapping])


def read_tables(path: Path) -> dict[str, TableMapping]:
    """The tables of a `mapping.yaml`, without the files it names."""
    return _TABLES.validate_python(read_yaml(path))


def load_mapping(catalog: Path, source: str) -> SourceMapping:
    """The mapping of one source and its queries. `MappingError` names the file, and the place in it."""
    folder = catalog / "mappings" / source
    path = folder / FILE
    try:
        tables = read_tables(path)
        names = {b.query for t in tables.values() for b in t.blocks if b.query is not None}
        queries = {name: (folder / name).read_text() for name in sorted(names)}
        for sql in queries.values():
            check_query(sql)
        stems = {s for t in tables.values() for b in t.blocks for r in b.columns.values() for s in r.codes}
        codes = {stem: _code_rows(catalog, folder, stem) for stem in sorted(stems)}
    except (OSError, yaml.YAMLError, ValueError) as error:
        raise MappingError(f"{path}: {error}") from error
    return SourceMapping(source, tables, queries, codes)


_NO_TERM = "sssom:NoTermFound"
_TERM = "amaterm:"  # `amaterm:<list>/<code>`


def _code_rows(catalog: Path, folder: Path, stem: str) -> tuple[CodeRow, ...]:
    """The rows of `<stem>.sssom.tsv`, from the source's folder or else `catalog/crosswalks/`."""
    name = f"{stem}.sssom.tsv"
    path = folder / name if (folder / name).is_file() else catalog / "crosswalks" / name
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if line and not line.startswith("#")]
    out: list[CodeRow] = []
    for row in csv.DictReader(lines, delimiter="\t", quoting=csv.QUOTE_NONE):
        object_id, vocabulary, term = row["object_id"] or _NO_TERM, None, None
        if object_id != _NO_TERM:
            if not object_id.startswith(_TERM):
                raise ValueError(f"{name}: `{object_id}` is no term of ours")
            vocabulary, _, term = object_id.removeprefix(_TERM).partition("/")
        confidence = float(row.get("confidence") or 1.0)
        out.append(CodeRow(row["subject_label"].strip(), term, vocabulary, confidence))
    return tuple(out)


@contextmanager
def stopped_after(con: duckdb.DuckDBPyConnection) -> Generator[None]:
    """Interrupt `con` after `SECONDS`, and refuse what took longer: DuckDB cannot break off every step."""
    late = threading.Event()

    def stop() -> None:
        late.set()
        con.interrupt()

    timer = threading.Timer(SECONDS, stop)
    timer.start()
    try:
        yield
    finally:
        timer.cancel()
        if late.is_set():
            raise MappingError(f"the query takes longer than {SECONDS:g} s over no rows")


def check_query(sql: str) -> set[str]:
    """Refused unless it is one SELECT of the view `T` that gives the same rows every time: no other table, no
    function that stands for one (a file or a URL), no sample, no function whose result can change and none that takes
    a value by the order of rows without saying it. Gives the functions it calls."""
    with duckdb.connect() as parser:  # its own, as in `model`
        try:
            statements = parser.extract_statements(sql)
        except duckdb.Error as error:
            raise MappingError(f"the query does not parse: {error}") from error
        if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
            raise MappingError("a query is one SELECT")
        rows = parser.execute("SELECT json_serialize_sql(?)", [sql]).fetchall()
        unstable = {str(r[0]) for r in parser.execute(_UNSTABLE).fetchall()}
    tree: dict[str, Any] = json.loads(rows[0][0])
    if tree["error"]:
        raise MappingError(f"a query is one SELECT: {tree.get('error_message')}")
    called: set[str] = set()
    _check_node(tree, frozenset({VIEW.lower()}), unstable, called)
    return called


def parsed_query(sql: str) -> str:
    """A query as DuckDB reads it, without the places of its words: a comment or a space changes nothing."""

    def placeless(node: object) -> object:
        if isinstance(node, list):
            return [placeless(each) for each in cast("list[object]", node)]
        if isinstance(node, dict):
            return {k: placeless(v) for k, v in cast("dict[str, object]", node).items() if k != "query_location"}
        return node

    with duckdb.connect() as parser:
        tree = parser.execute("SELECT json_serialize_sql(?)", [sql]).fetchall()[0][0]
    return json.dumps(placeless(json.loads(tree)), sort_keys=True)


def _check_node(node: object, tables: frozenset[str], unstable: set[str], called: set[str]) -> None:
    """`tables` are those in scope: `T`, and the CTEs that this place of the query can see."""
    if isinstance(node, list):
        for each in cast("list[object]", node):
            _check_node(each, tables, unstable, called)
    if not isinstance(node, dict):
        return
    said = cast("dict[str, Any]", node)
    for entry in said.get("cte_map", {}).get("map", []):
        _check_node(entry["value"], tables, unstable, called)  # a CTE sees those before it, and not itself
        tables |= {entry["key"].lower()}
    kind, function = said.get("type"), said.get("function_name", "")
    names = cast("list[str]", said.get("column_names", []) if said.get("class") == "COLUMN_REF" else [])
    if kind in ("TABLE_FUNCTION", "SHOW_REF"):
        raise MappingError(f"a query reads `{VIEW}` alone, not {kind}")
    outside = kind == "BASE_TABLE" and (said["schema_name"] or said["catalog_name"])
    if outside or (kind == "BASE_TABLE" and said["table_name"].lower() not in tables):
        raise MappingError(f"a query reads `{VIEW}` alone, not {said['schema_name']}.{said['table_name']}")
    aged = function == "age" and len(said.get("arguments", [])) == 1  # from today
    if said.get("sample") or aged or function in unstable or (len(names) == 1 and names[0].lower() in _NOW):
        raise MappingError(f"a query gives the same rows every time: {function or names or 'a sample'}")
    called.add(function)
    ordered = said.get("orders") or cast("dict[str, Any]", said.get("order_bys") or {}).get("orders")
    if function in _BY_ORDER and not ordered:
        raise MappingError(f"a query gives the same rows every time: {function} needs an ORDER BY")
    for key, value in said.items():
        if key == "right" and kind == "RECURSIVE_CTE_NODE":
            _check_node(value, tables | {said["cte_name"].lower()}, unstable, called)
        elif key != "cte_map":
            _check_node(value, tables, unstable, called)


def query_reads(con: duckdb.DuckDBPyConnection, sql: str) -> set[str]:
    """The columns of the view `T` of `con` that a query reads, lower-cased."""
    return _run_of(con.sql(f"FROM {VIEW} LIMIT 0").to_arrow_table(), sql)[0]


def _run_of(empty: pa.Table, sql: str) -> tuple[set[str], set[str]]:
    """The columns a query reads, lower-cased, and those it gives, by DuckDB's plan of it over `T` with no rows."""
    with tempfile.TemporaryDirectory() as spill, duckdb.connect(config={**LIMITS, "temp_directory": spill}) as con:
        con.from_arrow(empty).create(VIEW)
        con.execute(f"SET disabled_optimizers = '{_UNPRUNED}'")
        with stopped_after(con):
            given = set(con.sql(sql).columns)
            nodes: list[dict[str, Any]] = json.loads(con.execute(f"EXPLAIN (FORMAT json) {sql}").fetchall()[0][1])
    reads: set[str] = set()
    while nodes:
        node = nodes.pop()
        nodes += node["children"]
        if node["name"].strip() == "SEQ_SCAN":
            found = node["extra_info"].get("Projections", [])
            reads.update(c.lower() for c in cast("list[str]", _several(found)))
    return reads, given


def check_columns(
    con: duckdb.DuckDBPyConnection, table: TableMapping, queries: Mapping[str, str], files: Sequence[Path]
) -> None:
    """Every stored column is set aside, has a row in a block with no query, or is read by a query; every column a
    query gives has a row (design section 4). `con` sees the stored table of `files` as `T`; a column that our reader
    added to them needs none of this."""
    if not isinstance(table.aside, dict):
        return
    empty = con.sql(f"FROM {VIEW} LIMIT 0").to_arrow_table()
    ours = {f.name for file in files for f in pq.read_schema(file) if is_added(f)} | {ROW, ORD}
    stored = [c for c in empty.column_names if c not in ours]
    read = {c.lower() for c in table.aside}
    for block in table.blocks:
        of = {r.of for r in block.columns.values() if r.of is not None and not FIXED_TERM.fullmatch(r.of)}
        meant = set(block.columns) | set(block.record.key) | of  # `with` and `names` are among the rows
        if block.query is None:
            given = set(empty.column_names)
            read |= {c.lower() for c in meant}
        else:
            check_query(queries[block.query])
            reads, given = _run_of(empty, queries[block.query])
            read |= reads
            if ROW not in given:
                raise MappingError(f"{block.query}: does not give `{ROW}`")
            if unsaid := given - meant - {ROW, ORD, ITEM}:
                raise MappingError(f"{block.query}: columns with no row: {sorted(unsaid)}")
        if absent := meant - given:
            raise MappingError(f"{block.query or 'rows'}: names columns that are not there: {sorted(absent)}")
    if left := [c for c in stored if c.lower() not in read]:
        raise MappingError(f"columns with no row, not set aside and not read by a query: {sorted(left)}")
