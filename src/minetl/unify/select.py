"""The query of one block: from a stored table, one row for each value that a row of the mapping states, with what the
writer always does (design section 4). Codes, units, `applies` and errata are `map_table`'s."""

from __future__ import annotations

import threading
from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from minetl.contracts.columns import SOURCE_ROW_HASH
from minetl.contracts.keys import record_id
from minetl.unify.mapping import (
    FIXED_TERM,
    ITEM,
    ORD,
    ROW,
    VIEW,
    Block,
    ColumnRow,
    MappingError,
    Record,
    check_query,
)
from minetl.unify.model import NUMBERS, TIMES, YEAR_TYPE
from minetl.unify.names import ColumnPart, ValueType

RESULT = "Q"  # what a block's query gave
_CONSTANT = "_constant"  # the column that a constant of a block is read as
TEXTS = frozenset({"string", "name", "boolean"})
_TEXT = (
    f"{ROW} col property names_col named of of_col of_word vtype said word text term unit unit_word unit_col rest"
    " qualifier zone point_is ref_kind ref_space ref_key starts ends label note"
)
FIELDS = {  # what every select gives, so that `map_table` can name any of them
    **dict.fromkeys(_TEXT.split(), "VARCHAR"),
    **dict.fromkeys(("key", "candidates"), "VARCHAR[]"),
    **dict.fromkeys((ITEM, "place"), "BIGINT"),
    **dict.fromkeys(("number", "lat", "lon", "accuracy_m"), "DOUBLE"),
    "geometry": "BLOB",
}
_NUMBER = r"^[+-]?((\d{1,3}(,\d{3})+|\d+)(\.\d+)?|\.\d+)([eE][+-]?\d+)?"  # a comma parts thousands
_ISO = r"^(\d{4}-\d{2}-\d{2})[ T]\d{2}:\d{2}.*$"  # a timestamp, of which the date is kept


def quoted(text: str, mark: str = '"') -> str:
    """A name, or with `'` a value, as SQL. Nothing of a mapping or a publisher enters SQL another way."""
    return mark + text.replace(mark, mark * 2) + mark


def _value(value: object) -> str:
    return quoted(str(value), "'")


def open_table(files: Sequence[Path], config: Mapping[str, str | int] | None = None) -> duckdb.DuckDBPyConnection:
    """A connection that sees a stored table as the view `T`, with `_row` (the row's hash) and `_ord` (its number in
    the order of the files), and that can read no other file."""
    con = duckdb.connect(config=dict(config or {}))
    con.execute("SET TimeZone = 'UTC'")
    con.execute("SET enable_geoparquet_conversion = false")  # a geometry is the WKB that is stored
    selects: list[str] = []
    before = 0
    for file in files:
        selects.append(
            f"SELECT * EXCLUDE (file_row_number, {SOURCE_ROW_HASH}), {SOURCE_ROW_HASH} AS {ROW},"
            f" file_row_number + {before} AS {ORD}"
            f" FROM read_parquet({_value(file)}, file_row_number = true, hive_partitioning = false)"
        )
        before += pq.read_metadata(file).num_rows
    con.execute(f"CREATE TEMP VIEW {VIEW} AS {' UNION ALL BY NAME '.join(selects)}")
    con.create_function("minetl_record_id", _record_id, ["VARCHAR", "VARCHAR", "VARCHAR[]"], "VARCHAR")
    con.execute(f"SET allowed_paths = [{', '.join(_value(f) for f in files)}]")
    con.execute("SET enable_external_access = false")
    con.execute("SET lock_configuration = true")
    return con


@contextmanager
def time_limited(con: duckdb.DuckDBPyConnection, seconds: float | None) -> Generator[None]:
    """Interrupts what `con` runs once `seconds` have passed, and whatever it runs after; none: no limit. DuckDB has no
    setting for it."""
    if seconds is None:
        yield
        return
    done = threading.Event()

    def watch() -> None:
        if not done.wait(seconds):
            while not done.wait(0.1):  # an interrupt between two queries is lost, so it is said again
                con.interrupt()

    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    try:
        yield
    finally:
        done.set()
        watcher.join()


def _record_id(kind: str, key_space: str, key: list[str]) -> str:
    return record_id(kind, key_space, *key)


def shape(con: duckdb.DuckDBPyConnection, block: Block, queries: Mapping[str, str]) -> str:
    """The relation a block's rows are of: `T`, or the result of its query."""
    if block.query is None:
        return VIEW
    sql = queries[block.query]
    check_query(sql)
    con.execute(f"CREATE OR REPLACE TEMP TABLE {RESULT} AS {sql}")
    return RESULT


def _trimmed(expr: str) -> str:
    return rf"nullif(regexp_replace(CAST({expr} AS VARCHAR), '^\s+|\s+$', '', 'g'), '')"


def cut(values: Sequence[str], pattern: str) -> list[list[str]] | None:
    """The pieces of each value of a list in one cell, as a column's `split` gives them: cut and trimmed, without the
    empty ones. None where the pattern is not one."""
    pieces = f"regexp_split_to_array({_trimmed('value')}, $1)"
    kept = f"list_filter(list_transform({pieces}, lambda x: {_trimmed('x')}), lambda x: x IS NOT NULL)"
    with duckdb.connect() as con:
        con.register("_values", pa.table({"value": pa.array(values, pa.string())}))
        try:
            found = con.execute(f"SELECT coalesce({kept}, []) FROM _values", [pattern]).fetchall()
        except duckdb.Error:
            return None
    return [list(row) for (row,) in found]


def _whole(expr: str) -> str:
    """A whole number served as a decimal is the whole number."""
    return rf"regexp_replace({expr}, '^(-?\d+)\.0+$', '\1')"


def _word(expr: str) -> str:
    """A value as a key: what a record, a code or a reference is matched by."""
    return _whole(_trimmed(expr))


def _said(name: str, columns: Mapping[str, str]) -> str:
    """The publisher's text. The `.0` of a decimal column is our cast's and not the publisher's."""
    text = _trimmed(f"s.{quoted(name)}")
    return _whole(text) if columns[name].startswith(("DOUBLE", "FLOAT", "DECIMAL")) else text


def _number(expr: str) -> str:
    """The number of a value that may be written with its unit ("999 metres")."""
    return f"try_cast(replace(regexp_extract({expr}, {_value(_NUMBER)}), ',', '') AS DOUBLE)"


def _date(expr: str) -> str:
    return rf"regexp_replace({expr}, {_value(_ISO)}, '\1')"


def _stated(value: str, nothing: Sequence[str | float]) -> list[str]:
    """The conditions under which `value` is one: not empty, and none of the values that mean no value."""
    words = [_value(v.strip().lower()) for v in nothing if isinstance(v, str)]
    numbers = [_value(v) for v in nothing if not isinstance(v, str)]
    out = [f"{value} IS NOT NULL"]
    if words:
        out.append(f"lower({value}) NOT IN ({', '.join(words)})")
    if numbers:
        listed = ", ".join(f"CAST({n} AS DOUBLE)" for n in numbers)
        out.append(f"coalesce(try_cast({value} AS DOUBLE) NOT IN ({listed}), TRUE)")
    return out


def _only(value: str, nothing: Sequence[str | float]) -> str:
    return f"CASE WHEN {' AND '.join(_stated(value, nothing))} THEN {value} END"


def _fields(given: Mapping[str, str]) -> str:
    return ", ".join(f"{expr} AS {quoted(name)}" for name, expr in given.items())


def _type_of(range_: str | None) -> ValueType:
    if range_ is None or range_ in TEXTS:
        return ValueType.TEXT
    if range_ == YEAR_TYPE or range_ in TIMES:
        return ValueType.TIME
    return ValueType.QUANTITY if range_ in NUMBERS else ValueType.TERM


def select_of(con: duckdb.DuckDBPyConnection, block: Block, relation: str, ranges: Mapping[str, str]) -> str:
    """One SELECT for each row of the block that states something, and one for each constant. `relation` is what
    `shape` gave for the block; `ranges` the vocabulary's range of each property of the record's kind.

    A fact is given once: identical stored rows, which have one hash, are one statement. That takes a `DISTINCT`, left
    out for a block with no query over a table with no two equal rows; elsewhere it is what the memory grows with."""
    columns = {str(r[0]): str(r[1]) for r in con.execute(f"DESCRIBE {quoted(relation)}").fetchall()}
    unequal = con.execute(f"SELECT count(*) = count(DISTINCT {ROW}) FROM {VIEW}").fetchall()[0][0]
    parts: dict[str, dict[ColumnPart, list[str]]] = {}
    for name, row in block.columns.items():
        if row.part and row.with_:
            parts.setdefault(row.with_, {}).setdefault(row.part, []).append(name)
    named = {row.names: name for name, row in block.columns.items() if row.names}
    keys = [_word(f"s.{quoted(k)}") for k in block.record.key]
    item = f"s.{ITEM}" if block.query and ITEM in columns else "NULL"
    head = {"key": f"[{', '.join(keys)}]", ROW: f"s.{ROW}", ITEM: item}
    keyed = f"(SELECT * FROM {quoted(relation)} AS s WHERE {' AND '.join(f'{k} IS NOT NULL' for k in keys)})"
    selects = [f"SELECT {', '.join(f'NULL::{t} AS {quoted(n)}' for n, t in FIELDS.items())} WHERE false"]
    for name, row in block.columns.items():
        if row.is_ or name in named:
            given, inner, where = _column(
                block, name, row, parts.get(name, {}), named.get(name), columns, ranges, keyed
            )
            selects.append(f"SELECT {_fields({**head, **given})} FROM {inner} AS s WHERE {' AND '.join(where)}")
    for prop, constant in block.constant.items():
        source = f"(SELECT *, {_value(constant)} AS {_CONSTANT} FROM {keyed} AS s)"
        row, known = ColumnRow.model_validate(prop), {**columns, _CONSTANT: "VARCHAR"}
        given, inner, where = _column(block, _CONSTANT, row, {}, None, known, ranges, source)
        if _type_of(ranges.get(prop)) is ValueType.TERM:  # our own term, not the publisher's word for one
            given |= {"vtype": _value(ValueType.TERM), "term": given.pop("text")}
        given |= {"col": "NULL"}
        selects.append(f"SELECT {_fields({**head, **given})} FROM {inner} AS s WHERE {' AND '.join(where)}")
    union = " UNION ALL BY NAME ".join(f"({s})" for s in selects)
    return f"SELECT {'' if block.query is None and unequal else 'DISTINCT '}* FROM ({union})"


def _column(
    block: Block,
    name: str,
    row: ColumnRow,
    parts: Mapping[ColumnPart, list[str]],
    namer: str | None,
    columns: Mapping[str, str],
    ranges: Mapping[str, str],
    source: str,
) -> tuple[dict[str, str], str, list[str]]:
    """What one row of the mapping gives, from where, and on which rows."""
    cell = f"s.{quoted(name)}"
    geometry = columns[name].startswith(("BLOB", "GEOMETRY"))
    said = "NULL" if geometry else _said(name, columns)
    word = "NULL" if geometry else _word(cell)
    where = [f"{cell} IS NOT NULL"] if geometry else _stated(word, row.nothing)
    given = {"col": _value(name)}
    if row.split:
        pieces = f"regexp_split_to_array({_trimmed(quoted(name))}, {_value(row.split)})"
        source = f"(SELECT *, unnest({pieces}) AS _piece, generate_subscripts({pieces}, 1) AS _place FROM {source})"
        said, word = _trimmed("s._piece"), _word("s._piece")
        where = _stated(word, row.nothing)
        given["place"] = "s._place"
    given |= {"said": said, "word": word}

    def held(column: str, key: bool = False) -> str:
        """The value of a column that is a part of this one, with what its own row says is nothing."""
        value = _word(f"s.{quoted(column)}") if key else _said(column, columns)
        return _only(value, block.columns[column].nothing)

    def part(of: ColumnPart, key: bool = False) -> str | None:
        found = parts.get(of)
        return held(found[0], key) if found else None

    if namer:  # a table of type and value: the property is what `map_table` finds the other column's word to name
        given |= {"names_col": _value(namer), "named": _word(f"s.{quoted(namer)}")}
        where.append(f"{given['named']} IS NOT NULL")
    elif len(row.is_) > 1:
        given["candidates"] = f"[{', '.join(map(_value, row.is_))}]"
    else:
        given["property"] = _value(row.is_[0])
    if row.of is not None and FIXED_TERM.fullmatch(row.of):
        given["of"] = _value(row.of.split(".", 1)[1])
    elif row.of is not None:
        given |= {"of_col": _value(row.of), "of_word": _word(f"s.{quoted(row.of)}")}
        if not (row.of in block.columns and block.columns[row.of].by):  # else its term is found in the codes
            given["of"] = given["of_word"]

    kind = _type_of(ranges.get(row.is_[0])) if row.is_ else ValueType.TEXT
    if row.to:
        vtype = ValueType.RELATION
        given |= {"ref_kind": _value(row.to.kind), "ref_space": _value(row.to.key_space), "ref_key": word}
    elif geometry:
        vtype = ValueType.GEOMETRY
        given["geometry"] = cell
    elif row.part is ColumnPart.LAT:
        vtype = ValueType.GEOMETRY
        lon = part(ColumnPart.LON, key=True)
        if lon is None:
            raise MappingError(f"a latitude with no longitude: {name!r}")
        point = {"lat": f"try_cast({word} AS DOUBLE)", "lon": f"try_cast({lon} AS DOUBLE)"}  # the whole cell
        given |= point
        where += [f"{value} IS NOT NULL" for value in point.values()]
    elif row.part is ColumnPart.FROM:
        vtype = ValueType.TIME
        start, end = _only(_date(word), row.nothing), part(ColumnPart.TO, key=True) or "NULL"
        given["starts"] = start
        where = [f"({start} IS NOT NULL OR {end} IS NOT NULL)"]  # a period with only an end is one
    elif row.by:
        vtype = ValueType.TERM
    elif kind is ValueType.QUANTITY or row.unit or ColumnPart.UNIT in parts:
        vtype = ValueType.QUANTITY  # text with no number is stated still, for `map_table` to mark invalid
        units = parts.get(ColumnPart.UNIT)
        rest = f"nullif(trim(regexp_replace({word}, {_value(_NUMBER)}, '')), '')"  # what follows the number
        given |= {"number": _number(word), "rest": rest, "unit_col": _value(units[0] if units else name)}
        if units:
            given["unit_word"] = held(units[0], key=True)
        if row.unit:
            given["unit"] = _value(row.unit)
    elif kind is ValueType.TIME:
        vtype = ValueType.TIME
        given |= {"starts": _date(word), "ends": _date(word)}
    else:
        vtype = ValueType.TEXT
        given["text"] = said
    given["vtype"] = _value(vtype)

    for of, field, key in (  # a key is read as a code or a number is, and may be a date; the rest is text
        (ColumnPart.QUALIFIER, "qualifier", False),
        (ColumnPart.ZONE, "zone", False),
        (ColumnPart.LABEL, "label", False),
        (ColumnPart.FROM, "starts", True),
        (ColumnPart.TO, "ends", True),
    ):
        if expr := part(of, key):
            given[field] = _date(expr) if key else expr
    if found := parts.get(ColumnPart.ACCURACY):
        number = _number(_word(f"s.{quoted(found[0])}"))  # `nothing` is said of the number: "0 metres" is 0
        stated = " AND ".join(_stated(f"CAST({number} AS VARCHAR)", block.columns[found[0]].nothing))
        given["accuracy_m"] = f"CASE WHEN {stated} THEN {number} END"
    if found := parts.get(ColumnPart.NOTE):
        notes = ", ".join(f"{_value(c + ': ')} || {held(c)}" for c in found)
        given["note"] = f"nullif(concat_ws('; ', {notes}), '')"
    if vtype is ValueType.GEOMETRY and block.point_is:
        given["point_is"] = _value(block.point_is)
    return given, source, where


def identified(statements: str, record: Record | None, mapping: str) -> str:
    """`statements`, which name their `kind` and `key_space`, with `record_id` and `statement_id`, once `property` and
    `of` are what they will be. With no `record`, each row names its own `kind` and `key_space`: a reader may speak of
    the record's site. `mapping`
    names the block: its source, table and what the block says it is, so that no other block's place changes an id."""
    named_ = ("kind", "key_space") if record is None else (_value(record.kind), _value(record.key_space))
    rid = f"minetl_record_id({named_[0]}, {named_[1]}, key)"
    said = ["property", quoted("of"), _value(mapping), "col", ROW, f"CAST({ITEM} AS VARCHAR)", "CAST(place AS VARCHAR)"]
    hashed = ", ".join([rid, *said])
    return (
        f"SELECT {rid} AS record_id, sha256(CAST(to_json([{hashed}]) AS VARCHAR)) AS statement_id, *"
        f" FROM ({statements})"
    )
