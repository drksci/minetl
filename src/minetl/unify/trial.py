"""`trial` and `settle`: how a proposed `map` or `add` goes live with nobody approving it (design section 5).

The baseline is the vocabulary's file, the person's mappings and the applied `change` rows. A trial builds the tables to
one side with `map_table`, as files, and counts what differs, by SQL. The changes of one table are tried as one, then
the run's set once; while a trial fails, every row that a failure names is left out at once and the rest is tried
again. So a result depends on the stored tables, the files, the applied rows and the proposals, and not on their order.

A `map` row's `subject` is `<source>:<table>`, with `after` the facts of the table in the shape of a mapping's;
`<source>:<table>.<column>`, with `after` the column's row; or `<source>:<table>.<column>=<value>`, a code row, with
`after` its `term` and `vocabulary`.

A person's row (`curated`) comes before any other, and waits only if it cannot be laid or built. A row that rests on
a model is applied only while its proposer is at the bar, and what states a table's facts is held to their bounds
(`facts.py`); a key that fails its own is replaced by the row's own hash. Not here: whether sites are joined or split
(the join is not built), and the other operations (tasks 2.5, 4.1).
"""

# (pyarrow ships partial types)
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

from __future__ import annotations

import hashlib
import json
import tempfile
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from functools import partial
from itertools import groupby
from pathlib import Path
from typing import Any, Protocol, cast

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import BaseModel, ConfigDict

from minetl.contracts.columns import SOURCE_ROW_HASH
from minetl.contracts.errors import ContractError
from minetl.contracts.records import Erratum
from minetl.contracts.statement import STATEMENT_SCHEMA
from minetl.contracts.states import Named
from minetl.contracts.types import ChangeOperation, ChangeState, MappingOrigin
from minetl.unify import facts
from minetl.unify.changes import Change, in_order, lay
from minetl.unify.choose import (
    ID_SCHEMA,
    M_PER_DEGREE,
    UNKNOWN_TERM,
    VALUE_KEY,
    cells,
    point_function,
    quoted,
    view,
)
from minetl.unify.held import literal
from minetl.unify.kinds import kind_table
from minetl.unify.map import RAW
from minetl.unify.mapping import (
    FILE,
    FIXED_TERM,
    Block,
    CodeRow,
    ColumnRow,
    SourceMapping,
    TableMapping,
    load_mapping,
    query_reads,
)
from minetl.unify.model import ColumnRole, Ontology, TermAnnotations
from minetl.unify.names import Aside, ColumnPart, FoundBy, ValueType
from minetl.unify.profile import stated
from minetl.unify.select import ORD, ROW, open_table
from minetl.unify.units import units_named
from minetl.unify.wording import claims

# the bounds' figures (design section 5)
PARSED = 0.98  # of a column's filled cells give a value that parses and lies in the property's range
SHOWN = 0.001  # of a source's things may show another value, since a person last mapped the source
CONTRADICTED = 0.05  # of the things where both speak
PRECISION = 0.95  # the bar: of what a proposer says, against what a person has written
# the longest text of ours; the design states no figure
NAME_LENGTH, LABEL_LENGTH, REASON_LENGTH, TEXT_LENGTH = 64, 80, 300, 500
_LABELS = frozenset({"title", "aliases"})  # LinkML's keys
_BARRED = frozenset({"judgement", "pinned"})  # what only a person marks
assert TermAnnotations.model_fields.keys() >= _BARRED
_EXPRESSION = "expression"  # SQL that a model may not have us run
_CONSTANT, _OF, _TERM = "constant", "of", "term"  # keys of a mapping that say a term
_UNIT_LIST = "unit"  # the object vocabulary of the code rows of a unit
_CODE_MARK = "="  # of a code row's subject, before the value
_TRIED = (ChangeOperation.MAP, ChangeOperation.ADD)
_RANK = {MappingOrigin.CURATED: 3, MappingOrigin.DERIVED: 2, MappingOrigin.INFERRED: 1}
_REFUSED_WORDS = "Refused: its wording."
_REFUSED_AUTHOR = "refused"
_KEY_FIGURE = "key"  # in `trial`: what a row is known by when it is proposed again
# The version of the bounds and of what `retry` does with them: the loop tries the applied rows again when it changes.
BOUNDS = 2
# what a row can be the fault of. Anything else (no memory, no time, no disk) is the run's, and changes no row.
ROW_FAULTS = (ValueError, KeyError, ContractError, RecursionError, duckdb.ProgrammingError, duckdb.DataError)
ENGINE = "minetl"  # the author of an `undo` row
_UNDONE_REASON = "It no longer passes its trial."
_BROKEN_WHY = "its table can no longer be built with it"

_TableKey = tuple[str, str]  # source, table


class Bound(Named):
    """What a row of a trial failed."""

    OPERATION = "operation"  # not one that can be tried yet
    BARRED = "barred"  # what only a person may write
    WORDING = "wording"
    PERSON = "person"  # a person's row stands
    RIVAL = "rival"  # the run says two things of one subject
    LAYS = "lays"  # the vocabulary or the mapping cannot hold it
    FITS = "fits"  # the table cannot be built with it
    PARSED = "parsed"
    SHOWN = "shown_changes"
    CONTRADICTS = "contradicts"
    MEMBERSHIP = "membership"  # too many things joined or split
    MOVED = "moved"  # an `add` touched a value that had a meaning
    ADD_SHOWN = "add_shown"  # an `add` changed what was shown
    STATED = "stated"  # an `add` that no source states
    COVERAGE = "coverage"
    GOLDEN = "golden"
    BELOW_BAR = "below_bar"  # its proposer is not measured at `PRECISION`
    UNIT = "unit"  # a quantity whose unit is missing, cannot be converted, or is not what the publisher says


_HARD = (Bound.LAYS, Bound.FITS)  # what a person's row waits on too
_ISOLATED = (Bound.FITS, Bound.GOLDEN)  # failures that name no row until each is tried alone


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


# the golden facts that do not hold over the statement files of the tables, each named
Golden = Callable[[Mapping[_TableKey, Path]], Sequence[str]]


@dataclass(frozen=True)
class Inputs:
    """What a trial reads beside the rows. `work` is a folder for the files it builds. `baseline` is the stored
    statement file of each table as the stored rows give it; without it they are built. `members` is the join's file
    (`id`, `thing_id`); a record with none is a thing of its own. `join` gives that file for a layer
    (`matching.members_of`): with it the things that the rows join and split are counted and bounded, and without it
    every record stays where it is. `precision` is each proposer's, by its author: one that is not there is below the
    bar. `meant` is what the vocabulary's answers say each column of a table means."""

    file: Path  # the vocabulary
    catalog: Path
    tables: tuple[Table, ...]
    map_table: MapTable
    work: Path
    baseline: Mapping[_TableKey, Path] | None = None
    golden: Golden | None = None
    members: Path | None = None
    join: Callable[[Layer], Path] | None = None
    config: Mapping[str, str | int] | None = None
    precision: Mapping[str, float] = field(default_factory=lambda: {})
    completes: bool = False  # a column with no row is set aside in every table, also one that only a person maps
    meant: Mapping[_TableKey, Mapping[str, Sequence[str]]] | None = None


@dataclass(frozen=True)
class Layer:
    """The vocabulary, the mappings and the statement files that a set of rows gives."""

    ontology: Ontology
    mappings: Mapping[str, SourceMapping]
    statements: Mapping[_TableKey, Path]
    faults: Mapping[str, str]  # the applied rows that could not be laid, by id


@dataclass(frozen=True)
class Failure:
    bound: Bound | facts.FactBound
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
    rows: tuple[Change, ...]  # one for each proposal that is news, in the order of the proposals
    layer: Layer  # the baseline with what was applied


# --- the mappings -------------------------------------------------------------------------------------------------


def persons(catalog: Path, source: str) -> SourceMapping:
    """The person's mapping of a source, empty where it has none."""
    if (catalog / "mappings" / source / FILE).is_file():
        return load_mapping(catalog, source)
    return SourceMapping(source, {}, {}, {})


def _stored_columns(tables: Iterable[Table]) -> dict[_TableKey, frozenset[str]]:
    return {
        (t.source, t.name): frozenset(n for f in t.files for n in pq.read_schema(f).names) - {SOURCE_ROW_HASH}
        for t in tables
    }


@dataclass(frozen=True)
class _Subject:
    source: str
    table: str
    column: str | None
    value: str | None = None  # of a code row


def _subject(text: str, tables: Mapping[_TableKey, frozenset[str]]) -> _Subject:
    source, _, rest = text.partition(":")
    for table in sorted((t for s, t in tables if s == source), key=len, reverse=True):
        if rest == table:
            return _Subject(source, table, None)
        if rest.startswith(f"{table}."):
            column = rest.removeprefix(f"{table}.")
            if column in tables[source, table] or _CODE_MARK not in column:
                return _Subject(source, table, column)
            column, _, value = column.partition(_CODE_MARK)
            return _Subject(source, table, column, value)
    raise ValueError(f"{text}: names no stored table")


def _column_id(source: str, table: str, column: str) -> str:
    """A statement's `mapping_id`; a block's constants have no column."""
    return f"{source}:{table}.{column}" if column else f"{source}:{table}"


def _row_at(table: TableMapping, column: str) -> ColumnRow | None:
    return next((b.columns[column] for b in table.blocks if column in b.columns), None)


def _stem(table: str, column: str) -> str:
    """The name of the code rows that `change` rows give a column, beside the stems of files."""
    return f"{ChangeOperation.MAP}:{table}.{column}"


def _with_column(table: TableMapping | None, column: str, row: ColumnRow) -> TableMapping:
    if table is None or not table.blocks:
        raise ValueError("the table has no facts")
    at = [n for n, b in enumerate(table.blocks) if column in b.columns]
    if not at and len(table.blocks) > 1:
        raise ValueError(f"{column}: in none of several blocks")
    blocks = [*table.blocks]
    for n in at or [0]:
        block = blocks[n]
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


def _codes_of(mapping: SourceMapping, row: ColumnRow) -> list[CodeRow]:
    return [c for stem in row.codes for c in mapping.codes[stem]]


def _same_word(code: CodeRow, value: str, vocabulary: str | None) -> bool:
    return code.value.casefold() == value.casefold() and (
        code.vocabulary == vocabulary or code.vocabulary is None or vocabulary is None
    )


def _with_code(mapping: SourceMapping, at: _Subject, said: Mapping[str, Any], origin: MappingOrigin) -> SourceMapping:
    """`mapping` with a code row: the column gets its own copy of its code rows, with this one in place of another of
    the same word."""
    assert at.column is not None and at.value is not None
    table = mapping.tables.get(at.table)
    held = None if table is None else _row_at(table, at.column)
    if table is None or held is None:
        raise ValueError(f"{at.column}: the column has no row")
    if said.keys() - {_TERM, "vocabulary"}:
        raise ValueError("a code row says a `term` and its `vocabulary`")
    term, vocabulary = said.get(_TERM), said.get("vocabulary")
    if not all(each is None or isinstance(each, str) for each in (term, vocabulary)) or (term and not vocabulary):
        raise ValueError("a term is of a list")
    stem = _stem(at.table, at.column)
    kept = [c for c in _codes_of(mapping, held) if not _same_word(c, at.value, vocabulary)]
    rows = (*kept, CodeRow(at.value, term, vocabulary, 1.0, origin))
    update: dict[str, Any] = {"codes": [stem]}
    if not (held.by or held.names or held.part is ColumnPart.UNIT or vocabulary == _UNIT_LIST):
        update["by"] = FoundBy.CODE
    row = ColumnRow.model_validate(held.model_dump(by_alias=True) | update)
    table = _with_column(table, at.column, row)
    return replace(mapping, tables={**mapping.tables, at.table: table}, codes={**mapping.codes, stem: rows})


def _laid(mapping: SourceMapping, at: _Subject, after: str | None, origin: MappingOrigin) -> SourceMapping:
    """`mapping` with one `map` row over it, and who said what of it."""
    said: Any = json.loads(after or "null")
    if not isinstance(said, (dict, str)):
        raise ValueError("`after` is no row")
    if at.value is not None:
        return _with_code(mapping, at, cast("Mapping[str, Any]", said), origin)
    held = mapping.tables.get(at.table)
    origins = dict(mapping.origins)
    if at.column is None:
        facts = cast("Mapping[str, Any]", said)
        table = _with_facts(held, facts)
        origins[at.table, ""] = origin
        for block in TableMapping.model_validate(facts).blocks:
            origins |= {(at.table, column): origin for column in block.columns}
    else:
        row = ColumnRow.model_validate(said)
        old = None if held is None else _row_at(held, at.column)
        if old is not None and not row.codes and _stem(at.table, at.column) in old.codes:
            row = row.model_copy(update={"codes": old.codes})
        table = _with_column(held, at.column, row)
        # a part or a namer says how another column is read
        for column in (at.column, row.with_, row.names):
            if column is not None:
                origins[at.table, column] = origin
    if unknown := {b.query for b in table.blocks if b.query} - mapping.queries.keys():
        raise ValueError(f"no query {', '.join(sorted(unknown))}")
    return replace(mapping, tables={**mapping.tables, at.table: table}, origins=origins)


def _order_in_run(row: Change) -> int:
    """A table's facts before its columns, and a column before its code rows."""
    rest = row.subject.partition(":")[2]
    return 2 if _CODE_MARK in rest else 1 if "." in rest else 0


def mapped(inputs: Inputs, rows: Iterable[Change]) -> tuple[dict[str, SourceMapping], dict[str, str]]:
    """The person's mapping of each source of the tables with the applied `map` rows laid over it, run by run; and why
    each row that could not be laid was not."""
    columns = _stored_columns(inputs.tables)
    rows = in_order(rows)
    undone = {c.reverses for c in rows if c.state is ChangeState.APPLIED and c.operation is ChangeOperation.UNDO}
    mappings = {source: persons(inputs.catalog, source) for source in sorted({s for s, _ in columns})}
    faults: dict[str, str] = {}
    applied = [
        c for c in rows if c.state is ChangeState.APPLIED and c.operation is ChangeOperation.MAP and c.id not in undone
    ]
    for _, of_run in groupby(applied, key=lambda c: c.run):
        for row in sorted(of_run, key=_order_in_run):
            try:
                at = _subject(row.subject, columns)
                mappings[at.source] = _laid(mappings[at.source], at, row.after, row.origin)
            except (ValueError, RecursionError) as error:  # a pydantic error is a ValueError
                faults[row.id] = str(error)
    return mappings, faults


# --- the build ----------------------------------------------------------------------------------------------------


def _of_table(mapping: SourceMapping, table: str) -> tuple[object, ...]:
    """What a table's statements hang on in its mapping."""
    said = mapping.tables.get(table)
    stems = sorted({s for b in said.blocks for r in b.columns.values() for s in r.codes}) if said else []
    return (
        said.model_dump_json(by_alias=True) if said else None,
        [(s, [vars(c) for c in mapping.codes[s]]) for s in stems],
        sorted((column, origin) for (of, column), origin in mapping.origins.items() if of == table),
    )


def _said_of_table(mapping: SourceMapping, table: str) -> tuple[object, ...]:
    """What `_of_table` holds of a mapping, its code rows in no order: a row said again is put last."""
    said, codes, _ = _of_table(mapping, table)
    return said, [(stem, sorted(rows, key=repr)) for stem, rows in cast("list[tuple[str, list[object]]]", codes)]


def completed(
    mapping: SourceMapping, table: Table, config: Mapping[str, str | int] | None, *, is_every: bool = False
) -> SourceMapping:
    """`mapping` with each stored column that nothing of the table reads set aside as not understood, where `change`
    rows map the table: a column with no row yet, or whose row was left out, is a gap and no fault of the others."""
    said = mapping.tables.get(table.name)
    is_mapped = is_every or any(of == table.name for of, _ in mapping.origins)
    if said is None or not isinstance(said.aside, dict) or not is_mapped:
        return mapping
    left = {name: Aside.NOT_UNDERSTOOD for name in unread_columns(mapping, table, config)}
    whole = TableMapping.model_validate(dict(said) | {"aside": {**left, **said.aside}})
    return replace(mapping, tables={**mapping.tables, table.name: whole})


def unread_columns(mapping: SourceMapping, table: Table, config: Mapping[str, str | int] | None = None) -> list[str]:
    """The stored columns that no block of the table's mapping reads."""
    said = mapping.tables[table.name]
    read: set[str] = set()
    with open_table(table.files, config) as con:
        stored = [name for name, *_ in con.execute("DESCRIBE T").fetchall()]
        for block in said.blocks:
            if block.query is None:
                of = {r.of for r in block.columns.values() if r.of is not None}
                read |= {c.lower() for c in set(block.columns) | set(block.record.key) | of}
            else:
                read |= query_reads(con, mapping.queries[block.query])
    return [name for name in stored if name.lower() not in read and name not in (ROW, ORD)]


def build(inputs: Inputs, rows: Sequence[Change], base: Layer | None = None) -> Layer:
    """The layer that the file, the person's mappings and the applied `rows` give. A table whose mapping is that of
    `base` keeps its file; without `base`, `inputs.baseline` is taken as these rows'."""
    laid = lay(inputs.file, rows)
    mappings, faults = mapped(inputs, rows)
    inputs.work.mkdir(parents=True, exist_ok=True)
    vocabulary = laid.ontology.model_dump_json()
    statements: dict[_TableKey, Path] = {}
    for table in inputs.tables:
        key = table.source, table.name
        mapping = mappings[table.source]
        if base is None and inputs.baseline is not None:
            statements[key] = inputs.baseline[key]
            continue
        of = _of_table(mapping, table.name)
        if base is not None and of == _of_table(base.mappings[table.source], table.name):
            statements[key] = base.statements[key]
            continue
        said = mapping.tables.get(table.name)
        whole = json.dumps([key, of, vocabulary, table.licence, [str(f) for f in table.files]], default=str)
        path = inputs.work / f"statement-{hashlib.sha256(whole.encode()).hexdigest()[:24]}.parquet"
        if not path.exists():
            if said is None or not said.blocks:
                made = STATEMENT_SCHEMA.empty_table()
            else:
                made = inputs.map_table(
                    table.files,
                    catalog=inputs.catalog,
                    mapping=completed(mapping, table, inputs.config, is_every=inputs.completes),
                    table=table.name,
                    ontology=laid.ontology,
                    licence=table.licence,
                    config=inputs.config,
                ).cast(STATEMENT_SCHEMA)
            pq.write_table(made, path.with_suffix(".part"))
            path.with_suffix(".part").replace(path)
        statements[key] = path
    return Layer(laid.ontology, mappings, statements, {r.id: r.reason for r in laid.refused} | faults)


# --- what only a row's own words can fail -------------------------------------------------------------------------


def _strings(said: object, key: str = "") -> Iterable[tuple[str, str]]:
    """Every key and every string of a parsed definition, with the key that it is under. Objects are tuples of pairs,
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


def _parsed(text: str | None) -> object:
    try:
        return json.loads(text or "null", object_pairs_hook=tuple)
    except ValueError:
        return text  # read as one text


def _vocabulary_names(ontology: Ontology) -> dict[str, list[str]]:
    """Every kind, property, list and term by its name, with its definitions."""
    found: dict[str, list[str]] = {}
    for kind, holder in ontology.classes.items():
        found.setdefault(kind, []).append(kind)
        for name, said in holder.attributes.items():
            found.setdefault(name, []).append(said.model_dump_json())
    for listed, enum in ontology.enums.items():
        found.setdefault(listed, []).append(enum.model_dump_json())
        for code, term in enum.permissible_values.items():
            found.setdefault(code, []).append(term.model_dump_json())
    return found


@dataclass(frozen=True)
class _Known:
    """What a proposal is read against."""

    columns: Mapping[_TableKey, frozenset[str]]
    names: frozenset[str]  # of the vocabulary as it stands
    tables: tuple[Table, ...]


def _values(known: _Known, at: _Subject, texts: set[str]) -> set[str]:
    """Those of `texts` that the publisher's column holds."""
    if at.column is None or at.column not in known.columns[at.source, at.table] or not texts:
        return set()
    files = next(t.files for t in known.tables if (t.source, t.name) == (at.source, at.table))
    wanted = ", ".join(map(literal, sorted(texts)))
    listed = ", ".join(literal(str(f)) for f in files)
    with duckdb.connect() as con:
        found = con.execute(
            f"SELECT DISTINCT CAST({quoted(at.column)} AS VARCHAR) FROM read_parquet([{listed}], union_by_name = true)"
            f" WHERE CAST({quoted(at.column)} AS VARCHAR) IN ({wanted})"
        ).fetchall()
    return {str(v) for (v,) in found}


def _texts(row: Proposal, known: _Known) -> Iterable[tuple[str, str, int]]:
    """Every text of a row that is not a publisher's: where it stands, the text and the longest it may be."""
    said = _parsed(row.after)
    theirs: set[str] = set(known.names)
    parts = [("subject", row.subject)]
    if row.operation is ChangeOperation.ADD:
        parts = [("subject", part) for part in row.subject.split(".", 3)]
    else:
        try:
            at = _subject(row.subject, known.columns)
        except ValueError:
            pass
        else:
            stored = known.columns[at.source, at.table]
            theirs |= stored | {at.source, at.table}
            theirs |= _values(known, at, {text for _, text in _strings(said)} | ({at.value} if at.value else set()))
            parts = [("subject", p) for p in (at.column, at.value) if p is not None]
    for where, text in parts:
        if text not in theirs:
            yield where, text, NAME_LENGTH
    yield "reason", row.reason, REASON_LENGTH
    for of, text in (("author", row.author), ("profile", row.profile)):
        if text is not None:
            yield of, text, TEXT_LENGTH
    for _, text in _strings(_parsed(row.evidence), "evidence"):
        yield "evidence", text, TEXT_LENGTH
    for key, text in _strings(said):
        if text not in theirs:
            yield key or "name", text, LABEL_LENGTH if key in _LABELS else TEXT_LENGTH if key else NAME_LENGTH


def _judgements(ontology: Ontology) -> set[str]:
    """The judgement terms of every list, by code and by `list.code`, without regard to case."""
    return {
        each.casefold()
        for listed in ontology.enums
        for code in ontology.judgements(listed)
        for each in (code, f"{listed}.{code}")
    }


def _barred(row: Proposal, known: _Known, ontology: Ontology) -> Failure | None:
    """Why the row may not be made whatever it would do."""
    if row.operation not in _TRIED:
        return Failure(Bound.OPERATION, f"`{row.operation}` cannot be tried yet")
    person = row.origin is MappingOrigin.CURATED
    worded = sorted({w for w, text, most in _texts(row, known) if len(text) > most or claims(text, by_person=person)})
    if worded:
        return Failure(Bound.WORDING, f"says what we may not, or too much: {', '.join(worded)}")
    if person:
        return None
    pairs = list(_pairs(_parsed(row.after)))
    if marks := {name for name, value in pairs if name in _BARRED and value is not False}:
        return Failure(Bound.BARRED, f"only a person marks {', '.join(sorted(marks))}")
    if any(name == _EXPRESSION and value is not None for name, value in pairs):
        return Failure(Bound.BARRED, "only a person writes an expression")
    if row.operation is ChangeOperation.MAP:
        terms = [v for n, v in pairs if n == _TERM]
        terms += [v for n, v in pairs if n == _OF and isinstance(v, str) and FIXED_TERM.fullmatch(v)]
        terms += [v for n, value in pairs if n == _CONSTANT for _, v in _strings(value)]
        if {str(t).casefold() for t in terms} & _judgements(ontology):
            return Failure(Bound.BARRED, "only a person says a judgement of access or safety")
    return None


def _clean_parent(row: Proposal) -> str:
    """As much of the subject, from its start, as says nothing that we may not."""
    text = row.subject
    while text:
        cut = max(text.rfind(mark) for mark in (_CODE_MARK, ".", ":"))
        text = text[: max(cut, 0)]
        if text and not claims(text) and len(text) <= NAME_LENGTH * 2:
            return text
    return row.operation


# --- the trial ----------------------------------------------------------------------------------------------------

# a statement that has a meaning: under a property of the vocabulary, and no source's own term
_MEANT = f"""NOT ends_with(property, {literal(RAW)}) AND (term IS NULL OR instr(term, ':') = 0)"""
_KEY = ("record_id", '"row"', "mapping_id", "said")
_OF_STATEMENT = ("property", '"of"', "term")


def _added(rows: Sequence[Change]) -> dict[str, tuple[str, str]]:
    """What each `add` adds, by id: the section of the vocabulary and the name."""
    found: dict[str, tuple[str, str]] = {}
    for row in rows:
        if row.operation is ChangeOperation.ADD:
            parts = row.subject.split(".", 3)
            found[row.id] = (parts[0] if len(parts) == 2 else parts[2], parts[-1])
    return found


def _naming(rows: Sequence[Change], name: str) -> set[str]:
    return {r.id for r in rows if name in {text for _, text in _strings(_parsed(r.after))}}


def _count(con: duckdb.DuckDBPyConnection, sql: str) -> int:
    [(n,)] = con.execute(sql).fetchall()
    return int(n or 0)


def _fed(
    rows: Sequence[Change], after: Layer, columns: Mapping[_TableKey, frozenset[str]]
) -> dict[tuple[_TableKey, str], set[str]]:
    """The columns that the rows give a meaning, each with the rows that do; the column "" is a block's constants."""
    found: dict[tuple[_TableKey, str], set[str]] = {}
    for row in rows:
        if row.operation is not ChangeOperation.MAP:
            continue
        at = _subject(row.subject, columns)
        key = at.source, at.table
        table = after.mappings[at.source].tables[at.table]
        if at.column is None:
            said = TableMapping.model_validate(json.loads(row.after or "null"))
            fed = [(c, r) for b in said.blocks for c, r in b.columns.items()]
            if any(b.constant for b in said.blocks):
                found.setdefault((key, ""), set()).add(row.id)
        else:
            fed = [(at.column, held)] if (held := _row_at(table, at.column)) else []
        for column, held in fed:
            # a part or a namer says how another column is read, and that one states
            own = held.is_ or held.by or (held.part is None and held.names is None and held.of is None)
            targets = [column] if own and held.names is None else [c for c in (held.with_, held.names) if c]
            for target in targets:
                found.setdefault((key, target), set()).add(row.id)
    return found


def _filled(inputs: Inputs, after: Layer, key: _TableKey, column: str) -> int:
    """The rows of the stored table that fill `column`."""
    table = next(t for t in inputs.tables if (t.source, t.name) == key)
    mapping = after.mappings[table.source]
    selects: list[str] = []
    for block in mapping.tables[table.name].blocks:
        if column not in block.columns:
            continue
        relation = "T" if block.query is None else f"({mapping.queries[block.query].strip().rstrip(';')}\n)"
        value = quoted(column)
        selects.append(f"SELECT {ROW} FROM {relation} WHERE trim(CAST({value} AS VARCHAR)) <> ''")
    if not selects:
        return 0
    with open_table(table.files, inputs.config) as con:
        return _count(con, f"SELECT count(*) FROM ({' UNION '.join(selects)})")


def _members(con: duckdb.DuckDBPyConnection, name: str, members: Path | None) -> None:
    """`name`: `id` and `thing_id`, as `members` gives them, of every record that a statement speaks of or names."""
    view(con, f"joined_{name}", ID_SCHEMA.empty_table() if members is None else [members], ID_SCHEMA)
    con.execute(
        f"CREATE TEMP TABLE {name} AS SELECT r.id, coalesce(j.thing_id, r.id) AS thing_id FROM"
        " (SELECT record_id AS id FROM old UNION SELECT ref_id FROM old UNION SELECT record_id FROM new"
        f" UNION SELECT ref_id FROM new) r LEFT JOIN joined_{name} j USING (id) WHERE r.id IS NOT NULL"
    )


def _moved_apart(con: duckdb.DuckDBPyConnection) -> tuple[int, int]:
    """Of `member` and `member_now`, both over the records that are there before and after: the things that are made
    of several that stood apart, and those that are cut into several. `affected` is left: each record that was in a
    thing of either sort, or in a thing that lost a record."""
    con.execute(
        "CREATE TEMP TABLE both_ways AS SELECT a.id, a.thing_id AS was, b.thing_id AS now"
        " FROM member a JOIN member_now b USING (id)"
        " WHERE a.id IN (SELECT record_id FROM old) AND a.id IN (SELECT record_id FROM new)"
    )
    joined = "SELECT now FROM both_ways GROUP BY now HAVING count(DISTINCT was) > 1"
    split = "SELECT was FROM both_ways GROUP BY was HAVING count(DISTINCT now) > 1"
    con.execute(
        f"CREATE TEMP TABLE affected AS SELECT id, thing_id FROM member WHERE thing_id IN ({split}"
        f" UNION SELECT was FROM both_ways WHERE now IN ({joined})"
        " UNION SELECT thing_id FROM member WHERE id IN (SELECT record_id FROM old)"
        " AND id NOT IN (SELECT record_id FROM new))"
    )
    return _count(con, f"SELECT count(*) FROM ({joined})"), _count(con, f"SELECT count(*) FROM ({split})")


def _written(reader: pa.RecordBatchReader, path: Path) -> Path:
    with pq.ParquetWriter(path, reader.schema) as writer:
        for batch in reader:
            writer.write_batch(batch)
    return path


def _shown(
    con: duckdb.DuckDBPyConnection, ontology: Ontology, statements: Sequence[Path], near: Path, name: str, folder: Path
) -> None:
    """What the kinds' tables show as the table `name`: thing, property, and a value with its unit, qualifier and
    accuracy; each value of a list by itself. A source's own term has no meaning and is no value here."""
    con.execute(f"CREATE TEMP TABLE {name} (thing VARCHAR, property VARCHAR, item VARCHAR)")
    chosen = _written(
        cells(con, ontology, statements=statements, members=[near], targets=[near]), folder / f"{name}-cell.parquet"
    )
    for kind in ontology.classes:
        of_kind = f"SELECT count(*) FROM read_parquet({literal(str(near))}) WHERE split_part(id, ':', 3) = "
        if not _count(con, of_kind + literal(kind)):
            continue
        path = _written(
            kind_table(con, ontology, kind, statements=statements, members=[near], targets=[near], cells=[chosen]),
            folder / f"{name}-{kind}.parquet",
        )
        beside: dict[str, list[tuple[ColumnRole, str]]] = {}
        for column in ontology.columns(kind):
            if column.role not in (ColumnRole.VALUE, ColumnRole.MISSING):
                beside.setdefault(column.property, []).append((column.role, column.name))
        for prop, said in ontology.classes[kind].attributes.items():
            many = ontology.is_list(said)
            parts = [(ColumnRole.VALUE, prop), *beside.get(prop, [])]
            held = ", ".join(
                f"{literal(role)}: {f'list_extract({quoted(c)}, i)' if many else quoted(c)}" for role, c in parts
            )
            value = f"list_extract({quoted(prop)}, i)" if many else quoted(prop)
            meant = f"({value}) IS NOT NULL"
            if ontology.value_type(said) is ValueType.TERM:
                term = f'({value})."value"' if said.annotations.of is not None else value
                meant += f" AND instr({term}, ':') = 0"
            rows = f"range(1, len({quoted(prop)}) + 1) t(i)" if many else "(SELECT 1) t(i)"
            con.execute(
                f"INSERT INTO {name} SELECT id, {literal(f'{kind}.{prop}')},"
                f" CAST(to_json({{{held}}}) AS VARCHAR) FROM read_parquet({literal(str(path))}), {rows}"
                f" WHERE {meant}"
            )


def _contradictions(
    con: duckdb.DuckDBPyConnection, ontology: Ontology, columns: Iterable[str]
) -> dict[str, tuple[int, int]]:
    """For each of `columns`: the things and properties where it and any other column both speak, and those where it
    states a value that no other is near. A property with a `choose` takes several values as written."""
    plain = [
        {"kind": kind, "property": name, "tolerance": said.annotations.tolerance}
        for kind, holder in ontology.classes.items()
        for name, said in holder.attributes.items()
        if said.annotations.choose is None and said.annotations.of is None and not said.multivalued
    ]
    schema = pa.schema([("kind", pa.string()), ("property", pa.string()), ("tolerance", pa.float64())])
    con.register("plain", pa.Table.from_pylist(plain, schema))
    point_function(con)
    con.execute(
        "CREATE TEMP TABLE spoken AS SELECT m.thing_id, s.kind, s.property, s.mapping_id, s.id, s.number, s.unit,"
        f" s.accuracy_m, p.tolerance, {VALUE_KEY} AS value_key, minetl_point(s.geometry_wkb) AS at"
        " FROM new s JOIN plain p USING (kind, property) JOIN member_now m ON m.id = s.record_id"
        " LEFT JOIN member_now t ON t.id = s.ref_id"
        f" WHERE s.is_invalid IS NOT TRUE AND s.term IS DISTINCT FROM {literal(UNKNOWN_TERM)}"
    )
    near = (
        "a.value_key = b.value_key"
        " OR abs(a.number - b.number) <= coalesce(a.tolerance, 0) + 1e-9 * greatest(1, abs(a.number))"
        " AND a.unit IS NOT DISTINCT FROM b.unit"
        f" OR sqrt(pow((a.at.lat - b.at.lat) * {M_PER_DEGREE!r}, 2) + pow((a.at.lon - b.at.lon)"
        f" * {M_PER_DEGREE!r} * cos(radians((a.at.lat + b.at.lat) / 2)), 2))"
        " <= coalesce(greatest(a.accuracy_m, b.accuracy_m), a.tolerance)"
    )
    wanted = ", ".join(map(literal, columns)) or "NULL"
    found = con.execute(
        "SELECT mapping_id, count(DISTINCT (thing_id, property)),"
        " count(DISTINCT (thing_id, property)) FILTER (ok IS NOT TRUE) FROM ("
        f" SELECT a.mapping_id, a.thing_id, a.property, a.id, bool_or({near}) AS ok FROM spoken a JOIN spoken b"
        " ON b.thing_id = a.thing_id AND b.kind = a.kind AND b.property = a.property AND b.mapping_id <> a.mapping_id"
        f" WHERE a.mapping_id IN ({wanted}) AND a.value_key IS NOT NULL AND b.value_key IS NOT NULL GROUP BY ALL)"
        " GROUP BY mapping_id"
    ).fetchall()
    return {str(column): (int(both), int(differ)) for column, both, differ in found}


def _shown_before(stored: Sequence[Change], source: str, figure: str = "shown") -> int:
    """The things of `source` that other rows have shown another value on since a person last mapped it."""
    total: dict[str, int] = {}
    for row in in_order(stored):
        if row.state is not ChangeState.APPLIED:
            continue
        if row.origin is MappingOrigin.CURATED and row.subject.startswith(f"{source}:"):
            total.clear()
        elif row.trial:
            n = int(json.loads(row.trial).get(figure, {}).get(source, 0))
            total[row.run] = max(n, total.get(row.run, 0))  # the rows of a run carry one figure
    return sum(total.values())


# --- the bounds on a table's facts, and on the proposer -----------------------------------------------------------


def _source_files(inputs: Inputs, source: str) -> dict[str, tuple[Path, ...]]:
    return {t.name: t.files for t in inputs.tables if t.source == source}


def _unlisted(
    inputs: Inputs, after: Layer, rows: Sequence[Change], columns: Mapping[_TableKey, frozenset[str]]
) -> list[Failure]:
    """The tables that `rows` say a column or the facts of whose records are of a key space with no line."""
    if (spaces := facts.key_space_sources(inputs.catalog)) is None:
        return []
    of_table: dict[_TableKey, list[tuple[Change, str | None]]] = {}
    for row in rows:
        if row.operation is ChangeOperation.MAP:
            at = _subject(row.subject, columns)
            of_table.setdefault((at.source, at.table), []).append((row, at.column))
    out: list[Failure] = []
    for (source, table), said in sorted(of_table.items()):
        held = after.mappings[source].tables.get(table)
        for space in sorted({b.record.key_space for b in held.blocks} - spaces.keys()) if held else ():
            named = [r.id for r, column in said if column is None] or [r.id for r, _ in said]
            why = f"{source}:{table}: the key space {space} has no line in {facts.KEY_SPACES}"
            out.append(Failure(facts.FactBound.UNLISTED, why, tuple(named)))
    return out


def _unlisted_of(
    inputs: Inputs,
    mappings: Mapping[str, SourceMapping],
    row: Proposal,
    columns: Mapping[_TableKey, frozenset[str]],
) -> list[str]:
    """The key spaces with no line of the records that a row's table has."""
    spaces = facts.key_space_sources(inputs.catalog)
    key = _subject_key(row.subject, columns) if row.operation is ChangeOperation.MAP else None
    if spaces is None or key is None:
        return []
    held = mappings[key[0]].tables.get(key[1])
    return sorted({b.record.key_space for b in held.blocks} - spaces.keys()) if held else []


def _unit_doubt(
    inputs: Inputs, con: duckdb.DuckDBPyConnection, after: Layer, key: _TableKey, column: str
) -> str | None:
    """Why the unit of the quantities that a column states cannot be relied on, or None. `new_touched` holds its
    statements."""
    if not column:
        return None
    source, table = key
    held = after.mappings[source].tables[table]
    blocks = [b for b in held.blocks if column in b.columns]
    found = con.execute(
        f"SELECT property, unit, count(*) FROM new_touched WHERE mapping_id = {literal(_column_id(*key, column))}"
        " AND number IS NOT NULL GROUP BY ALL"
    ).fetchall()
    total = missing = other = 0
    targets: set[str] = set()
    for name, unit, n in found:
        said = next((p for b in blocks if (p := after.ontology.classes[b.record.kind].attributes.get(str(name)))), None)
        if said is None or after.ontology.value_type(said) is not ValueType.QUANTITY:
            continue
        total += n
        if unit is None:
            missing += n
        elif said.unit is not None and unit != said.unit.ucum_code:
            other += n
            targets.add(said.unit.ucum_code)
    if not total:
        return None
    if missing > (1 - PARSED) * total:
        return f"{missing} of {total} quantities have no unit"
    if other > (1 - PARSED) * total:
        return f"{other} of {total} quantities cannot be converted to {', '.join(sorted(targets))}"
    claimed = {unit for b in blocks if (unit := b.columns[column].unit)}
    files = next(t.files for t in inputs.tables if (t.source, t.name) == key)
    schema = pq.read_schema(files[0])
    theirs = units_named(column, stated(schema.field(column))) if column in schema.names else set()
    if claimed and theirs and not claimed & theirs:
        return f"the publisher's words say {', '.join(sorted(theirs))} and the row says {', '.join(sorted(claimed))}"
    return None


def _fact_failures(
    inputs: Inputs, after: Layer, rows: Sequence[Change], columns: Mapping[_TableKey, frozenset[str]]
) -> list[Failure]:
    """The bounds on the facts of each table that `rows` say a column or the facts of. A failure names the rows of
    that column, else the row of the facts, else all the table's."""
    of_table: dict[_TableKey, list[tuple[Change, str | None]]] = {}
    for row in rows:
        if row.operation is ChangeOperation.MAP:
            at = _subject(row.subject, columns)
            if at.value is None:
                of_table.setdefault((at.source, at.table), []).append((row, at.column))
    out: list[Failure] = []
    for (source, table), said in sorted(of_table.items()):
        found = facts.misses(
            catalog=inputs.catalog,
            source=source,
            table=table,
            mapping=after.mappings[source],
            files=_source_files(inputs, source),
            statements=after.statements,
            meant=None if inputs.meant is None else inputs.meant.get((source, table), {}),
            config=inputs.config,
        )
        for miss in found:
            named = [r.id for r, column in said if column == miss.column]
            named = named or [r.id for r, column in said if column is None] or [r.id for r, _ in said]
            out.append(Failure(miss.bound, f"{source}:{table}: {miss.why}", tuple(named)))
    return out


def _is_below_bar(row: Proposal, inputs: Inputs) -> bool:
    # `not >=`: a precision that is no number is below the bar
    return row.origin is not MappingOrigin.CURATED and not inputs.precision.get(row.author, 0.0) >= PRECISION


def _with_run_facts(
    proposals: Sequence[Proposal], baseline: Layer, columns: Mapping[_TableKey, frozenset[str]]
) -> dict[str, SourceMapping]:
    """The baseline's mappings with the table facts of the run laid over them: a register and its detail table that
    arrive together are read together."""
    mappings = dict(baseline.mappings)
    for row in proposals:
        if row.operation is not ChangeOperation.MAP:
            continue
        try:
            at = _subject(row.subject, columns)
            if at.column is None:
                mappings[at.source] = _laid(mappings[at.source], at, row.after, row.origin)
        except (ValueError, KeyError, RecursionError):
            continue  # the trial says what is wrong with it
    return mappings


def _keyed(
    row: Proposal,
    inputs: Inputs,
    mappings: Mapping[str, SourceMapping],
    columns: Mapping[_TableKey, frozenset[str]],
) -> Proposal:
    """A table's facts as proposed, save that a key which fails its bound is the row's own hash: the table is then
    keyless. A person's key is left as written."""
    if row.operation is not ChangeOperation.MAP or row.origin is MappingOrigin.CURATED:
        return row
    try:
        at = _subject(row.subject, columns)
        if at.column is not None:
            return row
        mapping = _laid(mappings[at.source], at, row.after, row.origin)
        found = facts.key_misses(
            at.source,
            at.table,
            mapping,
            _source_files(inputs, at.source),
            facts.key_space_sources(inputs.catalog),
            inputs.config,
        )
        if not found:
            return row
        said = json.loads(row.after or "null")
        for miss in found:
            assert miss.block is not None
            said["blocks"][miss.block]["record"]["key"] = [ROW]
    except (*ROW_FAULTS, IndexError, TypeError):
        return row  # the trial says what is wrong with it
    return row.model_copy(update={"after": json.dumps(said, sort_keys=True, ensure_ascii=False)})


# --- the trial itself ---------------------------------------------------------------------------------------------


def trial(
    inputs: Inputs, baseline: Layer, after: Layer, rows: Sequence[Change], stored: Sequence[Change] = ()
) -> Trial:
    """Count what differs between `baseline` and `after`, which is it with `rows` applied, against the bounds of each
    row's operation. `stored` are the rows before them."""
    mine = {r.id for r in rows}
    if faults := {i: why for i, why in after.faults.items() if i in mine}:
        return Trial({}, tuple(Failure(Bound.LAYS, why, (i,)) for i, why in faults.items()))
    columns = _stored_columns(inputs.tables)
    if unlisted := _unlisted(inputs, after, rows, columns):
        return Trial({}, tuple(unlisted))  # the join would stop at a record of such a key space
    fed = _fed(rows, after, columns)
    ids = {_column_id(*key, column): of for (key, column), of in fed.items()}
    maps = [r for r in rows if r.operation is ChangeOperation.MAP]
    touched = sorted({(a.source, a.table) for a in (_subject(r.subject, columns) for r in maps)})
    added = _added(rows)
    failures: list[Failure] = []
    per_column: dict[str, dict[str, int]] = {}
    keys = [(t.source, t.name) for t in inputs.tables]
    with (
        tempfile.TemporaryDirectory(dir=inputs.work) as scratch,
        duckdb.connect(config=dict(inputs.config or {})) as con,
    ):
        folder = Path(scratch)
        view(con, "old", [baseline.statements[k] for k in keys], STATEMENT_SCHEMA)
        view(con, "new", [after.statements[k] for k in keys], STATEMENT_SCHEMA)
        view(con, "old_touched", [baseline.statements[k] for k in touched], STATEMENT_SCHEMA)
        view(con, "new_touched", [after.statements[k] for k in touched], STATEMENT_SCHEMA)
        held = ", ".join((*_KEY, *_OF_STATEMENT))
        for side, of in (("b", "old_touched"), ("a", "new_touched")):
            con.execute(
                f"CREATE TEMP TABLE {side} AS SELECT {held}, is_invalid, ({_MEANT}) AS meant, count(*) AS n"
                f" FROM {of} GROUP BY ALL"
            )
        key = ", ".join(_KEY)
        total = f"SELECT {key}, sum(n) AS n FROM {{}} GROUP BY ALL"
        lost = _count(
            con,
            f"SELECT sum(greatest(x.n - coalesce(y.n, 0), 0)) FROM ({total.format('b')}) x"
            f" LEFT JOIN ({total.format('a')}) y USING ({key})",
        )
        same = " AND ".join(f"a.{c} IS NOT DISTINCT FROM b.{c}" for c in (*_KEY, *_OF_STATEMENT))
        here = " AND ".join(f"a.{c} IS NOT DISTINCT FROM b.{c}" for c in _KEY)
        con.execute(
            f"CREATE TEMP TABLE gone AS SELECT {', '.join(f'b.{c}' for c in _KEY)}, b.n - coalesce(a.n, 0) AS n"
            f" FROM b LEFT JOIN a ON {same} WHERE b.meant AND b.n > coalesce(a.n, 0)"
            f" AND EXISTS (SELECT 1 FROM a WHERE {here})"
        )
        moved = _count(con, "SELECT sum(n) FROM gone")
        sound = 'SELECT DISTINCT mapping_id, "row" FROM {} WHERE meant AND NOT is_invalid'
        covered = [_count(con, f"SELECT count(*) FROM ({sound.format(side)})") for side in ("b", "a")]
        if covered[1] < covered[0]:
            poorer = con.execute(f"SELECT DISTINCT mapping_id FROM ({sound.format('b')} EXCEPT {sound.format('a')})")
            named = {i for (m,) in poorer.fetchall() for i in ids.get(str(m), ())}
            why = f"coverage falls from {covered[0]} to {covered[1]}"
            failures.append(Failure(Bound.COVERAGE, why, tuple(sorted(named))))
        for (table, column), of in fed.items():
            mid = _column_id(*table, column)
            said = f"FROM new_touched WHERE mapping_id = {literal(mid)}"
            n, bad = _count(con, f"SELECT count(*) {said}"), _count(con, f"SELECT count(*) {said} AND is_invalid")
            sound_rows = _count(
                con, f'SELECT count(*) FROM (SELECT "row" {said} GROUP BY "row" HAVING NOT bool_or(is_invalid))'
            )
            stated = _count(con, f'SELECT count(DISTINCT "row") {said}')
            filled = _filled(inputs, after, table, column) if column else stated
            per_column[mid] = {"statements": n, "invalid": bad, "filled": filled, "both": 0, "differ": 0}
            if doubt := _unit_doubt(inputs, con, after, table, column):
                failures.append(Failure(Bound.UNIT, f"{mid}: {doubt}", tuple(sorted(of))))
            if not n or (filled and sound_rows / filled < PARSED):
                why = f"{mid}: {sound_rows} of {filled} filled cells give a value that fits"
                failures.append(Failure(Bound.PARSED, why, tuple(sorted(of))))
        for row, (section, name) in added.items():
            of_kind = {
                "attributes": f"property = {literal(name)}",
                "permissible_values": f'(term = {literal(name)} OR "of" = {literal(name)})',
            }.get(section)
            if of_kind is None:  # a list is stated where a property of it is
                props = [
                    literal(p)
                    for holder in after.ontology.classes.values()
                    for p, s in holder.attributes.items()
                    if s.range == name
                ]
                of_kind = f"property IN ({', '.join(props) or 'NULL'})"
            naming = {row} | _naming(rows, name)
            if not _count(con, f"SELECT count(*) FROM new WHERE {of_kind}"):
                failures.append(Failure(Bound.STATED, f"no source states `{name}`", (row,)))
            onto = _count(
                con, f"SELECT sum(g.n) FROM gone g SEMI JOIN (SELECT * FROM a WHERE {of_kind}) x USING ({key})"
            )
            if onto:
                why = f"`{name}` takes {onto} values that had a meaning"
                failures.append(Failure(Bound.MOVED, why, tuple(sorted(naming))))
            con.execute("CREATE TEMP TABLE IF NOT EXISTS adds (row VARCHAR, record VARCHAR)")
            con.execute(f"INSERT INTO adds SELECT {literal(row)}, record_id FROM new WHERE {of_kind}")
        before_members = inputs.members
        now_members = inputs.members
        if inputs.join is not None:
            before_members = inputs.join(baseline) if before_members is None else before_members
            now_members = inputs.join(after)
        _members(con, "member", before_members)
        _members(con, "member_now", now_members)
        joined, split = _moved_apart(con)
        # the records whose things, before or after, hold one of a touched table: those are shown before and after
        con.execute(
            "CREATE TEMP TABLE touching AS SELECT record_id AS id FROM old_touched"
            " UNION SELECT record_id FROM new_touched"
        )
        for _ in range(2):
            con.execute(
                "CREATE OR REPLACE TEMP TABLE touching AS SELECT id FROM touching UNION SELECT id FROM member"
                " WHERE thing_id IN (SELECT thing_id FROM member JOIN touching USING (id)) UNION SELECT id FROM"
                " member_now WHERE thing_id IN (SELECT thing_id FROM member_now JOIN touching USING (id))"
            )
        near, near_now = folder / "near.parquet", folder / "near-now.parquet"
        for table, path in (("member", near), ("member_now", near_now)):
            con.execute(
                f"COPY (SELECT * FROM {table} SEMI JOIN touching USING (id) ORDER BY id)"
                f" TO {literal(str(path))} (FORMAT parquet)"
            )
        view(con, "near", [near], ID_SCHEMA)
        _shown(con, baseline.ontology, [baseline.statements[k] for k in keys], near, "was", folder)
        _shown(con, after.ontology, [after.statements[k] for k in keys], near_now, "is_now", folder)
        con.execute("CREATE TEMP TABLE changed AS SELECT DISTINCT thing, property FROM (FROM was EXCEPT FROM is_now)")
        shown: dict[str, int] = {}
        things: dict[str, int] = {}
        membership: dict[str, int] = {}

        def of_source(source: str) -> str:
            return (
                "SELECT DISTINCT thing_id FROM member WHERE id IN (SELECT record_id FROM old WHERE source ="
                f" {literal(source)} UNION SELECT record_id FROM new WHERE source = {literal(source)})"
            )

        # a source's things may be joined by another's rows: every source with a record in one of them is bounded
        joins = con.execute(
            "SELECT DISTINCT source FROM old WHERE record_id IN (SELECT id FROM affected) ORDER BY 1"
        ).fetchall()
        for source in sorted({s for s, _ in touched} | {str(s) for (s,) in joins}):
            things[source] = _count(con, f"SELECT count(*) FROM ({of_source(source)})")
            membership[source] = _count(
                con,
                "SELECT count(DISTINCT thing_id) FROM affected WHERE id IN (SELECT record_id FROM old WHERE source ="
                f" {literal(source)})",
            )
            earlier = _shown_before(stored, source, "membership")
            if membership[source] and earlier + membership[source] > SHOWN * things[source]:
                why = f"{membership[source]} of {things[source]} things are joined or split, and {earlier} before"
                failures.append(Failure(Bound.MEMBERSHIP, why, tuple(sorted(r.id for r in maps))))
        for source in sorted({s for s, _ in touched}):
            shown[source] = _count(
                con, f"SELECT count(DISTINCT thing) FROM changed WHERE thing IN ({of_source(source)})"
            )
            before = _shown_before(stored, source)
            if shown[source] and before + shown[source] > SHOWN * things[source]:
                altered = {str(p).split(".", 1)[1] for (p,) in con.execute("SELECT property FROM changed").fetchall()}
                named = {i for p in altered for i in _naming(maps, p)}
                named |= {r.id for r in maps if r.before and any(f'"{p}"' in r.before for p in altered)}
                why = f"{shown[source]} of {things[source]} things show another value, and {before} before"
                failures.append(Failure(Bound.SHOWN, why, tuple(sorted(named or {r.id for r in maps}))))
        for row, (_, name) in added.items():
            touches = _count(
                con,
                "SELECT count(DISTINCT c.thing) FROM changed c JOIN near n ON n.thing_id = c.thing"
                f" JOIN adds d ON d.record = n.id AND d.row = {literal(row)}",
            )
            if touches:
                why = f"`{name}` changes what {touches} things showed"
                failures.append(Failure(Bound.ADD_SHOWN, why, tuple(sorted({row} | _naming(rows, name)))))
        for mid, (both, differ) in _contradictions(con, after.ontology, ids).items():
            per_column[mid] |= {"both": both, "differ": differ}
            if differ > CONTRADICTED * both:
                why = f"{mid}: another value on {differ} of {both} things"
                failures.append(Failure(Bound.CONTRADICTS, why, tuple(sorted(ids[mid]))))
    failures += _fact_failures(inputs, after, rows, columns)
    broken: list[str] = []
    if inputs.golden is not None:
        try:
            broken = sorted(set(inputs.golden(after.statements)) - set(inputs.golden(baseline.statements)))
        except (MemoryError, OSError, duckdb.OperationalError, duckdb.InterruptException):
            raise
        except Exception as error:  # whatever else it raises, the rows are not proven and the run goes on
            failures.append(Failure(Bound.GOLDEN, f"the golden facts could not be checked: {type(error).__name__}"))
        if broken:
            failures.append(Failure(Bound.GOLDEN, f"golden facts that no longer hold: {', '.join(broken)}"))
    figures = {
        "lost": lost,
        "moved": moved,
        "shown": shown,
        "things": things,
        "joined": joined,
        "split": split,
        "membership": membership,
        "coverage": {"before": covered[0], "after": covered[1]},
        "columns": per_column,
        "golden_broken": broken,
    }
    return Trial(figures, tuple(failures))


# --- settle -------------------------------------------------------------------------------------------------------


def _groups(rows: Sequence[Change], columns: Mapping[_TableKey, frozenset[str]]) -> list[list[Change]]:
    """The rows that are tried as one: those of one table, and each `add` with the rows that name what it adds."""
    of: dict[str, str] = {}
    for row in rows:
        of[row.id] = row.id
        if row.operation is ChangeOperation.MAP:
            try:
                at = _subject(row.subject, columns)
                of[row.id] = f"{at.source}:{at.table}"
            except ValueError:
                pass
    for i, (_, name) in _added(rows).items():
        for other in _naming(rows, name) - {i}:
            was, becomes = of[i], of[other]
            of = {k: becomes if v == was else v for k, v in of.items()}
    groups: dict[str, list[Change]] = {}
    for row in rows:
        groups.setdefault(of[row.id], []).append(row)
    return list(groups.values())


def _with_needs(row: Change, rows: Sequence[Change]) -> list[Change]:
    """`row` with those of `rows` that it cannot stand without: its table's facts, its column, what it names."""
    named = {text for _, text in _strings(_parsed(row.after))}
    wanted = {row.id} | {i for i, (_, name) in _added(rows).items() if name in named}
    if row.operation is ChangeOperation.MAP:
        wanted |= {r.id for r in rows if row.subject.startswith((f"{r.subject}.", f"{r.subject}{_CODE_MARK}"))}
    return [r for r in rows if r.id in wanted]


def _hash(said: object) -> str:
    return hashlib.sha256(json.dumps(said, sort_keys=True, default=str).encode()).hexdigest()


def _added_already(row: Proposal, stored: Sequence[Change]) -> bool:
    """Whether an applied row has added what `row` adds, and no `undo` has taken it back."""
    undone = _undone(stored)
    return any(
        c.state is ChangeState.APPLIED
        and c.id not in undone
        and (c.operation, c.subject) == (row.operation, row.subject)
        and _parsed(c.after) == _parsed(row.after)
        for c in stored
    )


def _said_last(row: Proposal, stored: Sequence[Change]) -> bool:
    """Whether the applied row that says a column or the facts of a table last says what `row` does, at its rank or
    above. A table's facts stand so, though the columns that were applied on them have made its mapping another."""
    if row.operation is not ChangeOperation.MAP:
        return False
    of = [c for c in live(stored) if (c.operation, c.subject) == (row.operation, row.subject)]
    if not of or _RANK[of[-1].origin] < _RANK[row.origin]:
        return False
    return _parsed(of[-1].after) == _parsed(row.after)


def _standing(baseline: Layer, row: Proposal, columns: Mapping[_TableKey, frozenset[str]]) -> tuple[bool, int, str]:
    """Whether what a row says stands already, the rank of who said what stands of its subject (0: nobody), and what
    stands there."""
    if row.operation is ChangeOperation.ADD:
        return False, 0, ""
    try:
        at = _subject(row.subject, columns)
        mapping = baseline.mappings[at.source]
    except ValueError:
        return False, 0, ""
    table = mapping.tables.get(at.table)
    if table is None:
        return False, 0, ""
    text, origin = "", None
    if at.value is not None:
        held = None if at.column is None else _row_at(table, at.column)
        for code in _codes_of(mapping, held) if held else []:
            if code.value.casefold() == at.value.casefold():
                text, origin = f"{code.term} {code.vocabulary}", code.origin or MappingOrigin.CURATED
    elif at.column is not None:
        if found := _row_at(table, at.column):
            text = found.model_dump_json(by_alias=True, exclude_defaults=True)
            origin = mapping.origins.get((at.table, at.column), MappingOrigin.CURATED)
        elif (
            not isinstance(table.aside, dict)
            or table.aside.get(at.column, Aside.NOT_UNDERSTOOD) != Aside.NOT_UNDERSTOOD
        ):
            text, origin = "aside", mapping.origins.get((at.table, at.column), MappingOrigin.CURATED)
    else:
        text = table.model_dump_json(by_alias=True, exclude_defaults=True)
        origin = mapping.origins.get((at.table, ""), MappingOrigin.CURATED)
    try:
        then = _laid(mapping, at, row.after, row.origin)
        stands = _said_of_table(then, at.table) == _said_of_table(mapping, at.table)
    except (ValueError, RecursionError):
        stands = False
    return stands, _RANK[origin] if origin else 0, text


def settle(
    proposals: Sequence[Proposal], *, inputs: Inputs, stored: Sequence[Change], run: str, now: datetime
) -> Settled:
    """A `change` row for each proposal that is news: `applied` if it passes its trial, `waiting` with why if not,
    `refused` if it may not be made at all. A proposal is no news if it stands already, or if it was stored and neither
    its profile, what it names nor its author's rank has changed. `run` is new, and `now` has a zone; the rows are
    stamped later than every stored one."""
    if any(c.run == run for c in stored):
        raise ContractError(f"the run id `{run}` is used")
    if now.tzinfo is None:
        raise ContractError("a time without its zone")
    at = max([now, *(datetime.fromisoformat(c.at) + timedelta(microseconds=1) for c in stored)])
    baseline = build(inputs, stored)
    columns = _stored_columns(inputs.tables)
    known = _Known(columns, frozenset(_vocabulary_names(baseline.ontology)), inputs.tables)
    arriving = _with_run_facts(proposals, baseline, columns)
    proposals = [_keyed(p, inputs, arriving, columns) for p in proposals]
    seen = {str(json.loads(c.trial).get(_KEY_FIGURE)) for c in stored if c.trial}

    # what the run would add, so that a row that names it is read with it
    def as_row(p: Proposal, n: int) -> Change:
        return Change(id=f"{run}-{n:06d}", at=at.isoformat(), run=run, state=ChangeState.APPLIED, **p.model_dump())

    adds = [as_row(p, n) for n, p in enumerate(proposals) if p.operation is ChangeOperation.ADD]
    overlay = lay(inputs.file, [*stored, *adds]).ontology
    names = _vocabulary_names(overlay)

    ordered = sorted(
        enumerate(proposals), key=lambda p: (p[1].operation, p[1].subject, p[1].after or "", -_RANK[p[1].origin])
    )
    done: dict[int, Change] = {}
    place: dict[str, int] = {}  # a row's id -> the place of its proposal
    said: set[tuple[ChangeOperation, str, str | None]] = set()
    open_: list[Change] = []
    keys: dict[str, str] = {}

    def close(row: Change, state: ChangeState, figures: Mapping[str, Any], failed: Sequence[Failure] = ()) -> None:
        held = dict(figures) | {_KEY_FIGURE: keys[row.id]}
        if failed:
            held["failed"] = [{"bound": f.bound, "why": f.why} for f in failed]
        update: dict[str, Any] = {"state": state, "trial": json.dumps(held, sort_keys=True, ensure_ascii=False)}
        done[place[row.id]] = row.model_copy(update=update)

    def unsaid(row: Change, proposal: Proposal) -> Change:
        """A change is published: what was refused is not said again."""
        author = _REFUSED_AUTHOR if claims(proposal.author) else proposal.author
        update: dict[str, Any] = {"subject": _clean_parent(proposal), "after": None, "before": None, "profile": None}
        return row.model_copy(update=update | {"reason": _REFUSED_WORDS, "evidence": "{}", "author": author})

    candidates: list[tuple[int, Proposal, str]] = []
    for n, proposal in ordered:
        if (of := (proposal.operation, proposal.subject, proposal.after)) in said:
            continue
        said.add(of)
        person = proposal.origin is MappingOrigin.CURATED
        refusal = _hash(proposal.model_dump(mode="json"))
        if refusal in seen:
            continue
        try:
            barred = _barred(proposal, known, overlay)
        except RecursionError:
            barred = Failure(Bound.LAYS, "`after` or `evidence` is nested too deeply to be read")
        row = as_row(proposal, len(place))
        place[row.id] = n
        if barred:
            keys[row.id] = refusal
            unread = barred.bound in (Bound.WORDING, Bound.LAYS)
            state = ChangeState.WAITING if barred.bound is Bound.LAYS else ChangeState.REFUSED
            close(unsaid(row, proposal) if unread else row, state, {}, [barred])
            continue
        stands, rank, there = _standing(baseline, proposal, columns)
        added_already = proposal.operation is ChangeOperation.ADD and _added_already(proposal, stored)
        if added_already or (stands and rank >= _RANK[proposal.origin]) or _said_last(proposal, stored):
            continue
        named = {text for _, text in _strings(_parsed(proposal.after))} | {proposal.subject.split(".")[-1]}
        below = _is_below_bar(proposal, inputs)
        keys[row.id] = _hash(
            [of, proposal.profile, proposal.origin, there, {k: names[k] for k in sorted(named & names.keys())}]
            + [Bound.BELOW_BAR] * below  # it comes back when its proposer reaches the bar
            + _unlisted_of(inputs, arriving, proposal, columns)  # and when its key space has its line
        )
        if not person and keys[row.id] in seen:
            continue
        if proposal.operation is ChangeOperation.MAP:
            row = row.model_copy(update={"before": there or None})
            if rank == _RANK[MappingOrigin.CURATED] and not person:
                close(row, ChangeState.WAITING, {}, [Failure(Bound.PERSON, "a person's row stands")])
                continue
        if below:
            why = f"its proposer is not measured at {PRECISION} or more"
            close(row, ChangeState.WAITING, {}, [Failure(Bound.BELOW_BAR, why)])
            continue
        open_.append(row)
        candidates.append((n, proposal, row.id))

    best: dict[str, int] = {}
    for _, proposal, _ in candidates:
        best[proposal.subject] = max(_RANK[proposal.origin], best.get(proposal.subject, 0))
    top = [p.subject for _, p, _ in candidates if _RANK[p.origin] == best[p.subject]]
    for _, proposal, i in candidates:
        row = next(r for r in open_ if r.id == i)
        if _RANK[proposal.origin] < best[proposal.subject]:
            close(row, ChangeState.WAITING, {}, [Failure(Bound.PERSON, "a row of higher rank says otherwise")])
        elif top.count(proposal.subject) > 1:
            close(row, ChangeState.WAITING, {}, [Failure(Bound.RIVAL, "the run says two things of this")])
        else:
            continue
        open_.remove(row)

    def tried(rows: Sequence[Change]) -> Trial:
        applied = [*stored, *rows]
        try:
            after = build(inputs, applied, baseline)
        except ROW_FAULTS as error:
            return Trial({}, (Failure(Bound.FITS, str(error)),))
        return trial(inputs, baseline, after, rows, stored)

    def wait(row: Change, failures: Sequence[Failure], figures: Mapping[str, Any]) -> None:
        close(row, ChangeState.WAITING, figures, failures)

    def surviving(rows: list[Change]) -> tuple[list[Change], Mapping[str, Any]]:
        return _surviving(tried, rows, wait)

    accepted: list[Change] = []
    figures: dict[str, Mapping[str, Any]] = {}
    groups = _groups(open_, columns)
    for group in groups:
        kept, of_group = surviving(group)
        accepted += kept
        figures |= {r.id: of_group for r in kept}
    if len(groups) > 1:
        accepted, of_set = surviving(sorted(accepted, key=lambda r: r.id))
        figures = {r.id: of_set for r in accepted}
    for row in accepted:
        close(row, ChangeState.APPLIED, figures[row.id])
    rows = tuple(done[n] for n in sorted(done))
    return Settled(rows, build(inputs, [*stored, *rows], baseline))


# --- undo ---------------------------------------------------------------------------------------------------------


def _undone(rows: Iterable[Change]) -> set[str | None]:
    return {c.reverses for c in rows if c.state is ChangeState.APPLIED and c.operation is ChangeOperation.UNDO}


def live(rows: Sequence[Change]) -> list[Change]:
    """The applied rows that no `undo` has taken back, in their order."""
    undone = _undone(rows)
    return [
        c for c in in_order(rows) if c.state is ChangeState.APPLIED and c.operation in _TRIED and c.id not in undone
    ]


@dataclass(frozen=True)
class Retried:
    rows: tuple[Change, ...]  # new: an `undo` for each change taken back, and a row again for each new profile
    persons: Mapping[str, tuple[str, ...]]  # the bounds that a person's row fails, by subject: the row stands
    blocked: frozenset[_TableKey]  # tables that a person's row keeps from being built


def _of_one(rows: Sequence[Change], key: _TableKey) -> list[Change]:
    """The `map` rows of one table: its facts, then its columns, then its codes."""
    subject = f"{key[0]}:{key[1]}"
    of = [
        r
        for r in rows
        if r.operation is ChangeOperation.MAP and (r.subject == subject or r.subject.startswith(f"{subject}."))
    ]
    return sorted(of, key=lambda r: (_order_in_run(r), r.at, r.id))


def _unbuildable(inputs: Inputs, key: _TableKey, stored: Sequence[Change]) -> list[Change]:
    """The rows of a table with which it cannot be built, so that no trial of another could be."""
    table = next(t for t in inputs.tables if (t.source, t.name) == key)
    one = replace(inputs, tables=(table,), join=None, baseline=None)
    if not (mine := _of_one(live(stored), key)):
        return []
    others = [c for c in stored if c.id not in {r.id for r in mine}]

    def faults(rows: Sequence[Change]) -> Collection[str] | None:
        """The rows that cannot be laid, or None where the table cannot be built at all."""
        try:
            return build(one, rows).faults.keys()
        except ROW_FAULTS:
            return None

    ids = {r.id for r in mine}
    if (found := faults(stored)) is not None and not ids & set(found):
        return []
    kept: list[Change] = []
    out: list[Change] = []
    for row in mine:
        said = faults([*others, *kept, row])
        (out if said is None or row.id in said else kept).append(row)
    return out


def _surviving(
    tried: Callable[[Sequence[Change]], Trial],
    rows: list[Change],
    failed: Callable[[Change, Sequence[Failure], Mapping[str, Any]], None],
    spared: Callable[[Change, Failure], None] = lambda row, failure: None,
) -> tuple[list[Change], Mapping[str, Any]]:
    """`rows` less those left out, and the figures of the trial that the rest passed. `failed` is told of each row left
    out, and `spared` of a bound that a person's row stands in spite of."""
    while rows:
        found = tried(rows)
        if found.passed:
            return rows, found.figures
        persons = {r.id: r for r in rows if r.origin is MappingOrigin.CURATED}
        out: dict[str, list[Failure]] = {}
        for failure in found.failures:
            named = set(failure.rows) & {r.id for r in rows}
            if not named:
                if failure.bound in _ISOLATED and len(rows) > 1:
                    for r in rows:
                        alone = tried(_with_needs(r, rows))
                        if any(f.bound is failure.bound for f in alone.failures):
                            named.add(r.id)
                named = named or {r.id for r in rows}
            if failure.bound not in _HARD:
                for i in sorted(named & persons.keys()):
                    spared(persons[i], failure)
                named -= persons.keys()
            for i in named:
                out.setdefault(i, []).append(failure)
        if not out:
            return rows, found.figures
        for row in rows:
            if row.id in out:
                failed(row, out[row.id], found.figures)
        rows = [r for r in rows if r.id not in out]
    return rows, {}


def _said(row: Change) -> tuple[ChangeOperation, str, str | None]:
    """What a row says: one that is written again says the same."""
    return row.operation, row.subject, row.after


def _again(
    inputs: Inputs,
    base: Layer,
    earlier: Sequence[Change],
    held: Collection[tuple[object, str]],
    part: Sequence[Change],
) -> Trial:
    """The trial of `part` on what was applied before it. What `held` holds failed without it, and is not its own."""
    try:
        after = build(inputs, [*earlier, *part], base)
        found = trial(inputs, base, after, part, earlier)
    except ROW_FAULTS:
        return Trial({}, (Failure(Bound.FITS, _BROKEN_WHY),))
    return Trial(found.figures, tuple(f for f in found.failures if (f.bound, f.why) not in held))


def _replayed(inputs: Inputs, rows: Sequence[Change]) -> dict[str, list[Failure]]:
    """By id, why an applied row no longer passes. The rows are tried as they were applied: those of one run together,
    on what the runs before applied and still passes. Nothing that a later run applied is in the trial of an earlier
    one, so rows that passed together are not set against each other. A bound on a table's facts that fails without
    them too is not theirs."""
    columns = _stored_columns(inputs.tables)
    runs: dict[str, list[Change]] = {}
    said: set[tuple[ChangeOperation, str, str | None]] = set()
    again: dict[str, list[Change]] = {}
    for row in rows:
        (again if _said(row) in said else runs).setdefault(row.run, []).append(row)
        said.add(_said(row))
    out: dict[str, list[Failure]] = {}
    lost: set[tuple[ChangeOperation, str, str | None]] = set()
    earlier: list[Change] = []
    base = build(inputs, earlier)
    for run in dict.fromkeys(r.run for r in rows):
        mine = runs.get(run, [])
        if mine:
            base = build(inputs, earlier, base)
            laid = lay(inputs.file, [*earlier, *mine]).ontology
            known = _Known(columns, frozenset(_vocabulary_names(base.ontology)), inputs.tables)
            for row in list(mine):
                proposed = Proposal.model_validate({name: getattr(row, name) for name in Proposal.model_fields})
                if barred := _barred(proposed, known, laid):
                    out[row.id] = [barred]
                    if row.origin is not MappingOrigin.CURATED:
                        mine = [r for r in mine if r.id != row.id]
            there = [
                r
                for r in mine
                if r.operation is ChangeOperation.MAP
                and (at := _subject_key(r.subject, columns)) is not None
                and at[1] in base.mappings[at[0]].tables
            ]
            before = {(f.bound, f.why) for f in _fact_failures(inputs, base, there, columns)}

            def failed(row: Change, failures: Sequence[Failure], _: Mapping[str, Any]) -> None:
                out.setdefault(row.id, []).extend(failures)

            def spared(row: Change, failure: Failure) -> None:
                out.setdefault(row.id, []).append(failure)

            tried = partial(_again, inputs, base, tuple(earlier), before)
            _surviving(tried, mine, failed, spared)
            lost |= {_said(r) for r in runs[run] if r.id in out and r.origin is not MappingOrigin.CURATED}
        earlier += [r for r in [*runs.get(run, []), *again.get(run, [])] if _said(r) not in lost]
    for row in rows:
        if _said(row) in lost and row.id not in out:
            out[row.id] = next(out[r.id] for r in rows if _said(r) == _said(row) and r.id in out)
    return out


def retry(inputs: Inputs, stored: Sequence[Change], changed: Mapping[str, str], run: str, now: datetime) -> Retried:
    """Try the applied changes again as the tables are now. What fails is taken back by an `undo` row, and what was
    built on it is tried again, until all that is left passes. A person's row is never taken back: what it fails is
    said. `changed` gives, by the id of a row whose column has another profile now, that profile: a row that passes is
    written again with it. A row that rests on no person and cannot be built is undone like any other."""
    at = max([now, *(datetime.fromisoformat(c.at) + timedelta(microseconds=1) for c in stored)]).isoformat()
    columns = _stored_columns(inputs.tables)
    out: list[Change] = []
    persons: dict[str, tuple[str, ...]] = {}
    blocked: set[_TableKey] = set()

    def next_id() -> str:
        return f"{run}-{len(out):06d}"

    def undo(row: Change, failures: Sequence[Failure]) -> None:
        said = [{"bound": f.bound, "why": _BROKEN_WHY if f.bound is Bound.FITS else f.why} for f in failures]
        out.append(
            Change(
                id=next_id(),
                at=at,
                run=run,
                operation=ChangeOperation.UNDO,
                subject=row.subject,
                before=row.after,
                reason=_UNDONE_REASON,
                evidence="{}",
                trial=json.dumps({"failed": said}, sort_keys=True, ensure_ascii=False),
                origin=MappingOrigin.DERIVED,
                author=ENGINE,
                profile=row.profile,
                state=ChangeState.APPLIED,
                reverses=row.id,
            )
        )

    def take(found: Mapping[str, Sequence[Failure]], rows: Sequence[Change]) -> bool:
        """Undo what `found` names, save a person's; and with an `add`, the rows that name what it added."""
        by_id = {r.id: r for r in rows}
        wanted = {i: list(why) for i, why in found.items() if i in by_id}
        for i, (_, name) in _added(rows).items():
            if i in wanted and by_id[i].origin is not MappingOrigin.CURATED:
                for other in _naming(rows, name) - {i}:
                    wanted.setdefault(other, [Failure(Bound.LAYS, f"`{name}` is undone")])
        taken = False
        for i in sorted(wanted):
            row = by_id[i]
            if row.origin is MappingOrigin.CURATED:
                persons[row.subject] = tuple(sorted({str(f.bound) for f in wanted[i]}))
            else:
                undo(row, wanted[i])
                taken = True
        return taken

    while True:
        rows = [*stored, *out]
        usable = replace(inputs, tables=tuple(t for t in inputs.tables if (t.source, t.name) not in blocked))
        unbuilt: dict[str, list[Failure]] = {}
        for table in usable.tables:
            key = table.source, table.name
            if bad := _unbuildable(inputs, key, rows):
                unbuilt |= {r.id: [Failure(Bound.FITS, _BROKEN_WHY)] for r in bad}
                if all(r.origin is MappingOrigin.CURATED for r in bad):
                    blocked.add(key)
        if unbuilt:
            before = len(blocked)
            if take(unbuilt, live(rows)) or len(blocked) > before:
                continue
        usable = replace(inputs, tables=tuple(t for t in inputs.tables if (t.source, t.name) not in blocked))
        here = {(t.source, t.name) for t in usable.tables}
        mine = [r for r in live(rows) if r.operation is ChangeOperation.ADD or _subject_key(r.subject, columns) in here]
        take(_replayed(usable, mine), mine)
        break
    for row in live([*stored, *out]):
        if row.id in changed and row.subject not in persons:
            update = {"id": next_id(), "at": at, "run": run, "profile": changed[row.id], "before": row.after}
            out.append(row.model_copy(update=update | {"trial": None}))
    return Retried(tuple(out), persons, frozenset(blocked))


def _subject_key(subject: str, columns: Mapping[_TableKey, frozenset[str]]) -> _TableKey | None:
    try:
        at = _subject(subject, columns)
    except ValueError:
        return None
    return at.source, at.table
