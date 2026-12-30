"""What the layer lacks, from which the questions of the next run are opened (design section 5): a table with no facts,
a column with no row, a word with no term, and a key space with no line.

A gap is worked out from the mappings, the stored tables and the built statements, on every run; nothing is queued.
"""

# (pyarrow ships partial types)
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

from __future__ import annotations

import json
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass

import duckdb

from minetl.contracts.states import Named
from minetl.contracts.types import ChangeOperation
from minetl.unify.changes import Change
from minetl.unify.choose import quoted
from minetl.unify.columns import Column, table_key
from minetl.unify.held import literal
from minetl.unify.mapping import CodeRow, SourceMapping, TableMapping
from minetl.unify.model import Ontology
from minetl.unify.names import Aside
from minetl.unify.select import open_table, shape
from minetl.unify.trial import Layer, Table, unread_columns

PROPERTIES_OF = "property:"  # before a kind: the list that a word of a `names` column is read against


class GapKind(Named):
    NO_FACTS = "no_facts"  # a table
    NO_ROW = "no_row"  # a column, or one that is set aside as not understood
    NO_TERM = "no_term"  # a word of a column
    NO_LINE = "no_line"  # a key space that `key_spaces.yaml` does not list
    CHANGED = "changed"  # a column or a table whose row was written for another profile of it


@dataclass(frozen=True)
class Gap:
    kind: GapKind
    source: str
    table: str
    column: str | None = None  # of a query's result too
    value: str | None = None  # the word, or the key space
    vocabulary: str | None = None  # the list that a word has no term of
    count: int = 0  # the statements or rows that hold a word


@dataclass(frozen=True)
class Stale:
    """An applied `map` row whose column, or whose table where it says what several columns mean, has another profile
    now than the one that it was written for."""

    row: str  # its id
    source: str
    table: str
    column: str | None
    profile: str | None  # as it is now; None: the column is gone


def stale(rows: Sequence[Change], columns: Sequence[Column]) -> list[Stale]:
    """Of the live `map` rows, in their order, the last one of each subject, where its profile is not that of now. A
    table's facts are compared only where they carry columns: they are otherwise tried with the columns' rows."""
    tables: dict[tuple[str, str], list[Column]] = {}
    for column in columns:
        tables.setdefault((column.source, column.table), []).append(column)
    last = {r.subject: r for r in rows if r.operation is ChangeOperation.MAP and r.profile is not None}
    out: list[Stale] = []
    for subject, row in last.items():
        source, _, rest = subject.partition(":")
        for (of, table), held in tables.items():
            if of != source or not (rest == table or rest.startswith(f"{table}.")):
                continue
            if rest == table:
                said = json.loads(row.after or "{}")
                if not any(block.get("columns") for block in said.get("blocks", ())):
                    continue
                column, now = None, table_key(held)
            else:
                column = rest.removeprefix(f"{table}.")
                if column not in {c.name for c in held}:
                    column = column.partition("=")[0]
                now = next((c.key for c in held if c.name == column), None)
            if now != row.profile:
                out.append(Stale(row.id, source, table, column, now))
    return out


def gaps(
    tables: Sequence[Table],
    layer: Layer,
    key_spaces: Collection[str] | None,
    config: Mapping[str, str | int] | None = None,
    changed: Iterable[Stale] = (),
) -> list[Gap]:
    """The gaps of the stored `tables` under the mappings and statements of `layer`. Without `key_spaces` nothing is
    said of any. `changed` are the rows that `stale` finds."""
    moved = {Gap(GapKind.CHANGED, s.source, s.table, s.column) for s in changed}
    out = sorted(moved, key=lambda g: (g.source, g.table, str(g.column)))
    for table in tables:
        source, name = table.source, table.name
        mapping = layer.mappings[source]
        said = mapping.tables.get(name)
        if said is None or (not said.blocks and said.aside != Aside.OUT_OF_SCOPE):
            out.append(Gap(GapKind.NO_FACTS, source, name))
            continue
        if said.aside == Aside.OUT_OF_SCOPE:
            continue
        left = unread_columns(mapping, table, config)
        left += [c for c, why in said.aside.items() if why == Aside.NOT_UNDERSTOOD and c not in left]
        out += [Gap(GapKind.NO_ROW, source, name, column) for column in left]
        if key_spaces is not None:
            spaces = sorted({b.record.key_space for b in said.blocks} - set(key_spaces))
            out += [Gap(GapKind.NO_LINE, source, name, value=space) for space in spaces]
        out += _stated_words(table, said, layer, config)
        out += _naming_words(table, mapping, config)
    return out


def _stated_words(table: Table, said: TableMapping, layer: Layer, config: Mapping[str, str | int] | None) -> list[Gap]:
    """The words that statements hold as the source's own term: no code row judged them."""
    own = f"{table.source}:"
    start = f"{table.source}:{table.name}."
    with duckdb.connect(config=dict(config or {})) as con:
        found = con.execute(
            f"SELECT mapping_id, split_part(record_id, ':', 3), property, term, \"of\", count(*)"
            f" FROM read_parquet({literal(str(layer.statements[table.source, table.name]))})"
            f' WHERE starts_with(term, {literal(own)}) OR starts_with("of", {literal(own)}) GROUP BY ALL'
        ).fetchall()
    out: dict[tuple[str, str, str], int] = {}
    for mapping_id, kind, prop, term, of, count in found:
        column = str(mapping_id).removeprefix(start)
        for word, is_of in ((term, False), (of, True)):
            if not word or not str(word).startswith(own):
                continue
            listed = _list_of(layer.ontology, kind, prop, is_of=is_of)
            at = column
            if is_of:  # the word stands in the column that the stating column's `of` names
                at = next((r.of for b in said.blocks if (r := b.columns.get(column)) and r.of), column)
            if listed is not None:
                key = at, str(word).removeprefix(own), listed
                out[key] = out.get(key, 0) + count
    return [
        Gap(GapKind.NO_TERM, table.source, table.name, column, value, listed, count)
        for (column, value, listed), count in out.items()
    ]


def _list_of(ontology: Ontology, kind: str, prop: str, *, is_of: bool) -> str | None:
    holder = ontology.classes.get(kind)
    said = None if holder is None else holder.attributes.get(prop)
    if said is None:
        return None
    listed = said.annotations.of if is_of else said.range
    return listed if listed in ontology.enums else None


def _naming_words(table: Table, mapping: SourceMapping, config: Mapping[str, str | int] | None) -> list[Gap]:
    """The words of a `names` column that name no property. A statement keeps the column and not the word, so they are
    read from the rows."""
    said = mapping.tables[table.name]
    out: list[Gap] = []
    for block in said.blocks:
        namers = {name: row for name, row in block.columns.items() if row.names}
        listed = f"{PROPERTIES_OF}{block.record.kind}"
        if not namers:
            continue
        with open_table(table.files, config) as con:
            relation = quoted(shape(con, block, mapping.queries))
            for name, row in namers.items():
                held: list[CodeRow] = [c for stem in row.codes for c in mapping.codes[stem]]
                judged = {c.value.casefold() for c in held}
                word = f"trim(CAST({quoted(name)} AS VARCHAR))"
                found = con.execute(
                    f"SELECT {word}, count(*) FROM {relation} WHERE {word} <> '' GROUP BY 1 ORDER BY 1"
                ).fetchall()
                out += [
                    Gap(GapKind.NO_TERM, table.source, table.name, name, str(value), listed, count)
                    for value, count in found
                    if str(value).casefold() not in judged
                ]
    return out
