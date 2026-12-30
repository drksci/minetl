"""Which records may be the same thing, and which record a publisher's reference names, as `link` rows (design
section 6).

Two steps, each over tables, in DuckDB:

- `said_links`: what an erratum or a publisher's mapped column says. It reads every record, to find the one named.
- `near_links`: the pairs that place and name give. It reads the records of one area, or of all.

Nothing is joined here: `join` reads these rows. A pair is `used` unless this step already knows why it cannot be:
its reference finds no record, or an erratum says `unlink`. The refusals that depend on the other pairs are the
join's. An `unlink` is itself a row, `used` false with the reason `unlink`, so that the join forbids what it names
however far apart the pairs that would reach it.

An input is a table or a dataset of the columns its parameter names; several rows of one record are read together.
The rows come with the columns of `LINK_SCHEMA`, ordered; the common columns are the engine's to stamp.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any, cast

import duckdb
import pyarrow as pa
import yaml
from duckdb.func import ARROW
from duckdb.sqltypes import VARCHAR

from minetl.contracts import Origin
from minetl.contracts.keys import UNIFY_KEYS
from minetl.contracts.states import Named
from minetl.contracts.types import ErratumOp, UnifyTable
from minetl.engine.stamp import row_hashes

NAME_NOISE = "unify/name_noise.yaml"  # in the catalogue
# Two records whose commodities share nothing lose the pair to any other candidate: only the order of pairs reads it.
DISJOINT_FACTOR = 0.5
_M_PER_DEGREE = 111_320.0
_BATCH = 100_000


class LinkMethod(Named):
    """How a pair was found, in the order in which `join` takes them."""

    ERRATUM = "erratum"
    STATED = "stated"
    PLACE_NAME = "place_name"
    PLACE = "place"


class LinkRelation(Named):
    """The relations this layer itself names; the others are properties of the vocabulary."""

    SAME = "same"
    COMPILES = "compiles"  # a compiled record and the records it covers but does not join


class UnusedReason(Named):
    """Why a link is not used, as far as the pairs alone can tell."""

    NO_RECORD = "no_record"  # the reference finds no record
    UNLINK = "unlink"  # the row is an erratum's own `unlink`: never this pair
    UNLINKED = "unlinked"  # an `unlink` forbids the pair


LINK_SCHEMA = pa.schema(
    [
        ("id", pa.string()),
        ("from_id", pa.string()),
        ("relation", pa.string()),
        ("of", pa.string()),
        ("to_id", pa.string()),
        ("reference", pa.string()),
        ("method", pa.string()),
        ("confidence", pa.float64()),
        ("distance_m", pa.float64()),
        ("origin", pa.string()),
        ("evidence", pa.string()),  # JSON
        ("used", pa.bool_()),
        ("unused_reason", pa.string()),
    ]
)

Rows = Any  # what DuckDB can read as a view: a `pyarrow.Table` or a `pyarrow.dataset.Dataset`


# ---- names


def _fold(text: str) -> str:
    """Unicode NFKC, case-folded."""
    return unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", text).casefold())


def _folded(values: Any) -> pa.Array:
    return pa.array([None if v is None else _fold(v) for v in values.to_pylist()], pa.string())


def load_noise(catalog: Path) -> dict[str, frozenset[str]]:
    """The noise words of each language."""
    said = cast("dict[str, list[str]]", yaml.safe_load((catalog / NAME_NOISE).read_text()))
    return {lang: frozenset(_fold(w) for w in words) for lang, words in said.items()}


def name_keys(con: duckdb.DuckDBPyConnection, names: Rows, noise: Mapping[str, frozenset[str]]) -> str:
    """The SQL of `(name, lang, name_key)`, one row for each distinct name and language of `names` (`name`, `lang`).

    The key is the name folded, its letters, digits and marks of any script as words, without the noise words of its
    language. A name of nothing but noise words keeps them all. It is null only for a name with no letter or digit.
    `lang` is a BCP 47 tag, of which the first part is read.
    """
    if not con.execute("SELECT 1 FROM duckdb_functions() WHERE function_name = 'minetl_fold'").fetchall():
        con.create_function("minetl_fold", _folded, [VARCHAR], VARCHAR, type=ARROW)
    words = [(lang, word) for lang, all_of in sorted(noise.items()) for word in sorted(all_of)]
    con.register("link_name_rows", names)
    con.register(
        "link_noise",
        pa.table({"lang": [w[0] for w in words], "word": [w[1] for w in words]}, schema=_NOISE_SCHEMA),
    )
    return r"""
        SELECT name, lang, coalesce(
                 nullif(array_to_string(list_filter(words, lambda w: NOT list_contains(dropped, w)), ' '), ''),
                 nullif(array_to_string(words, ' '), '')) AS name_key
        FROM (
          SELECT name, lang,
                 list_filter(regexp_split_to_array(minetl_fold(name), '[^\p{L}\p{N}\p{M}]+'), lambda w: w <> '')
                   AS words,
                 coalesce(n.dropped, []::VARCHAR[]) AS dropped
          FROM (SELECT DISTINCT name, lang FROM link_name_rows WHERE name IS NOT NULL)
          LEFT JOIN (SELECT lang AS code, list(word) AS dropped FROM link_noise GROUP BY lang) n
            ON n.code = lower(split_part(lang, '-', 1))
        )
    """


_NOISE_SCHEMA = pa.schema([("lang", pa.string()), ("word", pa.string())])


# ---- rows

_ERRATA = f"""
    SELECT erratum_id, op, from_id, relation, to_id,
           least(from_id, to_id) AS low, greatest(from_id, to_id) AS high
    FROM link_errata WHERE op IN ('{ErratumOp.LINK}', '{ErratumOp.UNLINK}')
"""
# one row a pair that may not be; `same` says nothing of which record is named first
_FORBIDDEN = f"""
    SELECT relation,
           CASE WHEN relation = '{LinkRelation.SAME}' THEN low ELSE from_id END AS a,
           CASE WHEN relation = '{LinkRelation.SAME}' THEN high ELSE to_id END AS b,
           min(erratum_id) AS erratum_id
    FROM ({_ERRATA}) WHERE op = '{ErratumOp.UNLINK}' GROUP BY ALL
"""


def _links(con: duckdb.DuckDBPyConnection, query: str) -> pa.RecordBatchReader:
    """The rows of `query` (every column of `LINK_SCHEMA` but `id`), in the order of their key columns."""
    keys = UNIFY_KEYS[UnifyTable.LINK]
    order = ", ".join(f'"{c}" NULLS FIRST' for c in keys)
    reader = con.sql(f"SELECT * FROM ({query}) ORDER BY {order}").to_arrow_reader(_BATCH)

    def batches() -> Iterator[pa.RecordBatch]:
        for batch in reader:
            table = pa.Table.from_batches([batch])
            ids = pa.array(row_hashes(table.select(list(keys))), pa.string())  # `contracts.unify_id`, by column
            table = table.append_column("id", ids).select(LINK_SCHEMA.names).cast(LINK_SCHEMA)
            yield from table.to_batches()

    return pa.RecordBatchReader.from_batches(LINK_SCHEMA, batches())


def _confidences(confidence: Mapping[LinkMethod, float]) -> str:
    return "CASE method " + " ".join(f"WHEN '{m}' THEN {float(confidence[m])!r}" for m in confidence) + " END"


def said_links(
    con: duckdb.DuckDBPyConnection,
    *,
    records: Rows,
    references: Rows,
    errata: Rows,
    confidence: Mapping[LinkMethod, float],
) -> pa.RecordBatchReader:
    """The links that errata and publishers state.

    - `records`: `record_id`, every record there is.
    - `references`: `from_id`, `relation`, `of`, `to_id` (the URN the column's value forms, or null), `reference` (the
      publisher's text), `evidence` (JSON): one row for each value of a mapped column that names a record.
    - `errata`: `erratum_id`, `op`, `from_id`, `relation`, `to_id`: the `link` and `unlink` errata that fit, the
      record ids formed and the relation as this layer names it.

    A link to no record is kept with no `to_id`, its reference and `no_record`.
    """
    con = con.cursor()
    con.register("link_records", records)
    con.register("link_references", references)
    con.register("link_errata", errata)
    query = f"""
        WITH known AS (SELECT DISTINCT record_id FROM link_records),
        said AS (
            SELECT from_id, relation, "of", to_id, coalesce(reference, to_id) AS reference,
                   '{LinkMethod.STATED}' AS method, '{Origin.SOURCE}' AS origin, evidence, NULL AS op
            FROM link_references
            UNION ALL
            SELECT from_id, relation, NULL, to_id, to_id, '{LinkMethod.ERRATUM}', '{Origin.CURATED}',
                   CAST(json_object('erratum_id', erratum_id) AS VARCHAR), op
            FROM ({_ERRATA})
        ),
        found AS (
            SELECT s.from_id, s.relation, s."of", t.record_id AS to_id, s.reference, s.method, s.origin,
                   s.evidence, s.op, f.record_id IS NOT NULL AND t.record_id IS NOT NULL AS is_found,
                   x.erratum_id AS unlinked_by
            FROM said s
            LEFT JOIN known f ON f.record_id = s.from_id
            LEFT JOIN known t ON t.record_id = s.to_id
            LEFT JOIN ({_FORBIDDEN}) x
              ON s.method <> '{LinkMethod.ERRATUM}' AND x.relation = s.relation
             AND x.a = CASE WHEN s.relation = '{LinkRelation.SAME}' THEN least(s.from_id, s.to_id) ELSE s.from_id END
             AND x.b = CASE WHEN s.relation = '{LinkRelation.SAME}' THEN greatest(s.from_id, s.to_id) ELSE s.to_id END
        ),
        judged AS (
            SELECT from_id, relation, "of", to_id, reference, method, origin,
                   CASE WHEN unlinked_by IS NULL THEN evidence
                        ELSE CAST(json_object('erratum_id', unlinked_by) AS VARCHAR) END AS evidence,
                   CASE WHEN NOT is_found THEN '{UnusedReason.NO_RECORD}'
                        WHEN op = '{ErratumOp.UNLINK}' THEN '{UnusedReason.UNLINK}'
                        WHEN unlinked_by IS NOT NULL THEN '{UnusedReason.UNLINKED}' END AS unused_reason
            FROM found
        )
        SELECT from_id, relation, "of", to_id, reference, method, {_confidences(confidence)} AS confidence,
               CAST(NULL AS DOUBLE) AS distance_m, origin, evidence, unused_reason IS NULL AS used, unused_reason
        FROM (
            SELECT from_id, relation, "of", to_id, reference, method, min(origin) AS origin,
                   min(evidence) AS evidence, min(unused_reason) AS unused_reason
            FROM judged GROUP BY from_id, relation, "of", to_id, reference, method
        )
    """
    return _links(con, query)


def near_links(
    con: duckdb.DuckDBPyConnection,
    *,
    records: Rows,
    names: Rows,
    commodities: Rows,
    errata: Rows,
    noise: Mapping[str, frozenset[str]],
    confidence: Mapping[LinkMethod, float],
) -> pa.RecordBatchReader:
    """The pairs of records of one kind that place and name give, `from_id` the lesser id.

    - `records`: `record_id`, `lon`, `lat` (degrees, WGS 84 or as near), `distance_m` (the mapping's: how near a record
      of an equal name must lie), `copied_m` (of a source that copies positions: how near any record must lie; null
      for every other).
    - `names`: `record_id`, `name`, `lang`.
    - `commodities`: `record_id`, `code`.
    - `errata`: as `said_links`; only the `unlink`s are read.

    A pair is as near as its records' nearest positions. Its limit is the smaller of the two records' distances, or
    the one that is given. `place_name`: within `distance_m` and a name key in common. Else `place`: within
    `copied_m`. Where both records say commodities and share none, the confidence is lowered.
    """
    con = con.cursor()
    keyed = name_keys(con, names, noise)
    con.register("link_records", records)
    con.register("link_commodities", commodities)
    con.register("link_errata", errata)
    placed = "lon IS NOT NULL AND lat IS NOT NULL AND isfinite(lon) AND isfinite(lat)"
    [(furthest,)] = con.execute(
        f"SELECT max(greatest(coalesce(distance_m, 0), coalesce(copied_m, 0))) FROM link_records WHERE {placed}"
    ).fetchall()
    reach = float(furthest or 0)
    # the side of a grid cell in degrees: no pair is further apart than one cell, north or east
    side = max(reach, 1.0) / _M_PER_DEGREE
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE link_at AS
        SELECT record_id, split_part(record_id, ':', 3) AS kind, lon, lat,
               min(min(distance_m)) OVER (PARTITION BY record_id) AS distance_m,
               min(min(copied_m)) OVER (PARTITION BY record_id) AS copied_m,
               CAST(floor(lat / {side!r}) AS BIGINT) AS y
        FROM link_records WHERE {placed} GROUP BY record_id, lon, lat
    """)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE link_grid AS
        SELECT y, {side!r} / greatest(cos(radians(least((abs(y) + 2) * {side!r}, 89.9))), 0.001) AS width
        FROM (SELECT DISTINCT y + d AS y FROM link_at, range(-1, 2) AS r(d))
    """)
    con.execute("""
        CREATE OR REPLACE TEMP TABLE link_cells AS
        SELECT a.*, CAST(floor(a.lon / g.width) AS BIGINT) AS x FROM link_at a JOIN link_grid g USING (y)
    """)
    con.execute(f"CREATE OR REPLACE TEMP TABLE link_keys AS SELECT * FROM ({keyed}) WHERE name_key IS NOT NULL")
    con.execute("""
        CREATE OR REPLACE TEMP TABLE link_named AS
        SELECT DISTINCT n.record_id, k.name_key
        FROM link_name_rows n JOIN link_keys k ON k.name = n.name AND k.lang IS NOT DISTINCT FROM n.lang
    """)
    # only a record with a distance of its own looks; a pair's other record may have none
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE link_close AS
        WITH looks AS (
            SELECT a.record_id, a.kind, a.lon, a.lat, a.distance_m, a.copied_m, g.y, g.width,
                   a.lon + turn AS turned
            FROM link_at a
            CROSS JOIN range(-1, 2) AS r(d)
            JOIN link_grid g ON g.y = a.y + r.d
            CROSS JOIN (VALUES (-360.0), (0.0), (360.0)) AS t(turn)
            WHERE (a.distance_m IS NOT NULL OR a.copied_m IS NOT NULL)
              AND (turn = 0 OR abs(a.lon + turn) <= 180 + g.width)
        ),
        probes AS (
            SELECT * EXCLUDE (turned, width, d), CAST(floor(turned / width) AS BIGINT) + d AS x
            FROM looks, range(-1, 2) AS r(d)
        ),
        met AS (
            SELECT least(a.record_id, b.record_id) AS from_id, greatest(a.record_id, b.record_id) AS to_id,
                   sqrt(pow((a.lat - b.lat) * {_M_PER_DEGREE!r}, 2) + pow(
                       (a.lon - b.lon - 360 * round((a.lon - b.lon) / 360)) * {_M_PER_DEGREE!r}
                       * cos(radians((a.lat + b.lat) / 2)), 2)) AS metres,
                   least(a.distance_m, b.distance_m) AS near_m, least(a.copied_m, b.copied_m) AS copied_m
            FROM probes a JOIN link_cells b ON b.y = a.y AND b.x = a.x AND b.kind = a.kind
            WHERE a.record_id <> b.record_id
        )
        SELECT from_id, to_id, min(metres) AS metres, min(near_m) AS near_m, min(copied_m) AS copied_m
        FROM met WHERE metres <= greatest(near_m, copied_m) GROUP BY from_id, to_id
    """)
    query = f"""
        WITH wares AS (
            SELECT record_id, list(DISTINCT code) AS codes FROM link_commodities
            WHERE code IS NOT NULL GROUP BY record_id
        ),
        shared AS (
            SELECT c.from_id, c.to_id, min(a.name_key) AS name_key
            FROM link_close c
            JOIN link_named a ON a.record_id = c.from_id
            JOIN link_named b ON b.record_id = c.to_id AND b.name_key = a.name_key
            WHERE c.metres <= c.near_m
            GROUP BY c.from_id, c.to_id
        ),
        paired AS (
            SELECT c.from_id, c.to_id, c.metres, s.name_key,
                   CASE WHEN s.name_key IS NOT NULL THEN '{LinkMethod.PLACE_NAME}'
                        WHEN c.metres <= c.copied_m THEN '{LinkMethod.PLACE}' END AS method,
                   coalesce(NOT list_has_any(a.codes, b.codes), false) AS is_disjoint
            FROM link_close c
            LEFT JOIN shared s ON s.from_id = c.from_id AND s.to_id = c.to_id
            LEFT JOIN wares a ON a.record_id = c.from_id
            LEFT JOIN wares b ON b.record_id = c.to_id
        )
        SELECT p.from_id, '{LinkRelation.SAME}' AS relation, CAST(NULL AS VARCHAR) AS "of", p.to_id,
               CAST(NULL AS VARCHAR) AS reference, method,
               {_confidences(confidence)} * CASE WHEN is_disjoint THEN {DISJOINT_FACTOR!r} ELSE 1 END AS confidence,
               p.metres AS distance_m, '{Origin.DERIVED}' AS origin,
               CASE WHEN x.erratum_id IS NOT NULL
                      THEN CAST(json_object('erratum_id', x.erratum_id, 'name_key', p.name_key) AS VARCHAR)
                    WHEN p.name_key IS NOT NULL THEN CAST(json_object('name_key', p.name_key) AS VARCHAR)
               END AS evidence,
               x.erratum_id IS NULL AS used,
               CASE WHEN x.erratum_id IS NOT NULL THEN '{UnusedReason.UNLINKED}' END AS unused_reason
        FROM paired p
        LEFT JOIN ({_FORBIDDEN}) x
          ON x.relation = '{LinkRelation.SAME}' AND x.a = p.from_id AND x.b = p.to_id
        WHERE p.method IS NOT NULL
    """
    return _links(con, query)
