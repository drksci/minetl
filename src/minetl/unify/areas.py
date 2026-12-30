"""The layer's steps after the join (design section 10): the bucket of a source, the choice of an area, slice by
slice, the putting together of an area's files, and `check`.

Each function reads and writes files. `in_child` runs one in a process of its own, so that its memory is its own, is
given back when it ends and can be said of it.
"""

# (pyarrow ships partial types)
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false, reportMissingTypeStubs=false

from __future__ import annotations

import hashlib
import multiprocessing
import resource
import shutil
import sys
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any, NamedTuple

import duckdb
import pyarrow as pa

from minetl.contracts.keys import unify_id
from minetl.contracts.metadata import META_CONTENT
from minetl.contracts.sizes import ROW_GROUP_ROWS
from minetl.contracts.statement import Evidence, Invalid
from minetl.contracts.states import Named
from minetl.contracts.types import UnifyTable
from minetl.core.arrow import write_parquet
from minetl.core.errors import MinetlError
from minetl.unify.choose import CELL_ORDER, CELL_SCHEMA, cells
from minetl.unify.held import literal
from minetl.unify.kinds import KIND_ORDER, kind_schema, kind_table
from minetl.unify.link import _RANK  # pyright: ignore[reportPrivateUsage]
from minetl.unify.matching import connect, file_sha, written
from minetl.unify.model import Ontology
from minetl.unify.select import time_limited
from minetl.unify.slices import slice_count, slice_members, together

# what a kind's table says of where its thing's values are from, after the vocabulary's columns
SOURCES_SCHEMA = pa.schema([("sources", pa.list_(pa.string())), ("source", pa.string()), ("licence", pa.string())])
CHECK_SCHEMA = pa.schema(
    [
        ("id", pa.string()),
        ("name", pa.string()),
        ("subject", pa.string()),
        ("figure", pa.float64()),
        ("bound", pa.float64()),
        ("is_met", pa.bool_()),
    ]
)


class CheckName(Named):
    """The checks and measures of a build."""

    STATEMENT_IDS_REPEATED = "statement_ids_repeated"  # of a source
    TERMS_NOT_IN_VOCABULARY = "terms_not_in_vocabulary"  # of a source
    RECORDS_WITH_NO_THING = "records_with_no_thing"  # of a source
    THINGS = "things"  # of a kind; kinds are never added up, as a production item repeats its period's event
    LINKS_USED = "links_used"  # by method
    LINKS_UNUSED = "links_unused"  # by reason


class StepError(MinetlError):
    """A step failed in its own process; the message is ours or the class of the error, and quotes no data."""


def own_peak() -> int:
    """This process's peak memory in bytes. macOS gives bytes, Linux kilobytes."""
    used = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return used if sys.platform == "darwin" else used * 1024


def _guarded(fn: Callable[..., Any], args: tuple[Any, ...]) -> tuple[bool, Any, int]:
    try:
        return True, fn(*args), own_peak()
    except MinetlError as error:
        return False, str(error), own_peak()
    except Exception as error:  # a publisher's values may be in its message
        return False, type(error).__name__, own_peak()


def in_child(fn: Callable[..., Any], *args: Any) -> tuple[Any, int]:
    """`fn(*args)` in a new process: its result and that process's peak memory in bytes."""
    context = multiprocessing.get_context("forkserver")
    context.set_forkserver_preload([__name__])
    with ProcessPoolExecutor(max_workers=1, mp_context=context) as pool:
        ok, result, peak = pool.submit(_guarded, fn, args).result()
    if not ok:
        raise StepError(result)
    return result, peak


def _files(paths: Sequence[Path]) -> str:
    return f"read_parquet([{', '.join(literal(str(p)) for p in paths)}])"


def swap(new: Path, folder: Path) -> None:
    """`new` in place of `folder`."""
    old = folder.with_name(f"{folder.name}.old")
    shutil.rmtree(old, ignore_errors=True)
    if folder.exists():
        folder.rename(old)
    new.rename(folder)
    shutil.rmtree(old, ignore_errors=True)


def bucket(statements: Path, own: Path, folder: Path, config: Mapping[str, Any], seconds: float) -> dict[str, Any]:
    """The statements of one source by the area of each thing, and its members there: `<folder>/<area>/statements`
    and `members`. `own` holds `id, thing_id, area` of the records that the source speaks of. A statement of a record
    that makes no thing is in no area. `area -> (hash of the statements, hash of the members)`."""
    new = folder.with_name(f"{folder.name}.new")
    shutil.rmtree(new, ignore_errors=True)
    new.mkdir(parents=True)
    with connect(config) as con, time_limited(con, seconds):
        con.execute(f"CREATE TEMP TABLE own AS SELECT * FROM {_files([own])}")
        areas = [str(a) for (a,) in con.execute("SELECT DISTINCT area FROM own ORDER BY area").fetchall()]
        out: dict[str, Any] = {}
        for area in areas:
            held = written(
                con,
                f"SELECT s.* FROM {_files([statements])} s SEMI JOIN (SELECT id FROM own WHERE area ="
                f' {literal(area)}) o ON o.id = s.record_id ORDER BY record_id, "property", s.id',
                new / area / "statements.parquet",
            )
            members = written(
                con,
                f"SELECT id, thing_id FROM own WHERE area = {literal(area)} ORDER BY id",
                new / area / "members.parquet",
            )
            out[area] = (held, members)
    swap(new, folder)
    return out


def targets_of(statements: Sequence[Path], member: Path, out: Path, config: Mapping[str, Any], seconds: float) -> str:
    """The thing of every record that the statements refer to."""
    with connect(config) as con, time_limited(con, seconds):
        return written(
            con,
            f"SELECT id, thing_id FROM {_files([member])} SEMI JOIN (SELECT ref_id AS id FROM {_files(statements)}"
            " WHERE ref_id IS NOT NULL) USING (id) ORDER BY id",
            out,
        )


def count_slices(members: Sequence[Path], things: int, config: Mapping[str, Any]) -> int:
    with connect(config) as con:
        return slice_count(con, list(members), things=things)


def _sources_schema(ontology: Ontology, kind: str) -> pa.Schema:
    return pa.schema([*kind_schema(ontology, kind), *SOURCES_SCHEMA])


def choose_slice(
    statements: Sequence[Path],
    members: Sequence[Path],
    targets: Path,
    ontology: Ontology,
    conditions: Mapping[str, Sequence[str]],
    number: int,
    things: int,
    folder: Path,
    config: Mapping[str, Any],
    seconds: float,
) -> list[str]:
    """The `cell` rows and the kinds' tables of one slice of an area, as `<folder>/<facet>-<number>.parquet`; the
    kinds it wrote."""
    folder.mkdir(parents=True, exist_ok=True)
    with connect(config) as con, time_limited(con, seconds):
        mine = folder / f"members-{number}.parquet"
        con.register("slice", slice_members(con, list(members), number, things=things))
        written(con, "SELECT * FROM slice ORDER BY id", mine)
        chosen = folder / f"cell-{number}.parquet"
        _stream(chosen, CELL_SCHEMA, cells(con, ontology, statements=statements, members=[mine], targets=[targets]))
        con.register(
            "conditions",
            pa.table(
                {
                    "source": pa.array(list(conditions), pa.string()),
                    "conditions": pa.array([list(c) for c in conditions.values()], pa.list_(pa.string())),
                }
            ),
        )
        # a thing's sources are those of its statements; its licence is the most restrictive of theirs
        con.execute(f"""
            CREATE TEMP TABLE thing_sources AS
            SELECT thing_id, list_sort(list(DISTINCT source)) AS sources,
                   CASE WHEN count(DISTINCT source) = 1 THEN min(source) END AS source,
                   max({{'rank': {_RANK}, 'licence': licence}}).licence AS licence
            FROM (
                SELECT m.thing_id, s.source, s.licence, coalesce(c.conditions, []) AS conditions
                FROM {_files(statements)} s JOIN {_files([mine])} m ON m.id = s.record_id
                LEFT JOIN conditions c USING (source)
            ) GROUP BY thing_id
        """)
        found = con.execute(f"SELECT DISTINCT split_part(id, ':', 3) FROM {_files([mine])} ORDER BY 1").fetchall()
        kinds = [str(k) for (k,) in found if str(k) in ontology.classes]
        for kind in kinds:
            plain = folder / f"plain-{number}.parquet"
            _stream(
                plain,
                kind_schema(ontology, kind),
                kind_table(
                    con, ontology, kind, statements=statements, members=[mine], targets=[targets], cells=[chosen]
                ),
            )
            written(
                con,
                f"SELECT k.*, t.sources, t.source, t.licence FROM {_files([plain])} k"
                ' LEFT JOIN thing_sources t ON t.thing_id = k."id" ORDER BY k."id"',
                folder / f"{kind}-{number}.parquet",
                _sources_schema(ontology, kind),
            )
            plain.unlink()
    return kinds


def _stream(path: Path, schema: pa.Schema, reader: pa.RecordBatchReader) -> None:
    write_parquet(path, schema, reader, {}, row_group_size=ROW_GROUP_ROWS)


class Made(NamedTuple):
    """A file of an area: its hash and its rows."""

    sha: str
    rows: int


def assemble(
    folder: Path,
    slices: int,
    ontology: Ontology,
    kinds: Sequence[str],
    cell_facet: str,
    out: Mapping[str, Path],
    meta: Mapping[str, str],
    config: Mapping[str, Any],
    seconds: float,
) -> dict[str, Made]:
    """An area's files from those of its slices, one slice's too, so that their bytes follow from their rows alone.
    `out` is `facet -> file` for `cell` and every kind: a facet with no rows has no file. Each file is written beside
    its place and moved there when all are written."""
    made: dict[str, Made] = {}
    parts: dict[str, Path] = {}
    with connect(config) as con, time_limited(con, seconds):
        for facet, path in out.items():
            found = [folder / f"{facet}-{n}.parquet" for n in range(slices)]
            found = [f for f in found if f.exists()]
            if (facet != cell_facet and facet not in kinds) or not found:
                continue
            schema, order = (
                (CELL_SCHEMA, CELL_ORDER) if facet == cell_facet else (_sources_schema(ontology, facet), KIND_ORDER)
            )
            path.parent.mkdir(parents=True, exist_ok=True)
            part = path.with_name(f"{path.name}.part")
            content, rows = _content(con, found)
            if not rows:
                continue
            reader = together(con, found, schema, order)
            write_parquet(part, schema, reader, {**meta, META_CONTENT: content}, row_group_size=ROW_GROUP_ROWS)
            parts[facet] = part
            made[facet] = Made(file_sha(part), rows)
    for facet, path in out.items():
        if facet in parts:
            parts[facet].replace(path)
        else:
            path.unlink(missing_ok=True)
    return made


def _content(con: duckdb.DuckDBPyConnection, found: Sequence[Path]) -> tuple[str, int]:
    """A hash of the rows that does not hang on how they were cut into slices, and their number."""
    [(total, count)] = con.execute(
        f"SELECT coalesce(sum(hash(r)::HUGEINT), 0), count(*) FROM {_files(found)} r"
    ).fetchall()
    return hashlib.sha256(f"{count}-{total}".encode()).hexdigest(), int(count)


def check(
    statements: Mapping[str, Path],
    records: Mapping[str, Sequence[Path]],
    member: Path,
    link: Path,
    out: Path,
    meta: Mapping[str, str],
    config: Mapping[str, Any],
    seconds: float,
) -> Made:
    """The `check` rows of a build: counts, each with its bound where one holds it."""
    rows: list[dict[str, Any]] = []

    def row(name: CheckName, subject: str, figure: float, bound: float | None = None) -> None:
        met = None if bound is None else figure <= bound
        keys = {"name": str(name), "subject": subject}
        rows.append(
            {"id": unify_id(UnifyTable.CHECK, keys), **keys, "figure": float(figure), "bound": bound, "is_met": met}
        )

    not_a_term = literal(Invalid.NOT_A_TERM)
    with connect(config) as con, time_limited(con, seconds):
        for source, path in sorted(statements.items()):
            [(repeated, terms)] = con.execute(
                f"SELECT count(id) - count(DISTINCT id), count(*) FILTER (json_extract_string(evidence,"
                f" {literal(f'$.{Evidence.INVALID}')}) = {not_a_term}) FROM {_files([path])}"
            ).fetchall()
            row(CheckName.STATEMENT_IDS_REPEATED, source, repeated, 0)
            row(CheckName.TERMS_NOT_IN_VOCABULARY, source, terms, 0)
        for source, files in sorted(records.items()):
            [(lost,)] = con.execute(
                f"SELECT count(DISTINCT record_id) FROM {_files(files)} r"
                f" ANTI JOIN {_files([member])} m ON m.id = r.record_id"
            ).fetchall()
            row(CheckName.RECORDS_WITH_NO_THING, source, lost)
        counted = (
            (
                CheckName.THINGS,
                f"SELECT split_part(thing_id, ':', 3), count(DISTINCT thing_id) FROM {_files([member])}",
            ),
            (CheckName.LINKS_USED, f"SELECT method, count(*) FROM {_files([link])} WHERE used"),
            (CheckName.LINKS_UNUSED, f"SELECT unused_reason, count(*) FROM {_files([link])} WHERE NOT used"),
        )
        for name, query in counted:
            for subject, figure in con.execute(f"{query} GROUP BY 1 ORDER BY 1").fetchall():
                row(name, str(subject), figure)
    table = pa.Table.from_pylist(rows, CHECK_SCHEMA)
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_name(f"{out.name}.part")
    write_parquet(part, CHECK_SCHEMA, table.to_batches(), {**meta}, row_group_size=ROW_GROUP_ROWS)
    part.replace(out)
    return Made(file_sha(out), len(rows))
