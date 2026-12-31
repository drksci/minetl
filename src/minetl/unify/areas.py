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
import os
import resource
import sys
import threading
import traceback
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
from minetl.unify.held import files_of, literal
from minetl.unify.kinds import KIND_ORDER, kind_schema, kind_table
from minetl.unify.link import _RANK  # pyright: ignore[reportPrivateUsage]
from minetl.unify.matching import connect, file_sha, written
from minetl.unify.model import Ontology
from minetl.unify.select import time_limited
from minetl.unify.slices import slice_count, slice_members, together

# what a kind's table says of where its thing's values are from, after the vocabulary's columns
SOURCES_SCHEMA = pa.schema([("sources", pa.list_(pa.string())), ("source", pa.string()), ("licence", pa.string())])
_STAMPED = "input_hash"  # the statement column that names the inputs of the step that made a row
# the files of a bucket
STATEMENTS = "statements.parquet"
MEMBERS = "members.parquet"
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


_OURS = Path(__file__).parents[1]  # the package


class StepError(MinetlError):
    """A step failed in its own process; the message is ours, or says where in our code, and quotes no data."""


def own_peak() -> int:
    """This process's peak memory in bytes. macOS gives bytes, Linux kilobytes."""
    used = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return used if sys.platform == "darwin" else used * 1024


def where(error: Exception, ours: Path = _OURS) -> str:
    """The class of an error and the last line of our own code that it passed, with nothing of a publisher's data:
    its message may quote values, so none of it is said but a missing key that the line itself writes."""
    said = type(error).__name__
    frames = [f for f in traceback.extract_tb(error.__traceback__) if Path(f.filename).is_relative_to(ours)]
    if not frames:
        return said
    last = frames[-1]
    key = error.args[0] if isinstance(error, KeyError) and error.args else None
    if isinstance(key, str) and any(f"{mark}{key}{mark}" in (last.line or "") for mark in ("'", '"')):
        said = f"{said} {key!r}"
    return f"{said} at {Path(last.filename).relative_to(ours)}:{last.lineno}"


def _guarded(fn: Callable[..., Any], args: tuple[Any, ...]) -> tuple[bool, Any, int]:
    try:
        return True, fn(*args), own_peak()
    except MinetlError as error:
        return False, str(error), own_peak()
    except Exception as error:  # a publisher's values may be in its message
        return False, where(error), own_peak()


def _end_with_the_run() -> None:
    """End this process when the one that asked for it is gone: a killed run's step must not go on writing."""
    if (parent := multiprocessing.parent_process()) is not None:
        threading.Thread(target=lambda: (parent.join(), os._exit(1)), daemon=True).start()


def in_child(fn: Callable[..., Any], *args: Any) -> tuple[Any, int]:
    """`fn(*args)` in a new process: its result and that process's peak memory in bytes."""
    context = multiprocessing.get_context("forkserver")
    context.set_forkserver_preload([__name__])
    with ProcessPoolExecutor(max_workers=1, mp_context=context, initializer=_end_with_the_run) as pool:
        ok, result, peak = pool.submit(_guarded, fn, args).result()
    if not ok:
        raise StepError(result)
    return result, peak


def bucket(statements: Path, own: Path, folder: Path, config: Mapping[str, Any], seconds: float) -> dict[str, Any]:
    """The statements of one source by the area of each thing, and its members there: `<folder>/<area>/statements`
    and `members`. `own` holds `id, thing_id, area` of the records that the source speaks of. A statement of a record
    that makes no thing is in no area. The input hash of the step that made a statement is left out: the choice reads
    none, and the same statements give the same file. `area -> (hash of the statements, hash of the members, the kinds
    of its members)`."""
    with connect(config) as con, time_limited(con, seconds):
        con.execute(f"CREATE TEMP TABLE own AS SELECT * FROM {files_of([own])}")
        areas = [str(a) for (a,) in con.execute("SELECT DISTINCT area FROM own ORDER BY area").fetchall()]
        out: dict[str, Any] = {}
        for area in areas:
            held = written(
                con,
                f"SELECT s.* EXCLUDE ({_STAMPED}) FROM {files_of([statements])} s SEMI JOIN (SELECT id FROM own"
                f' WHERE area = {literal(area)}) o ON o.id = s.record_id ORDER BY record_id, "property", s.id',
                folder / area / STATEMENTS,
            )
            members = written(
                con,
                f"SELECT id, thing_id FROM own WHERE area = {literal(area)} ORDER BY id",
                folder / area / MEMBERS,
            )
            kinds = con.execute(
                f"SELECT DISTINCT split_part(id, ':', 3) FROM own WHERE area = {literal(area)} ORDER BY 1"
            ).fetchall()
            out[area] = (held, members, [str(kind) for (kind,) in kinds])
    return out


def targets_of(statements: Sequence[Path], member: Path, out: Path, config: Mapping[str, Any], seconds: float) -> str:
    """The thing of every record that the statements refer to."""
    with connect(config) as con, time_limited(con, seconds):
        return written(
            con,
            f"SELECT id, thing_id FROM {files_of([member])} SEMI JOIN (SELECT ref_id AS id FROM {files_of(statements)}"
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
                FROM {files_of(statements)} s JOIN {files_of([mine])} m ON m.id = s.record_id
                LEFT JOIN conditions c USING (source)
            ) GROUP BY thing_id
        """)
        found = con.execute(f"SELECT DISTINCT split_part(id, ':', 3) FROM {files_of([mine])} ORDER BY 1").fetchall()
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
                f"SELECT k.*, t.sources, t.source, t.licence FROM {files_of([plain])} k"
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
    `out` is `facet -> file` for `cell` and every kind: a facet with no rows has no file."""
    made: dict[str, Made] = {}
    with connect(config) as con, time_limited(con, seconds):
        for facet, path in out.items():
            found = [folder / f"{facet}-{n}.parquet" for n in range(slices)]
            found = [f for f in found if f.exists()]
            if (facet != cell_facet and facet not in kinds) or not found:
                continue
            schema, order = (
                (CELL_SCHEMA, CELL_ORDER) if facet == cell_facet else (_sources_schema(ontology, facet), KIND_ORDER)
            )
            content, rows = _content(con, found)
            if not rows:
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            reader = together(con, found, schema, order)
            write_parquet(path, schema, reader, {**meta, META_CONTENT: content}, row_group_size=ROW_GROUP_ROWS)
            made[facet] = Made(file_sha(path), rows)
    return made


def _content(con: duckdb.DuckDBPyConnection, found: Sequence[Path]) -> tuple[str, int]:
    """A hash of the rows that does not hang on how they were cut into slices, and their number."""
    [(total, count)] = con.execute(
        f"SELECT coalesce(sum(hash(r)::HUGEINT), 0), count(*) FROM {files_of(found)} r"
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
                f" {literal(f'$.{Evidence.INVALID}')}) = {not_a_term}) FROM {files_of([path])}"
            ).fetchall()
            row(CheckName.STATEMENT_IDS_REPEATED, source, repeated, 0)
            row(CheckName.TERMS_NOT_IN_VOCABULARY, source, terms, 0)
        for source, files in sorted(records.items()):
            [(lost,)] = con.execute(
                f"SELECT count(DISTINCT record_id) FROM {files_of(files)} r"
                f" ANTI JOIN {files_of([member])} m ON m.id = r.record_id"
            ).fetchall()
            row(CheckName.RECORDS_WITH_NO_THING, source, lost)
        counted = (
            (
                CheckName.THINGS,
                f"SELECT split_part(thing_id, ':', 3), count(DISTINCT thing_id) FROM {files_of([member])}",
            ),
            (CheckName.LINKS_USED, f"SELECT method, count(*) FROM {files_of([link])} WHERE used"),
            (CheckName.LINKS_UNUSED, f"SELECT unused_reason, count(*) FROM {files_of([link])} WHERE NOT used"),
        )
        for name, query in counted:
            for subject, figure in con.execute(f"{query} GROUP BY 1 ORDER BY 1").fetchall():
                row(name, str(subject), figure)
    table = pa.Table.from_pylist(rows, CHECK_SCHEMA)
    out.parent.mkdir(parents=True, exist_ok=True)
    write_parquet(out, CHECK_SCHEMA, table.to_batches(), {**meta}, row_group_size=ROW_GROUP_ROWS)
    return Made(file_sha(out), len(rows))
