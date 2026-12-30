"""Which of the values that are stated is shown, as `cell` rows, and why a property has none (design section 7).

`cells` is one query over `statement` joined to `member`; what each property takes is read from the vocabulary. The
statements of a thing are put in one order: a curated value, a publisher's under a person's mapping, a publisher's
under an accepted proposal, a derived value, an inferred one; then the property's `choose`; then the higher
confidence, the newer fetch and the statement's id. The order is total, so the order of the input changes nothing.

Values that are one value: numbers of one unit within the property's `tolerance`, and positions within the larger of
their stated accuracies, or within the `tolerance` where neither states one. Nearness is not transitive (36.4, 36.5 and
36.6 at 0.1), so the values are taken in the order above: each that is near none taken before it is another value. So
the shown value stands for its own neighbours, and no two counted values are near each other.

Both functions give the things of the `members` they are handed, so a slice of things is a slice of `members`; a
reference is followed through `targets`, which is never cut to the slice. The caller sets the memory limit and the
spill folder of the connection.
"""

# (shapely and pyarrow ship partial types)
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

from __future__ import annotations

import threading
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import duckdb
import numpy as np
import pyarrow as pa
import shapely
from duckdb.func import ARROW
from duckdb.sqltypes import BLOB

from minetl.contracts import Origin
from minetl.contracts.keys import UNIFY_KEYS
from minetl.contracts.types import MappingOrigin, Missing, UnifyTable
from minetl.engine.stamp import row_hashes
from minetl.unify.held import literal, stated, timestamp
from minetl.unify.model import Choose, Ontology, named

# The columns of `statement`, from design section 7 without the common ones but `source` and `licence`. It has no
# schema in `contracts` yet: task 2.1c gives it one, which replaces this.
STATEMENT_SCHEMA = pa.schema(
    [
        ("id", pa.string()),
        ("record_id", pa.string()),
        ("kind", pa.string()),
        ("property", pa.string()),
        ("of", pa.string()),
        ("text", pa.string()),
        ("number", pa.float64()),
        ("unit", pa.string()),
        ("qualifier", pa.string()),
        ("term", pa.string()),
        ("geometry_wkb", pa.binary()),
        ("ref_id", pa.string()),
        ("starts", pa.string()),  # ISO 8601
        ("ends", pa.string()),
        ("said", pa.string()),
        ("origin", pa.string()),
        ("mapping_origin", pa.string()),
        ("confidence", pa.float64()),
        ("mapping_id", pa.string()),
        ("row", pa.string()),
        ("evidence", pa.string()),  # JSON
        ("erratum_id", pa.string()),
        ("accuracy_m", pa.float64()),
        ("is_invalid", pa.bool_()),
        ("source", pa.string()),
        ("licence", pa.string()),
        ("as_at", pa.string()),  # the stored table's `minetl.fetched_at`, ISO 8601 in UTC
    ]
)

CELL_SCHEMA = pa.schema(
    [
        ("id", pa.string()),
        ("thing_id", pa.string()),
        ("property", pa.string()),
        ("of", pa.string()),
        ("statement_id", pa.string()),
        ("origin", pa.string()),
        ("mapping_origin", pa.string()),
        ("confidence", pa.float64()),
        ("said_count", pa.int64()),  # statements of a value, of this thing, property and `of`
        ("value_count", pa.int64()),  # the values among them
        ("source", pa.string()),
        ("licence", pa.string()),
    ]
)

REASON_SCHEMA = pa.schema([("thing_id", pa.string()), ("property", pa.string()), ("missing", pa.string())])

UNKNOWN_TERM = "UNKNOWN"  # the term by which a publisher says that a value is not known: no value, but a reason

_RULE_SCHEMA = pa.schema(
    [
        ("kind", pa.string()),
        ("property", pa.string()),
        ("how", pa.string()),
        ("tolerance", pa.float64()),
        ("type", pa.string()),
        ("unit", pa.string()),
        ("is_year", pa.bool_()),
        ("has_of", pa.bool_()),
    ]
)
_M_PER_DEGREE = 111_320.0
_BATCH = 100_000
_POINT_BYTES = 37  # the longest WKB of one point, with two more axes; only a point has a distance
_POINT = "STRUCT(lon DOUBLE, lat DOUBLE)"
_GROUP = 'thing_id, property, "of"'

# Parquet files, which DuckDB reads within its memory limit, or a table, for tests and small inputs.
Rows = pa.Table | Sequence[Path]

ID_SCHEMA = pa.schema([("id", pa.string()), ("thing_id", pa.string())])  # of `members` and of `targets`
_FUNCTION_LOCK = threading.Lock()  # a function is of the database: two calls must not both create it


def _points(values: Any) -> pa.Array:
    """The longitude and latitude of each WKB point; neither for any other geometry."""
    shapes = shapely.from_wkb(values.to_numpy(zero_copy_only=False), on_invalid="ignore")
    shapes = np.where(shapely.is_empty(shapes), None, shapes)  # pyright: ignore[reportArgumentType, reportCallIssue]  # an empty point has no coordinate to ask for
    lon, lat = (pa.array(axis, from_pandas=True) for axis in (shapely.get_x(shapes), shapely.get_y(shapes)))
    return pa.StructArray.from_arrays([lon, lat], ["lon", "lat"])


def rules(ontology: Ontology) -> pa.Table:
    """What each property of each kind says of the choice and of what its column holds."""
    rows = [
        {
            "kind": kind,
            "property": name,
            "how": said.annotations.choose,
            "tolerance": said.annotations.tolerance,
            "type": ontology.value_type(said),
            "unit": said.unit.ucum_code if said.unit else None,
            "is_year": ontology.is_year(said),
            "has_of": said.annotations.of is not None,
        }
        for kind, holder in ontology.classes.items()
        for name, said in holder.attributes.items()
    ]
    return pa.Table.from_pylist(rows, _RULE_SCHEMA)


def view(con: duckdb.DuckDBPyConnection, name: str, rows: Rows, schema: pa.Schema) -> None:
    """`rows` as the view `name`; no file at all is an empty table of `schema`."""
    if isinstance(rows, pa.Table):
        con.register(name, rows)
    elif not rows:
        con.register(name, schema.empty_table())
    else:
        files = ", ".join(literal(str(f)) for f in rows)
        con.execute(f"CREATE OR REPLACE TEMP VIEW {name} AS SELECT * FROM read_parquet([{files}])")


def register(con: duckdb.DuckDBPyConnection, statements: Rows, members: Rows) -> None:
    view(con, "choose_statements", statements, STATEMENT_SCHEMA)
    view(con, "choose_members", members, ID_SCHEMA)


def quoted(name: str) -> str:
    """A column's name in SQL."""
    return '"' + name.replace('"', '""') + '"'


RANK = f"""CASE
    WHEN s.origin = '{Origin.CURATED}' THEN 1
    WHEN s.origin = '{Origin.SOURCE}' AND s.mapping_origin = '{MappingOrigin.CURATED}' THEN 2
    WHEN s.origin = '{Origin.SOURCE}' THEN 3
    WHEN s.origin = '{Origin.DERIVED}' THEN 4
    ELSE 5 END"""


def choose_key(rule: str) -> str:
    """The sort key that a property's `choose`, in the row `rule` of the rules, gives a statement `s`: its value as a
    number, a flag, or a period's end where the largest is taken and its start where the smallest is."""

    def ordinal(date: str) -> str:
        time = timestamp(date)
        # a date of a year property is years, to be compared with a number of them
        in_years = f"year({time}) + (dayofyear({time}) - 1) / 366"
        since = f"CASE WHEN {rule}.is_year THEN {in_years} ELSE epoch({time}) END"
        return f"coalesce(s.number, CASE s.term WHEN 'true' THEN 1 WHEN 'false' THEN 0 END, {since})"

    return (
        f"CASE {rule}.how WHEN '{Choose.LARGEST}' THEN -({ordinal('coalesce(s.ends, s.starts)')}) "
        f"WHEN '{Choose.SMALLEST}' THEN {ordinal('coalesce(s.starts, s.ends)')} ELSE 0 END"
    )


# the order of the statements of one value's group, over the columns `rank` and `choose_key`; it is total
ORDER = "rank, choose_key, confidence DESC NULLS LAST, as_at DESC NULLS LAST, statement_id"

# what makes two statements say the very same value; a reference says a thing, whichever of its records it names
_VALUE = """CASE
    WHEN s.number IS NOT NULL THEN 'n' || CAST(s.number AS VARCHAR) || ' ' || coalesce(s.unit, '')
    WHEN s.term IS NOT NULL THEN 't' || s.term
    WHEN s.text IS NOT NULL THEN 'x' || s.text
    WHEN s.ref_id IS NOT NULL THEN 'r' || coalesce(t.thing_id, s.ref_id)
    WHEN s.geometry_wkb IS NOT NULL THEN 'g' || md5(s.geometry_wkb) || coalesce(CAST(s.accuracy_m AS VARCHAR), '')
    WHEN s.starts IS NOT NULL OR s.ends IS NOT NULL THEN 'p' || coalesce(s.starts, '') || '/' || coalesce(s.ends, '')
    END"""

# whether a statement `s` says anything, and whether the column of its property, by the rules `r`, can hold it
_SAYS = """(coalesce(CAST(s.number AS VARCHAR), s.term, s.text, s.ref_id, s.starts, s.ends) IS NOT NULL
    OR s.geometry_wkb IS NOT NULL)"""
_HELD = f"(r.type IS NULL OR {' OR '.join(f'({value}) IS NOT NULL' for value in stated('r'))})"

# every different value once, by its first statement in the order: `n` is its place there
_VALUES = f"""
    CREATE OR REPLACE TEMP TABLE choose_values AS
    WITH said AS (
        SELECT m.thing_id, s.property, s."of", s.id AS statement_id, s.origin, s.mapping_origin, s.confidence,
               s.source, s.licence, s.number, s.unit, s.accuracy_m, r.how, r.tolerance,
               CASE WHEN octet_length(s.geometry_wkb) <= {_POINT_BYTES} THEN s.geometry_wkb END AS point_wkb,
               {_VALUE} AS value_key,
               {RANK} AS rank,
               {choose_key("r")} AS choose_key,
               s.as_at
        FROM (
            SELECT * REPLACE (CASE WHEN isfinite(number) THEN number END AS number,
                              CASE WHEN isfinite(accuracy_m) THEN accuracy_m END AS accuracy_m)
            FROM choose_statements
        ) s
        JOIN choose_members m ON m.id = s.record_id
        LEFT JOIN choose_targets t ON t.id = s.ref_id
        LEFT JOIN choose_rules r ON r.kind = s.kind AND r.property = s.property
        WHERE s.is_invalid IS NOT TRUE AND s.term IS DISTINCT FROM '{UNKNOWN_TERM}' AND {_HELD}
    ),
    ordered AS (
        SELECT * EXCLUDE (rank, choose_key, as_at),
               row_number() OVER (PARTITION BY {_GROUP} ORDER BY {ORDER}, value_key) AS n,
               count(*) OVER (PARTITION BY {_GROUP}) AS said_count
        FROM said WHERE value_key IS NOT NULL
    )
    SELECT * FROM ordered QUALIFY row_number() OVER (PARTITION BY {_GROUP}, value_key ORDER BY n) = 1
"""

# whether the value `r`, taken before, and `x[1]` are one value
_NEAR = f"""(
    (abs(r.number - x[1].number) <= tolerance + 1e-9 * greatest(1, abs(r.number))
     AND r.unit IS NOT DISTINCT FROM x[1].unit)
    OR sqrt(pow((r.at.lat - x[1].at.lat) * {_M_PER_DEGREE!r}, 2)
            + pow((r.at.lon - x[1].at.lon - 360 * round((r.at.lon - x[1].at.lon) / 360)) * {_M_PER_DEGREE!r}
                  * cos(radians((r.at.lat + x[1].at.lat) / 2)), 2))
       <= coalesce(greatest(r.accuracy, x[1].accuracy), tolerance)
)"""

# the values that are one with a value before them, found only where a group has two that could be
_COVERED = f"""
    CREATE OR REPLACE TEMP TABLE choose_covered AS
    WITH near AS (
        SELECT {_GROUP}, any_value(tolerance) AS tolerance,
               list({{'n': n, 'number': number, 'unit': unit, 'at': minetl_point(point_wkb), 'accuracy': accuracy_m}}
                    ORDER BY n) AS said
        FROM choose_values
        WHERE point_wkb IS NOT NULL OR (number IS NOT NULL AND tolerance IS NOT NULL)
        GROUP BY {_GROUP} HAVING count(*) > 1
    ),
    taken AS (
        SELECT {_GROUP}, said, list_reduce(
                   list_transform(said, lambda v: [v]),
                   lambda taken, x: CASE WHEN len(list_filter(taken, lambda r: {_NEAR})) > 0 THEN taken
                                         ELSE list_append(taken, x[1]) END) AS taken
        FROM near
    ),
    firsts AS (SELECT {_GROUP}, said, list_transform(taken, lambda v: v.n) AS firsts FROM taken)
    SELECT {_GROUP}, unnest(list_filter(list_transform(said, lambda v: v.n),
                                        lambda n: NOT list_contains(firsts, n))) AS n
    FROM firsts
"""

CELL_ORDER = 'thing_id, property, "of" NULLS FIRST, statement_id'  # of the `cell` rows

_CELLS = f"""
    SELECT thing_id, property, "of", statement_id, origin, mapping_origin, confidence, said_count, value_count,
           source, licence
    FROM (
        SELECT v.*, count(*) OVER (PARTITION BY v.thing_id, v.property, v."of") AS value_count
        FROM choose_values v
        ANTI JOIN choose_covered c ON c.thing_id = v.thing_id AND c.property = v.property
                                  AND c."of" IS NOT DISTINCT FROM v."of" AND c.n = v.n
        QUALIFY v.how = '{Choose.EVERY}' OR row_number() OVER (PARTITION BY v.thing_id, v.property, v."of"
                                                              ORDER BY v.n) = 1
    )
    ORDER BY {CELL_ORDER}
"""


def cells(
    con: duckdb.DuckDBPyConnection, ontology: Ontology, *, statements: Rows, members: Rows, targets: Rows
) -> pa.RecordBatchReader:
    """The `cell` rows, ordered by thing, property, `of` and statement; the common columns are the engine's to stamp.

    - `statements`: the columns of `STATEMENT_SCHEMA`. Those of a record that `members` does not have take no part,
      nor do those marked `is_invalid`, those of the term `UNKNOWN_TERM` and those with no value. A source whose
      licence keeps it out of the choice is left out by the caller.
    - `members`: `id` (the record's), `thing_id`, of the records whose things are chosen for.
    - `targets`: the same columns, of every record that a statement refers to, whatever its thing.

    A property of `choose: every` has a row for each value; any other has one, by the first statement in the order.
    """
    con = con.cursor()
    register(con, statements, members)
    view(con, "choose_targets", targets, ID_SCHEMA)
    con.register("choose_rules", rules(ontology))
    with _FUNCTION_LOCK:
        if not con.execute("SELECT 1 FROM duckdb_functions() WHERE function_name = 'minetl_point'").fetchall():
            con.create_function("minetl_point", _points, [BLOB], _POINT, type=ARROW)  # pyright: ignore[reportArgumentType]
    con.execute(_VALUES)
    con.execute(_COVERED)
    reader = con.sql(_CELLS).to_arrow_reader(_BATCH)
    keys = UNIFY_KEYS[UnifyTable.CELL]

    def batches() -> Iterator[pa.RecordBatch]:
        for batch in reader:
            table = pa.Table.from_batches([batch])
            ids = pa.array(row_hashes(table.select(list(keys))), pa.string())  # `contracts.unify_id`, by column
            table = table.append_column("id", ids).select(CELL_SCHEMA.names).cast(CELL_SCHEMA)
            yield from table.to_batches()

    return pa.RecordBatchReader.from_batches(CELL_SCHEMA, batches())


def _not_applicable(ontology: Ontology) -> Iterator[str]:
    """For each property with an `applies`, the things of its kind whose shown terms make it false. A thing that has no
    value for a property that the predicate names is not known to be outside it."""
    for kind, holder in ontology.classes.items():
        for name, said in holder.attributes.items():
            if (predicate := said.annotations.applies) is None:
                continue
            shown: list[str] = []
            for column in sorted(named(predicate)[0]):
                # only a term of the property's list says what a thing is: a publisher's unjudged word does not
                listed = ontology.enums[holder.attributes[column].range or ""].permissible_values
                terms = ", ".join(map(literal, listed))
                shown.append(
                    f"(SELECT c.thing_id, CASE WHEN s.term IN ({terms}) THEN s.term END AS {quoted(column)} "
                    f"FROM choose_cells c JOIN choose_statements s ON s.id = c.statement_id "
                    f"WHERE c.property = {literal(column)} AND s.kind = {literal(kind)})"
                )
            things = " UNION ".join(f"SELECT thing_id FROM {one}" for one in shown)
            joins = " ".join(f"LEFT JOIN {one} AS t{i} USING (thing_id)" for i, one in enumerate(shown))
            yield (
                f"SELECT thing_id, {literal(name)} AS property, 2 AS place, '{Missing.NOT_APPLICABLE}' AS missing "
                f"FROM ({things}) {joins} GROUP BY thing_id HAVING NOT bool_or(TRY(({predicate}\n)))"
            )


def reasons(
    con: duckdb.DuckDBPyConnection, ontology: Ontology, *, statements: Rows, members: Rows, cells: Rows
) -> pa.RecordBatchReader:
    """Why a property of a thing has no value, where the statements and the vocabulary say: one row a thing and
    property that has no row in `cells`, which `cells()` gave for the same input. The first that holds is given:

    - `invalid`: it was stated, and every value failed a check or is one that the column cannot hold;
    - `not_applicable`: the property's `applies` is false of the thing;
    - `unknown`: a publisher says that it is not known.

    A property with no row here and no cell is a plain gap: `not_asked` in the kinds' tables until the rules of task
    6.1b say `pending`, `error` or `not_fillable`.
    """
    con = con.cursor()
    register(con, statements, members)
    view(con, "choose_cells", cells, CELL_SCHEMA)
    con.register("choose_rules", rules(ontology))
    failed = f"""
        SELECT thing_id, property,
               CASE WHEN is_bad THEN 1 ELSE 3 END AS place,
               CASE WHEN is_bad THEN '{Missing.INVALID}' ELSE '{Missing.UNKNOWN}' END AS missing
        FROM (
            SELECT m.thing_id, s.property, s.term,
                   s.is_invalid IS TRUE OR (s.term IS DISTINCT FROM '{UNKNOWN_TERM}' AND {_SAYS} AND NOT {_HELD})
                       AS is_bad
            FROM choose_statements s JOIN choose_members m ON m.id = s.record_id
            LEFT JOIN choose_rules r ON r.kind = s.kind AND r.property = s.property
        )
        WHERE is_bad OR term = '{UNKNOWN_TERM}'
    """
    found = " UNION ALL ".join([failed, *_not_applicable(ontology)])
    reader = con.sql(f"""
        SELECT thing_id, property, arg_min(missing, place) AS missing
        FROM ({found}) f ANTI JOIN choose_cells c USING (thing_id, property)
        GROUP BY thing_id, property ORDER BY thing_id, property
    """).to_arrow_reader(_BATCH)
    return pa.RecordBatchReader.from_batches(REASON_SCHEMA, (batch.cast(REASON_SCHEMA) for batch in reader))
