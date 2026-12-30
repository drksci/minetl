"""`map_table`: a stored table and its mapping as `statement` rows (design sections 4 and 7).

`select_of` says what each row of a mapping states. Here the codes are joined, `applies` decides among several `is`,
a unit is converted, a geometry is brought to longitude and latitude, and every value is checked by its type and by
what its property states. A value that fails is kept as stated, marked `is_invalid`, with why in `evidence`: nothing is
dropped and nothing is mended (D176).

Units: a short table of factors, by UCUM code. A number in a unit that is not in it is kept as served, with a gap
said in its evidence, as is one for which the mapping gives no unit.
"""

# (shapely, pyproj and pyarrow ship partial types)
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import shapely
import yaml
from pyproj import CRS, Transformer

from minetl.contracts.metadata import META_CRS, META_FETCHED
from minetl.contracts.records import Erratum
from minetl.contracts.statement import STATEMENT_SCHEMA, Evidence, Gap, Invalid
from minetl.contracts.types import MappingOrigin, Origin
from minetl.core.measure import LENGTH_TO_M
from minetl.sources.catalogue import BBox, country_bbox
from minetl.unify.choose import rules
from minetl.unify.held import holds, is_flag, is_whole, timestamp
from minetl.unify.mapping import (
    FIXED_TERM,
    Block,
    CodeRow,
    MappingError,
    SourceMapping,
    TableMapping,
    check_columns,
    query_reads,
)
from minetl.unify.model import Ontology, named
from minetl.unify.names import ValueType
from minetl.unify.readers import READERS, Finding
from minetl.unify.select import identified, open_table, quoted, select_of, shape, time_limited

PRESENCE = ("working_presence", "working_count")  # never stated of a word that has no term
RAW = "_raw"  # ends the property under which a word with no term is kept
FLAGS = ("true", "false")
WGS84 = "EPSG:4326"
ONE = "1"  # the unit of a count
BOXES = "unify/countries.yaml"  # a country's box that only the layer reads: code -> box
# the most that a share can be, by the unit that says it: more is more than the whole
SHARE_MAXIMA = {"%": 100.0, "[ppth]": 1e3, "[ppm]": 1e6, "g/t": 1e6, "[ppb]": 1e9}
CRS_COLUMN = "crs"  # where a connector writes each row's own (`connectors/rasters.py`)
# the units that a number is converted between: for each dimension, a UCUM code -> how many of its first
_FACTORS: tuple[dict[str, float], ...] = (
    {"m": 1.0, "km": 1e3, "[ft_i]": 0.3048},
    {"m2": 1.0, "km2": 1e6, "har": 1e4},
    {"t": 1.0, "kg": 1e-3, "g": 1e-6},
)
_LENGTH_CODES = {"M": "m", "KM": "km", "FT": "[ft_i]"}  # `core.measure`'s word for a length -> its UCUM code


class _Role:
    """What a column's code rows are joined to."""

    VALUE = "value"
    OF = "of"
    UNIT = "unit"
    NAMES = "names"


def _text(value: object) -> str:
    return "NULL" if value is None else quoted(str(value), "'")


def map_table(
    files: Sequence[Path],
    *,
    catalog: Path,
    mapping: SourceMapping,
    table: str,
    ontology: Ontology,
    licence: str,
    errata: Sequence[Erratum] = (),
    config: Mapping[str, str | int] | None = None,
    seconds: float | None = None,
) -> pa.Table:
    """The statements of one stored table, as `STATEMENT_SCHEMA`, ordered by record, property and id.

    `files` are the table's stored Parquet parts, in order; their metadata says when it was fetched and in which CRS its
    geometry is. `catalog` holds the countries' boxes. `config` is DuckDB's (memory limit, spill folder), and after
    `seconds` its queries are interrupted. `errata` are
    taken and none is applied yet (task 3.2). Raises `MappingError` where the mapping does not fit the table or the
    vocabulary, or two statements have one id."""
    del errata
    said = mapping.tables[table]
    if not said.blocks:
        return STATEMENT_SCHEMA.empty_table()
    metas = [pq.read_schema(f).metadata or {} for f in files]
    fetched = max(datetime.fromisoformat(m[META_FETCHED.encode()].decode()) for m in metas)
    crs = {m.get(META_CRS.encode(), b"").decode() for m in metas}
    if len(crs) > 1:
        raise MappingError(f"{table}: a table has one CRS, and its parts are in several: {sorted(crs)}")
    box = box_of(catalog, said)
    with open_table(files, config) as con, time_limited(con, seconds):
        check_columns(con, said, mapping.queries, files)
        _one_crs(con, table)
        _properties(con, ontology)
        reads = _said(con, mapping, said, ontology)
        _codes(con, mapping, said, ontology)
        _coded(con, mapping.source)
        _read(con, mapping.source, said, ontology)
        _applied(con, ontology)
        _units(con)
        _placed(con, crs.pop(), box)
        _checked(con, fetched.date())
        selects = [
            identified(f"SELECT * FROM _checked WHERE block = {n}", None, _block_name(mapping.source, table, block))
            for n, block in enumerate(said.blocks)
        ]
        con.execute(f"CREATE TEMP TABLE _identified AS {' UNION ALL BY NAME '.join(f'({s})' for s in selects)}")
        _drop(con, "_checked")
        ids, distinct = con.execute("SELECT count(*), count(DISTINCT statement_id) FROM _identified").fetchall()[0]
        if ids != distinct:
            raise MappingError(f"{table}: {ids - distinct} statements have the id of another")
        con.register("_reads", reads)
        con.register("_rules", rules(ontology))
        given = [{"col": column, "origin": origin} for (of, column), origin in mapping.origins.items() if of == table]
        con.register("_origin", pa.Table.from_pylist(given, pa.schema([("col", pa.string()), ("origin", pa.string())])))
        out = con.sql(
            _out(mapping.source, table, licence, fetched.isoformat()),
        ).to_arrow_table()
    return out.cast(STATEMENT_SCHEMA)


def box_of(catalog: Path, table: TableMapping) -> BBox | None:
    """The box of a table's country for the layer: its own, else the catalogue's; none where the table says no country.
    The frozen pipeline admits sources by the catalogue's (`sources/extract.py`), so a box that only the layer needs is
    not added there."""
    if not table.country:
        return None
    country = table.country.split("-")[0].upper()
    own = yaml.safe_load((catalog / BOXES).read_text()) if (catalog / BOXES).is_file() else {}
    return tuple(own[country]) if country in own else country_bbox(catalog, country)


def _one_crs(con: duckdb.DuckDBPyConnection, table: str) -> None:
    """A table has one CRS: nothing is brought to degrees by a CRS that differs from row to row."""
    if CRS_COLUMN not in {name for name, *_ in con.execute("DESCRIBE T").fetchall()}:
        return
    found = con.execute(f"SELECT DISTINCT {CRS_COLUMN} FROM T WHERE {CRS_COLUMN} IS NOT NULL").fetchall()
    if len(found) > 1:
        several = sorted(str(crs) for (crs,) in found)
        raise MappingError(f"{table}: a table has one CRS, and its rows are in several: {several}")


def _drop(con: duckdb.DuckDBPyConnection, *tables: str) -> None:
    """A step's input, once its result is made: the memory of a table is its statements once, not once a step."""
    for table in tables:
        con.execute(f"DROP TABLE {table}")


_PROPERTY_COLUMNS = pa.schema(
    [
        ("kind", pa.string()),
        ("property", pa.string()),
        ("ptype", pa.string()),
        ("list", pa.string()),
        ("of_list", pa.string()),
        ("unit", pa.string()),
        ("minimum", pa.float64()),
        ("maximum", pa.float64()),
        ("pattern", pa.string()),
        ("past", pa.bool_()),
    ]
)


def _block_name(source: str, table: str, block: Block) -> str:
    """What a block is, for the ids of its statements: its query and its record, never its place among the others."""
    record = block.record
    return json.dumps([source, table, block.query, record.kind, record.key_space, record.key])


def _properties(con: duckdb.DuckDBPyConnection, ontology: Ontology) -> None:
    """What each property says of its values, as `_property`; and the terms of every list, as `_term`."""
    rows = []
    for kind, holder in ontology.classes.items():
        for name, said in holder.attributes.items():
            range_ = said.range or ontology.default_range
            rows.append(
                {
                    "kind": kind,
                    "property": name,
                    "ptype": ValueType.TIME if ontology.is_year(said) else ontology.value_type(said),
                    "list": range_ if range_ in ontology.enums else None,
                    "of_list": said.annotations.of,
                    "unit": said.unit.ucum_code if said.unit else None,
                    "minimum": said.minimum_value,
                    "maximum": said.maximum_value,
                    "pattern": said.pattern,
                    "past": said.annotations.past,
                }
            )
    con.register("_property", pa.Table.from_pylist(rows, _PROPERTY_COLUMNS))
    terms = [
        {"list": name, "term": code} for name, listed in ontology.enums.items() for code in listed.permissible_values
    ]
    con.register("_term", pa.Table.from_pylist(terms, pa.schema([("list", pa.string()), ("term", pa.string())])))


def _said(con: duckdb.DuckDBPyConnection, mapping: SourceMapping, table: TableMapping, ontology: Ontology) -> pa.Table:
    """What every block's rows state, as `_said`; the stored columns that each column of a block is read from."""
    reads: list[dict[str, Any]] = []
    selects: list[str] = []
    for n, block in enumerate(table.blocks):
        kind = block.record.kind
        if kind not in ontology.classes:
            raise MappingError(f"no kind `{kind}` in the vocabulary")
        properties = ontology.classes[kind].attributes
        rows = block.columns.values()
        if unknown := ({p for r in rows for p in r.is_} | set(block.constant)) - properties.keys():
            raise MappingError(f"{kind}: no property {sorted(unknown)}")
        for row in rows:
            if row.of and FIXED_TERM.fullmatch(row.of):
                listed, term = row.of.split(".", 1)
                if listed not in ontology.enums or term not in ontology.enums[listed].permissible_values:
                    raise MappingError(f"`{row.of}` is no term of a list")
        ranges = {name: p.range or ontology.default_range for name, p in properties.items()}
        relation = shape(con, block, mapping.queries)
        of_query: list[str] = []
        if block.query:
            keys = {k.lower() for k in block.record.key}
            of_query = sorted(query_reads(con, mapping.queries[block.query]) - keys - {"_row", "_ord"})
        for name, row in block.columns.items():
            beside = [c for c, r in block.columns.items() if r.with_ == name or r.names == name]
            of = [row.of] if row.of in block.columns else []
            columns = of_query or [name, *beside, *of]
            reads.append({"block": n, "col": name, "columns": columns})
        sql = select_of(con, block, relation, ranges)
        con.execute(f"CREATE TEMP TABLE _block_{n} AS {sql}")
        selects.append(
            f"SELECT {n} AS block, {_text(kind)} AS kind, {_text(block.record.key_space)} AS key_space, *"
            f" FROM _block_{n}"
        )
    con.execute(f"CREATE TEMP TABLE _said AS {' UNION ALL BY NAME '.join(selects)}")
    _drop(con, *(f"_block_{n}" for n in range(len(table.blocks))))
    schema = pa.schema([("block", pa.int32()), ("col", pa.string()), ("columns", pa.list_(pa.string()))])
    return pa.Table.from_pylist(reads, schema)


def _codes(con: duckdb.DuckDBPyConnection, mapping: SourceMapping, table: TableMapping, ontology: Ontology) -> None:
    """The code rows of every column, as `_code`, each said of the column it is joined to; and the columns that only an
    `of` names, as `_of_only`."""
    lists = {
        name: {code.lower(): code for code in listed.permissible_values} for name, listed in ontology.enums.items()
    }
    out: list[dict[str, Any]] = []
    only: list[dict[str, Any]] = []
    for n, block in enumerate(table.blocks):
        ofs = {r.of for r in block.columns.values() if r.of in block.columns}
        for col, row in block.columns.items():
            rows: list[CodeRow] = [c for stem in row.codes for c in mapping.codes[stem]]
            if col in ofs and not row.is_:
                only.append({"block": n, "col": col})
            if not rows:
                continue
            if row.names:
                roles = [_Role.NAMES]
            elif row.by:
                roles = [_Role.VALUE] + ([_Role.OF] if col in ofs else [])
            else:  # the words of a unit, in a column of their own or written after the number
                roles = [_Role.UNIT]
            _fits(ontology, block.record.kind, col, row.is_, rows)
            if row.names:
                named_ = {c.term for c in rows if c.term is not None}
                if unknown := named_ - ontology.classes[block.record.kind].attributes.keys():
                    raise MappingError(f"{col}: its codes name no property of {block.record.kind}: {sorted(unknown)}")
            # two values that differ by case alone are matched exactly; every other without regard to it
            lowered: dict[str, set[str]] = {}
            for c in rows:
                lowered.setdefault(c.value.lower(), set()).add(c.value)
            seen: dict[tuple[str, str | None], str | None] = {}
            for c in rows:
                exact = len(lowered[c.value.lower()]) > 1
                once = (c.value if exact else c.value.lower(), c.vocabulary)
                term = c.term
                if term is not None and c.vocabulary in lists:
                    term = lists[c.vocabulary].get(term.lower(), term)
                if once in seen:
                    if seen[once] != term:
                        raise MappingError(f"{col}: `{c.value}` has two terms in the list {c.vocabulary}")
                    continue
                seen[once] = term
                for role in roles:
                    out.append(
                        {
                            "block": n,
                            "col": col,
                            "role": role,
                            "value": c.value,
                            "term": term,
                            "vocabulary": c.vocabulary,
                            "confidence": c.confidence,
                            "exact": exact,
                            "origin": c.origin,
                        }
                    )
    schema = pa.schema(
        [
            ("block", pa.int32()),
            ("col", pa.string()),
            ("role", pa.string()),
            ("value", pa.string()),
            ("term", pa.string()),
            ("vocabulary", pa.string()),
            ("confidence", pa.float64()),
            ("exact", pa.bool_()),
            ("origin", pa.string()),
        ]
    )
    con.register("_code", pa.Table.from_pylist(out, schema))
    con.register("_of_only", pa.Table.from_pylist(only, pa.schema([("block", pa.int32()), ("col", pa.string())])))


def _fits(ontology: Ontology, kind: str, col: str, properties: Sequence[str], rows: Sequence[CodeRow]) -> None:
    """A column whose property has a list of terms names code rows of that list."""
    listed = {ontology.classes[kind].attributes[p].range for p in properties} & ontology.enums.keys()
    found = {c.vocabulary for c in rows if c.term is not None}
    if listed and found and not listed & found:
        raise MappingError(
            f"{col}: its codes are of {sorted(map(str, found))}, and it takes {sorted(map(str, listed))}"
        )


def _match(code: str, word: str) -> str:
    return f"CASE WHEN {code}.exact THEN {code}.value = {word} ELSE lower({code}.value) = lower({word}) END"


def _join(alias: str, role: str, col: str, word: str, more: str = "TRUE") -> str:
    return (
        f" LEFT JOIN _code {alias} ON {alias}.block = s.block AND {alias}.col = {col}"
        f" AND {alias}.role = {_text(role)} AND {_match(alias, word)} AND {more}"
    )


def _coded(con: duckdb.DuckDBPyConnection, source: str) -> None:
    """`_said` with its codes joined, as `_coded`: the property that a column names, the term of a value and of an
    `of`. A word with no code row is the source's own term; a word judged to name nothing is kept as text."""
    own = _text(f"{source}:")
    term, text, flag = _text(ValueType.TERM), _text(ValueType.TEXT), _text(ValueType.FLAG)
    presence = ", ".join(map(_text, PRESENCE))
    flags = ", ".join(map(_text, FLAGS))
    named_sql = (
        "SELECT s.* REPLACE ("
        f"CASE WHEN s.names_col IS NULL THEN s.property ELSE coalesce(n.term, s.names_col || {_text(RAW)}) END"
        " AS property), n.confidence AS names_sure, n.origin AS names_origin,"
        " s.names_col IS NOT NULL AND n.term IS NULL AS is_unnamed"
        " FROM _said s" + _join("n", _Role.NAMES, "s.names_col", "s.named")
    )
    con.execute(f"CREATE TEMP TABLE _named AS {named_sql}")
    _drop(con, "_said")
    joined = (
        " FROM _named s LEFT JOIN _property p ON p.kind = s.kind AND p.property = s.property"
        + _join("v", _Role.VALUE, "s.col", "s.word", "(v.term IS NULL OR p.list IS NULL OR v.vocabulary = p.list)")
        + _join(
            "o", _Role.OF, "s.of_col", "s.of_word", "(o.term IS NULL OR p.of_list IS NULL OR o.vocabulary = p.of_list)"
        )
    )
    judged = "v.value IS NOT NULL AND v.term IS NULL"
    is_text = f"s.vtype = {text} AND s.col IS NOT NULL AND NOT s.is_unnamed"
    becomes = (
        f"CASE WHEN {judged} OR s.is_unnamed THEN {text}"
        f" WHEN {is_text} AND (p.ptype = {term} OR p.ptype = {flag} AND lower(s.said) IN ({flags})) THEN {term}"
        " ELSE s.vtype END"
    )
    chosen = (
        f"CASE WHEN {judged} OR s.is_unnamed THEN NULL WHEN v.term IS NOT NULL THEN v.term"
        f" WHEN p.ptype = {flag} AND lower(s.word) IN ({flags}) THEN lower(s.word)"
        f" WHEN s.col IS NOT NULL AND (s.vtype = {term} OR {is_text} AND p.ptype = {term}) THEN {own} || s.word"
        " ELSE s.term END"
    )
    of = f'CASE WHEN s.of_col IS NULL THEN s."of" WHEN o.value IS NULL THEN {own} || s.of_word ELSE o.term END'
    held = f"CASE WHEN {judged} OR s.is_unnamed THEN s.said WHEN {becomes} = {text} THEN coalesce(s.text, s.said) END"
    main = (
        "SELECT s.* EXCLUDE (is_unnamed, names_origin) REPLACE ("
        f"CASE WHEN {judged} THEN s.property || {_text(RAW)} ELSE s.property END AS property,"
        f' {becomes} AS vtype, {chosen} AS term, {held} AS text, {of} AS "of"),'
        " least(coalesce(v.confidence, 1), coalesce(o.confidence, 1), coalesce(s.names_sure, 1)) AS sure,"
        " coalesce(v.origin, o.origin, s.names_origin) AS code_origin"
        + joined
        + f" WHERE NOT (s.of_col IS NOT NULL AND coalesce(s.property IN ({presence}), FALSE) AND o.term IS NULL)"
    )
    # the word of an `of` that has no term, where nothing else keeps it
    only = "EXISTS (SELECT 1 FROM _of_only y WHERE y.block = s.block AND y.col = s.of_col)"
    kept = (
        "SELECT DISTINCT o.origin AS code_origin, s.block, s.kind, s.key_space, s.key, s._row, s.item, s.of_col AS col,"
        f" p.of_list || {_text(RAW)} AS property,"
        f" CASE WHEN o.value IS NULL THEN {term} ELSE {text} END AS vtype,"
        f" CASE WHEN o.value IS NULL THEN {own} || s.of_word END AS term,"
        " CASE WHEN o.value IS NOT NULL THEN s.of_word END AS text,"
        " s.of_word AS said, s.of_word AS word, 1.0 AS sure"
        + joined
        + " WHERE s.of_col IS NOT NULL AND p.of_list IS NOT NULL AND o.term IS NULL"
        f" AND (s.property IN ({presence}) OR o.value IS NOT NULL AND {only})"
    )
    con.execute(f"CREATE TEMP TABLE _coded AS ({main}) UNION ALL BY NAME ({kept})")
    _drop(con, "_named")


_FOUND = pa.schema(
    [
        ("block", pa.int32()),
        ("col", pa.string()),
        ("whole", pa.string()),
        ("publisher_kind", pa.string()),
        ("place", pa.int64()),
        ("reader", pa.string()),
        ("quote", pa.string()),
        ("property", pa.string()),
        ("vtype", pa.string()),
        ("number", pa.float64()),
        ("unit", pa.string()),
        ("value_text", pa.string()),
        ("term", pa.string()),
        ("ref_kind", pa.string()),
        ("ref_space", pa.string()),
        ("ref_key", pa.string()),
        ("of", pa.string()),
        ("qualifier", pa.string()),
        ("confidence", pa.float64()),
    ]
)


def _read(con: duckdb.DuckDBPyConnection, source: str, table: TableMapping, ontology: Ontology) -> None:
    """What the readers of the table's columns find in their texts, added to `_coded` as statements to be converted
    and checked as any other. A property that the record's kind does not have is said of the record's site."""
    con.execute("ALTER TABLE _coded ADD COLUMN reader VARCHAR")
    con.execute("ALTER TABLE _coded ADD COLUMN quote VARCHAR")
    found: list[dict[str, Any]] = []
    elsewhere: set[tuple[int, str]] = set()  # the block and property that the record's kind lacks
    for n, block in enumerate(table.blocks):
        for col, row in block.columns.items():
            if not (readers := [(name, READERS[name]) for name in row.readers]):
                continue
            texts = con.execute(
                'SELECT DISTINCT text, of_word FROM _coded WHERE block = ? AND col = ? AND "text" IS NOT NULL'
                " AND property NOT LIKE ?",
                [n, col, f"%{RAW}"],
            ).fetchall()
            for whole, publisher_kind in texts:
                place = 0
                for name, reader in readers:
                    if publisher_kind is not None and reader.kinds is not None and publisher_kind not in reader.kinds:
                        continue
                    for finding in reader.read(whole, publisher_kind):
                        place += 1
                        if finding.property not in ontology.classes[block.record.kind].attributes:
                            elsewhere.add((n, finding.property))
                        found.append(
                            {
                                "block": n,
                                "col": col,
                                "whole": whole,
                                "publisher_kind": publisher_kind,
                                "place": place,
                                "reader": name,
                                "quote": finding.quote,
                                "property": finding.property,
                                "vtype": _found_type(finding),
                                "number": finding.number,
                                "unit": finding.unit,
                                "value_text": finding.text,
                                "term": finding.term,
                                "ref_kind": finding.ref_kind,
                                "ref_space": finding.ref_space and f"{source}.{finding.ref_space}",  # the source's own
                                "of": finding.of,
                                "ref_key": finding.ref_key,
                                "qualifier": finding.qualifier,
                                "confidence": finding.confidence,
                            }
                        )
    if not found:
        return
    con.register("_found", pa.Table.from_pylist(found, _FOUND))
    of_site = " OR ".join(f"f.block = {n} AND f.property = {_text(p)}" for n, p in sorted(elsewhere)) or "FALSE"
    con.execute(
        "CREATE TEMP TABLE _read AS SELECT c.block,"
        f" CASE WHEN {of_site} THEN a.ref_kind ELSE c.kind END AS kind,"
        f" CASE WHEN {of_site} THEN a.ref_space ELSE c.key_space END AS key_space,"
        f" CASE WHEN {of_site} THEN [a.ref_key] ELSE c.key END AS key,"
        " c._row, c.item, c.col, f.place, f.property, f.vtype, f.number, f.unit, f.value_text AS text, f.term,"
        ' f.ref_kind, f.ref_space, f.ref_key, f."of", f.qualifier, f.quote AS said, f.quote AS word, f.quote, f.reader,'
        " least(c.sure, f.confidence) AS sure, c.code_origin"
        " FROM _coded c JOIN _found f ON f.block = c.block AND f.col = c.col AND f.whole = c.text"
        " AND f.publisher_kind IS NOT DISTINCT FROM c.of_word"
        " LEFT JOIN (SELECT DISTINCT block, _row, item, ref_kind, ref_space, ref_key FROM _coded"
        " WHERE property = 'site' AND ref_key IS NOT NULL) a"
        " ON a.block = c.block AND a._row = c._row AND a.item IS NOT DISTINCT FROM c.item"
        f" WHERE c.reader IS NULL AND NOT ({of_site} AND a.ref_key IS NULL)"
    )
    con.execute("INSERT INTO _coded BY NAME SELECT * FROM _read")
    _drop(con, "_read")


def _found_type(finding: Finding) -> ValueType:
    if finding.number is not None:
        return ValueType.QUANTITY
    if finding.ref_key is not None:
        return ValueType.RELATION
    return ValueType.TERM if finding.term is not None else ValueType.TEXT


def _applied(con: duckdb.DuckDBPyConnection, ontology: Ontology) -> None:
    """Among several `is`, the first that applies to the record, else the last; and `is_outside` where the vocabulary
    says that the property of a statement does not apply to its record. Both are read off the record's own terms."""
    record = "kind, key_space, key"
    ours = "_kind, _key_space, _key"  # as the predicate sees them: a property may be named `kind` or `key`
    renamed = "kind AS _kind, key_space AS _key_space, key AS _key"
    truths: list[tuple[str, str, str]] = []  # kind, property, the table of whether it applies to each record
    for kind, holder in ontology.classes.items():
        for name, said in holder.attributes.items():
            if (predicate := said.annotations.applies) is None:
                continue
            columns = sorted(named(predicate)[0])
            terms = [
                f"(SELECT DISTINCT {renamed}, term AS {quoted(c)} FROM _coded WHERE kind = {_text(kind)}"
                f" AND property = {_text(c)} AND term IN (SELECT term FROM _term WHERE list ="
                f" {_text(holder.attributes[c].range)}))"
                for c in columns
            ]
            joins = " ".join(f"LEFT JOIN {t} AS t{i} USING ({ours})" for i, t in enumerate(terms))
            table = f"_applies_{len(truths)}"
            things = " UNION ".join(f"SELECT {ours} FROM {t}" for t in terms)
            con.execute(
                f"CREATE TEMP TABLE {table} AS SELECT _kind AS kind, _key_space AS key_space, _key AS key,"
                # TRY, as in `choose`: a predicate that fails on a publisher's word is not true of its record
                f" bool_or(TRY(({predicate}\n))) AS ok FROM ({things}) {joins} GROUP BY {ours}"
            )
            truths.append((kind, name, table))
    applies = {(kind, name): table for kind, name, table in truths}
    lists = con.execute("SELECT DISTINCT kind, candidates FROM _coded WHERE candidates IS NOT NULL").fetchall()
    for kind, candidates in lists:
        cases: list[str] = []
        joins = ""
        for i, name in enumerate(candidates):
            if (table := applies.get((kind, name))) is None:
                cases.append(f"ELSE {_text(name)}")
                break
            joins += f" LEFT JOIN {table} AS a{i} USING ({record})"
            cases.append(f"WHEN a{i}.ok THEN {_text(name)}")
        if not cases[-1].startswith("ELSE"):
            cases.append(f"ELSE {_text(candidates[-1])}")
        chosen = f"CASE {' '.join(cases)} END" if len(cases) > 1 else cases[0].removeprefix("ELSE ")
        mine = f"kind = {_text(kind)} AND candidates = [{', '.join(map(_text, candidates))}]"
        con.execute(
            f"CREATE OR REPLACE TEMP TABLE _coded AS (SELECT c.* REPLACE ({chosen} AS property) FROM"
            f" (SELECT * FROM _coded WHERE {mine}) AS c{joins}) UNION ALL BY NAME"
            f" (SELECT * FROM _coded WHERE ({mine}) IS NOT TRUE)"
        )
    outside = " OR ".join(
        f"c.kind = {_text(kind)} AND c.property = {_text(name)} AND EXISTS (SELECT 1 FROM {table} a WHERE NOT a.ok"
        " AND a.kind = c.kind AND a.key_space = c.key_space AND a.key = c.key)"
        for kind, name, table in truths
    )
    con.execute(f"CREATE TEMP TABLE _applied AS SELECT c.*, {outside or 'FALSE'} AS is_outside FROM _coded c")
    _drop(con, "_coded", *(table for _, _, table in truths))


def _factor(source: str, target: str) -> float | None:
    """How many of `target` one of `source` is; none where the table has no dimension with both."""
    return next((units[source] / units[target] for units in _FACTORS if source in units and target in units), None)


def can_convert(word: str, unit: str) -> bool:
    """Whether a number in the unit that a publisher writes as `word` can be one of `unit` (UCUM): true where `word`
    is not known."""
    known = {code for units in _FACTORS for code in units}
    code = word if word in known else _LENGTH_CODES.get(word.strip().upper())
    return code is None or code == unit or _factor(code, unit) is not None


def _units(con: duckdb.DuckDBPyConnection) -> None:
    """The unit of each quantity, converted to its property's, as `_converted`. A unit is what a code row says, the
    property's or the row's own, or a length that `core.measure` knows by its word."""
    words = {
        word: code
        for name, code in _LENGTH_CODES.items()
        for word, metres in LENGTH_TO_M.items()
        if word and metres == LENGTH_TO_M[name]
    } | {"KM2": "km2", "HA": "har", "KG": "kg"}
    con.register("_unit_word", pa.table({"word": list(words), "ucum": list(words.values())}))
    quantity, count = _text(ValueType.QUANTITY), _text(ValueType.COUNT)

    def known(word: str, code: str) -> str:
        return (
            f"CASE WHEN {word} IS NULL THEN NULL ELSE coalesce({code}.term, CASE WHEN {word} IN (s.unit, p.unit)"
            f" THEN {word} END, (SELECT ucum FROM _unit_word w WHERE w.word = upper({word}))) END"
        )

    unit_word, rest = known("s.unit_word", "u"), known("s.rest", "r")
    con.execute(
        "CREATE TEMP TABLE _sourced AS SELECT s.* REPLACE (least(s.sure, coalesce(u.confidence, 1),"
        " coalesce(r.confidence, 1)) AS sure,"
        " coalesce(s.code_origin, u.origin, r.origin) AS code_origin),"
        f" coalesce({unit_word}, {rest}, s.unit, CASE WHEN p.unit = {_text(ONE)} OR p.ptype = {count}"
        f" THEN {_text(ONE)} END) AS source_unit,"
        f" s.unit_word IS NOT NULL AND {unit_word} IS NULL OR s.number IS NOT NULL AND s.rest IS NOT NULL"
        f" AND {rest} IS NULL AS is_no_unit,"
        " p.unit AS target_unit"
        " FROM _applied s LEFT JOIN _property p ON p.kind = s.kind AND p.property = s.property"
        + _join("u", _Role.UNIT, "s.unit_col", "s.unit_word")
        + _join("r", _Role.UNIT, "s.unit_col", "s.rest")
    )
    _drop(con, "_applied")
    pairs = con.execute(
        "SELECT DISTINCT source_unit, target_unit FROM _sourced WHERE source_unit <> target_unit AND number IS NOT NULL"
    ).fetchall()
    factors = []
    for source, target in pairs:
        if (factor := _factor(source, target)) is not None:
            factors.append({"source_unit": source, "target_unit": target, "factor": factor})
    schema = pa.schema([("source_unit", pa.string()), ("target_unit", pa.string()), ("factor", pa.float64())])
    con.register("_factor", pa.Table.from_pylist(factors, schema))
    con.execute(
        "CREATE TEMP TABLE _converted AS SELECT s.*,"
        f" CASE WHEN s.vtype = {quantity} THEN coalesce(f.factor * s.number, s.number) + 0.0 END AS value,"
        f" CASE WHEN s.vtype = {quantity} THEN coalesce(CASE WHEN f.factor IS NOT NULL THEN s.target_unit END,"
        " s.source_unit, s.unit_word, s.rest) END AS written_unit,"
        " f.factor IS NOT NULL AS is_converted,"
        " s.source_unit <> s.target_unit AND f.factor IS NULL AS is_unconverted"
        " FROM _sourced s LEFT JOIN _factor f USING (source_unit, target_unit)"
    )
    _drop(con, "_sourced")


def _geometries(crs: str, box: BBox | None) -> Callable[[Any, Any, Any], tuple[pa.Array, pa.Array]]:
    """The function that gives each geometry as longitude and latitude, and what is wrong with it: from a
    stored WKB in `crs`, or from a latitude and a longitude."""
    project = None
    if crs and not CRS.from_user_input(crs).equals(CRS.from_user_input(WGS84), ignore_axis_order=True):
        project = Transformer.from_crs(crs, WGS84, always_xy=True).transform
    country = None if box is None else shapely.box(*box)

    def fault_of(shape_: Any) -> Invalid | None:
        bounds = shapely.bounds(shape_)
        if not np.isfinite(bounds).all():
            return Invalid.NOT_FINITE
        west, south, east, north = bounds
        if west < -180 or east > 180 or south < -90 or north > 90:
            return Invalid.OFF_THE_GLOBE
        if country is not None and not shapely.intersects(country, shape_):
            return Invalid.OUTSIDE_COUNTRY
        return None

    def place(wkb: Any, lat: Any, lon: Any) -> tuple[pa.Array, pa.Array]:
        stored = wkb.to_numpy(zero_copy_only=False)
        lats, lons = (np.asarray(v.to_numpy(zero_copy_only=False), dtype=float) for v in (lat, lon))
        out = np.array(stored, dtype=object)
        faults: list[Invalid | None] = [None] * len(stored)
        is_wkb = np.array([v is not None for v in stored], dtype=bool)
        points = np.asarray(shapely.points(np.where(is_wkb, 0.0, lons), np.where(is_wkb, 0.0, lats)))
        shapes = shapely.from_wkb(stored, on_invalid="ignore")
        readable = np.array([s is not None for s in shapes], dtype=bool)
        empty = readable & shapely.is_empty(shapes)
        usable = readable & ~empty
        if (to_degrees := project) is not None and usable.any():
            moved = shapely.transform(  # pyright: ignore[reportCallIssue, reportUnknownVariableType]
                shapes[usable],
                lambda xy: np.column_stack(to_degrees(xy[:, 0], xy[:, 1], *xy[:, 2:].T)),
                include_z=None,  # pyright: ignore[reportArgumentType]: keep a height where there is one
            )
            shapes = shapes.copy()
            shapes[usable] = moved
        for i in range(len(stored)):
            if not is_wkb[i]:
                if not (np.isfinite(lats[i]) and np.isfinite(lons[i])):
                    faults[i] = Invalid.NOT_FINITE
                else:
                    faults[i] = fault_of(points[i])
                out[i] = shapely.to_wkb(points[i], byte_order=1)
            elif not readable[i]:
                faults[i] = Invalid.NOT_A_GEOMETRY
            elif empty[i]:
                faults[i] = Invalid.EMPTY_GEOMETRY
            elif not crs:
                faults[i] = Invalid.NO_CRS
            else:
                faults[i] = fault_of(shapes[i])
                out[i] = shapely.to_wkb(shapes[i], byte_order=1)
        return pa.array(out, pa.binary()), pa.array(faults, pa.string())

    return place


def _placed(con: duckdb.DuckDBPyConnection, crs: str, box: BBox | None) -> None:
    """Each geometry in longitude and latitude, as `_placed`. Worked out here and not in a function of DuckDB: that
    would be called from several threads, and GEOS and PROJ crashed there."""
    con.execute("CREATE TEMP TABLE _numbered AS SELECT row_number() OVER () AS n, * FROM _converted")
    _drop(con, "_converted")
    found = con.sql(
        f"SELECT n, geometry, lat, lon FROM _numbered WHERE vtype = {_text(ValueType.GEOMETRY)}"
    ).to_arrow_table()
    wkb, fault = _geometries(crs, box)(found["geometry"], found["lat"], found["lon"])
    con.register("_places", pa.table({"n": found["n"], "wkb": wkb, "fault": fault}))
    con.execute(
        "CREATE TEMP TABLE _placed AS SELECT s.*, p.wkb AS placed_wkb, p.fault AS place_fault"
        " FROM _numbered s LEFT JOIN _places p USING (n)"
    )
    _drop(con, "_numbered")


def _checked(con: duckdb.DuckDBPyConnection, fetched: date) -> None:
    """Every value checked by its type and its property, as `_checked`, with the first fault of each; and `gap` where
    a number has no unit that its property's column takes, which is no fault of the value."""
    quantity, time, term = _text(ValueType.QUANTITY), _text(ValueType.TIME), _text(ValueType.TERM)
    geometry, text = _text(ValueType.GEOMETRY), _text(ValueType.TEXT)
    count, flag = _text(ValueType.COUNT), _text(ValueType.FLAG)

    def year(x: str) -> str:
        return f"year({timestamp(x)})"

    def listed(column: str, of: str) -> str:
        return (
            f"s.{column} IS NOT NULL AND p.{of} IS NOT NULL AND instr(s.{column}, ':') = 0"
            f" AND NOT EXISTS (SELECT 1 FROM _term t WHERE t.list = p.{of} AND t.term = s.{column})"
        )

    gap = (
        f"CASE WHEN s.vtype = {quantity} AND p.ptype IN ({quantity}, {count}) AND s.value IS NOT NULL"
        f" AND NOT s.is_no_unit THEN CASE WHEN s.source_unit IS NULL THEN {_text(Gap.NO_UNIT)}"
        f" WHEN s.is_unconverted THEN {_text(Gap.UNIT_NOT_CONVERTED)} END END"
    )
    # a day of grace: the publisher's day may be ahead of ours
    latest = f"DATE {_text((fetched + timedelta(days=1)).isoformat())}"

    def bounded(op: str, limit: str) -> str:
        return (
            f"s.vtype = {quantity} AND ({gap}) IS NULL AND s.value {op} p.{limit}"
            f" OR s.vtype = {time} AND ({year('s.starts')} {op} p.{limit} OR {year('s.ends')} {op} p.{limit})"
        )

    share = " ".join(f"WHEN {_text(unit)} THEN {most}" for unit, most in SHARE_MAXIMA.items())
    faults: list[tuple[str, Invalid | str]] = [
        ("s.place_fault IS NOT NULL", "s.place_fault"),
        (f"s.vtype <> {geometry} AND p.ptype = {geometry}", Invalid.NOT_A_GEOMETRY),
        ("s.accuracy_m < 0", Invalid.NEGATIVE_ACCURACY),
        ("NOT isfinite(s.accuracy_m)", Invalid.NOT_FINITE),
        (
            f"s.vtype = {quantity} AND (s.value IS NOT NULL AND NOT isfinite(s.value)"
            " OR s.value IS NULL AND lower(s.word) IN ('nan', 'inf', '-inf', '+inf', 'infinity', '-infinity'))",
            Invalid.NOT_FINITE,
        ),
        (f"s.vtype = {quantity} AND s.value IS NULL", Invalid.NOT_A_NUMBER),
        (f"s.vtype = {quantity} AND s.is_no_unit", Invalid.NOT_A_UNIT),
        (f"s.vtype = {quantity} AND p.ptype = {count} AND NOT ({is_whole('s.value')})", Invalid.NOT_A_WHOLE_NUMBER),
        (
            f"s.vtype = {time} AND (s.starts IS NOT NULL AND {timestamp('s.starts')} IS NULL"
            f" OR s.ends IS NOT NULL AND {timestamp('s.ends')} IS NULL)",
            Invalid.NOT_A_DATE,
        ),
        (
            f"s.vtype = {time} AND left(s.starts, least(length(s.starts), length(s.ends)))"
            " > left(s.ends, least(length(s.starts), length(s.ends)))",
            Invalid.ENDS_BEFORE_IT_STARTS,
        ),
        (
            f"p.past AND (s.vtype = {time}"
            f" AND greatest({timestamp('s.starts')}, {timestamp('s.ends')})::DATE > {latest}"
            f" OR s.vtype = {quantity} AND s.value > {fetched.year})",
            Invalid.AFTER_THE_FETCH,
        ),
        (f"s.vtype = {term} AND p.ptype = {flag} AND NOT {is_flag('s.term')}", Invalid.NOT_A_FLAG),
        (f"s.vtype = {text} AND p.ptype = {flag}", Invalid.NOT_A_FLAG),
        (f"s.vtype = {term} AND {listed('term', 'list')}", Invalid.NOT_A_TERM),
        (listed('"of"', "of_list"), Invalid.NOT_A_TERM),
        (bounded("<", "minimum"), Invalid.BELOW_MINIMUM),
        (bounded(">", "maximum"), Invalid.ABOVE_MAXIMUM),
        (
            f"s.vtype = {quantity} AND s.value > CASE s.written_unit {share} END",
            Invalid.ABOVE_MAXIMUM,
        ),
        (f"s.vtype = {text} AND NOT regexp_matches(s.text, p.pattern)", Invalid.NOT_THE_PATTERN),
    ]
    cases = " ".join(f"WHEN {when} THEN {_text(why) if isinstance(why, Invalid) else why}" for when, why in faults)
    con.execute(
        f"CREATE TEMP TABLE _checked AS SELECT s.*, CASE {cases} END AS fault, {gap} AS gap"
        " FROM _placed s LEFT JOIN _property p ON p.kind = s.kind AND p.property = s.property"
    )
    _drop(con, "_placed")


def _out(source: str, table: str, licence: str, fetched: str) -> str:
    """The columns of `STATEMENT_SCHEMA` from `_identified`."""
    quantity, time, term = _text(ValueType.QUANTITY), _text(ValueType.TIME), _text(ValueType.TERM)
    geometry, text, relation = _text(ValueType.GEOMETRY), _text(ValueType.TEXT), _text(ValueType.RELATION)
    evidence = {
        Evidence.TABLE: _text(table),
        Evidence.KEY: "s.key",
        Evidence.COLUMNS: "r.columns",
        Evidence.INVALID: "s.fault",
        Evidence.GAP: "s.gap",
        Evidence.AS_SERVED: f"CASE WHEN s.vtype = {quantity} AND s.is_converted THEN s.number END",
        Evidence.UNIT_AS_SERVED: f"CASE WHEN s.vtype = {quantity} AND s.is_converted THEN s.source_unit END",
        Evidence.APPLIES: "CASE WHEN s.is_outside THEN FALSE END",
        Evidence.POINT_IS: "s.point_is",
        Evidence.NOTE: "s.note",
        Evidence.ZONE: "s.zone",
        Evidence.LABEL: "s.label",
        Evidence.READER: "s.reader",
        Evidence.QUOTE: "s.quote",
    }
    pairs = ", ".join(f"{_text(key)}, {value}" for key, value in evidence.items())
    # a key with no value is left out
    evidence_sql = f"CAST(json_merge_patch('{{}}', json_object({pairs})) AS VARCHAR)"
    given = {
        "id": "s.statement_id",
        "record_id": "s.record_id",
        "kind": "s.kind",
        "property": "s.property",
        "of": 's."of"',
        "text": f"CASE WHEN s.vtype = {text} THEN s.text END",
        "number": f"CASE WHEN s.vtype = {quantity} THEN s.value END",
        "unit": "s.written_unit",
        "qualifier": "s.qualifier",
        "term": f"CASE WHEN s.vtype = {term} THEN s.term END",
        "geometry_wkb": f"CASE WHEN s.vtype = {geometry} THEN s.placed_wkb END",
        "ref_id": f"CASE WHEN s.vtype = {relation} THEN minetl_record_id(s.ref_kind, s.ref_space, [s.ref_key]) END",
        "starts": f"CASE WHEN s.vtype IN ({time}, {quantity}) THEN s.starts END",
        "ends": f"CASE WHEN s.vtype IN ({time}, {quantity}) THEN s.ends END",
        "said": "s.said",
        "origin": f"CASE WHEN s.reader IS NULL THEN {_text(Origin.SOURCE)} ELSE {_text(Origin.DERIVED)} END",
        "mapping_origin": f"coalesce(s.code_origin, g.origin, {_text(MappingOrigin.CURATED)})",
        "confidence": "s.sure",
        "mapping_id": f"{_text(f'{source}:{table}')} || coalesce('.' || s.col, '')",
        "row": "s._row",
        "evidence": evidence_sql,
        "erratum_id": "CAST(NULL AS VARCHAR)",
        "accuracy_m": "s.accuracy_m + 0.0",
        "is_invalid": "s.fault IS NOT NULL",
        "source": _text(source),
        "licence": _text(licence),
        "as_at": _text(fetched),
    }
    columns = ", ".join(f"{given[name]} AS {quoted(name)}" for name in STATEMENT_SCHEMA.names)
    made = (
        f"SELECT {columns}, s.gap AS _gap FROM _identified s LEFT JOIN _reads r ON r.block = s.block AND r.col = s.col"
        " LEFT JOIN _origin g ON g.col = coalesce(s.col, '')"
    )
    # last, over the row as it is written: what has no other fault and no gap, and its column cannot hold
    unheld = f"NOT s.is_invalid AND s._gap IS NULL AND NOT {holds('r')}"
    marked = _text(json.dumps({Evidence.INVALID: Invalid.NOT_OF_THE_TYPE}))
    return (
        "SELECT s.* EXCLUDE (_gap) REPLACE ("
        f"CASE WHEN {unheld} THEN CAST(json_merge_patch(s.evidence, {marked}) AS VARCHAR) ELSE s.evidence END"
        f" AS evidence, s.is_invalid OR coalesce({unheld}, FALSE) AS is_invalid)"
        f" FROM ({made}) s LEFT JOIN _rules r ON r.kind = s.kind AND r.property = s.property"
        ' ORDER BY s.record_id, s."property", s.id'
    )
