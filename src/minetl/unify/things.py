"""The layer's steps after map, over the `statement` files of the mapped sources (design section 10).

`resolve_things` runs them: match, the stated pairs and the pairs of all records, the join, a bucket a source, for each
area the targets and the choice, and `check`. Each is a step of `engine/graph.py`, memoised on a key that names the
hashes of what it reads and the versions of the steps that made them, and each is awaited before the step that reads it
is mounted. What a step does runs in a process of its own (`areas.in_child`) and makes its files in a folder of the
step's; CocoIndex's file target puts them in their place. A step that fails leaves the last ones, and the run row names
it. The files of a source or an area that is no longer are those of no mounted step, and CocoIndex removes them.

An area is a country's two letters.
"""

# (pyarrow ships partial types)
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false

from __future__ import annotations

import asyncio
import json
import shutil
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from functools import partial
from pathlib import Path
from typing import Any, cast

import pyarrow.parquet as pq

from minetl.contracts.keys import input_hash
from minetl.contracts.metadata import META_CONTENT, META_INPUT, META_KIND, META_PRODUCER, META_VERSION
from minetl.contracts.paths import ALL, facet_path
from minetl.contracts.states import Named, OutputKind, RunStatus
from minetl.contracts.types import UnifyTable
from minetl.engine import graph
from minetl.runner.catalogue import Catalogue
from minetl.store.files import Files
from minetl.unify import slices
from minetl.unify.areas import (
    MEMBERS,
    STATEMENTS,
    assemble,
    bucket,
    check,
    choose_slice,
    count_slices,
    in_child,
    targets_of,
)
from minetl.unify.link import NAME_NOISE
from minetl.unify.matching import (
    Flag,
    Joined,
    Matched,
    conditions_of,
    extract,
    file_sha,
    flags_of,
    join_pairs,
    near_pairs,
    stated_pairs,
)
from minetl.unify.model import Ontology
from minetl.unify.names import LinkMethod
from minetl.unify.settings import Settings
from minetl.unify.steps import (
    LAYER,
    MAP,
    SECONDS,
    Log,
    Mapped,
    changes_of,
    duckdb_config,
    footer,
    layer_files,
    layer_sources,
    mapping_of,
    statement_path,
    vocabulary_of,
    why,
)

STAGING = "staging"  # beside the files: what a step hands to the next
THINGS_STATE = "state-things"  # CocoIndex's state of the steps after map
FILES = "things-files.json"  # the files that the last run left, to find one that is lost
RUNS = "runs.jsonl"  # the run rows of the layer, one a line
SLICE_THINGS = slices.SLICE_THINGS  # the things of an area chosen at once
_NEW = ".new"  # in staging: where a step makes its files
_SLICES = ".slices"  # in staging: the files of the slices of an area, while it is chosen
_STATED = "stated"
_NEAR = "near"
_APP = "minetl_things"


class LayerStep(Named):
    """The steps of the layer, as the run row names them."""

    MAP = "map"
    MATCH = "match"  # what matching reads of a source's statements
    PAIRS = "pairs"  # the stated pairs, and those that place and name give
    JOIN = "join"
    BUCKET = "bucket"
    TARGETS = "targets"  # the thing of every record that an area's statements refer to
    CHOOSE = "choose"
    CHECK = "check"


# the version of the code of each step after map: in its own key and in that of the steps that read what it made
VERSIONS: dict[LayerStep, int] = dict.fromkeys(LayerStep, 1)


@dataclass
class StepFigures:
    ran: int = 0  # how often its work was done in this run; 0: nothing it reads has changed
    peak_memory_bytes: int = 0  # of the largest of its processes


@dataclass
class Layered:
    """What the steps after map did."""

    steps: dict[str, StepFigures] = field(default_factory=lambda: {})
    failed: dict[str, str] = field(default_factory=lambda: {})  # `step` or `step/source or area` -> why

    def ran(self, step: LayerStep, peak: int = 0, count: int = 1) -> None:
        figures = self.steps.setdefault(step, StepFigures())
        figures.ran += count
        figures.peak_memory_bytes = max(figures.peak_memory_bytes, peak)


@dataclass
class _Run:
    """What the steps read beside their keys, which say all of it that their work hangs on."""

    catalog: Path
    out: Path  # the layer's folder
    spill: Path
    ontology: Ontology
    flags: dict[str, list[Flag]]
    conditions: dict[str, list[str]]
    confidence: Mapping[LinkMethod, float]
    key_spaces: dict[str, str]
    done: Layered

    def staging(self, *parts: str) -> Path:
        return self.out.joinpath(STAGING, *parts)

    def statements(self, source: str) -> Path:
        return self.out / statement_path(source)

    def facet(self, facet: str, partition: str = ALL) -> Path:
        return self.out / facet_path(facet, partition, 0)

    def made(self, scratch: Path, path: Path) -> Path:
        """Where a step makes the file that belongs at `path`."""
        return scratch / path.relative_to(self.out)

    def config(self, *where: str) -> dict[str, Any]:
        return duckdb_config(self.spill.joinpath(*where))

    async def child(self, step: LayerStep, fn: Callable[..., Any], *args: Any) -> Any:
        result, peak = await asyncio.to_thread(in_child, fn, *args)
        self.done.ran(step, peak, 0)
        return result

    def meta(self, step: LayerStep, key: str) -> dict[str, str]:
        return {
            META_PRODUCER: f"unify_{step}",
            META_VERSION: str(VERSIONS[step]),
            META_INPUT: key,
            META_KIND: OutputKind.FACET,
        }


_Work = Callable[[Path], Awaitable[Any]]  # makes a step's files under the folder it is given, and its result


def _last(path: Path) -> Any:
    """What the step whose result is at `path` gave when it last ran."""
    return json.loads(path.read_text()) if path.is_file() else None


async def _made(run: _Run, subpath: Sequence[str], last: Path, work: _Work) -> graph.Made:
    scratch = run.staging(_NEW, *subpath)
    shutil.rmtree(scratch, ignore_errors=True)
    result = await work(scratch)
    kept = run.made(scratch, last)  # the result is one of the step's files: it stays and goes with them
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_text(json.dumps(result, sort_keys=True))
    return graph.Made(result, {run.out / f.relative_to(scratch): f for f in scratch.rglob("*") if f.is_file()})


async def _step(run: _Run, step: LayerStep, part: str, key: str, work: _Work) -> Any:
    """What the step gives for `key`; where it fails, what it gave last. `part` is its source or area, if it has one."""
    subpath = (step, part) if part else (step,)
    last = run.staging(step, f"{part}.json") if part else run.staging(f"{step}.json")
    try:
        return await graph.result(subpath, key, partial(_made, run, subpath, last, work))
    except Exception as exc:
        run.done.failed["/".join(subpath)] = why(exc)
        return _last(last)


async def _match(run: _Run, source: str, scratch: Path) -> dict[str, dict[str, str]]:
    found = await run.child(
        LayerStep.MATCH,
        extract,
        [run.statements(source)],
        run.flags[source],
        {source: run.conditions[source]},
        run.made(scratch, run.staging(LayerStep.MATCH, source)),
        run.config(LayerStep.MATCH),
        SECONDS,
    )
    run.done.ran(LayerStep.MATCH)
    return found


async def _stated(run: _Run, records: tuple[str, ...], references: tuple[str, ...], scratch: Path) -> str:
    found = await run.child(
        LayerStep.PAIRS,
        stated_pairs,
        [run.staging(r) for r in records],
        [run.staging(r) for r in references],
        run.confidence,
        run.made(scratch, run.staging(LayerStep.PAIRS, f"{_STATED}.parquet")),
        run.config(LayerStep.PAIRS),
        SECONDS,
    )
    run.done.ran(LayerStep.PAIRS)
    return found


async def _near(
    run: _Run,
    records: tuple[str, ...],
    names: tuple[str, ...],
    commodities: tuple[str, ...],
    scratch: Path,
) -> str:
    found = await run.child(
        LayerStep.PAIRS,
        near_pairs,
        [run.staging(r) for r in records],
        [run.staging(r) for r in names],
        [run.staging(r) for r in commodities],
        run.catalog,
        run.confidence,
        run.made(scratch, run.staging(LayerStep.PAIRS, f"{_NEAR}.parquet")),
        run.config(LayerStep.PAIRS),
        SECONDS,
    )
    run.done.ran(LayerStep.PAIRS)
    return found


async def _join(
    run: _Run, records: dict[str, dict[str, tuple[str, ...]]], pairs: tuple[str, ...], scratch: Path
) -> dict[str, Any]:
    found: Joined = await run.child(
        LayerStep.JOIN,
        join_pairs,
        {a: {s: [run.staging(f) for f in files] for s, files in of.items()} for a, of in records.items()},
        [run.staging(p) for p in pairs],
        run.key_spaces,
        run.made(scratch, run.facet(UnifyTable.MEMBER)),
        run.made(scratch, run.facet(UnifyTable.LINK)),
        run.made(scratch, run.staging(LayerStep.JOIN)),
        run.config(LayerStep.JOIN),
        SECONDS,
    )
    run.done.ran(LayerStep.JOIN)
    return found._asdict()


async def _bucket(run: _Run, source: str, scratch: Path) -> dict[str, list[Any]]:
    found = await run.child(
        LayerStep.BUCKET,
        bucket,
        run.statements(source),
        run.staging(LayerStep.JOIN, f"{source}.parquet"),
        run.made(scratch, run.staging(LayerStep.BUCKET, source)),
        run.config(LayerStep.BUCKET),
        SECONDS,
    )
    run.done.ran(LayerStep.BUCKET)
    return {area: list(said) for area, said in found.items()}


def _bucketed(run: _Run, sources: Sequence[str], area: str, name: str) -> list[Path]:
    return [run.staging(LayerStep.BUCKET, s, area, name) for s in sources]


async def _targets(run: _Run, area: str, sources: tuple[str, ...], scratch: Path) -> str:
    found = await run.child(
        LayerStep.TARGETS,
        targets_of,
        _bucketed(run, sources, area, STATEMENTS),
        run.facet(UnifyTable.MEMBER),
        run.made(scratch, run.staging(LayerStep.TARGETS, f"{area}.parquet")),
        run.config(LayerStep.TARGETS),
        SECONDS,
    )
    run.done.ran(LayerStep.TARGETS)
    return found


async def _choose(run: _Run, area: str, key: str, sources: tuple[str, ...], scratch: Path) -> dict[str, list[Any]]:
    statements = _bucketed(run, sources, area, STATEMENTS)
    members = _bucketed(run, sources, area, MEMBERS)
    folder = run.staging(_SLICES, area)
    shutil.rmtree(folder, ignore_errors=True)
    config = run.config(LayerStep.CHOOSE)
    count = await run.child(LayerStep.CHOOSE, count_slices, members, SLICE_THINGS, config)
    kinds: set[str] = set()
    for number in range(count):  # one process at a time: the area's memory is one slice's
        kinds.update(
            await run.child(
                LayerStep.CHOOSE,
                choose_slice,
                statements,
                members,
                run.staging(LayerStep.TARGETS, f"{area}.parquet"),
                run.ontology,
                run.conditions,
                number,
                SLICE_THINGS,
                folder,
                config,
                SECONDS,
            )
        )
    facets = (UnifyTable.CELL, *run.ontology.classes)
    made = await run.child(
        LayerStep.CHOOSE,
        assemble,
        folder,
        count,
        run.ontology,
        sorted(kinds),
        UnifyTable.CELL,
        {facet: run.made(scratch, run.facet(facet, area)) for facet in facets},
        run.meta(LayerStep.CHOOSE, key),
        config,
        SECONDS,
    )
    shutil.rmtree(folder, ignore_errors=True)
    run.done.ran(LayerStep.CHOOSE)
    return {str(facet): list(file) for facet, file in made.items()}


async def _check(
    run: _Run, key: str, sources: tuple[str, ...], records: dict[str, tuple[str, ...]], scratch: Path
) -> list[Any]:
    made = await run.child(
        LayerStep.CHECK,
        check,
        {s: run.statements(s) for s in sources},
        {s: [run.staging(f) for f in files] for s, files in records.items()},
        run.facet(UnifyTable.MEMBER),
        run.facet(UnifyTable.LINK),
        run.made(scratch, run.facet(UnifyTable.CHECK)),
        run.meta(LayerStep.CHECK, key),
        run.config(LayerStep.CHECK),
        SECONDS,
    )
    run.done.ran(LayerStep.CHECK)
    return list(made)


def _key(step: LayerStep, reads: Mapping[str, str], made_by: Sequence[LayerStep | int], **params: Any) -> str:
    """A step's key: the hashes of what it reads, its version, and those of the steps that made what it reads."""
    versions = [VERSIONS[s] if isinstance(s, LayerStep) else s for s in made_by]
    return input_hash(reads, {"version": VERSIONS[step], "made_by": versions, **params})


_UNREAD = frozenset({"title", "description", "aliases", "in_subset"})  # of a definition, what changes no value


def _read_of(definition: object) -> object:
    if isinstance(definition, dict):
        return {k: _read_of(v) for k, v in cast("dict[str, object]", definition).items() if k not in _UNREAD}
    if isinstance(definition, list):
        return [_read_of(v) for v in cast("list[object]", definition)]
    return definition


def properties_used(ontology: Ontology, kinds: Sequence[str]) -> dict[str, Any]:
    """Of the vocabulary, what the choice and the tables of `kinds` read: their properties, the lists and types of
    those, and nothing that only describes."""
    held = [(k, ontology.classes[k]) for k in kinds if k in ontology.classes]
    lists = {
        name
        for _, kind in held
        for said in kind.attributes.values()
        for name in (said.range or ontology.default_range, said.annotations.of)
        if name in ontology.enums
    }
    return {
        "classes": {
            name: [[p, _read_of(said.model_dump(mode="json", by_alias=True))] for p, said in kind.attributes.items()]
            for name, kind in held
        },
        "enums": {n: _read_of(ontology.enums[n].model_dump(mode="json", by_alias=True)) for n in sorted(lists)},
        "types": {n: ontology.types[n].typeof for n in sorted(ontology.types)},
    }


async def _things(run: _Run, sources: tuple[str, ...], contents: dict[str, str], dates: dict[str, list[str]]) -> None:
    matched: dict[str, dict[str, dict[str, str]]] = {}
    for source in sources:
        if source in run.flags:
            key = _key(
                LayerStep.MATCH,
                {"statements": contents[source]},
                [MAP.version],
                flags=[list(flag) for flag in run.flags[source]],
                conditions=run.conditions[source],
            )
            found = await _step(run, LayerStep.MATCH, source, key, partial(_match, run, source))
        else:  # its mapping cannot be read: what matching read of it last stands
            await graph.keep((LayerStep.MATCH, source))
            found = _last(run.staging(LayerStep.MATCH, f"{source}.json"))
        if found is not None:
            matched[source] = found

    def files(what: str) -> tuple[dict[str, str], tuple[str, ...]]:
        """The hashes and the paths, from the staging folder, of the match files of that name."""
        hashes = {
            f"{LayerStep.MATCH}/{source}/{area}/{what}.parquet": of[area][what]
            for source, of in matched.items()
            for area in of
        }
        return hashes, tuple(hashes)

    areas = sorted({area for of in matched.values() for area in of})
    if not areas:
        return
    confidence = {str(m): v for m, v in run.confidence.items()}
    records, record_files = files(Matched.IDENTITY)
    references, reference_files = files(Matched.REFERENCES)
    key = _key(LayerStep.PAIRS, records | references, [LayerStep.MATCH], confidence=confidence)
    stated = await _step(run, LayerStep.PAIRS, _STATED, key, partial(_stated, run, record_files, reference_files))
    read = [files(what) for what in (Matched.RECORDS, Matched.NAMES, Matched.COMMODITIES)]
    hashes = {name: sha for of, _ in read for name, sha in of.items()}
    key = _key(
        LayerStep.PAIRS, hashes, [LayerStep.MATCH], confidence=confidence, noise=file_sha(run.catalog / NAME_NOISE)
    )
    near = await _step(run, LayerStep.PAIRS, _NEAR, key, partial(_near, run, *(paths for _, paths in read)))
    if stated is None or near is None:
        return  # the join is of all pairs or of none; it has never run where either has not
    pairs = {f"{LayerStep.PAIRS}/{_STATED}.parquet": stated, f"{LayerStep.PAIRS}/{_NEAR}.parquet": near}
    by_area = {
        area: {
            source: (f"{LayerStep.MATCH}/{source}/{area}/{Matched.IDENTITY}.parquet",)
            for source, of in matched.items()
            if area in of
        }
        for area in areas
    }
    key = _key(
        LayerStep.JOIN,
        records | pairs,
        [LayerStep.MATCH, LayerStep.PAIRS],
        key_spaces=list(run.key_spaces.items()),
    )
    joined = await _step(run, LayerStep.JOIN, "", key, partial(_join, run, by_area, tuple(pairs)))
    if joined is None:
        return

    bucketed: dict[str, dict[str, list[Any]]] = {}
    for source in sources:
        if source not in joined["sources"]:
            continue
        # the fetch dates order the choice, and are in no hash of the statements\' content
        key = _key(
            LayerStep.BUCKET,
            {"statements": contents[source], "members": joined["sources"][source]},
            [MAP.version, LayerStep.JOIN],
            as_at=dates[source],
        )
        found = await _step(run, LayerStep.BUCKET, source, key, partial(_bucket, run, source))
        if found is not None:
            bucketed[source] = found

    outputs: dict[str, str] = {}
    for area in sorted({area for of in bucketed.values() for area in of}):
        here = tuple(s for s, of in bucketed.items() if area in of)
        reads = {f"{s}/{STATEMENTS}": bucketed[s][area][0] for s in here}
        key = _key(LayerStep.TARGETS, reads | {"member": joined["member"]}, [LayerStep.BUCKET, LayerStep.JOIN])
        targets = await _step(run, LayerStep.TARGETS, area, key, partial(_targets, run, area, here))
        if targets is None:
            continue
        kinds = sorted({kind for s in here for kind in bucketed[s][area][2]})
        key = _key(
            LayerStep.CHOOSE,
            reads | {f"{s}/{MEMBERS}": bucketed[s][area][1] for s in here} | {"targets": targets},
            [MAP.version, LayerStep.BUCKET, LayerStep.TARGETS],
            used=properties_used(run.ontology, kinds),
            conditions={s: run.conditions[s] for s in here},
        )
        # the key is in the files\' metadata too
        made = await _step(run, LayerStep.CHOOSE, area, key, partial(_choose, run, area, key, here))
        if made is not None:
            outputs.update({f"{facet}/{area}": file[0] for facet, file in made.items()})

    key = _key(
        LayerStep.CHECK,
        records | {f"{s}/statements": contents[s] for s in matched} | outputs | {"link": joined["link"]},
        [LayerStep.JOIN, LayerStep.CHOOSE],
    )
    of_source = {
        source: tuple(f"{LayerStep.MATCH}/{source}/{area}/{Matched.IDENTITY}.parquet" for area in of)
        for source, of in matched.items()
    }
    await _step(run, LayerStep.CHECK, "", key, partial(_check, run, key, tuple(matched), of_source))


def _left(out: Path) -> list[str]:
    """The files of the steps after map that are there."""
    facets = Path(facet_path(UnifyTable.STATEMENT, ALL, 0)).parts[0]
    return sorted(
        str(f.relative_to(out))
        for folder in (out / STAGING, out / facets)
        for f in folder.rglob("*")
        if f.is_file()
        and not {_NEW, _SLICES, UnifyTable.STATEMENT} & set(f.relative_to(out).parts)
        and f.suffix in {".parquet", ".json"}
    )


def _run_app(run: _Run, sources: tuple[str, ...], contents: dict[str, str], dates: dict[str, list[str]]) -> None:
    def progress() -> int:
        return max((p.stat().st_mtime_ns for p in run.out.rglob("*.parquet")), default=0)

    shutil.rmtree(run.staging(_NEW), ignore_errors=True)  # what a killed run left
    manifest = run.out / FILES
    # the file target does not look whether a file it wrote is still there
    lost = any(not (run.out / name).is_file() for name in _last(manifest) or ())
    main = partial(_things, run, sources, contents, dates)
    graph.run(run.out / THINGS_STATE, _APP, main, progress, full=lost)
    shutil.rmtree(run.staging(_NEW), ignore_errors=True)
    manifest.write_text(json.dumps(_left(run.out)))


async def resolve_things(store: Files, catalog: Path, work: Path, spill: Path, log: Log = lambda _: None) -> Layered:
    """The steps after map, over the `statement` file of every source that has one, is mapped and is not withdrawn. A
    source that the run did not map keeps its place."""
    catalogue = Catalogue(catalog)
    rows = changes_of(catalog)
    ontology, _ = vocabulary_of(catalog, rows)
    out, done = layer_files(work), Layered()
    folder = (work / LAYER).resolve()
    spill = spill.resolve()
    spill.mkdir(parents=True, exist_ok=True)  # DuckDB makes its own folder in it, not the folders above
    sources: list[str] = []
    contents: dict[str, str] = {}
    dates: dict[str, list[str]] = {}
    flags: dict[str, list[Flag]] = {}
    conditions: dict[str, list[str]] = {}
    for source in layer_sources(catalog, rows):
        if source in catalogue.withdrawn or not await out.exists(statement_path(source)):
            continue
        sources.append(source)
        contents[source] = (await footer(out, statement_path(source)))[META_CONTENT]
        fetched = pq.read_table(folder / statement_path(source), columns=["as_at"]).column("as_at")
        dates[source] = sorted(str(d) for d in fetched.unique().to_pylist())
        conditions[source] = conditions_of(catalogue, source)
        try:
            licence = catalogue.source(source).licence
            mapping, _ = await mapping_of(store, catalog, source, rows, licence, folder, spill)
            flags[source] = flags_of(mapping)
        except Exception as exc:
            done.failed[f"{LayerStep.MATCH}/{source}"] = why(exc)
    run = _Run(
        catalog=catalog,
        out=folder,
        spill=spill,
        ontology=ontology,
        flags=flags,
        conditions=conditions,
        confidence=Settings.load(catalog).confidence,
        key_spaces={space.name: space.source for space in catalogue.key_spaces},
        done=done,
    )
    folder.mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread(_run_app, run, tuple(sources), contents, dates)
    for step, figures in done.steps.items():
        log(f"{step}: ran {figures.ran}, peak {figures.peak_memory_bytes / 1e9:.2f} GB")
    return done


@dataclass(frozen=True)
class LayerRun:
    """The row of one run of the layer."""

    run: str
    started_at: str
    ended_at: str
    status: str  # `states.RunStatus`
    tables_mapped: int
    areas_chosen: int
    steps: Mapping[str, Mapping[str, int]]
    failed: Mapping[str, str]  # a table, source, area or step -> why


def run_row(work: Path, run: str, started_at: str, ended_at: str, maps: Mapped, things: Layered) -> LayerRun:
    """Write the run's row beside the layer's files."""
    steps = {
        str(LayerStep.MAP): {"ran": maps.tables, "peak_memory_bytes": maps.peak_memory_bytes},
        **{str(step): asdict(figures) for step, figures in things.steps.items()},
    }
    failed = maps.failed | things.failed
    status = RunStatus.FAILED if failed else RunStatus.OK
    if not failed and not any(figures["ran"] for figures in steps.values()):
        status = RunStatus.UNCHANGED
    chosen = things.steps.get(LayerStep.CHOOSE, StepFigures()).ran
    row = LayerRun(run, started_at, ended_at, status, maps.tables, chosen, steps, failed)
    path = work / LAYER / RUNS
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        f.write(json.dumps(asdict(row), sort_keys=True) + "\n")
    return row
