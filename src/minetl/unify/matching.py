"""From statements to things (design section 6): what of a statement matching reads, the pairs of it, and the join.

Each function reads and writes files, so that it runs as a step of its own (`unify/steps.py`), and `members_of` runs
them one after another over the files of a trial. Records are paired within their country: the design's coarse H3
cell inside a country needs a library that is no dependency of ours, so an area is a country.
"""

# (pyarrow ships partial types)
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false, reportMissingTypeStubs=false

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, NamedTuple, cast

import duckdb
import pyarrow as pa
import pyarrow.dataset as ds

from minetl.contracts.paths import ALL
from minetl.contracts.sizes import ROW_GROUP_ROWS
from minetl.contracts.statement import Evidence
from minetl.core.arrow import write_parquet
from minetl.runner.catalogue import Catalogue
from minetl.unify.choose import point_function
from minetl.unify.held import literal
from minetl.unify.join import join
from minetl.unify.link import LINK_SCHEMA, LinkRelation, load_noise, near_links, said_links
from minetl.unify.mapping import ROW, SourceMapping
from minetl.unify.names import LinkMethod
from minetl.unify.select import time_limited

# the properties that name the record itself, that place it, that say what it holds and that say it is another
NAMES = ("name", "alt_names", "working_name", "place_name")
POSITION = "position"
COMMODITIES = ("commodity", "primary_commodity")
SAME_AS = "same_as"


class Matched:
    """The files that `extract` writes for a source and a country."""

    RECORDS = "records"  # with their positions and distances, which only the pairs read
    IDENTITY = "identity"  # what a record is, which the stated pairs and the join read
    NAMES = "names"
    COMMODITIES = "commodities"
    REFERENCES = "references"
    ALL = (RECORDS, IDENTITY, NAMES, COMMODITIES, REFERENCES)


class Flag(NamedTuple):
    """What a mapping says of the records of one kind and key space that one table speaks of, for matching."""

    source: str
    table: str
    kind: str
    key_space: str
    area: str
    lang: str | None
    distance_m: float | None
    copied_m: float | None
    compiles: bool
    lists: bool
    keyless: bool


_FLAGS = pa.schema(
    [
        ("source", pa.string()),
        ("table", pa.string()),
        ("kind", pa.string()),
        ("key_space", pa.string()),
        ("area", pa.string()),
        ("lang", pa.string()),
        ("distance_m", pa.float64()),
        ("copied_m", pa.float64()),
        ("compiles", pa.bool_()),
        ("lists", pa.bool_()),
        ("keyless", pa.bool_()),
    ]
)
_ERRATA = pa.schema([(c, pa.string()) for c in ("erratum_id", "op", "from_id", "relation", "to_id")])
_CONDITIONS = pa.schema([("source", pa.string()), ("conditions", pa.list_(pa.string()))])
_COUNTRY = re.compile(r"[a-z]{2}")


def area_of(country: str | None) -> str:
    """The area of a mapping's country, as `au-qld`: the country's two letters, or `all` where it gives none."""
    found = (country or "")[:2].lower()
    return found if _COUNTRY.fullmatch(found) else ALL


def flags_of(mapping: SourceMapping) -> list[Flag]:
    out: dict[tuple[str, str, str], Flag] = {}
    for table, said in mapping.tables.items():
        for block in said.blocks:
            record = block.record
            key = [record.key] if isinstance(record.key, str) else record.key
            at = table, record.kind, record.key_space
            held = out.get(at)
            out[at] = Flag(
                mapping.source,
                *at,
                area=area_of(said.country),
                lang=said.lang,
                distance_m=said.distance_m,
                copied_m=said.copied_m,
                compiles=record.compiles or bool(held and held.compiles),
                lists=record.lists or bool(held and held.lists),
                keyless=ROW in key or bool(held and held.keyless),
            )
    return list(out.values())


def conditions_of(catalogue: Catalogue, source: str) -> list[str]:
    return [str(c) for c in catalogue.raw_entry(source).get("licence_conditions") or ()]


def file_sha(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def written(con: duckdb.DuckDBPyConnection, query: str, path: Path, schema: pa.Schema | None = None) -> str:
    """The rows of `query` as the file `path`, a row group at a time, and its hash: the same rows, the same bytes. The
    file is there whole or not at all."""
    reader = cast("pa.RecordBatchReader", con.sql(query).to_arrow_reader(ROW_GROUP_ROWS))
    schema = schema or reader.schema
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{path.name}.part")
    write_parquet(part, schema, (b.cast(schema) for b in reader), {}, row_group_size=ROW_GROUP_ROWS)
    return placed(part, path)


def placed(part: Path, path: Path) -> str:
    """Put the file `part` at `path`, unless the same bytes are there already, and give their hash."""
    found = file_sha(part)
    if path.is_file() and file_sha(path) == found:
        part.unlink()
    else:
        part.replace(path)
    return found


def connect(config: Mapping[str, Any]) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(config=dict(config))
    con.execute("SET enable_geoparquet_conversion = false")
    con.execute("SET enable_progress_bar = false")
    return con


def _files(paths: Sequence[Path]) -> str:
    return f"read_parquet([{', '.join(literal(str(p)) for p in paths)}])"


def extract(
    statements: Sequence[Path],
    flags: Sequence[Flag],
    conditions: Mapping[str, Sequence[str]],
    folder: Path,
    config: Mapping[str, Any],
    seconds: float,
) -> dict[str, dict[str, str]]:
    """What matching reads of `statements`, as `<folder>/<area>/<name>.parquet`; `area -> name -> hash`."""
    with connect(config) as con, time_limited(con, seconds):
        con.register("flags", pa.Table.from_pylist([f._asdict() for f in flags], _FLAGS))
        con.register(
            "conditions",
            pa.Table.from_pylist([{"source": s, "conditions": list(c)} for s, c in conditions.items()], _CONDITIONS),
        )
        point_function(con)
        con.execute(f"""
            CREATE TEMP TABLE said AS
            SELECT s.record_id, s.source, s.licence, s.id, s.property, s."of", s.text, s.term, s.ref_id, s.said,
                   s.geometry_wkb, s.is_invalid IS NOT TRUE AS is_sound, f.area, f.lang, f.distance_m, f.copied_m,
                   f.compiles, f.lists, f.keyless, f."table"
            FROM {_files(statements)} s
            JOIN flags f ON f.source = s.source AND f.kind = s.kind
              AND f."table" = json_extract_string(s.evidence, {literal(f"$.{Evidence.TABLE}")})
              AND f.key_space = regexp_extract(s.record_id, '^urn:minetl:[^:]+:(.*)/[^/]*$', 1)
        """)
        # a record is in one area: the first of those that its tables give
        con.execute("""
            CREATE TEMP TABLE area AS SELECT record_id,
                coalesce(min(area) FILTER (WHERE area <> 'all'), 'all') AS area
            FROM said GROUP BY record_id
        """)
        con.execute(f"""
            CREATE TEMP TABLE placed AS SELECT DISTINCT record_id, "table", minetl_point(geometry_wkb) AS at
            FROM said WHERE property = {literal(POSITION)} AND geometry_wkb IS NOT NULL AND is_sound
        """)
        con.execute("""
            CREATE TEMP TABLE records AS
            SELECT DISTINCT r.record_id, p.at.lon AS lon, p.at.lat AS lat, r.distance_m, r.copied_m, r.source,
                   r.licence, coalesce(c.conditions, []) AS conditions, r.compiles, r.keyless, r.lists, a.area
            FROM (SELECT DISTINCT record_id, "table", distance_m, copied_m, source, licence, compiles, keyless, lists
                  FROM said) r
            LEFT JOIN placed p USING (record_id, "table")
            LEFT JOIN conditions c USING (source)
            JOIN area a USING (record_id)
        """)
        names = ", ".join(map(literal, NAMES))
        commodities = ", ".join(map(literal, COMMODITIES))
        queries = {
            Matched.RECORDS: "SELECT * EXCLUDE (area) FROM records WHERE area = {0} ORDER BY ALL",
            Matched.IDENTITY: (
                "SELECT DISTINCT record_id, source, licence, conditions, compiles, keyless, lists FROM records"
                " WHERE area = {0} ORDER BY ALL"
            ),
            Matched.NAMES: (
                f"SELECT DISTINCT s.record_id, s.text AS name, s.lang FROM said s JOIN area a USING (record_id)"
                f" WHERE a.area = {{0}} AND s.property IN ({names}) AND s.text IS NOT NULL AND s.is_sound ORDER BY ALL"
            ),
            Matched.COMMODITIES: (
                f"SELECT DISTINCT s.record_id, s.term AS code FROM said s JOIN area a USING (record_id)"
                f" WHERE a.area = {{0}} AND s.property IN ({commodities}) AND s.term IS NOT NULL AND s.is_sound"
                " ORDER BY ALL"
            ),
            Matched.REFERENCES: (
                f"SELECT DISTINCT s.record_id AS from_id, CASE s.property WHEN {literal(SAME_AS)} THEN"
                f' {literal(LinkRelation.SAME)} ELSE s.property END AS relation, s."of", s.ref_id AS to_id,'
                f" s.said AS reference, CAST(json_object('statement_id', s.id) AS VARCHAR) AS evidence"
                " FROM said s JOIN area a USING (record_id) WHERE a.area = {0} AND s.ref_id IS NOT NULL"
                " AND s.is_sound ORDER BY ALL"
            ),
        }
        areas = [str(a) for (a,) in con.execute("SELECT DISTINCT area FROM area ORDER BY area").fetchall()]
        return {
            area: {
                name: written(con, query.format(literal(area)), folder / area / f"{name}.parquet")
                for name, query in queries.items()
            }
            for area in areas
        }


def _dataset(paths: Sequence[Path]) -> ds.Dataset:
    return ds.dataset([str(p) for p in paths])


def _link_file(reader: pa.RecordBatchReader, path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{path.name}.part")
    write_parquet(part, LINK_SCHEMA, reader, {}, row_group_size=ROW_GROUP_ROWS)
    part.replace(path)
    return file_sha(path)


def stated_pairs(
    records: Sequence[Path],
    references: Sequence[Path],
    confidence: Mapping[LinkMethod, float],
    out: Path,
    config: Mapping[str, Any],
    seconds: float,
) -> str:
    """The links that publishers state, over every record there is."""
    with connect(config) as con, time_limited(con, seconds):
        found = said_links(
            con,
            records=_dataset(records),
            references=_dataset(references),
            errata=_ERRATA.empty_table(),
            confidence=confidence,
        )
        return _link_file(found, out)


def near_pairs(
    records: Sequence[Path],
    names: Sequence[Path],
    commodities: Sequence[Path],
    catalog: Path,
    confidence: Mapping[LinkMethod, float],
    out: Path,
    config: Mapping[str, Any],
    seconds: float,
) -> str:
    """The pairs that place and name give, of the records of one area."""
    with connect(config) as con, time_limited(con, seconds):
        found = near_links(
            con,
            records=_dataset(records),
            names=_dataset(names),
            commodities=_dataset(commodities),
            errata=_ERRATA.empty_table(),
            noise=load_noise(catalog),
            confidence=confidence,
        )
        return _link_file(found, out)


class Joined(NamedTuple):
    member: str  # the hash of `member`
    link: str
    sources: dict[str, str]  # source -> the hash of `id, thing_id, area` of the records that it speaks of


def join_pairs(
    records: Mapping[str, Mapping[str, Sequence[Path]]],
    pairs: Sequence[Path],
    key_spaces: Mapping[str, str],
    member: Path,
    link: Path,
    own: Path,
    config: Mapping[str, Any],
    seconds: float,
) -> Joined:
    """Join the pairs into `member` and the judged `link` rows. `records` is `area -> source -> files`. Beside them,
    `<own>/<source>.parquet`: the thing of each record that the source speaks of, and that thing's area, which is that
    of its first record."""
    every = [f for of in records.values() for files in of.values() for f in files]
    with connect(config) as con, time_limited(con, seconds):
        found = join(con, records=_dataset(every), pairs=_dataset(pairs), key_spaces=key_spaces)
        con.register("members", found.members)
        con.register("links", found.links)
        hashes = (
            written(con, "SELECT * FROM members ORDER BY id", member, found.members.schema),
            written(con, "SELECT * FROM links", link, LINK_SCHEMA),
        )
        areas = " UNION ALL ".join(
            f"SELECT record_id, {literal(area)} AS area, {literal(source)} AS source FROM {_files(files)}"
            for area, of in records.items()
            for source, files in of.items()
        )
        con.execute(f"CREATE TEMP TABLE spoken AS SELECT DISTINCT * FROM ({areas})")
        con.execute("""
            CREATE TEMP TABLE first_area AS SELECT record_id,
                coalesce(min(area) FILTER (WHERE area <> 'all'), 'all') AS area
            FROM spoken GROUP BY record_id
        """)
        sources = {
            source: written(
                con,
                "SELECT DISTINCT m.id, m.thing_id, a.area FROM spoken s JOIN members m ON m.id = s.record_id"
                f" JOIN first_area a ON a.record_id = m.thing_id WHERE s.source = {literal(source)} ORDER BY ALL",
                own / f"{source}.parquet",
            )
            for source in sorted({s for of in records.values() for s in of})
        }
    return Joined(*hashes, sources)


def members_of(
    statements: Mapping[str, Sequence[Path]],
    mappings: Mapping[str, SourceMapping],
    catalog: Path,
    confidence: Mapping[LinkMethod, float],
    folder: Path,
    config: Mapping[str, Any],
    seconds: float = 900,
) -> Path:
    """The `member` file of the statement files of each source under `mappings`: the steps above, one after another,
    in `folder`."""
    catalogue = Catalogue(catalog)
    records: dict[str, dict[str, list[Path]]] = {}
    files: dict[str, dict[str, list[Path]]] = {}  # area -> name -> files
    for source, paths in sorted(statements.items()):
        out = folder / "match" / source
        found = extract(
            paths, flags_of(mappings[source]), {source: conditions_of(catalogue, source)}, out, config, seconds
        )
        for area in found:
            records.setdefault(area, {})[source] = [out / area / f"{Matched.IDENTITY}.parquet"]
            for name in Matched.ALL:
                files.setdefault(area, {}).setdefault(name, []).append(out / area / f"{name}.parquet")
    pairs = [folder / "pairs" / "stated.parquet"]
    stated_pairs(
        [f for of in files.values() for f in of[Matched.IDENTITY]],
        [f for of in files.values() for f in of[Matched.REFERENCES]],
        confidence,
        pairs[0],
        config,
        seconds,
    )
    for area, of in sorted(files.items()):
        pairs.append(folder / "pairs" / f"{area}.parquet")
        near_pairs(
            of[Matched.RECORDS],
            of[Matched.NAMES],
            of[Matched.COMMODITIES],
            catalog,
            confidence,
            pairs[-1],
            config,
            seconds,
        )
    key_spaces = {k.name: k.source for k in catalogue.key_spaces}
    member = folder / "member.parquet"
    join_pairs(records, pairs, key_spaces, member, folder / "link.parquet", folder / "own", config, seconds)
    return member
