"""The golden facts of the unify layer (design section 3 of `openspec/changes/unify-layer`): the loader of a source's
facts, and of the stored columns and cited rows that they are read from. A fact has no property name in it."""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal

import duckdb
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from minetl.contracts.columns import SOURCE_ROW_HASH
from minetl.unify.model import read_yaml

GOLDEN = Path(__file__).resolve().parent / "golden"
SOURCES = ("au_qld_minocc", "cz_cgs_dulni_dila")


class _Closed(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Value(_Closed):
    """What a fact's one statement holds. A `term` of null is a word that names no term; an `accuracy_m` of null, a
    position with no accuracy. `by_reader`: the value is in a text, and that reader states it, not the mapping."""

    text: str | None = None
    number: float | None = None
    unit: str | None = None
    measures: Literal["depth", "length", "width"] | None = None  # which size a number is
    date: dt.date | None = None
    year: int | None = None
    word: str | None = None
    term: str | None = None
    ref: str | None = None
    lat: float | None = None
    lon: float | None = None
    accuracy_m: float | None = None
    x: float | None = None
    y: float | None = None
    crs: str | None = None
    by_reader: str | None = None

    @model_validator(mode="after")
    def _whole(self) -> Value:
        for together in (("number", "unit"), ("lat", "lon"), ("x", "y", "crs")):
            if len({getattr(self, name) is None for name in together}) > 1:
                raise ValueError(f"given together or not at all: {together}")
        if all(getattr(self, n) is None for n in ("text", "number", "date", "year", "word", "ref", "lat", "x")):
            raise ValueError("the value says nothing")
        return self


class Fact(_Closed):
    record: str = Field(pattern=r"^[a-z0-9_]+/.+$")  # key space and key
    column: str
    says: str = Field(min_length=1)  # in plain words
    value: Value | None  # none: the column states nothing of this record


Columns = tuple[str, str]  # two columns, each written `<source>.<column>`


class Same(_Closed):
    same: Columns


class Different(_Closed):
    different: Columns


_FACTS: TypeAdapter[list[Fact | Same | Different]] = TypeAdapter(list[Fact | Same | Different])


class Stored(_Closed):
    """The columns of a stored table with their types, and the rows that the facts cite."""

    columns: dict[str, str]
    rows: list[dict[str, Any]]


def facts_of(source: str, folder: Path = GOLDEN) -> Sequence[Fact | Same | Different]:
    return _FACTS.validate_python(read_yaml(folder / f"{source}.yaml"))


def stored_of(source: str, folder: Path = GOLDEN) -> Stored:
    return Stored.model_validate(read_yaml(folder / f"{source}.rows.yaml"))


def write_stored(stored: Stored, path: Path) -> Path:
    """The cited rows as a stored table: the columns as stored, then the row's hash."""
    with duckdb.connect() as con:
        con.execute("SET TimeZone = 'UTC'")
        columns = ", ".join(f'"{name}" {kind}' for name, kind in stored.columns.items())
        con.execute(f'CREATE TABLE T ({columns}, "{SOURCE_ROW_HASH}" VARCHAR)')
        marks = ", ".join("unhex(?)" if kind == "BLOB" else "?" for kind in stored.columns.values())
        for number, row in enumerate(stored.rows):
            values = [row.get(name) for name in stored.columns]
            con.execute(f"INSERT INTO T VALUES ({marks}, ?)", [*values, f"row-{number}"])
        con.execute(f"COPY T TO '{path}' (FORMAT parquet)")
    return path
