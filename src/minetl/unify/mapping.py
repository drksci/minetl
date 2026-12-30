"""What a mapping may say, as a closed list, and the loader of a source's mapping and its queries (design section 4).

A person's mapping of a source is `catalog/mappings/<source>/mapping.yaml`, table name to table, with the queries its
blocks name beside it."""

from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, TypeAdapter, model_validator

from minetl.unify.model import read_yaml
from minetl.unify.names import Aside, ColumnPart, FoundBy

FILE = "mapping.yaml"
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
