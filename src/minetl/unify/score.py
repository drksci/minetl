"""Whether what a draft says of a stored column is true, by what a person's mapping of its source says.

A draft and the person's mapping are both mapped over the stored rows, and their statements compared: the same record,
property and `of`, and a value that the choice would take as the same, in the same unit; of a column that is a part of
another's value, the field that it fills. An invalid statement is never a match. A column is judged by what it says and
by what the person's mapping says of it, and with neither it has no verdict. Which column or table of the source says
it does not matter. How a publisher's words are read into terms is judged by its own questions, so a draft's column is
read with the person's code rows of the same words, but for a word that a `code` answer judged."""

from __future__ import annotations

import hashlib
import tempfile
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import astuple, dataclass, replace
from decimal import Decimal
from pathlib import Path
from typing import NamedTuple

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from minetl.contracts.columns import SOURCE_ROW_HASH
from minetl.contracts.keys import params_hash
from minetl.contracts.statement import Evidence
from minetl.unify.choose import SAME_VALUE, UNKNOWN_TERM, VALUE_KEY, point_function, rules
from minetl.unify.held import literal
from minetl.unify.map import RAW, map_table
from minetl.unify.mapping import (
    FILE,
    FIXED_TERM,
    Block,
    CodeRow,
    ColumnRow,
    MappingError,
    SourceMapping,
    TableMapping,
    load_mapping,
)
from minetl.unify.model import Ontology
from minetl.unify.names import ColumnPart, FoundBy, ValueType, Verdict
from minetl.unify.questions import Coded
from minetl.unify.trial import Table, completed, unread_columns

AGREE = 0.99  # of a column's statements that the person's mapping has to say too
RECORDS = 3000  # about how many rows of a source's largest table are judged: the same records of every table
FILLED = 20  # and at least this many of the filled rows of every column of every table
_SEED = "1"
_UNIT = "a unit"
_OF = "of "  # begins what the words of a column that an `of` names are read as
_LENT = "_lent"  # begins the name of the code rows that a draft is lent
_FAULTS = (MappingError, duckdb.Error, ValueError)

# the statements of one side, `mine` numbered, with what they are compared by
_SAID = f"""CREATE OR REPLACE TEMP TABLE {{into}} AS
SELECT row_number() OVER () AS n, of_table, s.record_id, s.property, s."of", s.number, s.unit, s.accuracy_m,
       r.tolerance, {VALUE_KEY} AS value_key, minetl_point(s.geometry_wkb) AS at,
       from_json(json_extract(s.evidence, '$.{Evidence.COLUMNS}'), '["VARCHAR"]') AS columns,
       s.is_invalid AS bad, s.qualifier, s.starts, s.ends,
       coalesce(json_extract_string(s.evidence, '$.{Evidence.UNIT_AS_SERVED}'), s.unit) AS served,
       json_extract_string(s.evidence, '$.{Evidence.LABEL}') AS label,
       json_extract_string(s.evidence, '$.{Evidence.NOTE}') AS note,
       json_extract_string(s.evidence, '$.{Evidence.ZONE}') AS zone
FROM (
    SELECT * REPLACE (
        CASE WHEN starts_with(term, {{own}}) THEN NULL ELSE term END AS term,
        CASE WHEN starts_with(term, {{own}}) THEN substr(term, length({{own}}) + 1) ELSE text END AS text,
        regexp_replace(property, '{RAW}$', '') AS property
    ) FROM {{given}}
) s
LEFT JOIN _rules r ON r.kind = s.kind AND r.property = s.property
LEFT JOIN (SELECT NULL::VARCHAR AS id, NULL::VARCHAR AS thing_id) t ON t.id = s.ref_id
WHERE s.term IS DISTINCT FROM '{UNKNOWN_TERM}'
"""
_SAME_STATED = f"{SAME_VALUE} AND (a.served IS NULL OR b.served IS NULL OR a.served = b.served)"  # also of zeros
# by column, of its statements of `a`: how many there are, how many one of `b` says too, and how many `b` says otherwise
_FOUND = """SELECT c, count(*), count(*) FILTER (is_said), count(*) FILTER (is_spoken AND NOT is_said)
FROM (
    SELECT a.c, a.n, coalesce(bool_or(NOT a.bad AND {same}), FALSE) AS is_said, count(b.n) > 0 AS is_spoken
    FROM (SELECT * FROM (SELECT *, unnest(columns) AS c FROM {a}) WHERE list_contains($1, c) AND {mine}) a
    LEFT JOIN (SELECT * FROM {b} WHERE NOT bad AND {theirs}) b
      ON b.record_id = a.record_id AND b.property = a.property AND b."of" IS NOT DISTINCT FROM a."of" {more}
    GROUP BY a.c, a.n
) GROUP BY c"""
# the field of a statement that a part fills; a part of a place fills the value
_FIELDS = {
    ColumnPart.UNIT: "served",
    ColumnPart.FROM: "starts",
    ColumnPart.TO: "ends",
    ColumnPart.QUALIFIER: "qualifier",
    ColumnPart.ACCURACY: "accuracy_m",
    ColumnPart.NOTE: Evidence.NOTE,
    ColumnPart.LABEL: Evidence.LABEL,
    ColumnPart.ZONE: Evidence.ZONE,
}
_VALUE = "value_key"


class Judged(NamedTuple):
    verdict: Verdict
    is_row: bool  # the draft gives the column a meaning, and does not set it aside


@dataclass
class _Count:
    stated: int = 0
    said: int = 0
    otherwise: int = 0

    def add(self, stated: int, said: int, otherwise: int) -> None:
        self.stated, self.said, self.otherwise = self.stated + stated, self.said + said, self.otherwise + otherwise


class Judge:
    """The statements of the person's mapping of each source, made once, and drafts judged by them."""

    def __init__(
        self,
        catalog: Path,
        tables: Sequence[Table],
        ontology: Ontology,
        config: Mapping[str, str | int] | None = None,
        records: int = RECORDS,
    ) -> None:
        self._catalog, self._tables, self._ontology, self._config = catalog, tuple(tables), ontology, config
        self._persons: dict[str, SourceMapping | None] = {}
        self._con = duckdb.connect()
        self._spill = tempfile.TemporaryDirectory()
        self._con.execute("SET memory_limit = '2GB'")
        self._con.execute("SET temp_directory = $1", [self._spill.name])
        self._con.register("_rules", rules(ontology))
        point_function(self._con)
        self._of: dict[str, str] = {}  # by source, its table of statements
        self._done: dict[str, dict[str, Judged]] = {}
        self._sampled: dict[tuple[str, str], Table] = {}
        self._picked: dict[str, tuple[int, np.ndarray]] = {}  # by source, one record in how many, and those added
        self._records = records
        self.notes: list[str] = []  # what a person mapped and nothing is judged by

    def persons(self, source: str) -> SourceMapping | None:
        if source not in self._persons:
            held = (self._catalog / "mappings" / source / FILE).is_file()
            self._persons[source] = load_mapping(self._catalog, source) if held else None
        return self._persons[source]

    def judge(
        self, source: str, table: str, draft: TableMapping, queries: Mapping[str, str], words: Sequence[Coded]
    ) -> dict[str, Judged]:
        """By stored column, the verdict on each that the draft gives a row or sets aside. Empty for a source that no
        person has mapped a stored table of. A column that only a key names says nothing, and has none."""
        person = self.persons(source)
        if person is None or all((t.source, t.name) != (source, table) for t in self._tables):
            return {}
        if self._statements(person) is None:
            return {}
        stored = self._sample(person, table)
        key = params_hash(
            [source, table, draft.model_dump(mode="json", by_alias=True), dict(queries), [vars(w) for w in words]]
        )
        if key not in self._done:
            self._done[key] = self._judge(person, stored, draft, queries, words)
        return self._done[key]

    def _judge(
        self,
        person: SourceMapping,
        stored: Table,
        draft: TableMapping,
        queries: Mapping[str, str],
        words: Sequence[Coded],
    ) -> dict[str, Judged]:
        theirs = self._statements(person)
        assert theirs is not None
        empty = SourceMapping(stored.source, {stored.name: TableMapping()}, dict(queries), {})
        names = unread_columns(empty, stored, self._config)
        aside = set(names) if isinstance(draft.aside, str) else set(draft.aside)
        sayable, unsayable = self._sayable(draft)
        given = {c for b in sayable.blocks if b.query is None for c in b.columns} | unsayable
        statements, failed = self._mapped(person, stored, sayable, queries, words)
        self._con.register("_draft", statements)
        given_ = "(SELECT *, '' AS of_table FROM _draft)"
        self._con.execute(_SAID.format(into="drafted", given=given_, own=literal(f"{stored.source}:")))
        self._con.unregister("_draft")
        held = person.tables.get(stored.name)
        mine = f"of_table = {literal(stored.name)}"
        parts = _parts(sayable, is_queried=False)
        of_person = _parts(held, is_queried=True)
        agreed_parts = {c for c, found in parts.items() if found & of_person.get(c, set())}
        # a value that fails as the person's mapping reads the same column too is the data's fault: neither way
        sound = (
            "NOT (bad AND (record_id, property, coalesce(\"of\", ''), c) IN (SELECT (record_id, property, o, c)"
            f" FROM (SELECT record_id, property, coalesce(\"of\", '') AS o, unnest(columns) AS c FROM {theirs}"
            f" WHERE bad AND {mine})))"
        )
        drafted = self._counted(
            "drafted", theirs, _fields(draft, names), lambda f: f"({f} IS NOT NULL OR bad) AND {sound}"
        )
        kept = self._counted(
            theirs, "drafted", _fields(held, names), lambda f: f"{f} IS NOT NULL AND NOT bad AND {mine}"
        )
        elsewhere = self._counted(
            theirs,
            theirs,
            _fields(held, names),
            lambda f: f"{f} IS NOT NULL AND NOT bad AND {mine}",
            f"AND NOT (b.{mine} AND list_contains(b.columns, a.c))",
        )
        for column in parts.keys() - agreed_parts - failed - unsayable - aside:
            without = self._without(person, stored, sayable, column, queries, words)
            drafted[column] = self._changed(theirs, without, column, _fields(draft, [column]), sound)
        out: dict[str, Judged] = {}
        for column in names:
            if column in failed | unsayable:
                out[column] = Judged(Verdict.UNSAID, True)
            elif column in aside:
                lost = elsewhere.get(column)
                if lost is None:
                    out[column] = Judged(Verdict.UNSCORED, False)
                else:
                    out[column] = Judged(Verdict.RIGHT if lost.said == lost.stated else Verdict.MISSED, False)
            elif column in given or column in drafted:
                says, should = drafted.get(column, _Count()), kept.get(column, _Count())
                is_held = should.said >= AGREE * should.stated
                if column in agreed_parts and says.stated + should.stated:
                    verdict = Verdict.RIGHT  # the person gave the column the same part of the same property
                elif not says.stated + should.stated or (column in parts and not says.stated and is_held):
                    verdict = Verdict.UNSCORED  # nothing is stated, or a part changes nothing
                elif says.said >= AGREE * says.stated and is_held:
                    verdict = Verdict.RIGHT
                elif says.otherwise > (1 - AGREE) * says.stated:
                    verdict = Verdict.CONTRADICTS
                else:
                    verdict = Verdict.UNSAID
                out[column] = Judged(verdict, True)
        return out

    def _without(
        self,
        person: SourceMapping,
        stored: Table,
        draft: TableMapping,
        column: str,
        queries: Mapping[str, str],
        words: Sequence[Coded],
    ) -> str:
        """The name of the table of what the draft states without the row of one column."""
        blocks = [
            b.model_copy(update={"columns": {c: r for c, r in b.columns.items() if c != column or b.query}})
            for b in draft.blocks
        ]
        said, _ = self._mapped(person, stored, draft.model_copy(update={"blocks": blocks}), queries, words)
        self._con.register("_draft", said)
        given = "(SELECT *, '' AS of_table FROM _draft)"
        self._con.execute(_SAID.format(into="without", given=given, own=literal(f"{stored.source}:")))
        self._con.unregister("_draft")
        return "without"

    def _changed(
        self, theirs: str, without: str, column: str, fields: Mapping[str, Sequence[str]], sound: str
    ) -> _Count:
        """What a part changes of what the draft states: of the statements that have another field with it, or that it
        takes away, how many the person's mapping says."""
        out = _Count()
        keys = 'b.record_id = a.record_id AND b.property = a.property AND b."of" IS NOT DISTINCT FROM a."of"'
        for field, columns in fields.items():
            unit = " AND a.served IS NOT DISTINCT FROM b.served" if field == _VALUE else ""
            self._con.execute(
                "CREATE OR REPLACE TEMP TABLE changed AS SELECT * FROM drafted a WHERE list_contains(columns, $1)"
                f" AND NOT EXISTS (SELECT 1 FROM {without} b WHERE {keys} AND a.bad = b.bad"
                f" AND a.{field} IS NOT DISTINCT FROM b.{field}{unit})",
                [column],
            )
            found = self._counted("changed", theirs, {field: columns}, lambda _: sound)
            out.add(*astuple(found.get(column, _Count())))
        [(gone,)] = self._con.execute(
            f"SELECT count(*) FROM {without} b WHERE NOT EXISTS (SELECT 1 FROM drafted a WHERE {keys})"
        ).fetchall()
        out.add(int(gone), 0, 0)
        return out

    def _counted(
        self,
        a: str,
        b: str,
        fields: Mapping[str, Sequence[str]],
        has: Callable[[str], str],
        more: str = "",
    ) -> dict[str, _Count]:
        """By column, how what the table `a` states of it is said by `b`, over the field that it fills. `has` is what a
        statement of `a` has to hold of that field to be counted."""
        out: dict[str, _Count] = {}
        for field, columns in fields.items():
            same = _SAME_STATED if field == _VALUE else f"a.{field} = b.{field}"
            sql = _FOUND.format(a=a, b=b, same=same, mine=has(field), theirs=f"{field} IS NOT NULL", more=more)
            for column, *counts in self._con.execute(sql, [list(columns)]).fetchall():
                out.setdefault(str(column), _Count()).add(*(int(n) for n in counts))
        return out

    def _statements(self, person: SourceMapping) -> str | None:
        """The name of the table of what the person's mapping says, over every stored table of the source. A table
        that it maps and that is not stored is left out, and `notes` says so. None where none is stored."""
        source = person.source
        if source not in self._of:
            stored = {t.name for t in self._tables if t.source == source}
            self.notes += [
                f"not judged by {source}:{name}: it is not stored"
                for name, said in sorted(person.tables.items())
                if said.blocks and name not in stored
            ]
            made: list[pa.Table] = []
            for name in sorted(stored & person.tables.keys()):
                table = self._sample(person, name)
                said = self._map(table, person)
                made.append(said.append_column("of_table", pa.array([name] * said.num_rows, pa.string())))
            into = ""
            if made:
                into = f"theirs_{len(self._of)}"
                self._con.register("_theirs", pa.concat_tables(made))
                self._con.execute(_SAID.format(into=into, given="_theirs", own=literal(f"{source}:")))
                self._con.unregister("_theirs")
            self._of[source] = into
        return self._of[source] or None

    def _chosen(self, person: SourceMapping) -> tuple[int, np.ndarray]:
        """One record in how many of the source is judged, and the records that are judged besides: of every column of
        every table, the `FILLED` filled rows that come first by their record's hash."""
        source = person.source
        if source not in self._picked:
            tables = [t for t in self._tables if t.source == source]
            largest = max(sum(pq.read_metadata(f).num_rows for f in t.files) for t in tables)
            step = -(-largest // self._records)
            added = [np.empty(0, np.uint64)]
            for table in tables if step > 1 else []:
                for file in table.files:
                    rows = pq.read_table(file)
                    hashes = _hashes(person, table.name, rows)
                    order = np.argsort(hashes, kind="stable")
                    for column in rows.columns:
                        filled = _filled(column)
                        added.append(hashes[order[filled[order]][:FILLED]])
            self._picked[source] = step, np.unique(np.concatenate(added))
        return self._picked[source]

    def _sample(self, person: SourceMapping, name: str) -> Table:
        """The stored table, cut to the records that are judged. A record is picked by the hash of its own number: the
        first column of the person's key, so that the tables of one source keep the same records; else the row's own
        hash."""
        source = person.source
        if (source, name) not in self._sampled:
            stored = next(t for t in self._tables if (t.source, t.name) == (source, name))
            step, added = self._chosen(person)
            if step > 1:
                files: list[Path] = []
                for n, file in enumerate(stored.files):
                    rows = pq.read_table(file)
                    hashes = _hashes(person, name, rows)
                    is_kept = (hashes % np.uint64(step) == 0) | np.isin(hashes, added)
                    kept = rows.filter(pa.array(is_kept, pa.bool_()))
                    files.append(Path(self._spill.name) / f"{source}.{len(self._sampled)}.{n}.parquet")
                    pq.write_table(kept, files[-1])
                stored = replace(stored, files=tuple(files))
            self._sampled[source, name] = stored
        return self._sampled[source, name]

    def _map(self, stored: Table, mapping: SourceMapping) -> pa.Table:
        return map_table(
            stored.files,
            catalog=self._catalog,
            mapping=mapping,
            table=stored.name,
            ontology=self._ontology,
            licence=stored.licence,
            config=self._config,
        )

    def _sayable(self, draft: TableMapping) -> tuple[TableMapping, set[str]]:
        """The draft without what names a kind, a property or a term that the vocabulary does not have, and the
        columns whose rows that leaves out."""
        blocks: list[Block] = []
        left: set[str] = set()
        for block in draft.blocks:
            of_kind = self._ontology.classes.get(block.record.kind)
            if of_kind is None:
                left |= set(block.columns) if block.query is None else set()
                continue
            columns: dict[str, ColumnRow] = {}
            for name, row in block.columns.items():
                listed, _, term = (row.of or "").partition(".")
                is_term = bool(row.of) and FIXED_TERM.fullmatch(row.of or "") is not None
                known = not is_term or term in getattr(self._ontology.enums.get(listed), "permissible_values", {})
                if set(row.is_) <= of_kind.attributes.keys() and known:
                    columns[name] = row
                    continue
                if block.query is None:
                    left.add(name)
                if any(other.of == name for other in block.columns.values()):  # what an `of` names is still read
                    columns[name] = row.model_copy(update={"is_": []})
            constant = {p: v for p, v in block.constant.items() if p in of_kind.attributes}
            blocks.append(block.model_copy(update={"columns": columns, "constant": constant}))
        return draft.model_copy(update={"blocks": blocks}), left

    def _mapped(
        self,
        person: SourceMapping,
        stored: Table,
        draft: TableMapping,
        queries: Mapping[str, str],
        words: Sequence[Coded],
    ) -> tuple[pa.Table, set[str]]:
        """The draft's statements, and the columns whose rows do not fit the table. Where the whole does not map, each
        column is mapped with what hangs on it alone, so that one bad row is counted and not the table."""
        try:
            return self._map(stored, self._lent(person, stored, draft, queries, words)), set()
        except _FAULTS:
            pass
        made: list[pa.Table] = []
        failed: set[str] = set()
        for block in draft.blocks:
            for name, row in block.columns.items():
                if row.part is not None or row.names is not None:
                    continue
                with_it = {name, row.of} | {c for c, r in block.columns.items() if name in (r.with_, r.names)}
                one = block.model_copy(update={"columns": {c: r for c, r in block.columns.items() if c in with_it}})
                alone = draft.model_copy(update={"blocks": [one], "aside": {}})
                try:
                    said = self._map(stored, self._lent(person, stored, alone, queries, words))
                except _FAULTS:
                    failed |= set(one.columns) if block.query is None else set()
                    continue
                own = f"{stored.source}:{stored.name}.{name}"
                made.append(said.filter(pc.field("mapping_id") == own))
        empty = self._map(stored, replace(person, tables={stored.name: TableMapping()}))
        return pa.concat_tables([empty, *made]), failed

    def _reads_as(self, block: Block, column: str) -> frozenset[str]:
        """What the words of a column of a block are read as: the properties that it gives terms of or names, the list
        that it names what another column is of by, a unit. Empty for a column whose words are not read."""
        row = block.columns[column]
        attributes = self._ontology.classes[block.record.kind].attributes
        out: set[str] = set()
        # words are read of a column that says how, and of one whose property has terms or is a flag
        read = {ValueType.TERM, ValueType.FLAG}
        if row.by or row.names or any(self._ontology.value_type(attributes[p]) in read for p in row.is_):
            out |= set(row.is_) or {"names"}
        if row.part is ColumnPart.UNIT:
            out.add(_UNIT)
        for other in block.columns.values():
            if other.of == column:
                out |= {f"{_OF}{attributes[p].annotations.of}" for p in other.is_ if attributes[p].annotations.of}
        return frozenset(out)

    def _lent(
        self,
        person: SourceMapping,
        stored: Table,
        draft: TableMapping,
        queries: Mapping[str, str],
        words: Sequence[Coded],
    ) -> SourceMapping:
        """The draft as a mapping of its table: each column that reads words with the code rows of the person's mapping
        for them, its own column's before another's, and a `code` answer's judgement in place of either."""
        pool = [
            (self._reads_as(block, column), column, stem)
            for said in person.tables.values()
            for block in said.blocks
            if block.record.kind in self._ontology.classes
            for column, row in block.columns.items()
            for stem in row.codes
        ]
        codes: dict[str, tuple[CodeRow, ...]] = {}
        blocks: list[Block] = []
        for n, block in enumerate(draft.blocks):
            columns: dict[str, ColumnRow] = dict(block.columns)
            for name, row in block.columns.items():
                if not (as_ := self._reads_as(block, name)):
                    continue
                judged = [
                    CodeRow(w.value, w.term, w.vocabulary if w.term else None, 1.0) for w in words if w.column == name
                ]
                judged_words = {c.value.casefold() for c in judged}
                lent = sorted(((column != name, stem) for theirs, column, stem in pool if theirs & as_), key=str)
                once: dict[tuple[str, str | None], CodeRow] = {}
                for code in judged:
                    once.setdefault((code.value, code.vocabulary), code)
                for _, stem in lent:
                    for code in person.codes[stem]:
                        if code.value.casefold() not in judged_words:
                            once.setdefault((code.value, code.vocabulary), code)
                if once:
                    stem = f"{_LENT}.{n}.{name}"
                    codes[stem] = tuple(once.values())
                    by = row.by
                    if by is None and not row.names and row.part is not ColumnPart.UNIT:
                        by = FoundBy.LABEL  # code rows are read as terms only of a column that is found by them
                    columns[name] = row.model_copy(update={"codes": [stem], "by": by})
            blocks.append(block.model_copy(update={"columns": columns}))
        said = draft.model_copy(update={"blocks": blocks})
        if not isinstance(said.aside, str):  # what a row left out leaves unread is set aside, so that the rest maps
            rows = {c for b in blocks if b.query is None for c in b.columns}
            said = said.model_copy(update={"aside": {c: w for c, w in said.aside.items() if c not in rows}})
        mapping = SourceMapping(stored.source, {stored.name: said}, dict(queries), codes)
        return completed(mapping, stored, self._config, is_every=True)


def _parts(table: TableMapping | None, is_queried: bool) -> dict[str, set[tuple[ColumnPart, frozenset[str], str]]]:
    """By column that is a part, the part, the properties that it is a part of, and their `of`."""
    out: dict[str, set[tuple[ColumnPart, frozenset[str], str]]] = {}
    for block in table.blocks if table else []:
        if block.query is not None and not is_queried:
            continue
        for column, row in block.columns.items():
            if row.part is None:
                continue
            whole = block.columns.get(row.with_) if row.with_ else None
            properties = frozenset(whole.is_ if whole else row.is_)
            out.setdefault(column, set()).add((row.part, properties, (whole.of if whole else row.of) or ""))
    return out


def _fields(table: TableMapping | None, names: Sequence[str]) -> dict[str, list[str]]:
    """By the field that a column fills, the columns of a table: the value, but for a part."""
    parts: dict[str, set[str]] = {}
    for block in table.blocks if table else []:
        for column, row in block.columns.items():
            field = _FIELDS.get(row.part, _VALUE) if row.part else _VALUE
            parts.setdefault(column.lower(), set()).add(field)
    out: dict[str, list[str]] = {}
    for column in names:
        for field in parts.get(column.lower(), {_VALUE}):
            out.setdefault(field, []).append(column)
    return out


def _hashes(person: SourceMapping, name: str, rows: pa.Table) -> np.ndarray:
    """Of each row, the hash of its record's number, the same however a table types a number."""
    said = person.tables.get(name)
    key = said.blocks[0].record.key[0] if said and said.blocks else SOURCE_ROW_HASH
    by = next((c for c in rows.column_names if c.lower() == key.lower()), SOURCE_ROW_HASH)
    out = np.empty(rows.num_rows, np.uint64)
    for n, value in enumerate(rows[by].to_pylist()):
        if isinstance(value, float | Decimal) and value == int(value):
            value = int(value)
        out[n] = int.from_bytes(hashlib.sha256(f"{_SEED}:{value}".encode()).digest()[:8])
    return out


def _filled(column: pa.ChunkedArray) -> np.ndarray:
    """Which rows of a column hold a value."""
    return np.fromiter(
        (v is not None and (not isinstance(v, str) or v.strip() != "") for v in column.to_pylist()), bool
    )


def verdicts(found: Iterable[Judged], is_row: bool) -> dict[Verdict, int]:
    """How many of the columns that a draft gives a meaning, or of those that it sets aside, have each verdict."""
    out = dict.fromkeys(Verdict, 0)
    for one in found:
        if one.is_row == is_row:
            out[one.verdict] += 1
    return out
