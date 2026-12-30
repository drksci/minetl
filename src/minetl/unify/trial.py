"""`trial` and `settle`: how a proposed `map` or `add` goes live with nobody approving it (design section 5).

The baseline is the vocabulary's file, the person's mappings and the applied `change` rows. A trial builds the tables to
one side with `map_table`, which it is handed, and counts what differs. The changes of one table are tried as one, then
the run's set once; while a trial fails, the last of the rows that it names (else the last of all) is left out and it
is tried again. So a result depends on the stored tables, the files, the applied rows and the proposals alone.

A `map` row's `subject` is `<source>:<table>`, with `after` the facts of the table in the shape of a mapping's, or
`<source>:<table>.<column>`, with `after` the column's row. A code row (`…=<code>`) cannot be laid yet.

A person's row (`curated`) comes before any other: only a person replaces it. Not here: the bounds on a table's facts
(task 2.3a), whether sites are joined or split (the join is not built), and the other operations (tasks 2.5, 4.1).
"""

# (pyarrow ships partial types)
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, fields, replace
from datetime import datetime, timedelta
from itertools import groupby
from pathlib import Path
from typing import Any, Protocol, cast

import duckdb
import pyarrow as pa
from pydantic import BaseModel, ConfigDict

from minetl.contracts.errors import ContractError
from minetl.contracts.records import Erratum
from minetl.contracts.states import Named
from minetl.contracts.types import ChangeOperation, ChangeState, MappingOrigin
from minetl.unify.changes import Change, in_order, lay
from minetl.unify.choose import ID_SCHEMA, STATEMENT_SCHEMA, cells, quoted
from minetl.unify.held import literal
from minetl.unify.kinds import kind_table
from minetl.unify.mapping import FILE, Block, ColumnRow, SourceMapping, TableMapping, load_mapping
from minetl.unify.model import ColumnRole, Ontology, TermAnnotations
from minetl.unify.names import ValueType
from minetl.unify.wording import claims

RAW = "_raw"  # ends the property under which a word with no term is kept
# the bounds' figures (design section 5)
PARSED = 0.98  # of a column's values parse and lie in the property's range
SHOWN = 0.001  # of the source's things may show another value
CONTRADICTED = 0.05  # of the things where both speak
# the longest text of ours; the design states no figure
NAME_LENGTH, LABEL_LENGTH, REASON_LENGTH, TEXT_LENGTH = 64, 80, 300, 500
_LABELS = frozenset({"title", "aliases"})  # LinkML's keys
_BARRED = frozenset({"judgement", "pinned"})  # what only a person marks
assert TermAnnotations.model_fields.keys() >= _BARRED
_OURS_IN_MAP = "constant"  # the key of a block whose values are ours
_CODE_MARK = "="  # of a code row's subject, before the code
_TRIED = (ChangeOperation.MAP, ChangeOperation.ADD)
_REFUSED_WORDS = "Refused: its wording."

_TableKey = tuple[str, str]  # source, table


class Bound(Named):
    """What a row of a trial failed."""

    OPERATION = "operation"  # not one that can be tried yet
    BARRED = "barred"  # it marks what only a person marks
    WORDING = "wording"
    PERSON = "person"  # a person's row stands
    LAYS = "lays"  # the vocabulary or the mapping cannot hold it
    FITS = "fits"  # the table cannot be built with it
    PARSED = "parsed"
    SHOWN = "shown_changes"
    CONTRADICTS = "contradicts"
    MOVED = "moved"  # an `add` touched a value that had a meaning
    STATED = "stated"  # an `add` that no source states
    COVERAGE = "coverage"
    GOLDEN = "golden"


class Proposal(BaseModel):
    """What a proposer gives. The rest of a `change` row is the engine's."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    operation: ChangeOperation
    subject: str
    after: str | None = None
    reason: str
    evidence: str
    origin: MappingOrigin
    author: str
    profile: str | None = None


@dataclass(frozen=True)
class Table:
    """A stored table: its parts in order, and its licence."""

    source: str
    name: str
    files: tuple[Path, ...]
    licence: str


class MapTable(Protocol):
    """The signature of `map.map_table`."""

    def __call__(
        self,
        files: Sequence[Path],
        *,
        catalog: Path,
        mapping: SourceMapping,
        table: str,
        ontology: Ontology,
        licence: str,
        errata: Sequence[Erratum] = (),
        config: Mapping[str, str | int] | None = None,
    ) -> pa.Table: ...


# the golden facts that do not hold over the statements of the tables, each named
Golden = Callable[[Mapping[_TableKey, pa.Table]], Sequence[str]]


@dataclass(frozen=True)
class Inputs:
    """What a trial reads beside the rows. `members` is the join's (`id`, `thing_id`); a record with none is a thing
    of its own."""

    file: Path  # the vocabulary
    catalog: Path
    tables: tuple[Table, ...]
    map_table: MapTable
    golden: Golden | None = None
    members: pa.Table | None = None
    config: Mapping[str, str | int] | None = None


@dataclass(frozen=True)
class Layer:
    """The vocabulary, the mappings and the statements that a set of rows gives."""

    ontology: Ontology
    mappings: Mapping[str, SourceMapping]
    statements: Mapping[_TableKey, pa.Table]
    faults: Mapping[str, str]  # the applied rows that could not be laid, by id


@dataclass(frozen=True)
class Failure:
    bound: Bound
    why: str
    rows: tuple[str, ...] = ()  # the ids of the rows it is about; none named means any


@dataclass(frozen=True)
class Trial:
    figures: Mapping[str, Any]
    failures: tuple[Failure, ...]

    @property
    def passed(self) -> bool:
        return not self.failures


@dataclass(frozen=True)
class Settled:
    rows: tuple[Change, ...]  # one for each proposal not stored yet, in their order
    layer: Layer  # the baseline with what was applied


# --- the mappings -------------------------------------------------------------------------------------------------


def _persons(catalog: Path, source: str) -> SourceMapping:
    if (catalog / "mappings" / source / FILE).is_file():
        return load_mapping(catalog, source)
    empty: dict[str, Any] = {f.name: {} for f in fields(SourceMapping)}  # every part of a mapping but its name
    return cast("Callable[..., SourceMapping]", SourceMapping)(**(empty | {"source": source}))


@dataclass(frozen=True)
class _Subject:
    source: str
    table: str
    column: str | None


def _subject(text: str, tables: Iterable[_TableKey]) -> _Subject:
    source, _, rest = text.partition(":")
    for table in sorted((t for s, t in tables if s == source), key=len, reverse=True):
        if rest == table:
            return _Subject(source, table, None)
        if rest.startswith(f"{table}."):
            return _Subject(source, table, rest.removeprefix(f"{table}."))
    raise ValueError(f"{text}: names no stored table")


def _column_id(source: str, table: str, column: str) -> str:
    """A statement's `mapping_id`."""
    return f"{source}:{table}.{column}"


def _with_column(table: TableMapping | None, column: str, row: ColumnRow) -> TableMapping:
    if table is None or not table.blocks:
        raise ValueError("the table has no facts")
    at = [n for n, b in enumerate(table.blocks) if column in b.columns]
    if not at and len(table.blocks) > 1:
        raise ValueError(f"{column}: in none of several blocks")
    n = at[0] if at else 0
    block = table.blocks[n]
    blocks = [*table.blocks]
    blocks[n] = Block.model_validate(dict(block) | {"columns": {**block.columns, column: row}})
    aside = table.aside
    if isinstance(aside, dict):
        aside = {c: why for c, why in aside.items() if c != column}
    return TableMapping.model_validate(dict(table) | {"blocks": blocks, "aside": aside})


def _with_facts(table: TableMapping | None, said: Mapping[str, Any]) -> TableMapping:
    facts = TableMapping.model_validate(said)
    if table is None:
        return facts
    merged = dict(table) | {name: getattr(facts, name) for name in facts.model_fields_set}
    if table.blocks and "blocks" in facts.model_fields_set:  # a block keeps the columns that it is not told of
        merged["blocks"] = [
            Block.model_validate(dict(b) | {"columns": {**table.blocks[n].columns, **b.columns}})
            if n < len(table.blocks)
            else b
            for n, b in enumerate(facts.blocks)
        ]
    return TableMapping.model_validate(merged)


def _stood(mapping: SourceMapping, subject: _Subject) -> str | None:
    """The row of `subject` as it is in `mapping`."""
    table = mapping.tables.get(subject.table)
    if table is None:
        return None
    if subject.column is None:
        return table.model_dump_json(by_alias=True, exclude_defaults=True)
    for block in table.blocks:
        if row := block.columns.get(subject.column):
            return row.model_dump_json(by_alias=True, exclude_defaults=True)
    return None


def mapped(
    catalog: Path, tables: Iterable[_TableKey], rows: Iterable[Change]
) -> tuple[dict[str, SourceMapping], dict[str, str]]:
    """The person's mapping of each source of `tables` with the applied `map` rows laid over it, run by run, a table's
    facts before its columns; and why each row that could not be laid was not."""
    keys = tuple(tables)
    rows = in_order(rows)
    undone = {c.reverses for c in rows if c.state is ChangeState.APPLIED and c.operation is ChangeOperation.UNDO}
    mappings = {source: _persons(catalog, source) for source in sorted({s for s, _ in keys})}
    faults: dict[str, str] = {}
    applied = [
        c for c in rows if c.state is ChangeState.APPLIED and c.operation is ChangeOperation.MAP and c.id not in undone
    ]
    for _, of_run in groupby(applied, key=lambda c: c.run):
        for row in sorted(of_run, key=lambda c: "." in c.subject.partition(":")[2]):
            try:
                at = _subject(row.subject, keys)
                said: Any = json.loads(row.after or "null")
                if not isinstance(said, (dict, str)):
                    raise ValueError("`after` is no row")
                mapping = mappings[at.source]
                held = mapping.tables.get(at.table)
                if at.column is None:
                    table = _with_facts(held, cast("Mapping[str, Any]", said))
                elif _CODE_MARK in at.column:
                    raise ValueError("a code row cannot be laid yet")
                else:
                    table = _with_column(held, at.column, ColumnRow.model_validate(said))
                if unknown := {b.query for b in table.blocks if b.query} - mapping.queries.keys():
                    raise ValueError(f"no query {', '.join(sorted(unknown))}")
            except ValueError as error:  # a pydantic error is one
                faults[row.id] = str(error)
            else:
                mappings[at.source] = replace(mapping, tables={**mapping.tables, at.table: table})
    return mappings, faults


def _mapping_origins(rows: Iterable[Change], tables: Iterable[_TableKey]) -> dict[str, MappingOrigin]:
    """Who gave each column that an applied row maps its meaning, by `mapping_id`."""
    keys = tuple(tables)
    found: dict[str, MappingOrigin] = {}
    for row in in_order(rows):
        if row.state is ChangeState.APPLIED and row.operation is ChangeOperation.MAP:
            try:
                at = _subject(row.subject, keys)
            except ValueError:
                continue
            if at.column is not None:
                found[_column_id(at.source, at.table, at.column)] = row.origin
    return found


def _stamped(statements: pa.Table, origins: Mapping[str, MappingOrigin]) -> pa.Table:
    if not origins or not statements.num_rows:
        return statements
    held = zip(statements["mapping_id"].to_pylist(), statements["mapping_origin"].to_pylist(), strict=True)
    at = statements.schema.get_field_index("mapping_origin")
    return statements.set_column(at, "mapping_origin", pa.array([origins.get(str(m), o) for m, o in held], pa.string()))


def build(inputs: Inputs, rows: Sequence[Change], cache: dict[tuple[str, ...], pa.Table] | None = None) -> Layer:
    """The layer that the file, the person's mappings and the applied `rows` give. `cache` holds the tables built
    before, by what they are built of."""
    cache = {} if cache is None else cache
    laid = lay(inputs.file, rows)
    keys = [(t.source, t.name) for t in inputs.tables]
    mappings, faults = mapped(inputs.catalog, keys, rows)
    origins = _mapping_origins(rows, keys)
    statements: dict[_TableKey, pa.Table] = {}
    vocabulary = laid.ontology.model_dump_json()
    for table in inputs.tables:
        mapping = mappings[table.source]
        said = mapping.tables.get(table.name)
        if said is None or not said.blocks:
            statements[table.source, table.name] = STATEMENT_SCHEMA.empty_table()
            continue
        of = (table.source, table.name, said.model_dump_json(), vocabulary)
        if of not in cache:
            cache[of] = inputs.map_table(
                table.files,
                catalog=inputs.catalog,
                mapping=mapping,
                table=table.name,
                ontology=laid.ontology,
                licence=table.licence,
                config=inputs.config,
            ).cast(STATEMENT_SCHEMA)
        statements[table.source, table.name] = _stamped(cache[of], origins)
    return Layer(laid.ontology, mappings, statements, {r.id: r.reason for r in laid.refused} | faults)


# --- what only a row's own words can fail -------------------------------------------------------------------------


def _strings(said: object, key: str = "") -> Iterable[tuple[str, str]]:
    """Every key and every string of a parsed definition, with the key that it is under. Objects are lists of pairs,
    so that a key given twice hides nothing."""
    if isinstance(said, tuple):
        for name, value in cast("tuple[tuple[str, object], ...]", said):
            yield "", name
            yield from _strings(value, name)
    elif isinstance(said, list):
        for each in cast("list[object]", said):
            yield from _strings(each, key)
    elif isinstance(said, str):
        yield key, said


def _pairs(said: object) -> Iterable[tuple[str, object]]:
    if isinstance(said, tuple):
        for name, value in cast("tuple[tuple[str, object], ...]", said):
            yield name, value
            yield from _pairs(value)
    elif isinstance(said, list):
        for each in cast("list[object]", said):
            yield from _pairs(each)


def _parsed(after: str | None) -> object:
    try:
        return json.loads(after or "null", object_pairs_hook=tuple)
    except ValueError:
        return after  # read as one text


def _own_words(row: Proposal) -> Iterable[tuple[str, str, int]]:
    """What a row would have us say: where it stands, the text and the longest it may be."""
    yield "reason", row.reason, REASON_LENGTH
    said = _parsed(row.after)
    if row.operation is ChangeOperation.ADD:
        yield "name", row.subject.split(".", 3)[-1], NAME_LENGTH
        for key, text in _strings(said):
            yield key or "name", text, LABEL_LENGTH if key in _LABELS else TEXT_LENGTH if key else NAME_LENGTH
    else:  # a column's row holds the publisher's names; a constant is ours
        for name, value in _pairs(said):
            if name == _OURS_IN_MAP:
                for _, text in _strings(value):
                    yield name, text, TEXT_LENGTH


def _barred(row: Proposal) -> Failure | None:
    """Why the row is refused whatever it would do."""
    if row.operation not in _TRIED:
        return Failure(Bound.OPERATION, f"`{row.operation}` cannot be tried yet")
    person = row.origin is MappingOrigin.CURATED
    worded = sorted(
        {where for where, text, most in _own_words(row) if len(text) > most or claims(text, by_person=person)}
    )
    if worded:
        return Failure(Bound.WORDING, f"says what we may not, or too much: {', '.join(worded)}")
    marks = {name for name, value in _pairs(_parsed(row.after)) if name in _BARRED and value is not False}
    if marks and not person:
        return Failure(Bound.BARRED, f"only a person marks {', '.join(sorted(marks))}")
    return None


def _persons_stands(inputs: Inputs, row: Change) -> Failure | None:
    """A person's mapping of a column, or facts of a table, that another's row would replace."""
    if row.origin is MappingOrigin.CURATED or row.operation is not ChangeOperation.MAP:
        return None
    try:
        at = _subject(row.subject, [(t.source, t.name) for t in inputs.tables])
    except ValueError:
        return None  # `mapped` says so
    mapping = _persons(inputs.catalog, at.source)
    table = mapping.tables.get(at.table)
    aside = table is not None and (not isinstance(table.aside, dict) or at.column in table.aside)
    if _stood(mapping, at) is None and not aside:
        return None
    return Failure(Bound.PERSON, "a person's row stands", (row.id,))


# --- the trial ----------------------------------------------------------------------------------------------------

# a statement that has a meaning: under a property of the vocabulary, and no source's own term
_MEANT = f"""NOT ends_with(property, {literal(RAW)}) AND (term IS NULL OR instr(term, ':') = 0)"""
_KEY = 'record_id, "row", mapping_id, said'


def _added(rows: Sequence[Change]) -> dict[str, tuple[str, str]]:
    """What each `add` adds, by id: the section of the vocabulary and the name."""
    found: dict[str, tuple[str, str]] = {}
    for row in rows:
        if row.operation is ChangeOperation.ADD:
            parts = row.subject.split(".", 3)
            found[row.id] = (parts[0] if len(parts) == 2 else parts[2], parts[-1])
    return found


def _whole(layer: Layer, keys: Iterable[_TableKey]) -> pa.Table:
    return pa.concat_tables([STATEMENT_SCHEMA.empty_table(), *(layer.statements[k] for k in keys)])


def _members(inputs: Inputs, *statements: pa.Table) -> pa.Table:
    """`id` and `thing_id` of every record that the statements speak of or name."""
    with duckdb.connect() as con:
        for n, table in enumerate(statements):
            con.register(f"s{n}", table)
        con.register("joined", ID_SCHEMA.empty_table() if inputs.members is None else inputs.members)
        of = " UNION ".join(
            f"SELECT record_id AS id FROM s{n} UNION SELECT ref_id FROM s{n}" for n in range(len(statements))
        )
        return (
            con.sql(
                f"SELECT r.id, coalesce(j.thing_id, r.id) AS thing_id FROM ({of}) r LEFT JOIN joined j USING (id)"
                " WHERE r.id IS NOT NULL ORDER BY r.id"
            )
            .to_arrow_table()
            .cast(ID_SCHEMA)
        )


def _shown(con: duckdb.DuckDBPyConnection, layer: Layer, statements: pa.Table, members: pa.Table, name: str) -> None:
    """The values of the kinds' tables of `layer` as the table `name`: thing, column, value. A source's own term has
    no meaning and is no value here."""
    ontology = layer.ontology
    con.execute(f'CREATE TEMP TABLE {name} (thing VARCHAR, "column" VARCHAR, value VARCHAR)')
    chosen = cells(con, ontology, statements=statements, members=members, targets=members).read_all()
    for kind in ontology.classes:
        wide = kind_table(
            con, ontology, kind, statements=statements, members=members, targets=members, cells=chosen
        ).read_all()
        if not wide.num_rows:
            continue
        con.register("wide", wide)
        for column in ontology.columns(kind):
            if column.role is not ColumnRole.VALUE:
                continue
            said = ontology.classes[kind].attributes[column.property]
            value = quoted(column.name)
            if ontology.value_type(said) is ValueType.TERM and said.annotations.of is None:
                value = (
                    f"nullif(list_filter({value}, lambda x: instr(x, ':') = 0), [])"
                    if ontology.is_list(said)
                    else f"CASE WHEN instr({value}, ':') = 0 THEN {value} END"
                )
            con.execute(
                f"INSERT INTO {name} SELECT id, {literal(f'{kind}.{column.name}')}, CAST(to_json({value}) AS VARCHAR)"
                f" FROM wide WHERE ({value}) IS NOT NULL"
            )
        con.unregister("wide")


def _count(con: duckdb.DuckDBPyConnection, sql: str) -> int:
    [(n,)] = con.execute(sql).fetchall()
    return int(n or 0)


def _contradictions(
    con: duckdb.DuckDBPyConnection, layer: Layer, statements: pa.Table, members: pa.Table, column: str, rivals: set[str]
) -> tuple[int, int]:
    """The things and properties where `column` and a rival both speak, and those where `column` states another value.
    A property with a `choose` takes several values as written, and none is counted."""
    plain = [
        {"kind": kind, "property": name}
        for kind, holder in layer.ontology.classes.items()
        for name, said in holder.attributes.items()
        if said.annotations.choose is None and said.annotations.of is None and not said.multivalued
    ]
    con.register("plain", pa.Table.from_pylist(plain, pa.schema([("kind", pa.string()), ("property", pa.string())])))
    con.register("every", statements)
    ours = list(rivals - {column})
    sides = []
    for of in ([column], ours, [column, *ours]):
        wanted = ", ".join(map(literal, of)) or "NULL"
        side = con.sql(
            f"SELECT s.* FROM every s SEMI JOIN plain USING (kind, property) WHERE mapping_id IN ({wanted})"
        ).to_arrow_table()
        sides.append(cells(con, layer.ontology, statements=side, members=members, targets=members).read_all())
    for name, table in zip(("one", "other", "together"), sides, strict=True):
        con.register(name, table)
    both = (
        ' FROM one a JOIN other b ON a.thing_id = b.thing_id AND a.property = b.property AND a."of" IS NOT DISTINCT'
        ' FROM b."of" JOIN together c ON c.thing_id = a.thing_id AND c.property = a.property AND c."of" IS NOT'
        ' DISTINCT FROM a."of"'
    )
    spoken = _count(con, f"SELECT count(*){both}")
    differ = _count(con, f"SELECT count(*){both} WHERE c.value_count > b.value_count")
    return spoken, differ


def trial(inputs: Inputs, baseline: Layer, after: Layer, rows: Sequence[Change]) -> Trial:
    """Count what differs between `baseline` and `after`, which is it with `rows` applied, against the bounds of each
    row's operation."""
    mine = {r.id for r in rows}
    if faults := {i: why for i, why in after.faults.items() if i in mine}:
        return Trial({}, tuple(Failure(Bound.LAYS, why, (i,)) for i, why in faults.items()))
    keys = [(t.source, t.name) for t in inputs.tables]
    columns: dict[str, str] = {}  # mapping_id -> the row that maps it
    touched: set[_TableKey] = set()
    for row in rows:
        if row.operation is ChangeOperation.MAP:
            at = _subject(row.subject, keys)
            touched.add((at.source, at.table))
            if at.column is not None:
                columns[_column_id(at.source, at.table, at.column)] = row.id
    added = _added(rows)
    # a new property changes the kinds' tables only where something states it
    touched |= {k for k in keys if not after.statements[k].equals(baseline.statements[k])}
    old, new = _whole(baseline, keys), _whole(after, keys)
    persons = {
        _column_id(t.source, t.name, column)
        for t in inputs.tables
        if (said := _persons(inputs.catalog, t.source).tables.get(t.name)) is not None
        for block in said.blocks
        for column in block.columns
    } - columns.keys()
    failures: list[Failure] = []
    per_column: dict[str, dict[str, int]] = {}
    with duckdb.connect(config=dict(inputs.config or {})) as con:
        con.register("old_all", _whole(baseline, touched))
        con.register("new_all", _whole(after, touched))
        for side, of in (("b", "old_all"), ("a", "new_all")):
            con.execute(
                f'CREATE TEMP TABLE {side} AS SELECT {_KEY}, property, "of", term, is_invalid, ({_MEANT}) AS meant,'
                f" count(*) AS n FROM {of} GROUP BY ALL"
            )
        total = f"SELECT {_KEY}, sum(n) AS n FROM {{}} GROUP BY ALL"
        lost = _count(
            con,
            f"SELECT sum(greatest(x.n - coalesce(y.n, 0), 0)) FROM ({total.format('b')}) x"
            f" LEFT JOIN ({total.format('a')}) y USING ({_KEY})",
        )
        con.execute(
            f"CREATE TEMP TABLE gone AS SELECT {', '.join(f'b.{c}' for c in _KEY.split(', '))},"
            " b.n - coalesce(a.n, 0) AS n FROM b LEFT JOIN a ON "
            + " AND ".join(f"a.{c} IS NOT DISTINCT FROM b.{c}" for c in (*_KEY.split(", "), "property", '"of"', "term"))
            + " WHERE b.meant AND b.n > coalesce(a.n, 0) AND EXISTS (SELECT 1 FROM a WHERE "
            + " AND ".join(f"a.{c} IS NOT DISTINCT FROM b.{c}" for c in _KEY.split(", "))
            + ")"
        )
        moved = _count(con, "SELECT sum(n) FROM gone")
        covered = [
            _count(con, f'SELECT count(DISTINCT (mapping_id, "row")) FROM {side} WHERE meant AND NOT is_invalid')
            for side in ("b", "a")
        ]
        if covered[1] < covered[0]:
            failures.append(Failure(Bound.COVERAGE, f"coverage falls from {covered[0]} to {covered[1]}"))
        for column, row in columns.items():
            said = f"FROM new_all WHERE mapping_id = {literal(column)}"
            n, bad = _count(con, f"SELECT count(*) {said}"), _count(con, f"SELECT count(*) {said} AND is_invalid")
            per_column[column] = {"statements": n, "invalid": bad}
            if n and (n - bad) / n < PARSED:
                failures.append(Failure(Bound.PARSED, f"{column}: {bad} of {n} values do not fit", (row,)))
        for row, (section, name) in added.items():
            of_kind = {
                "attributes": f"property = {literal(name)}",
                "permissible_values": f'(term = {literal(name)} OR "of" = {literal(name)})',
            }.get(section)
            if of_kind is None:  # a list is stated where a property of it is
                held = [
                    literal(p)
                    for holder in after.ontology.classes.values()
                    for p, s in holder.attributes.items()
                    if s.range == name
                ]
                of_kind = f"property IN ({', '.join(held) or 'NULL'})"
            con.register("new_whole", new)
            if not _count(con, f"SELECT count(*) FROM new_whole WHERE {of_kind}"):
                failures.append(Failure(Bound.STATED, f"no source states `{name}`", (row,)))
            onto = _count(
                con,
                f"SELECT sum(g.n) FROM gone g SEMI JOIN (SELECT * FROM a WHERE {of_kind}) x USING ({_KEY})",
            )
            if onto:  # the `add` and the rows that would put them there
                naming = (r.id for r in rows if name in {text for _, text in _strings(_parsed(r.after))})
                failures.append(
                    Failure(Bound.MOVED, f"`{name}` takes {onto} values that had a meaning", (row, *naming))
                )
        sources = {s for s, _ in touched}
        members = _members(inputs, old, new)
        con.register("member", members)
        con.register("old_touched", _whole(baseline, touched))
        con.register("new_touched", _whole(after, touched))
        # the things of the touched tables, with every record of theirs
        near = con.sql(
            "SELECT * FROM member WHERE thing_id IN (SELECT thing_id FROM member WHERE id IN"
            " (SELECT record_id FROM old_touched UNION SELECT record_id FROM new_touched))"
        ).to_arrow_table()
        con.register("near", near)
        _shown(con, baseline, old, near, "was")
        _shown(con, after, new, near, "is_now")
        con.register("old_whole", old)
        con.register("new_whole", new)
        wanted = ", ".join(map(literal, sorted(sources))) or "NULL"
        things = _count(
            con,
            "SELECT count(DISTINCT thing_id) FROM near WHERE id IN (SELECT record_id FROM old_whole WHERE source IN"
            f" ({wanted}) UNION SELECT record_id FROM new_whole WHERE source IN ({wanted}))",
        )
        shown = _count(
            con,
            'SELECT count(DISTINCT w.thing) FROM was w LEFT JOIN is_now i USING (thing, "column")'
            " WHERE i.value IS DISTINCT FROM w.value",
        )
        if shown > SHOWN * things:
            failures.append(
                Failure(Bound.SHOWN, f"{shown} of {things} things show another value", tuple(columns.values()))
            )
        for column, row in columns.items():
            spoken, differ = _contradictions(con, after, new, near, column, persons | columns.keys())
            per_column[column] |= {"both": spoken, "differ": differ}
            if differ > CONTRADICTED * spoken:
                failures.append(
                    Failure(Bound.CONTRADICTS, f"{column}: another value on {differ} of {spoken} things", (row,))
                )
    broken: list[str] = []
    if inputs.golden is not None:
        broken = sorted(set(inputs.golden(after.statements)) - set(inputs.golden(baseline.statements)))
        if broken:
            failures.append(Failure(Bound.GOLDEN, f"golden facts that no longer hold: {', '.join(broken)}"))
    figures = {
        "lost": lost,
        "moved": moved,
        "shown": shown,
        "things": things,
        "coverage": {"before": covered[0], "after": covered[1]},
        "columns": per_column,
        "golden_broken": broken,
    }
    return Trial(figures, tuple(failures))


# --- settle -------------------------------------------------------------------------------------------------------


def _groups(rows: Sequence[Change], tables: Sequence[_TableKey]) -> list[list[Change]]:
    """The rows that are tried as one: those of one table, and each `add` with the rows that name what it adds."""
    of: dict[str, str] = {}
    for row in rows:
        of[row.id] = row.id
        if row.operation is ChangeOperation.MAP:
            try:
                at = _subject(row.subject, tables)
                of[row.id] = f"{at.source}:{at.table}"
            except ValueError:
                pass
    named = {r.id: {text for _, text in _strings(_parsed(r.after))} for r in rows}
    for i, (_, name) in _added(rows).items():
        for other in rows:
            if other.id != i and name in named[other.id]:
                was, becomes = of[i], of[other.id]
                of = {k: becomes if v == was else v for k, v in of.items()}
    groups: dict[str, list[Change]] = {}
    for row in rows:
        groups.setdefault(of[row.id], []).append(row)
    return list(groups.values())


def settle(
    proposals: Sequence[Proposal], *, inputs: Inputs, stored: Sequence[Change], run: str, now: datetime
) -> Settled:
    """A `change` row for each proposal that is not stored yet: `applied` if it passes its trial, `waiting` with why
    if not, `refused` if it may not be made at all. `run` is new, and `now` has a zone; the rows are stamped later
    than every stored one."""
    if any(c.run == run for c in stored):
        raise ContractError(f"the run id `{run}` is used")
    if now.tzinfo is None:
        raise ContractError("a time without its zone")
    at = max([now, *(datetime.fromisoformat(c.at) + timedelta(microseconds=1) for c in stored)])
    seen = {(c.operation, c.subject, c.after, c.profile) for c in stored}
    fresh: list[Proposal] = []
    for proposal in proposals:
        of = (proposal.operation, proposal.subject, proposal.after, proposal.profile)
        if of not in seen:
            seen.add(of)
            fresh.append(proposal)
    cache: dict[tuple[str, ...], pa.Table] = {}
    baseline = build(inputs, stored, cache)
    keys = [(t.source, t.name) for t in inputs.tables]
    done: dict[str, Change] = {}
    open_: list[Change] = []

    def close(row: Change, state: ChangeState, figures: Mapping[str, Any], failed: Sequence[Failure] = ()) -> None:
        said = dict(figures)
        if failed:
            said["failed"] = [{"bound": f.bound, "why": f.why} for f in failed]
        update: dict[str, Any] = {"state": state, "trial": json.dumps(said, sort_keys=True, ensure_ascii=False)}
        if any(f.bound is Bound.WORDING for f in failed):  # a change is published: what was refused is not said again
            update |= {"after": None, "reason": _REFUSED_WORDS}
        done[row.id] = row.model_copy(update=update)

    for n, proposal in enumerate(fresh):
        before = None
        if proposal.operation is ChangeOperation.MAP:
            try:
                subject = _subject(proposal.subject, keys)
                before = _stood(baseline.mappings[subject.source], subject)
            except ValueError:
                pass
        row = Change(
            id=f"{run}-{n:06d}",
            at=at.isoformat(),
            run=run,
            before=before,
            state=ChangeState.APPLIED,
            **proposal.model_dump(),
        )
        if barred := _barred(proposal):
            close(row, ChangeState.REFUSED, {}, [barred])
        elif stands := _persons_stands(inputs, row):
            close(row, ChangeState.WAITING, {}, [stands])
        else:
            open_.append(row)

    def surviving(rows: list[Change], accepted: Sequence[Change]) -> tuple[list[Change], Mapping[str, Any]]:
        """`rows` less those left out, over `accepted`, and the figures of the trial that the rest passed."""
        while rows:
            tried = [*accepted, *rows]
            try:
                after = build(inputs, [*stored, *tried], cache)
            except (ValueError, KeyError, ContractError, duckdb.Error) as error:
                found = Trial({}, (Failure(Bound.FITS, str(error)),))
            else:
                found = trial(inputs, baseline, after, tried)
            if found.passed:
                return rows, found.figures
            mine = {r.id for r in rows}
            named = {i for f in found.failures for i in f.rows} & mine
            out = next(r for r in reversed(rows) if not named or r.id in named)
            why = [f for f in found.failures if not f.rows or out.id in f.rows] or list(found.failures)
            close(out, ChangeState.WAITING, found.figures, why)
            rows = [r for r in rows if r is not out]
        return rows, {}

    accepted: list[Change] = []
    figures: dict[str, Mapping[str, Any]] = {}
    groups = _groups(open_, keys)
    for group in groups:
        kept, of_group = surviving(group, ())
        accepted += kept
        figures |= {r.id: of_group for r in kept}
    if len(groups) > 1:
        accepted, of_set = surviving(sorted(accepted, key=lambda r: r.id), ())
        figures = {r.id: of_set for r in accepted}
    for row in accepted:
        close(row, ChangeState.APPLIED, figures[row.id])
    rows = tuple(done[i] for i in sorted(done))
    return Settled(rows, build(inputs, [*stored, *rows], cache))
