"""The loop of `unify` (design sections 5 and 10): try the applied changes again, find the gaps, make the proposals of
the answers on record, try them, and keep the `change` rows. It asks nobody anything: what is open is counted for `ask`.

It runs where there is an answer to a `table` or a `code` question on record, or an applied change. It does its work
only when something that it reads has changed: what it read and what it then said is kept in the work folder, and can
be lost.
"""

from __future__ import annotations

import asyncio
import json
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

import pyarrow.parquet as pq
from pydantic import BaseModel

from minetl.contracts.errors import ContractError
from minetl.contracts.metadata import META_CONTENT
from minetl.contracts.paths import table_resource, tables_prefix
from minetl.contracts.types import ChangeOperation, ChangeState
from minetl.runner.catalogue import Catalogue
from minetl.store.files import Files, FsFiles
from minetl.store.tables import part_paths
from minetl.unify.answers import Agreed, Score, agreed, precision, scores
from minetl.unify.areas import in_child
from minetl.unify.ask import about, listed, measure, profiles
from minetl.unify.calls import Call, CallBook
from minetl.unify.changes import Change, write
from minetl.unify.choose import ID_SCHEMA
from minetl.unify.columns import Column
from minetl.unify.facts import KEY_SPACES
from minetl.unify.gaps import Gap, gaps, stale
from minetl.unify.map import map_table
from minetl.unify.matching import members_of
from minetl.unify.names import CallState, QuestionKind
from minetl.unify.opening import Opening
from minetl.unify.profile import stated
from minetl.unify.score import Judge
from minetl.unify.settings import FILE as SETTINGS_FILE
from minetl.unify.settings import Settings
from minetl.unify.steps import CHANGES, LAYER, MAP, changes_of, duckdb_config, layer_sources, mapped_sources
from minetl.unify.trial import BOUNDS, Golden, Inputs, Layer, Proposal, Table, build, live, retry, settle
from minetl.unify.vocabulary import DEFINITIONS, Vocabulary, present

Log = Callable[[str], None]
GAPS = "gaps.json"  # in the store's root: the words that the built layer lacks a term for, which `ask` asks about
STATE = "loop.json"  # in the layer's work folder: what the last loop read, and what it said
_UNDO_RUN = "-undo"  # after a run's id: the run of the rows that take back and try again
_DRAFTS = (QuestionKind.TABLE, QuestionKind.CODE)  # the kinds whose answers give proposals
# the golden facts that every trial is given. None are kept where the package can read them: they stand with the tests
GOLDEN: Golden | None = None
Measure = Callable[[dict[str, Score]], dict[str, float]]  # `answers.precision`


class MovedError(ContractError):
    """The `change` rows were written by another run while this one tried its own."""


@dataclass
class Looped:
    """What the loop says of itself: counts and subjects."""

    applied: int = 0  # proposals that this run applied
    waiting: int = 0
    refused: int = 0
    undone: list[str] = field(default_factory=lambda: [])  # `subject (bounds)`, of this run
    persons: list[str] = field(default_factory=lambda: [])  # a person's rows that fail, which stand
    queries: dict[str, int] = field(default_factory=lambda: {})  # by `source:table`: what no proposal can hold
    open: int = 0  # questions for `ask`


class _State(BaseModel):
    """What the last loop read, and what it said."""

    read: str
    said: Looped


def answered_sources(calls: Sequence[Call]) -> list[str]:
    """The sources that a question on record shows: those whose columns the answers are about."""
    found: set[str] = set()
    for call in calls:
        evidence = (call.shown or {}).get("evidence", {})
        if call.kind == QuestionKind.TABLE:
            found.add(str(evidence.get("table", {}).get("source", "")))
        found |= {str(name).partition(":")[0] for name in evidence.get("tables", {})}
    return sorted(found - {""})


def loop_sources(catalog: Path, root: Path) -> list[str]:
    """The sources that have a mapping folder, an applied change or a question on record, and are not withdrawn."""
    rows = {r.subject.partition(":")[0] for r in live(changes_of(catalog)) if r.operation is ChangeOperation.MAP}
    found = set(mapped_sources(catalog)) | rows | set(answered_sources(CallBook(root).calls))
    known = Catalogue(catalog)
    return sorted(found - known.withdrawn)


def asked_gaps(root: Path) -> list[Gap]:
    path = root / GAPS
    return [Gap(**said) for said in json.loads(path.read_text())] if path.is_file() else []


def _replace_file(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{path.name}.part")
    part.write_text(text)
    part.replace(path)


def _digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest() if path.is_file() else ""


async def stored_tables(files: Files, catalogue: Catalogue, sources: Sequence[str]) -> list[Table]:
    out: list[Table] = []
    for source in sources:
        licence = catalogue.source(source).licence
        for name in sorted({table_resource(p) for p in await files.list(tables_prefix(source))}):
            parts = tuple(Path(local) for p in await part_paths(files, source, name) if (local := files.local_path(p)))
            out.append(Table(source, name, parts, licence))
    return out


def _seen(catalog: Path, sources: Sequence[str], tables: Sequence[Table], calls: Sequence[Call]) -> dict[str, object]:
    """All that the loop reads. Of a stored table: its rows' hash, and what its publisher says of each column."""

    def part(path: Path) -> list[object]:
        schema = pq.read_schema(path)
        meta = schema.metadata or {}
        rows = meta.get(META_CONTENT.encode(), b"").decode() or _digest(path)
        return [rows, [[f.name, str(f.type), asdict(stated(f))] for f in schema]]

    listed = [
        *sorted((catalog / DEFINITIONS).parent.rglob("*.yaml")),
        catalog / SETTINGS_FILE,
        catalog / KEY_SPACES,
        *sorted((catalog / "sources").rglob("*.yaml")),
        *sorted(p for p in (catalog / "mappings").glob("*/*") if p.is_file()),
    ]
    return {
        "changes": _digest(catalog / CHANGES),
        "files": [(str(p.relative_to(catalog)), _digest(p)) for p in listed],
        "tables": [(t.source, t.name, t.licence, [part(f) for f in t.files]) for t in tables],
        "calls": sorted(c.id for c in calls if c.state == CallState.ANSWERED),
        "versions": [MAP.version, BOUNDS],
        "sources": sorted(sources),
    }


def _name(seen: dict[str, object]) -> str:
    return sha256(json.dumps(seen, sort_keys=True, default=str).encode()).hexdigest()


def _lists(catalog: Path) -> Vocabulary:
    return replace(present(catalog), key_spaces=tuple(s.name for s in Catalogue(catalog).key_spaces))


def _in_scope(found: Agreed, tables: Sequence[Table]) -> list[Proposal]:
    """The proposals about the tables of this run, and each `add` that one of them names."""
    subjects = tuple(f"{t.source}:{t.name}" for t in tables)
    maps = [
        p
        for p in found.proposals
        if p.operation is ChangeOperation.MAP and any(p.subject == s or p.subject.startswith(f"{s}.") for s in subjects)
    ]
    said = " ".join(p.after or "" for p in maps)
    adds = [
        p for p in found.proposals if p.operation is ChangeOperation.ADD and f'"{p.subject.split(".")[-1]}"' in said
    ]
    return [*adds, *maps]


def run_loop(
    files: Files,
    catalog: Path,
    sources: Sequence[str],
    root: Path,
    work: Path,
    spill: Path,
    log: Log,
    now: datetime | None = None,
    measured_by: Measure | None = None,
    golden: Golden | None = None,
) -> Looped | None:
    """The loop, which proposes about the stored tables of `sources`. What is applied is tried over every table of the
    layer, whichever are asked for. The `change` rows are written whole, once, or not at all. None
    where there is nothing to do it with. Not to be called from inside an event loop."""
    now = now or datetime.now(UTC)
    book, stored = CallBook(root), changes_of(catalog)
    rows_live = live(stored)
    is_answered = any(c.state == CallState.ANSWERED and c.kind in _DRAFTS for c in book.calls)
    if not is_answered and not rows_live:
        return None
    catalogue = Catalogue(catalog)
    of_layer = set(sources) | set(layer_sources(catalog, stored))
    tables = asyncio.run(stored_tables(files, catalogue, sorted(of_layer - catalogue.withdrawn)))
    # named before the work: what is edited while it runs is new to the next one
    seen = _seen(catalog, sources, tables, book.calls)
    before = seen["changes"]
    state = work / LAYER / STATE
    if state.is_file() and (held := _State.model_validate_json(state.read_bytes())).read == _name(seen):
        return replace(held.said, applied=0, waiting=0, refused=0, undone=[])

    mapped = {r.subject.partition(":")[0] for r in rows_live if r.operation is ChangeOperation.MAP}
    asked = sorted((set(answered_sources(book.calls)) | mapped) - catalogue.withdrawn)
    settings = Settings.load(catalog)
    steps = asyncio.run(measure(files, catalogue, asked, settings, work, log))
    measured = profiles(steps, log)
    if measured.failed:  # a column that cannot be read is not one that has changed
        raise ContractError(f"profiles failed: {', '.join(sorted(measured.failed))}")
    columns: list[Column] = asyncio.run(listed(files, catalogue, asked, measured.columns))
    run = f"{now:%Y%m%dT%H%M%S%fZ}"
    config = duckdb_config(spill)
    done = Looped()
    (work / LAYER).mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work / LAYER) as scratch:

        def join(layer: Layer) -> Path:
            statements: dict[str, list[Path]] = {}
            for (source, _), path in sorted(layer.statements.items()):
                statements.setdefault(source, []).append(path)
            folder = Path(tempfile.mkdtemp(dir=scratch))
            if not any(pq.read_metadata(path).num_rows for paths in statements.values() for path in paths):
                pq.write_table(ID_SCHEMA.empty_table(), folder / "member.parquet")  # nothing states anything
                return folder / "member.parquet"
            return members_of(statements, layer.mappings, catalog, settings.confidence, folder, config)

        inputs = Inputs(
            catalog / DEFINITIONS,
            catalog,
            tuple(tables),
            map_table,
            Path(scratch),
            join=join,
            config=config,
            completes=True,
            golden=golden or GOLDEN,
        )
        asking: Callable[[Sequence[Gap]], Opening] | None = None
        if is_answered:  # with no answer on record there is nothing to propose, and no list is read
            described, lists = about(catalogue, asked), _lists(catalog)

            def opened(found: Sequence[Gap]) -> Opening:
                return Opening(columns, described, lists, settings, book.calls, found)

            asking = opened
            said = opened([])  # what the answers say a column means is read of no gap
            inputs = replace(
                inputs,
                meant={at: {c.name: [n for n, _ in said.meant(c)] for c in of} for at, of in said.tables.items()},
            )
        changed = stale(rows_live, columns)
        again = {s.row: s.profile for s in changed if s.profile is not None}
        retried = retry(inputs, stored, again, run + _UNDO_RUN, now)
        rows: list[Change] = [*stored, *retried.rows]
        inputs = replace(inputs, tables=tuple(t for t in tables if (t.source, t.name) not in retried.blocked))
        spaces = [s.name for s in catalogue.key_spaces]
        layer = build(inputs, rows)
        proposals: list[Proposal] = []
        if asking:
            first = asking(gaps(inputs.tables, layer, spaces, config, changed))
            found = agreed(first, catalog)
            proposals = _in_scope(found, [t for t in inputs.tables if t.source in sources])
            done.queries = dict(sorted(found.queries.items()))
            judge = Judge(catalog, tables, layer.ontology, config)
            counted = scores(first, judge, left_out=found.unsaid)
            for name, of in counted.items():
                log(f"precision {name}: {of.right} of {of.scored}")
            for note in judge.notes:
                log(note)
            inputs = replace(inputs, precision=(measured_by or precision)(counted))
        settled = settle(proposals, inputs=inputs, stored=rows, run=run, now=now)
        new = [*retried.rows, *settled.rows]
        left = gaps(inputs.tables, settled.layer, spaces, config)
        done.open = len(asking(left).questions()) if asking else 0

    if new:
        if _digest(catalog / CHANGES) != before:
            raise MovedError("another run has written `change` rows since this one read them; nothing is written")
        write([*stored, *new], catalog / CHANGES)
        seen["changes"] = _digest(catalog / CHANGES)
    _replace_file(root / GAPS, json.dumps([asdict(g) for g in left if g.value is not None and g.column is not None]))

    by_id = {r.id: r for r in rows}
    done.applied = sum(r.state is ChangeState.APPLIED for r in settled.rows)
    done.waiting = sum(r.state is ChangeState.WAITING for r in settled.rows)
    done.refused = sum(r.state is ChangeState.REFUSED for r in settled.rows)
    done.undone = [
        f"{r.subject} ({', '.join(f['bound'] for f in json.loads(r.trial or '{}')['failed'])})"
        for r in retried.rows
        if r.operation is ChangeOperation.UNDO and r.reverses in by_id
    ]
    done.persons = [f"{subject} ({', '.join(bounds)})" for subject, bounds in sorted(retried.persons.items())]
    _replace_file(state, _State(read=_name(seen), said=done).model_dump_json())
    return done


def _looped(
    store: str,
    catalog: Path,
    sources: Sequence[str],
    root: Path,
    work: Path,
    spill: Path,
    measured_by: Measure,
    golden: Golden | None,
) -> tuple[Looped | None, list[str], str]:
    """`run_loop` with what it logs, and why it refused, to hand back to another process."""
    said: list[str] = []
    try:
        done = run_loop(FsFiles(store), catalog, sources, root, work, spill, said.append, None, measured_by, golden)
    except ContractError as error:
        return None, said, str(error)
    return done, said, ""


def apart(
    store: str, catalog: Path, sources: Sequence[str], root: Path, work: Path, spill: Path, log: Log
) -> Looped | None:
    """`run_loop` in a process of its own, so that its memory is gone before the tables are mapped."""
    (done, said, refused), peak = in_child(_looped, store, catalog, sources, root, work, spill, precision, GOLDEN)
    for line in said:
        log(line)
    log(f"changes: peak {peak / 1e9:.2f} GB")
    if refused:
        raise ContractError(refused)
    return done


def lines(done: Looped) -> list[str]:
    """What a person sees of a loop."""
    out = [f"changes: applied={done.applied} waiting={done.waiting} refused={done.refused} undone={len(done.undone)}"]
    out += [f"undone: {said}" for said in done.undone]
    out += [f"a person's row fails and stands: {said}" for said in done.persons]
    out += [f"{table}: {n} queries that a draft needs and no row can hold" for table, n in done.queries.items()]
    if done.open:
        out.append(f"open: {done.open} questions for `ask`")
    return out
