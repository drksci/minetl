"""What a mapping may say, as a closed list, and the loader of a source's mapping and its queries (design section 4).

A person's mapping of a source is `catalog/mappings/<source>/mapping.yaml`, table name to table, with the queries its
blocks name beside it."""

from __future__ import annotations

import json
import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal, cast

import duckdb
import yaml
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, TypeAdapter, model_validator

from minetl.unify.model import read_yaml
from minetl.unify.names import Aside, ColumnPart, FoundBy

FILE = "mapping.yaml"
VIEW = "T"  # the stored table, as a query sees it
ROW, ORD, ITEM = "_row", "_ord", "item"  # the row's hash, its number in file order, and which of a row's results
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
    readers: list[str] = []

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
        return self


class Block(_Closed):
    query: str | None = Field(default=None, pattern=r"^[^/\\]+\.sql$")  # a file beside the mapping
    record: Record
    point_is: str | None = None
    constant: dict[str, str | float] = {}
    columns: dict[str, ColumnRow] = {}


class TableMapping(_Closed):
    lang: str | None = None
    country: str | None = None
    distance_m: float | None = Field(default=None, ge=0)
    copied_m: float | None = Field(default=None, ge=0)
    aside: dict[str, Aside] | Literal[Aside.OUT_OF_SCOPE] = {}
    blocks: list[Block] = []

    @model_validator(mode="after")
    def _scope_is_the_whole_table(self) -> TableMapping:
        if isinstance(self.aside, dict):
            if columns := [c for c, why in self.aside.items() if why == Aside.OUT_OF_SCOPE]:
                raise ValueError(f"{Aside.OUT_OF_SCOPE} is said of a whole table, never of a column: {columns}")
        elif self.blocks or self.lang or self.country or self.distance_m is not None or self.copied_m is not None:
            raise ValueError(f"a table that is {Aside.OUT_OF_SCOPE} says nothing else")
        return self


@dataclass(frozen=True)
class SourceMapping:
    source: str  # the name of the folder
    tables: dict[str, TableMapping]
    queries: dict[str, str]  # the SQL of each file a block names


_TABLES = TypeAdapter(dict[str, TableMapping])


def load_mapping(catalog: Path, source: str) -> SourceMapping:
    """The mapping of one source and its queries. `MappingError` names the file, and the place in it."""
    folder = catalog / "mappings" / source
    path = folder / FILE
    try:
        tables = _TABLES.validate_python(read_yaml(path))
        names = {b.query for t in tables.values() for b in t.blocks if b.query is not None}
        queries = {name: (folder / name).read_text() for name in sorted(names)}
        for sql in queries.values():
            query_reads(sql)
    except (OSError, yaml.YAMLError, ValueError) as error:
        raise MappingError(f"{path}: {error}") from error
    return SourceMapping(source, tables, queries)


def check_names(block: Block, columns: Collection[str]) -> None:
    """A bare `of`, and every `with` and `names`, is one of `columns`: the stored table's, or for a block with a query
    what the query gives. The column may have no row in this block."""
    named: set[str] = set()
    for row in block.columns.values():
        named.update(n for n in (row.with_, row.names) if n is not None)
        if row.of is not None and not FIXED_TERM.fullmatch(row.of):
            named.add(row.of)
    if unknown := named - set(columns):
        raise MappingError(
            f"`of`, `with` or `names` names no column (a term is written with its list): {sorted(unknown)}"
        )


def query_reads(sql: str) -> set[str]:
    """The names of the columns a query reads, lower-cased, by DuckDB's own parser (design section 4). Refused unless
    it is one SELECT of the view `T`: no other table, and no function that stands for one (a file or a URL)."""
    with duckdb.connect() as parser:  # its own, as in `model`
        try:
            statements = parser.extract_statements(sql)
        except duckdb.Error as error:
            raise MappingError(f"the query does not parse: {error}") from error
        if len(statements) != 1 or statements[0].type != duckdb.StatementType.SELECT:
            raise MappingError("a query is one SELECT")
        rows = parser.execute("SELECT json_serialize_sql(?)", [sql]).fetchall()
    tree: dict[str, Any] = json.loads(rows[0][0])
    if tree["error"]:
        raise MappingError(f"a query is one SELECT: {tree.get('error_message')}")
    reads: set[str] = set()
    tables: list[tuple[str, str]] = []
    own = {VIEW.lower()}
    nodes: list[object] = [tree]
    while nodes:
        node = nodes.pop()
        if isinstance(node, list):
            nodes += cast("list[object]", node)
        elif isinstance(node, dict):
            said = cast("dict[str, Any]", node)
            if said.get("class") == "COLUMN_REF":
                reads.add(said["column_names"][-1].lower())
            elif said.get("type") in ("TABLE_FUNCTION", "SHOW_REF"):
                raise MappingError(f"a query reads `{VIEW}` alone, not {said['type']}")
            elif said.get("type") == "BASE_TABLE":
                outside = said["schema_name"] or said["catalog_name"]
                tables.append((said["table_name"], f"{outside}.{said['table_name']}" if outside else ""))
            if cte := said.get("cte_map"):
                own.update(entry["key"].lower() for entry in cte["map"])
            nodes += said.values()
    if other := [full or name for name, full in tables if full or name.lower() not in own]:
        raise MappingError(f"a query reads `{VIEW}` alone, not {sorted(other)}")
    return reads


def check_columns(con: duckdb.DuckDBPyConnection, table: TableMapping, queries: Mapping[str, str]) -> None:
    """Every stored column is set aside, has a row in a block with no query, or is read by a query; every column a
    query gives has a row (design section 4). `con` sees the stored table as `T`."""
    if not isinstance(table.aside, dict):
        return
    stored = [c for c in con.sql(f"FROM {VIEW}").columns if c not in (ROW, ORD)]
    read = {c.lower() for c in table.aside}
    for block in table.blocks:
        named = {r.of for r in block.columns.values() if r.of is not None and not FIXED_TERM.fullmatch(r.of)}
        meant = set(block.columns) | set(block.record.key) | named
        if block.query is None:
            given = {*stored, ROW}
            read |= {c.lower() for c in meant}
        else:
            read |= query_reads(queries[block.query])
            given = set(con.sql(queries[block.query]).columns)
            if ROW not in given:
                raise MappingError(f"{block.query}: does not give `{ROW}`")
            if unsaid := given - meant - {ROW, ORD, ITEM}:
                raise MappingError(f"{block.query}: columns with no row: {sorted(unsaid)}")
        check_names(block, given)
        if absent := meant - given:
            raise MappingError(f"{block.query or 'rows'}: names columns that are not there: {sorted(absent)}")
    if left := [c for c in stored if c.lower() not in read]:
        raise MappingError(f"columns with no row, not set aside and not read by a query: {sorted(left)}")
