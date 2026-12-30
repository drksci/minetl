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
    quoted,
    reasons,
    register,
    rules,
    view,
)
from minetl.unify.held import ABOUT, literal, qualifier, stated, worked_out
from minetl.unify.model import Choose, ColumnRole, Ontology, Property
from minetl.unify.names import ValueType

# the things, and the bytes of their values, gathered at once: DuckDB's lists do not spill to disk
_THINGS = 50_000
_BYTES = 64_000_000
_CELL_BYTES = 64  # what a value costs beside its text or geometry
_BATCH = 20_000
_ID = "id"
_ARROW = {
    ValueType.QUANTITY: pa.float64(),
    ValueType.COUNT: pa.int64(),
    ValueType.FLAG: pa.bool_(),
    ValueType.GEOMETRY: pa.binary(),
}


def _type(ontology: Ontology, said: Property, role: ColumnRole) -> pa.DataType:
    """The type of a column."""
    if role is ColumnRole.ACCURACY:
        return pa.float64()
    if role is ColumnRole.MISSING:
        return pa.string()
    arrow = pa.string()
    if role is ColumnRole.VALUE:
        arrow = _ARROW.get(ontology.value_type(said), pa.string())
        if said.annotations.of is not None:
            arrow = pa.struct([("of", pa.string()), ("value", arrow)])
    return pa.list_(arrow) if ontology.is_list(said) else arrow


def kind_schema(ontology: Ontology, kind: str) -> pa.Schema:
    """The columns of the table of `kind`."""
    attributes = ontology.classes[kind].attributes
    fields = [(c.name, _type(ontology, attributes[c.property], c.role)) for c in ontology.columns(kind)]
    return pa.schema([(_ID, pa.string()), *fields])


def _said(kind: str) -> str:
    """Each chosen statement of a thing of `kind`, as its property holds it."""
    t, n, b = stated("p", "g")
    return f"""
    CREATE OR REPLACE TEMP TABLE kinds_said AS
    SELECT c.thing_id, c.property, c."of", p.how = '{Choose.EVERY}' AS is_every, p.has_of, s.id AS statement_id,
           s.confidence, s.as_at, {t} AS t, {n} AS n, {b} AS b, {qualifier("p")} AS q, s.unit AS u,
           CASE WHEN isfinite(s.accuracy_m) THEN s.accuracy_m END AS a, {RANK} AS rank,
           {choose_key("p")} AS choose_key
    FROM choose_cells c
    JOIN kinds_all k ON k.thing_id = c.thing_id
    JOIN choose_statements s ON s.id = c.statement_id AND s.property = c.property
    JOIN choose_rules p ON p.kind = {literal(kind)} AND p.property = c.property
    LEFT JOIN choose_targets g ON g.id = s.ref_id
    WHERE s.kind = {literal(kind)}
"""


def _parts() -> str:
    """The things in parts, in the order of their ids, each of at most `_THINGS` things and about `_BYTES` of values."""
    return f"""
    CREATE OR REPLACE TEMP TABLE kinds_things AS
    WITH sizes AS (
        SELECT thing_id, sum(coalesce(strlen(t), 0) + coalesce(octet_length(b), 0) + {_CELL_BYTES}) AS size
        FROM kinds_said GROUP BY thing_id
    ),
    placed AS (
        SELECT thing_id, row_number() OVER w - 1 AS place, sum(coalesce(size, 0)) OVER w - coalesce(size, 0) AS before
        FROM kinds_all LEFT JOIN sizes USING (thing_id)
        WINDOW w AS (ORDER BY thing_id ROWS UNBOUNDED PRECEDING)
    )
    SELECT thing_id, dense_rank() OVER (ORDER BY CAST(before // {_BYTES} AS BIGINT), place // {_THINGS}) - 1 AS part
    FROM placed
"""


def _boxes(part: int) -> str:
    """For each thing of one part and property that has a cell, its values in order."""
    return f"""
    CREATE OR REPLACE TEMP TABLE kinds_boxes AS
    WITH kept AS (
        SELECT * FROM kinds_said SEMI JOIN (SELECT thing_id FROM kinds_things WHERE part = {part}) USING (thing_id)
        -- one value of a property, one for each term it is `of`, or each different one where it takes every value
        QUALIFY row_number() OVER (
            PARTITION BY thing_id, property, CASE WHEN has_of THEN "of" END, CASE WHEN is_every THEN t END,
                         CASE WHEN is_every THEN n END, CASE WHEN is_every THEN b END,
                         CASE WHEN is_every THEN q END, CASE WHEN is_every THEN u END
            ORDER BY {ORDER}) = 1
    )
    SELECT thing_id, property,
           {{'items': list({{'of': "of", 't': t, 'n': n, 'b': b, 'q': q, 'u': u, 'a': a}}
                          ORDER BY CASE WHEN has_of THEN "of" END NULLS FIRST, {ORDER})}} AS box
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
    duck = ontology.duck_type(said)
    if said.annotations.of is not None:
        value = f"""list_transform({items}, lambda x: {{'of': x."of", 'value': x.{field}}})"""
    elif ontology.is_list(said):
        value = f"list_transform({items}, lambda x: x.{field})"
    else:
        value = f"{items}[1].{field}"
    yield f"CAST({value} AS {duck}) AS {quoted(name)}"
    for what in ("q", "u"):
        if ontology.is_list(said):
            yield (
                f"CASE WHEN len(list_filter({items}, lambda x: x.{what} IS NOT NULL)) > 0 "
                f"THEN list_transform({items}, lambda x: x.{what}) END AS {_hidden(what, name)}"
            )
        else:
            yield f"{items}[1].{what} AS {_hidden(what, name)}"
    yield f"{items}[1].a AS {_hidden('a', name)}"
    yield f"{_hidden('box', name)} IS NOT NULL AS {_hidden('cell', name)}"
    yield f"false AS {_hidden('bad', name)}"


def _worked_out(ontology: Ontology, kind: str, names: Sequence[str], rows: str) -> str:
    """`rows` with the computed properties `names` filled where no value was chosen."""
    attributes = ontology.classes[kind].attributes
    raws: list[str] = []
    values: list[str] = []
    replaced: list[str] = []
    for name in names:
        said = attributes[name]
        ours = said.annotations
        assert ours.expression is not None
        given = " OR ".join(f"{quoted(c)} IS NOT NULL" for c in ours.from_)
        raws.append(
            f"CASE WHEN {quoted(name)} IS NULL AND {_hidden('why', name)} IS DISTINCT FROM "
            f"'{Missing.NOT_APPLICABLE}' AND ({given}) THEN TRY(({ours.expression}\n)) END AS {_hidden('raw', name)}"
        )
        raw, value = _hidden("raw", name), _hidden("value", name)
        listed = ontology.enums.get(said.range or ontology.default_range)
        result = worked_out(
            ontology.value_type(said),
            ontology.duck_type(said),
            ontology.is_list(said),
            listed.permissible_values if listed else (),
            ontology.enums[ours.of].permissible_values if ours.of is not None else None,
            raw,
        )
        values.append(f"{result} AS {value}")
        replaced.append(f"coalesce({quoted(name)}, {value}) AS {quoted(name)}")
        replaced.append(f"{raw} IS NOT NULL AND {value} IS NULL AS {_hidden('bad', name)}")
        # what is worked out from a value that is not exact is only about right, whichever way the expression turns it
        qualified = " OR ".join(
            f"len(list_filter({_hidden('q', c)}, lambda x: x IS NOT NULL)) > 0"
            if ontology.is_list(attributes[c])
            else f"{_hidden('q', c)} IS NOT NULL"
            for c in ours.from_
        )
        word = f"CASE WHEN {qualified} THEN '{ABOUT}' END"
        if ontology.is_list(said):
            word = f"CASE WHEN {qualified} THEN list_transform({value}, lambda x: '{ABOUT}') END"
        replaced.append(f"CASE WHEN {value} IS NULL THEN {_hidden('q', name)} ELSE {word} END AS {_hidden('q', name)}")
    with_raws = f"SELECT *, {', '.join(raws)} FROM ({rows})"
    return f"SELECT * REPLACE ({', '.join(replaced)}) FROM (SELECT *, {', '.join(values)} FROM ({with_raws}))"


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
                    f"CASE WHEN {_hidden('cell', name)} OR {_hidden('bad', name)} THEN '{Missing.INVALID}' "
                    f"ELSE '{Missing.NOT_ASKED}' END) END"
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
    con.register("choose_rules", rules(ontology))
    why = reasons(con, ontology, statements=statements, members=members, cells=cells)
    con.register("kinds_reasons_read", why.read_all())
    con.execute("CREATE OR REPLACE TEMP TABLE kinds_reasons AS SELECT * FROM kinds_reasons_read")
    con.unregister("kinds_reasons_read")
    con.execute(
        "CREATE OR REPLACE TEMP TABLE kinds_all AS SELECT DISTINCT thing_id FROM choose_members "
        f"WHERE split_part(id, ':', 3) = {literal(kind)}"
    )
    con.execute(_said(kind))
    con.execute(_parts())
    schema = kind_schema(ontology, kind)
    [(parts,)] = con.execute("SELECT coalesce(max(part) + 1, 0) FROM kinds_things").fetchall()

    def batches() -> Iterator[pa.RecordBatch]:
        for part in range(parts):
            con.execute(_boxes(part))
            for batch in con.sql(_wide(ontology, kind, part)).to_arrow_reader(_BATCH):
                yield batch.cast(schema)

    return pa.RecordBatchReader.from_batches(schema, batches())
