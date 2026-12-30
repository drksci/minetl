"""The kinds' wide tables: one row for each thing, its chosen values as columns (design section 7).

The columns are the vocabulary's (`Ontology.columns`). For each property: its value; `_qualifier` where it is a number
or a date, so that "at least 5 m" is not shown as 5 m; `_unit` where the vocabulary gives a quantity no one unit;
`position_accuracy_m`; and `_missing`, the reason there is no value. A property of `choose: every`, or `of` a list, is
a list, best first (by its term first, where it is `of` one), and its qualifiers and units are lists beside it in the
same order. A property with an `expression` is worked out here, after the choice, where no value was chosen for it.

Like `choose.cells`, the function gives the things of the `members` it is handed, and follows a reference through
`targets`, so a slice of things gives the rows that the whole gives. The common columns are the engine's to stamp.
"""

# (pyarrow ships partial types)
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false

from __future__ import annotations

from collections.abc import Iterator, Sequence

import duckdb
import pyarrow as pa

from minetl.contracts.types import Missing
from minetl.unify.choose import (
    CELL_SCHEMA,
    ID_SCHEMA,
    ORDER,
    RANK,
    Rows,
    choose_key,
    literal,
    quoted,
    reasons,
    register,
    view,
)
from minetl.unify.model import Choose, ColumnRole, Ontology, Property
from minetl.unify.names import ValueType

# the things whose values are gathered at once: DuckDB's lists do not spill to disk, so they are bounded here
_THINGS = 50_000
_BATCH = 20_000
_ID = "id"
_ARROW = {
    ValueType.QUANTITY: (pa.float64(), "DOUBLE"),
    ValueType.COUNT: (pa.int64(), "BIGINT"),
    ValueType.FLAG: (pa.bool_(), "BOOLEAN"),
    ValueType.GEOMETRY: (pa.binary(), "BLOB"),
}
_TEXT = (pa.string(), "VARCHAR")  # every other type of value
_PROPERTY_SCHEMA = pa.schema(
    [
        ("property", pa.string()),
        ("type", pa.string()),
        ("how", pa.string()),
        ("is_every", pa.bool_()),
        ("has_of", pa.bool_()),
        ("is_year", pa.bool_()),
        ("unit", pa.string()),
    ]
)


def _types(ontology: Ontology, said: Property, role: ColumnRole) -> tuple[pa.DataType, str]:
    """The Arrow and the DuckDB type of a column."""
    held = ontology.value_type(said)
    if role is ColumnRole.VALUE:
        arrow, duck = _ARROW.get(held, _TEXT)
        if said.annotations.of is not None:
            arrow = pa.struct([("of", pa.string()), ("value", arrow)])
            duck = f'STRUCT("of" VARCHAR, "value" {duck})'
    elif role is ColumnRole.ACCURACY:
        return _ARROW[ValueType.QUANTITY]
    elif role is ColumnRole.MISSING:
        return _TEXT
    else:
        arrow, duck = _TEXT
    return (pa.list_(arrow), f"{duck}[]") if ontology.is_list(said) else (arrow, duck)


def kind_schema(ontology: Ontology, kind: str) -> pa.Schema:
    """The columns of the table of `kind`."""
    attributes = ontology.classes[kind].attributes
    fields = [(c.name, _types(ontology, attributes[c.property], c.role)[0]) for c in ontology.columns(kind)]
    return pa.schema([(_ID, pa.string()), *fields])


def _properties(ontology: Ontology, kind: str) -> pa.Table:
    rows = [
        {
            "property": name,
            "type": ontology.value_type(said),
            "how": said.annotations.choose,
            "is_every": said.annotations.choose is Choose.EVERY,
            "has_of": said.annotations.of is not None,
            "is_year": ontology.is_year(said),
            "unit": said.unit.ucum_code if said.unit else None,
        }
        for name, said in ontology.classes[kind].attributes.items()
    ]
    return pa.Table.from_pylist(rows, _PROPERTY_SCHEMA)


# The value of a statement `s` as its property holds it: in `t` what is text, a term or a flag, in `n` a number, in
# `b` a geometry. A statement that says it in no form the column can hold gives none of them: the column is `invalid`.
_PERIOD = """CASE WHEN s.ends IS NULL OR s.ends = s.starts THEN s.starts
    WHEN s.starts IS NULL THEN '../' || s.ends ELSE s.starts || '/' || s.ends END"""
_T = f"""CASE p.type
    WHEN '{ValueType.TERM}' THEN coalesce(s.term, s.text)
    WHEN '{ValueType.RELATION}' THEN coalesce(g.thing_id, s.ref_id, s.text, s.term)
    WHEN '{ValueType.TIME}' THEN coalesce({_PERIOD}, s.text)
    WHEN '{ValueType.FLAG}' THEN CASE WHEN s.term IN ('true', 'false') THEN s.term END
    WHEN '{ValueType.NAME}' THEN coalesce(s.text, s.term)
    WHEN '{ValueType.TEXT}' THEN coalesce(s.text, s.term) END"""
_NUMBER = """CASE WHEN isfinite(s.number) AND (p.unit IS NULL OR s.unit IS NULL OR s.unit = p.unit) THEN s.number
    WHEN p.is_year AND s.number IS NULL THEN TRY_CAST(substr(s.starts, 1, 4) AS DOUBLE) END"""
_N = f"""CASE p.type
    WHEN '{ValueType.QUANTITY}' THEN {_NUMBER}
    WHEN '{ValueType.COUNT}' THEN
        CASE WHEN ({_NUMBER}) = trunc({_NUMBER}) AND abs({_NUMBER}) < 9e18 THEN {_NUMBER} END END"""


def _said(kind: str) -> str:
    """Each chosen statement of a thing of `kind`, as its property holds it."""
    return f"""
    CREATE OR REPLACE TEMP TABLE kinds_said AS
    SELECT k.part, c.thing_id, c.property, c."of", p.is_every, p.has_of, s.id AS statement_id, s.confidence, s.as_at,
           {_T} AS t, {_N} AS n,
           CASE WHEN p.type = '{ValueType.GEOMETRY}' THEN s.geometry_wkb END AS b,
           s.qualifier AS q, s.unit AS u, CASE WHEN isfinite(s.accuracy_m) THEN s.accuracy_m END AS a,
           {RANK} AS rank, {choose_key("p.how")} AS choose_key
    FROM choose_cells c
    JOIN kinds_things k ON k.thing_id = c.thing_id
    JOIN choose_statements s ON s.id = c.statement_id AND s.property = c.property
    JOIN kinds_properties p ON p.property = c.property
    LEFT JOIN choose_targets g ON g.id = s.ref_id
    WHERE s.kind = {literal(kind)}
"""


def _boxes(part: int) -> str:
    """For each thing of one part and property that has a cell, its values in order; `box.items` is null where none can
    be read."""
    return f"""
    CREATE OR REPLACE TEMP TABLE kinds_boxes AS
    WITH kept AS (
        SELECT *, t IS NOT NULL OR n IS NOT NULL OR b IS NOT NULL AS is_read FROM kinds_said WHERE part = {part}
        -- one value of a property, one for each term it is `of`, or each different one where it takes every value
        QUALIFY row_number() OVER (
            PARTITION BY thing_id, property, CASE WHEN has_of THEN "of" END, CASE WHEN is_every THEN t END,
                         CASE WHEN is_every THEN n END, CASE WHEN is_every THEN b END,
                         CASE WHEN is_every THEN q END, CASE WHEN is_every THEN u END
            ORDER BY t IS NULL AND n IS NULL AND b IS NULL, {ORDER}) = 1
    )
    SELECT thing_id, property,
           {{'items': list({{'of': "of", 't': t, 'n': n, 'b': b, 'q': q, 'u': u, 'a': a}}
                          ORDER BY CASE WHEN has_of THEN "of" END NULLS FIRST, {ORDER})
                     FILTER (WHERE is_read)}} AS box
    FROM kept GROUP BY thing_id, property
"""


def _hidden(what: str, name: str) -> str:
    """A working column beside the property `name`."""
    return quoted(f"#{what}:{name}")


def _stated(ontology: Ontology, name: str, said: Property) -> Iterator[str]:
    """The working columns of one property, from its box."""
    items = f"{_hidden('box', name)}.items"
    held = ontology.value_type(said)
    field = {ValueType.QUANTITY: "n", ValueType.COUNT: "n", ValueType.GEOMETRY: "b"}.get(held, "t")
    duck = _ARROW.get(held, _TEXT)[1]
    if ontology.is_list(said):
        value = f"CAST(x.{field} AS {duck})"
        if said.annotations.of is not None:
            value = f"{{'of': x.\"of\", 'value': {value}}}"
        yield f"list_transform({items}, lambda x: {value}) AS {quoted(name)}"
        for what in ("q", "u"):
            yield (
                f"CASE WHEN len(list_filter({items}, lambda x: x.{what} IS NOT NULL)) > 0 "
                f"THEN list_transform({items}, lambda x: x.{what}) END AS {_hidden(what, name)}"
            )
    else:
        yield f"CAST({items}[1].{field} AS {duck}) AS {quoted(name)}"
        for what in ("q", "u"):
            yield f"{items}[1].{what} AS {_hidden(what, name)}"
    yield f"{items}[1].a AS {_hidden('a', name)}"
    yield f"{_hidden('box', name)} IS NOT NULL AS {_hidden('cell', name)}"


def _worked_out(ontology: Ontology, kind: str, names: Sequence[str], rows: str) -> str:
    """`rows` with the computed properties `names` filled where no value was chosen."""
    attributes = ontology.classes[kind].attributes
    values: list[str] = []
    for name in names:
        said = attributes[name]
        ours = said.annotations
        assert ours.expression is not None
        duck = _types(ontology, said, ColumnRole.VALUE)[1]
        result = f"CAST(TRY(({ours.expression}\n)) AS {duck})"
        if ontology.is_list(said):
            result = f"list_filter([{result}], lambda x: len(x) > 0)[1]"
        elif ontology.value_type(said) is ValueType.QUANTITY:
            result = f"list_filter([{result}], lambda x: isfinite(x))[1]"
        given = " OR ".join(f"{quoted(c)} IS NOT NULL" for c in ours.from_)
        values.append(
            f"CASE WHEN {quoted(name)} IS NULL AND {_hidden('why', name)} IS DISTINCT FROM "
            f"'{Missing.NOT_APPLICABLE}' AND ({given}) THEN {result} END AS {_hidden('value', name)}"
        )
    replaced: list[str] = []
    for name in names:
        said = attributes[name]
        value = _hidden("value", name)
        replaced.append(f"coalesce({quoted(name)}, {value}) AS {quoted(name)}")
        # what is worked out from "at least" or "about" says so
        parts = ", ".join(
            _hidden("q", c) if ontology.is_list(attributes[c]) else f"[{_hidden('q', c)}]"
            for c in said.annotations.from_
        )
        words = f"list_sort(list_distinct(flatten([{parts}])))"
        word = f"nullif(array_to_string({words}, '; '), '')"
        if ontology.is_list(said):
            word = f"CASE WHEN {word} IS NOT NULL THEN list_transform({value}, lambda x: {word}) END"
        replaced.append(f"CASE WHEN {value} IS NULL THEN {_hidden('q', name)} ELSE {word} END AS {_hidden('q', name)}")
    return f"SELECT * REPLACE ({', '.join(replaced)}) FROM (SELECT *, {', '.join(values)} FROM ({rows}))"


def _wide(ontology: Ontology, kind: str, part: int) -> str:
    """One part of the table of `kind`, from `kinds_things`, `kinds_boxes` and `kinds_reasons`."""
    attributes = ontology.classes[kind].attributes
    boxes = ", ".join(
        f"any_value(box) FILTER (WHERE property = {literal(n)}) AS {_hidden('box', n)}" for n in attributes
    )
    why = ", ".join(
        f"any_value(missing) FILTER (WHERE property = {literal(n)}) AS {_hidden('why', n)}" for n in attributes
    )
    stated = [column for name, said in attributes.items() for column in _stated(ontology, name, said)]
    rows = f"""SELECT thing_id AS "{_ID}", {", ".join([*stated, *(_hidden("why", n) for n in attributes)])}
        FROM (SELECT thing_id FROM kinds_things WHERE part = {part})
        LEFT JOIN (SELECT thing_id, {boxes} FROM kinds_boxes GROUP BY thing_id) USING (thing_id)
        LEFT JOIN (SELECT thing_id, {why} FROM kinds_reasons SEMI JOIN
            (SELECT thing_id FROM kinds_things WHERE part = {part}) USING (thing_id) GROUP BY thing_id)
            USING (thing_id)"""
    for names in ontology.computed(kind):
        rows = _worked_out(ontology, kind, names, rows)
    columns = [quoted(_ID)]
    for column in ontology.columns(kind):
        name = column.property
        value = quoted(name)
        match column.role:
            case ColumnRole.VALUE:
                text = value
            case ColumnRole.QUALIFIER:
                text = _hidden("q", name)
            case ColumnRole.UNIT:
                text = _hidden("u", name)
            case ColumnRole.ACCURACY:
                text = f"CASE WHEN {value} IS NOT NULL THEN {_hidden('a', name)} END"
            case ColumnRole.MISSING:
                text = (
                    f"CASE WHEN {value} IS NULL THEN coalesce({_hidden('why', name)}, "
                    f"CASE WHEN {_hidden('cell', name)} THEN '{Missing.INVALID}' ELSE '{Missing.NOT_ASKED}' END) END"
                )
        columns.append(f"{text} AS {quoted(column.name)}")
    return f'SELECT {", ".join(columns)} FROM ({rows}) ORDER BY "{_ID}"'


def kind_table(
    con: duckdb.DuckDBPyConnection,
    ontology: Ontology,
    kind: str,
    *,
    statements: Rows,
    members: Rows,
    targets: Rows,
    cells: Rows,
) -> pa.RecordBatchReader:
    """The table of `kind`, in the columns of `kind_schema`: a row for each thing of `members` whose records are of
    that kind, ordered by `id`, the thing's.

    `statements`, `members` and `targets` are those that `choose.cells` took, and `cells` what it gave for them.
    """
    con = con.cursor()
    register(con, statements, members)
    view(con, "choose_targets", targets, ID_SCHEMA)
    view(con, "choose_cells", cells, CELL_SCHEMA)
    con.register("kinds_properties", _properties(ontology, kind))
    why = reasons(con, ontology, statements=statements, members=members, cells=cells)
    con.register("kinds_reasons_read", why.read_all())
    con.execute("CREATE OR REPLACE TEMP TABLE kinds_reasons AS SELECT * FROM kinds_reasons_read")
    con.unregister("kinds_reasons_read")
    con.execute(
        "CREATE OR REPLACE TEMP TABLE kinds_things AS "
        f"SELECT thing_id, (row_number() OVER (ORDER BY thing_id) - 1) // {_THINGS} AS part "
        f"FROM (SELECT DISTINCT thing_id FROM choose_members WHERE split_part(id, ':', 3) = {literal(kind)})"
    )
    con.execute(_said(kind))
    schema = kind_schema(ontology, kind)
    [(parts,)] = con.execute("SELECT coalesce(max(part) + 1, 0) FROM kinds_things").fetchall()

    def batches() -> Iterator[pa.RecordBatch]:
        for part in range(parts):
            con.execute(_boxes(part))
            for batch in con.sql(_wide(ontology, kind, part)).to_arrow_reader(_BATCH):
                yield batch.cast(schema)

    return pa.RecordBatchReader.from_batches(schema, batches())
