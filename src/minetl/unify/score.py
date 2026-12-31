"""Whether what a draft says of a stored column is true, by what a person's mapping of its source says.

A draft and the person's mapping are both mapped over the stored rows, and their statements compared: the same record,
property and `of`, and a value that the choice would take as the same. Which column or table of the source says it does
not matter. How a publisher's words are read into terms is judged by its own questions, so a draft's column is read with
the person's code rows of the same words, but for a word that a `code` answer judged."""

from __future__ import annotations

import hashlib
import tempfile
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import duckdb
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
_SEED = "1"
_UNIT = "a unit"
_OF = "of "  # begins what the words of a column that an `of` names are read as
_LENT = "_lent"  # begins the name of the code rows that a draft is lent
_FAULTS = (MappingError, duckdb.Error, ValueError)

# the statements of one side, `mine` numbered, with what they are compared by
_SAID = f"""CREATE OR REPLACE TEMP TABLE {{into}} AS
SELECT row_number() OVER () AS n, of_table, s.record_id, s.property, s."of", s.number, s.unit, s.accuracy_m,
       r.tolerance, {VALUE_KEY} AS value_key, minetl_point(s.geometry_wkb) AS at,
       from_json(json_extract(s.evidence, '$.{Evidence.COLUMNS}'), '["VARCHAR"]') AS columns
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
# of each statement of `a`: whether one of `b` says the same, and whether one says anything of it
_FOUND = f"""SELECT a.n, coalesce(bool_or({SAME_VALUE}), FALSE) AS is_said, count(b.n) > 0 AS is_spoken
FROM {{a}} a LEFT JOIN {{b}} b
  ON b.record_id = a.record_id AND b.property = a.property AND b."of" IS NOT DISTINCT FROM a."of" {{more}}
WHERE a.value_key IS NOT NULL {{of}} GROUP BY a.n"""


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
        self._done: dict[str, dict[str, Verdict]] = {}
        self._sampled: dict[tuple[str, str], Table] = {}
        self._records = records

    def persons(self, source: str) -> SourceMapping | None:
        if source not in self._persons:
            held = (self._catalog / "mappings" / source / FILE).is_file()
            self._persons[source] = load_mapping(self._catalog, source) if held else None
        return self._persons[source]

    def judge(
        self, source: str, table: str, draft: TableMapping, queries: Mapping[str, str], words: Sequence[Coded]
    ) -> dict[str, Verdict]:
        """By stored column, the verdict on each that the draft gives a row or sets aside. Empty for a source that no
        person has mapped. A column that only a key names says nothing, and has none."""
        person = self.persons(source)
        if person is None or all((t.source, t.name) != (source, table) for t in self._tables):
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
    ) -> dict[str, Verdict]:
        theirs = self._statements(person)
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
        found = _FOUND.format(a="drafted", b=theirs, more="", of="")
        counted = {
            str(column): (int(n), int(said), int(differ))
            for column, n, said, differ in self._con.execute(
                "SELECT c, count(*), count(*) FILTER (is_said), count(*) FILTER (is_spoken AND NOT is_said) FROM"
                f" (SELECT unnest(d.columns) AS c, f.* FROM drafted d JOIN ({found}) f USING (n)) GROUP BY c"
            ).fetchall()
        }
        held = person.tables.get(stored.name)
        out: dict[str, Verdict] = {}
        for column in names:
            if column in failed | unsayable:
                out[column] = Verdict.UNSAID
            elif column in counted:
                n, said, differ = counted[column]
                if said >= AGREE * n:
                    out[column] = Verdict.RIGHT
                else:
                    out[column] = Verdict.CONTRADICTS if differ > (1 - AGREE) * n else Verdict.UNSAID
            elif (column in aside or column in given) and held is not None:
                is_aside = isinstance(held.aside, str) or column in held.aside
                out[column] = (
                    Verdict.RIGHT if is_aside or self._is_said(theirs, stored.name, column) else Verdict.MISSED
                )
        return out

    def _is_said(self, theirs: str, table: str, column: str) -> bool:
        """Whether every statement that the person's mapping makes of a column is made of another column too."""
        mine = "a.of_table = $1 AND list_contains(a.columns, $2)"
        other = "AND NOT (b.of_table = $1 AND list_contains(b.columns, $2))"
        found = _FOUND.format(a=theirs, b=theirs, more=other, of=f"AND {mine}")
        [(left,)] = self._con.execute(
            f"SELECT count(*) FILTER (NOT is_said) FROM ({found})", [table, column]
        ).fetchall()
        return left == 0

    def _statements(self, person: SourceMapping) -> str:
        """The name of the table of what the person's mapping says, over every stored table of the source."""
        source = person.source
        if source not in self._of:
            name = f"theirs_{len(self._of)}"
            made: list[pa.Table] = []
            for each in self._tables:
                if each.source != source or each.name not in person.tables:
                    continue
                stored = self._sample(person, each.name)
                said = self._map(stored, person)
                made.append(said.append_column("of_table", pa.array([stored.name] * said.num_rows, pa.string())))
            if not made:
                raise MappingError(f"{source}: the person's mapping maps no stored table of it")
            self._con.register("_theirs", pa.concat_tables(made))
            self._con.execute(_SAID.format(into=name, given="_theirs", own=literal(f"{source}:")))
            self._con.unregister("_theirs")
            self._of[source] = name
        return self._of[source]

    def _sample(self, person: SourceMapping, name: str) -> Table:
        """The stored table, cut to the records that are judged. A record is picked by its own number: the first column
        of the person's key, so that the tables of one source keep the same records; else the row's own hash."""
        source = person.source
        if (source, name) not in self._sampled:
            stored = next(t for t in self._tables if (t.source, t.name) == (source, name))
            largest = max(
                sum(pq.read_metadata(f).num_rows for f in t.files) for t in self._tables if t.source == source
            )
            step = -(-largest // self._records)
            if step > 1:
                said = person.tables.get(name)
                key = said.blocks[0].record.key[0] if said and said.blocks else SOURCE_ROW_HASH
                files: list[Path] = []
                for n, file in enumerate(stored.files):
                    rows = pq.read_table(file)
                    by = next((c for c in rows.column_names if c.lower() == key.lower()), SOURCE_ROW_HASH)
                    kept = rows.filter(pa.array([_picked(v, step) for v in rows[by].to_pylist()], pa.bool_()))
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


def _picked(value: object, step: int) -> bool:
    """One value in `step`, the same however a table types a number."""
    if isinstance(value, float | Decimal) and value == int(value):
        value = int(value)
    digest = hashlib.sha256(f"{_SEED}:{value}".encode()).digest()
    return int.from_bytes(digest[:8]) % step == 0


def verdicts(found: Iterable[Verdict]) -> dict[Verdict, int]:
    out = dict.fromkeys(Verdict, 0)
    for one in found:
        out[one] += 1
    return out
