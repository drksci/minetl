"""The columns that questions are asked about, read back from their profile."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

from minetl.contracts.keys import params_hash
from minetl.unify.names import MAY_REST_ON, Basis, Relation


@dataclass(frozen=True)
class Value:
    value: str
    count: int
    label: str | None = None


@dataclass(frozen=True)
class Column:
    source: str
    table: str
    name: str
    facts: Mapping[str, Any]  # the column's own row of the profile
    values: tuple[Value, ...] = field(default=())
    relations: tuple[Mapping[str, Any], ...] = field(default=())  # its rows of `relations`
    listed: tuple[Mapping[str, Any], ...] = ()  # the listed key spaces that hold its values

    @property
    def key(self) -> str:
        """The column as its publisher describes it. Its rows and its undeclared values are not part of it, so a new
        word in a list does not ask again what the column means."""
        declared = {v.value: v.label for v in self.values if v.label is not None}
        said = [self.facts[f] for f in ("type", "alias", "description", "unit")]
        return params_hash([self.source, self.table, self.name, said, declared])

    @property
    def is_empty(self) -> bool:
        return not self.facts["count"]

    @property
    def is_said_elsewhere(self) -> bool:
        """Whether a join found that another column says it already, on every row."""
        return any(r["relation"] != Relation.NEAR for r in self.relations)

    @property
    def sort(self) -> tuple[int, str, str, str]:
        """Like columns beside each other: by what their values are, which needs no language, then by name."""
        f = self.facts
        kind = 0 if f["is_coded"] else 1 if f["low"] is not None else 2 if f["words"] else 3
        return kind, self.name.lower(), self.source, self.table

    def shown(self, commonest: int) -> dict[str, Any]:
        """The evidence of this column, by the names that an answer cites it by, without the empty parts."""
        f = self.facts
        rows, filled = int(f["rows"]), int(f["count"])
        values = [[v.value, v.count] for v in self.values if v.count][:commonest]
        declared = [[v.value, v.label] for v in self.values if v.label is not None][:commonest]
        equals = [
            {
                "column": f"{r['of_table']}.{r['of_column']}",
                **(
                    {"one_to_one": True}
                    if r["equal"] is None
                    else {"equal_rows": r["equal"], "filled_rows": r["filled"]}
                ),
                **({"most_apart": r["most_apart"]} if r["most_apart"] is not None else {}),
            }
            for r in self.relations
            if r["relation"] == Relation.NEAR
        ]
        equals += [dict(listed) for listed in self.listed]
        found = {
            Basis.NAME: self.name,
            Basis.ALIAS: f["alias"],
            Basis.DESCRIPTION: f["description"],
            Basis.TYPE: f["type"],
            Basis.UNIT: f["unit"],
            Basis.FILL: {"rows": rows, "filled": filled, "distinct": f["distinct"] or "many"},
            Basis.VALUES: values,
            Basis.CODES: declared,
            Basis.RANGE: [f["low"], f["high"]] if f["low"] is not None else None,
            Basis.SHAPES: f["shapes"],
            Basis.WORDS: f["words"],
            Basis.EQUALS: equals,
        }
        out: dict[str, Any] = {str(k): v for k, v in found.items() if v}
        if f["separator"]:
            out["separator"] = f["separator"]
        if f["names_people"]:
            out["withheld"] = "names people: its values are not shown"
        return with_names(out)


def with_names(shown: dict[str, Any]) -> dict[str, Any]:
    """A column's evidence, saying by name what an answer about it may rest on."""
    shown[MAY_REST_ON] = [*(str(k) for k in shown if k in set(Basis)), str(Basis.TABLE), str(Basis.LISTS)]
    return shown


def read_columns(files: Iterable[Path], relations: Iterable[Path] = ()) -> list[Column]:
    """Every column of the profiles, in the order of their tables, with what joins say of it."""
    said: dict[tuple[str, str, str], list[Mapping[str, Any]]] = {}
    for file in relations:
        for row in pq.ParquetFile(file).read().to_pylist():
            said.setdefault((str(row["source"]), str(row["table"]), str(row["column"])), []).append(row)
    own: dict[tuple[str, str, str], dict[str, Any]] = {}
    values: dict[tuple[str, str, str], list[Value]] = {}
    for file in files:
        for row in pq.ParquetFile(file).read().to_pylist():
            at = (str(row["source"]), str(row["table"]), str(row["column"]))
            if row["value"] is None:
                own[at] = row
            else:
                values.setdefault(at, []).append(Value(row["value"], row["count"], row["label"]))
    return [
        Column(*at, facts=facts, values=tuple(values.get(at, ())), relations=tuple(said.get(at, ())))
        for at, facts in own.items()
    ]


def table_key(columns: Sequence[Column]) -> str:
    """A table as its publisher describes its columns: what a `table` question is known by."""
    return params_hash(sorted(c.key for c in columns))
