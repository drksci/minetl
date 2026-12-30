"""The bounds on a table's facts (design section 5): what the draft of a new table must show of itself before it is
used. Each is measured on the stored table and on the statements that the draft gives.

`KEY_SPACES` says whose numbering a key is. Where the catalogue has no such file nothing is said of any, and the two
bounds that read it are not checked. That joining does no harm is no bound here: the join keeps a pair that is the only
tie between two sites and does not use it (section 6).
"""

# (pyarrow ships partial types)
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import duckdb
import yaml

from minetl.contracts.keys import record_id
from minetl.contracts.statement import STATEMENT_SCHEMA, Evidence, Invalid
from minetl.contracts.states import Named
from minetl.runner.catalogue import KEY_SPACES, Catalogue
from minetl.unify.choose import M_PER_DEGREE, point_function, quoted, view
from minetl.unify.held import literal
from minetl.unify.link import NAME_NOISE, load_noise, name_keys
from minetl.unify.map import box_of
from minetl.unify.mapping import Block, SourceMapping, TableMapping
from minetl.unify.select import ROW, open_table, shape

# the bounds' figures
FILLED = 0.999  # of the rows that are records have a key (design section 5)
INSIDE = 0.98  # of the points lie in the stated country (design section 5)
NAMES_LONG = (2, 120)  # characters of a name (design section 5) ...
NAMES_FIT = 0.98  # ... of this share of the filled cells: the share is the one of a column that parses
NAMES_MOSTLY = 0.5  # of the filled cells hold a letter, and of the records with a name have one that is their own
EXISTING = 0.9  # of the keys are there, and of those with a name or a position they agree (design section 5)
DISTANCE_M = 250.0  # the most that a model may give: `derivations.yaml`, and both curated mappings

NAMING = ("name", "working_name")  # the properties that a column is taken as `name` by


class FactBound(Named):
    """What a table's facts failed."""

    KEY = "key"
    POINTS = "points"
    NAMES = "names"
    KIND = "kind"
    KEY_SPACE = "key_space"
    UNLISTED = "unlisted_key_space"  # a gap: a key space gets its line by a change of the catalogue
    LANGUAGE = "language"
    COUNTRY = "country"
    DISTANCE = "distance"


@dataclass(frozen=True)
class Miss:
    bound: FactBound
    why: str
    column: str | None = None  # where it is one column's
    block: int | None = None  # where it is one block's


def key_space_sources(catalog: Path) -> dict[str, str] | None:
    """Each listed key space and its own source, or None where the catalogue lists none."""
    path = catalog / KEY_SPACES
    if not path.is_file():
        return None
    lines = cast("list[dict[str, str]]", yaml.safe_load(path.read_text()) or [])
    return {str(line["key_space"]): str(line["source"]) for line in lines}


def _records(block: Block, source: str, spaces: Mapping[str, str] | None) -> bool:
    """Whether the block's rows are its records: the key is of this source's own numbering, and no query shapes them."""
    own = spaces is None or spaces.get(block.record.key_space, source) == source
    return block.query is None and (own or block.record.lists)


def _held(con: duckdb.DuckDBPyConnection, block: Block, queries: Mapping[str, str]) -> tuple[int, int, int, int]:
    """The rows, those with a whole key, the different rows with each key, and the different keys."""
    relation = quoted(shape(con, block, queries))
    parts = [f"nullif(trim(CAST({quoted(k)} AS VARCHAR)), '')" for k in block.record.key]
    filled = " AND ".join(f"{p} IS NOT NULL" for p in parts)
    key = f"[{', '.join(parts)}]"
    [found] = con.execute(
        f"SELECT count(*), count(*) FILTER ({filled}),"
        f" count(DISTINCT ({key}, {ROW})) FILTER ({filled}),"
        f" count(DISTINCT {key}) FILTER ({filled}) FROM {relation}"
    ).fetchall()
    return found[0], found[1], found[2], found[3]


def _holds(found: tuple[int, int, int, int]) -> bool:
    rows, filled, pairs, keys = found
    return pairs == keys and filled >= FILLED * rows


def key_misses(
    source: str,
    table: str,
    mapping: SourceMapping,
    files: Mapping[str, Sequence[Path]],
    spaces: Mapping[str, str] | None,
    config: Mapping[str, str | int] | None = None,
) -> list[Miss]:
    """Where the rows of a block are its records: the key is filled on `FILLED` of them and no two share it. A table of
    the source's own numbering speaks of another's records where another table holds that key space's records."""
    said = mapping.tables[table]
    out: list[Miss] = []
    with open_table(files[table], config) as con:
        for n, block in enumerate(said.blocks):
            if block.record.key == [ROW] or not _records(block, source, spaces):
                continue
            found = _held(con, block, mapping.queries)
            if _holds(found) or _held_elsewhere(mapping, table, block.record.key_space, files, config):
                continue
            rows, filled, pairs, keys = found
            why = f"a key on {filled} of {rows} rows, {keys} keys for {pairs}: the row's own hash is the key"
            out.append(Miss(FactBound.KEY, why, block=n))
    return out


def _held_elsewhere(
    mapping: SourceMapping,
    table: str,
    key_space: str,
    files: Mapping[str, Sequence[Path]],
    config: Mapping[str, str | int] | None,
) -> bool:
    """Whether another table of the source holds the records of `key_space`, one a row."""
    for name, said in mapping.tables.items():
        blocks = [b for b in said.blocks if b.record.key_space == key_space and b.query is None]
        if name == table or name not in files or not blocks:
            continue
        with open_table(files[name], config) as con:
            if any(_holds(_held(con, b, mapping.queries)) for b in blocks):
                return True
    return False


def _name_misses(
    con: duckdb.DuckDBPyConnection, block: Block, queries: Mapping[str, str], columns: Sequence[str]
) -> list[Miss]:
    out: list[Miss] = []
    relation = quoted(shape(con, block, queries))
    key = ", ".join(quoted(k) for k in block.record.key)
    for column in columns:
        value = f"nullif(trim(CAST({quoted(column)} AS VARCHAR)), '')"
        [(filled, long, lettered, distinct, records)] = con.execute(
            f"SELECT count(v), count(v) FILTER (length(v) BETWEEN {NAMES_LONG[0]} AND {NAMES_LONG[1]}),"
            r" count(v) FILTER (regexp_matches(v, '\p{L}')), count(DISTINCT v),"
            f" count(DISTINCT k) FILTER (v IS NOT NULL) FROM (SELECT {value} AS v, [{key}] AS k FROM {relation})"
        ).fetchall()
        if not filled:
            continue
        if long < NAMES_FIT * filled or lettered <= NAMES_MOSTLY * filled or distinct <= NAMES_MOSTLY * records:
            why = (
                f"{column} does not read as names: of {filled} cells {long} of the length, {lettered} with a letter,"
                f" {distinct} different for {records} records"
            )
            out.append(Miss(FactBound.NAMES, why, column))
    return out


def _points_miss(con: duckdb.DuckDBPyConnection, statements: Path, country: str | None) -> Miss | None:
    fault = f"json_extract_string(evidence, '$.{Evidence.INVALID}')"
    # a geometry that no system places, or that cannot be read, lies in no country either
    nowhere = (Invalid.OUTSIDE_COUNTRY, Invalid.OFF_THE_GLOBE, Invalid.NO_CRS, Invalid.NOT_A_GEOMETRY)
    outside = f"{fault} IN ({', '.join(map(literal, nowhere))})"
    [(points, out)] = con.execute(
        f"SELECT count(*) FILTER (geometry_wkb IS NOT NULL OR {outside}), count(*) FILTER ({outside})"
        f" FROM read_parquet({literal(str(statements))})"
    ).fetchall()
    if points and not country:
        return Miss(FactBound.POINTS, f"{points} points, and no country is stated")
    if points and points - out < INSIDE * points:
        return Miss(FactBound.POINTS, f"{out} of {points} points lie outside {country}")
    return None


def primary(tag: str) -> str:
    """The language or the country that a tag such as `en-AU` or `au-qld` names, as the bounds compare them."""
    return tag.split("-")[0].casefold()


def _stated_misses(catalog: Path, source: str, said: TableMapping) -> list[Miss]:
    """Language, country and distance, as the draft states them."""
    entry = Catalogue(catalog).raw_entry(source)
    out: list[Miss] = []
    for bound, given, known in (
        (FactBound.LANGUAGE, said.lang, entry.get("language")),
        (FactBound.COUNTRY, said.country, entry.get("country")),
    ):
        if given and known and primary(given) != primary(str(known)):
            out.append(Miss(bound, f"`{given}`, and the catalogue says `{known}`"))
    if said.country and box_of(catalog, said) is None:
        out.append(Miss(FactBound.COUNTRY, f"`{said.country}` has no box to hold points against"))
    near, copied = said.distance_m, said.copied_m
    if (near or 0) > DISTANCE_M or (copied or 0) > min(DISTANCE_M, DISTANCE_M if near is None else near):
        out.append(Miss(FactBound.DISTANCE, f"distance_m {near}, copied_m {copied}: at most {DISTANCE_M:g} m"))
    return out


def _kind_misses(said: TableMapping, meant: Mapping[str, Sequence[str]]) -> list[Miss]:
    """Most of a block's columns that the vocabulary gave a meaning are properties of its kind."""
    out: list[Miss] = []
    for block in said.blocks:
        kind = block.record.kind
        of = [meant[c] for c in block.columns if meant.get(c)]
        fit = sum(any(p.split(".")[0] == kind for p in ids) for ids in of)
        if of and fit <= NAMES_MOSTLY * len(of):
            out.append(Miss(FactBound.KIND, f"{fit} of {len(of)} columns mean a property of a {kind}"))
    return out


def _space_misses(
    con: duckdb.DuckDBPyConnection,
    catalog: Path,
    source: str,
    table: str,
    mapping: SourceMapping,
    spaces: Mapping[str, str],
    statements: Mapping[tuple[str, str], Path],
) -> list[Miss]:
    """A key space that is not listed, and one of another source whose records these are not."""
    out: list[Miss] = []
    said = mapping.tables[table]
    for block in said.blocks:
        space = block.record.key_space
        if (owner := spaces.get(space)) is None:
            out.append(Miss(FactBound.UNLISTED, f"the key space {space} has no line in {KEY_SPACES}"))
            continue
        if owner == source:
            continue
        theirs = [p for (s, _), p in statements.items() if s == owner]
        keys, there, compared, agreed = _agreement(con, catalog, statements[source, table], theirs, block, said)
        shown = compared > 0 and agreed >= EXISTING * compared
        if not compared:  # keys alone say nothing: another table of the source has to show the numbering is meant
            shown = _a_sibling_agrees(con, catalog, source, table, space, mapping, statements, theirs)
        if there < EXISTING * keys or not shown:
            why = f"{there} of {keys} keys are records of {owner}, and {agreed} of {compared} agree"
            out.append(Miss(FactBound.KEY_SPACE, why))
    return out


def _a_sibling_agrees(
    con: duckdb.DuckDBPyConnection,
    catalog: Path,
    source: str,
    table: str,
    space: str,
    mapping: SourceMapping,
    statements: Mapping[tuple[str, str], Path],
    theirs: Sequence[Path],
) -> bool:
    """Whether another table of the source speaks of records of `space` that agree with their own source's."""
    for name, said in mapping.tables.items():
        if name == table or (source, name) not in statements:
            continue
        for block in (b for b in said.blocks if b.record.key_space == space):
            _, _, compared, agreed = _agreement(con, catalog, statements[source, name], theirs, block, said)
            if compared and agreed >= EXISTING * compared:
                return True
    return False


def _agreement(
    con: duckdb.DuckDBPyConnection,
    catalog: Path,
    statements: Path,
    theirs: Sequence[Path],
    block: Block,
    said: TableMapping,
) -> tuple[int, int, int, int]:
    """Of the records that a block speaks of: how many there are, how many are records of the key space's own source,
    how many of those both sides give a name or a position, and how many agree."""
    start = record_id(block.record.kind, block.record.key_space, "-")[:-1]
    view(con, "mine", [statements], STATEMENT_SCHEMA)
    view(con, "theirs", theirs or STATEMENT_SCHEMA.empty_table(), STATEMENT_SCHEMA)
    for side in ("mine", "theirs"):
        _said_of(con, catalog, side, start, said.lang)
    near = said.distance_m if said.distance_m is not None else DISTANCE_M
    metres = (
        f"sqrt(pow((a.at.lat - b.at.lat) * {M_PER_DEGREE!r}, 2) + pow((a.at.lon - b.at.lon)"
        f" * {M_PER_DEGREE!r} * cos(radians((a.at.lat + b.at.lat) / 2)), 2))"
    )
    [(keys, there)] = con.execute(
        "SELECT count(DISTINCT id), count(DISTINCT id) FILTER (id IN (SELECT id FROM theirs_said)) FROM mine_said"
    ).fetchall()
    [(compared, agreed)] = con.execute(
        "SELECT count(DISTINCT id), count(DISTINCT id) FILTER (same) FROM ("
        f" SELECT a.id, bool_or(a.name = b.name OR {metres} <= {near!r}) AS same FROM mine_said a"
        " JOIN theirs_said b ON a.id = b.id AND (a.name IS NOT NULL AND b.name IS NOT NULL"
        " OR a.at IS NOT NULL AND b.at IS NOT NULL) GROUP BY a.id)"
    ).fetchall()
    return keys, there, compared, agreed


def _said_of(con: duckdb.DuckDBPyConnection, catalog: Path, side: str, start: str, lang: str | None) -> None:
    """`<side>_said`: each record of the key space that `side` speaks of, with the keys of its names and its points."""
    point_function(con)
    noise = load_noise(catalog) if (catalog / NAME_NOISE).is_file() else {}
    of = f"FROM {side} WHERE starts_with(record_id, {literal(start)})"
    named = ", ".join(map(literal, NAMING))
    con.execute(
        f"CREATE OR REPLACE TEMP TABLE {side}_names AS SELECT record_id, text AS name,"
        f" CAST({'NULL' if lang is None else literal(lang)} AS VARCHAR) AS lang {of} AND property IN ({named})"
    )
    keyed = name_keys(con, con.execute(f"SELECT name, lang FROM {side}_names").to_arrow_table(), noise)
    con.execute(f"CREATE OR REPLACE TEMP TABLE {side}_keys AS {keyed}")
    con.execute(
        f"CREATE OR REPLACE TEMP TABLE {side}_said AS"
        f" SELECT n.record_id AS id, k.name_key AS name, NULL AS at FROM {side}_names n"
        f" JOIN {side}_keys k ON k.name = n.name UNION ALL"
        f" SELECT record_id, NULL, minetl_point(geometry_wkb) {of} AND geometry_wkb IS NOT NULL AND NOT is_invalid"
        f" UNION ALL SELECT DISTINCT record_id, NULL, NULL {of}"
    )


def misses(
    *,
    catalog: Path,
    source: str,
    table: str,
    mapping: SourceMapping,
    files: Mapping[str, Sequence[Path]],
    statements: Mapping[tuple[str, str], Path],
    meant: Mapping[str, Sequence[str]] | None = None,
    config: Mapping[str, str | int] | None = None,
) -> list[Miss]:
    """What the facts of one table fail. `files` are the stored parts of the source's tables, `statements` what each
    table gives, `meant` the properties that the vocabulary's answers say each column means; without it the kind is not
    checked."""
    said = mapping.tables[table]
    spaces = key_space_sources(catalog)
    out = _stated_misses(catalog, source, said)
    if meant is not None:
        out += _kind_misses(said, meant)
    out += key_misses(source, table, mapping, files, spaces, config)
    with open_table(files[table], config) as con:
        for block in said.blocks:
            columns = [c for c, r in block.columns.items() if set(r.is_) & set(NAMING)]
            out += _name_misses(con, block, mapping.queries, columns)
    with duckdb.connect(config=dict(config or {})) as con:
        if miss := _points_miss(con, statements[source, table], said.country):
            out.append(miss)
        if spaces is not None:
            out += _space_misses(con, catalog, source, table, mapping, spaces, statements)
    return out
