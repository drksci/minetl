"""Which records may be the same thing, and which record a publisher's reference names, as `link` rows (design
section 6).

Two steps, each over tables, in DuckDB:

- `said_links`: what an erratum or a publisher's mapped column says. It reads every record, to find the one named.
- `near_links`: the pairs that place and name give. It reads the records of one area, or of all.

Nothing is joined here: `join` (`unify/join.py`) reads these rows. A pair is `used` unless this step already knows
why it cannot be: its reference finds no record, or an erratum says `unlink`. The refusals that depend on the other
pairs are the join's. An `unlink` is itself a row, `used` false with the reason `unlink`, so that the join forbids what
it names however far apart the pairs that would reach it.

An input is a table or a dataset of the columns its parameter names; several rows of one record are read together.
The rows come with the columns of `LINK_SCHEMA`, ordered; the other common columns are the engine's to stamp.

`source` and `licence` are the records' own (ADR 0005): a row of two sources has no `source` and the more restrictive
licence. That a row under a share-alike licence goes to that source's own files is task 3.8's, not done here.
"""

from __future__ import annotations

import threading
import unicodedata
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import duckdb
import pyarrow as pa
import yaml
from duckdb.func import ARROW
from duckdb.sqltypes import VARCHAR

from minetl.contracts import Origin
from minetl.contracts.columns import NOT_STATED_LICENCE
from minetl.contracts.keys import UNIFY_KEYS
from minetl.contracts.states import Named
from minetl.contracts.types import ErratumOp, UnifyTable
from minetl.engine.stamp import row_hashes
from minetl.unify.names import LinkMethod

NAME_NOISE = "unify/name_noise.yaml"  # in the catalogue
# Two records whose commodities share nothing lose the pair to any other candidate: only the order of pairs reads it.
DISJOINT_FACTOR = 0.5
_M_PER_DEGREE = 111_320.0
_BATCH = 100_000
_FUNCTION_LOCK = threading.Lock()


class LinkRelation(Named):
    """The relations this layer itself names; the others are properties of the vocabulary."""

    SAME = "same"
    COMPILES = "compiles"  # a compiled record and the records it covers but does not join


class UnusedReason(Named):
    """Why a link is not used. The pairs alone tell the first three; the rest are the join's (`unify/join.py`)."""

    NO_RECORD = "no_record"  # the reference finds no record
    UNLINK = "unlink"  # the row is an erratum's own `unlink`: never this pair
    UNLINKED = "unlinked"  # an `unlink` forbids the pair, or the things it would join
    SELF = "self"  # it names one record twice
    NO_THING = "no_thing"  # a record it names makes no thing: its key space's own source does not hold it
    TWO_KINDS = "two_kinds"  # `same` between records of two kinds
    SAME_KEY_SPACE = "same_key_space"  # a rule's: it would put two records of one key space into one thing
    TWO_THINGS = "two_things"  # a rule's: it would be the only tie between two things that stand apart


class LicenceCondition(Named):
    """What a source's entry says its licence asks (`licence_conditions`)."""

    ATTRIBUTION = "attribution"
    NON_COMMERCIAL = "non-commercial"
    NO_DERIVATIVES = "no-derivatives"
    SHARE_ALIKE = "share-alike"


# The more restrictive of two licences has the higher rank. A licence that is not stated grants nothing, and a
# share-alike one is above it because what rests on it is published as it says.
_RANK = f"""CASE WHEN list_contains(conditions, '{LicenceCondition.SHARE_ALIKE}') THEN 5
    WHEN licence = '{NOT_STATED_LICENCE}' THEN 4
    WHEN list_contains(conditions, '{LicenceCondition.NO_DERIVATIVES}') THEN 3
    WHEN list_contains(conditions, '{LicenceCondition.NON_COMMERCIAL}') THEN 2
    WHEN list_contains(conditions, '{LicenceCondition.ATTRIBUTION}') THEN 1 ELSE 0 END"""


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
        ("source", pa.string()),
        ("licence", pa.string()),
    ]
)

Rows = Any  # what DuckDB can read as a view: a `pyarrow.Table` or a `pyarrow.dataset.Dataset`


# ---- names


def _fold(text: str) -> str:
    """Unicode NFKC, case-folded."""
    return unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", text).casefold())


def _folded(values: Any) -> pa.Array:
    return pa.array([None if v is None else _fold(v) for v in values.to_pylist()], pa.string())


@dataclass(frozen=True)
class Words:
    """What one language's words do to a name (`name_noise.yaml`)."""

    noise: frozenset[str]
    nameless: frozenset[str]
    empty: frozenset[str]
    alike: Mapping[str, str]


def load_noise(catalog: Path) -> dict[str, Words]:
    """The words of each language, folded."""
    said = cast("dict[str, dict[str, Any]]", yaml.safe_load((catalog / NAME_NOISE).read_text()))
    return {
        lang: Words(
            noise=frozenset(map(_fold, words["noise"])),
            nameless=frozenset(map(_fold, words["nameless"])),
            empty=frozenset(map(_fold, words["empty"])),
            alike={_fold(word): _fold(as_) for word, as_ in words["alike"].items()},
        )
        for lang, words in said.items()
    }


_WORDS_SCHEMA = pa.schema(
    [
        ("lang", pa.string()),
        ("noise", pa.list_(pa.string())),
        ("nameless", pa.list_(pa.string())),
        ("empty", pa.list_(pa.string())),
        ("short", pa.list_(pa.string())),
        ("long", pa.list_(pa.string())),
    ]
)


def name_keys(con: duckdb.DuckDBPyConnection, names: Rows, noise: Mapping[str, Words]) -> str:
    """The SQL of `(name, lang, name_key)`, one row for each distinct name and language of `names` (`name`, `lang`).

    The key is the name folded, its letters, digits and marks of any script as words, short forms read as one, without
    the noise words of its language. It is null for a name that says it has none, and for one where no word with a
    letter is left beyond noise and the words that name nothing: a number or a kind of place names no one thing.
    `lang` is a BCP 47 tag, of which the first part is read.
    """
    with _FUNCTION_LOCK:  # a function is of the database: two calls must not both create it
        if not con.execute("SELECT 1 FROM duckdb_functions() WHERE function_name = 'minetl_fold'").fetchall():
            con.create_function("minetl_fold", _folded, [VARCHAR], VARCHAR, type=ARROW)
    said = sorted(noise.items())
    con.register("link_name_rows", names)
    con.register(
        "link_words",
        pa.table(
            {
                "lang": [lang for lang, _ in said],
                "noise": [sorted(w.noise) for _, w in said],
                "nameless": [sorted(w.nameless) for _, w in said],
                "empty": [sorted(w.empty) for _, w in said],
                "long": [sorted(w.alike) for _, w in said],
                "short": [[w.alike[long] for long in sorted(w.alike)] for _, w in said],
            },
            schema=_WORDS_SCHEMA,
        ),
    )
    return r"""
        SELECT name, said_in AS lang,
               CASE WHEN NOT is_nameless AND len(list_filter(words, lambda w:
                             regexp_matches(w, '\p{L}') AND NOT list_contains(noise, w)
                             AND NOT list_contains(empty, w))) > 0
                    THEN array_to_string(list_filter(words, lambda w: NOT list_contains(noise, w)), ' ') END
                 AS name_key
        FROM (
          SELECT name, said_in, coalesce(n.noise, []) AS noise, coalesce(n.empty, []) AS empty,
                 len(list_filter(coalesce(n.nameless, []), lambda m: contains(folded, m))) > 0 AS is_nameless,
                 list_transform(
                   regexp_extract_all(folded, '&|[\p{L}\p{N}\p{M}]+'),
                   lambda w: coalesce(n.short[list_position(n.long, w)], w)) AS words
          FROM (
            SELECT name, lang AS said_in, minetl_fold(name) AS folded
            FROM (SELECT DISTINCT name, lang FROM link_name_rows WHERE name IS NOT NULL)
          )
          LEFT JOIN link_words n ON n.lang = lower(split_part(said_in, '-', 1))
        )
    """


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
    """The rows of `query` (every column of `LINK_SCHEMA` but `id`, `source` and `licence`), in the order of their key
    columns, with the source and the licence of the records of `link_records` that they link."""
    keys = UNIFY_KEYS[UnifyTable.LINK]
    order = ", ".join(f'"{c}" NULLS FIRST' for c in keys)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE link_rights AS
        SELECT record_id, CASE WHEN count(DISTINCT source) = 1 THEN min(source) END AS source,
               max({{'rank': {_RANK}, 'licence': licence}}) AS most
        FROM link_records GROUP BY record_id
    """)
    reader = con.sql(f"""
        SELECT q.*,
               CASE WHEN b.record_id IS NULL OR a.source = b.source THEN a.source
                    WHEN a.record_id IS NULL THEN b.source END AS source,
               greatest(a.most, b.most).licence AS licence
        FROM ({query}) q
        LEFT JOIN link_rights a ON a.record_id = q.from_id
        LEFT JOIN link_rights b ON b.record_id = q.to_id
        ORDER BY {order}
    """).to_arrow_reader(_BATCH)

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

    - `records`: `record_id`, `source`, `licence`, `conditions` (the entry's `licence_conditions`): every record there
      is.
    - `references`: `from_id`, `relation`, `of`, `to_id` (the URN the column's value forms, or null), `reference` (the
      publisher's text), `evidence` (a JSON object): one row for each value of a mapped column that names a record.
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
                        ELSE CAST(json_merge_patch(coalesce(evidence, '{{}}'),
                                                   json_object('erratum_id', unlinked_by)) AS VARCHAR)
                   END AS evidence,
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
    noise: Mapping[str, Words],
    confidence: Mapping[LinkMethod, float],
) -> pa.RecordBatchReader:
    """The pairs of records of one kind that place and name give, `from_id` the lesser id.

    - `records`: as `said_links`, and `lon`, `lat` (degrees, WGS 84 or as near), `distance_m` (the mapping's: how near
      a record of an equal name must lie), `copied_m` (of a source that copies positions: how near any record must
      lie; null for every other). A position outside the globe, or at 0, 0, is none.
    - `names`: `record_id`, `name`, `lang`.
    - `commodities`: `record_id`, `code`.
    - `errata`: as `said_links`; only the `unlink`s are read.

    A pair is as near as its records' nearest positions. `place_name`: a name key in common, within the larger
    `distance_m` of the two. Else `place`: within the smaller `copied_m`. Where one record alone gives a distance, it
    holds. Where both records say commodities and share none, the confidence is lowered.
    """
    con = con.cursor()
    keyed = name_keys(con, names, noise)
    con.register("link_records", records)
    con.register("link_commodities", commodities)
    con.register("link_errata", errata)
    placed = "lat BETWEEN -90 AND 90 AND lon BETWEEN -180 AND 180 AND NOT (lat = 0 AND lon = 0)"
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE link_at AS
        SELECT record_id, split_part(record_id, ':', 3) AS kind, lon, lat,
               max(max(distance_m)) OVER (PARTITION BY record_id) AS distance_m,
               min(min(copied_m)) OVER (PARTITION BY record_id) AS copied_m
        FROM link_records WHERE {placed} GROUP BY record_id, lon, lat
    """)
    con.execute(f"CREATE OR REPLACE TEMP TABLE link_keys AS SELECT * FROM ({keyed}) WHERE name_key IS NOT NULL")
    con.execute("""
        CREATE OR REPLACE TEMP TABLE link_named AS
        SELECT DISTINCT n.record_id, k.name_key
        FROM link_name_rows n JOIN link_keys k ON k.name = n.name AND k.lang IS NOT DISTINCT FROM n.lang
    """)
    # names first: only records that share a key ever meet, however far a mapping says to look
    _meet(
        con,
        "link_by_name",
        "(SELECT * FROM link_at JOIN link_named USING (record_id))",
        "distance_m",
        larger=True,
        by_name=True,
    )
    # then place alone, for the sources that copy positions, as far as their own smaller distance
    _meet(con, "link_by_place", "link_at", "copied_m", larger=False, by_name=False)
    query = f"""
        WITH wares AS (
            SELECT record_id, list(DISTINCT code) AS codes FROM link_commodities
            WHERE code IS NOT NULL GROUP BY record_id
        ),
        paired AS (
            SELECT from_id, to_id, coalesce(n.metres, p.metres) AS metres, n.name_key,
                   CASE WHEN n.name_key IS NOT NULL THEN '{LinkMethod.PLACE_NAME}' ELSE '{LinkMethod.PLACE}' END
                     AS method
            FROM link_by_name n FULL JOIN link_by_place p USING (from_id, to_id)
        ),
        judged AS (
            SELECT p.*, coalesce(NOT list_has_any(a.codes, b.codes), false) AS is_disjoint
            FROM paired p
            LEFT JOIN wares a ON a.record_id = p.from_id
            LEFT JOIN wares b ON b.record_id = p.to_id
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
        FROM judged p
        LEFT JOIN ({_FORBIDDEN}) x
          ON x.relation = '{LinkRelation.SAME}' AND x.a = p.from_id AND x.b = p.to_id
    """
    return _links(con, query)


def _meet(con: duckdb.DuckDBPyConnection, into: str, rows: str, limit: str, *, larger: bool, by_name: bool) -> None:
    """Makes `into`: `(from_id, to_id, metres, name_key)`, the pairs of `rows` of one kind that lie within the `limit`
    of the two records (the larger of theirs, or the smaller), and with `by_name` share a `name_key`. Only a row
    with a limit of its own looks; the other of a pair may have none."""
    both = f"{'greatest' if larger else 'least'}(a.{limit}, b.{limit})"
    key = "a.name_key" if by_name else "CAST(NULL AS VARCHAR)"
    same_key = "AND b.name_key = a.name_key" if by_name else ""
    [(furthest,)] = con.execute(f"SELECT max({limit}) FROM {rows}").fetchall()
    # the side of a grid cell in degrees: no pair is further apart than one cell, north or east
    side = max(float(furthest or 0), 1.0) / _M_PER_DEGREE
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE link_grid AS
        SELECT y, {side!r} / greatest(cos(radians(least((abs(y) + 2) * {side!r}, 89.9))), 0.001) AS width
        FROM (SELECT DISTINCT CAST(floor(lat / {side!r}) AS BIGINT) + d AS y FROM link_at, range(-1, 2) AS r(d))
    """)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE link_cells AS
        SELECT a.*, g.y, CAST(floor(a.lon / g.width) AS BIGINT) AS x
        FROM {rows} a JOIN link_grid g ON g.y = CAST(floor(a.lat / {side!r}) AS BIGINT)
    """)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE {into} AS
        WITH looks AS (
            SELECT a.* EXCLUDE (y, x), g.y, g.width, a.lon + turn AS turned
            FROM link_cells a
            CROSS JOIN range(-1, 2) AS r(d)
            JOIN link_grid g ON g.y = a.y + r.d
            CROSS JOIN (VALUES (-360.0), (0.0), (360.0)) AS t(turn)
            WHERE a.{limit} IS NOT NULL AND (turn = 0 OR abs(a.lon + turn) <= 180 + g.width)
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
                   {both} AS within_m, {key} AS name_key
            FROM probes a
            JOIN link_cells b ON b.y = a.y AND b.x = a.x AND b.kind = a.kind {same_key}
            WHERE a.record_id <> b.record_id
        )
        SELECT from_id, to_id, min(metres) AS metres, min(name_key) AS name_key
        FROM met WHERE metres <= within_m GROUP BY from_id, to_id
    """)
