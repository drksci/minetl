"""The facet runner: each facet compiled to a memoised CocoIndex component (D116, D151).

For one scope (all sites, or a named set of sites) and a set of facets, the runner

1. validates every facet (executors registered, every input binding used, dependencies known and acyclic);
2. mounts one component per facet in dependency order at `/facet/<scope>/<group>/<name>`;
3. in each component, computes `inputs_id` (the hashes of every input file, the facet's file and its params) as the
   memo state, so a second run with the same inputs, version and model runs nothing;
4. runs the executors in order `rule`, `gis`, `library`, `api`, `infer`, merges their rows (an earlier executor's row
   wins for the same key), stamps provenance, and declares one Parquet file. A failure declares nothing, so the last
   good file stays; dependents of a failed facet are skipped.

`run_facets` is the entry point the Job and the request core's `facet.run` handler call: pass `facet_ids` and a
`Scope` of site ids and everything else is the same code path (an on-demand run is a scoped run).
"""

from __future__ import annotations

import asyncio
import hashlib
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import cocoindex as coco
import pyarrow as pa
import pyarrow.compute as pc  # pyright: ignore[reportMissingTypeStubs]
import pyarrow.parquet as pq
from cocoindex.connectors import localfs

from minetl.core.arrow import parquet_bytes
from minetl.core.errors import FacetFailedError
from minetl.core.objects import ObjectStore
from minetl.core.status import FacetRunRecord, FacetState, FacetStatus, Outcome
from minetl.core.telemetry import Budget
from minetl.facets.executors import load_builtin, lookup
from minetl.facets.ports import RunContext
from minetl.facets.runner_errors import FacetPendingError
from minetl.facets.spec import REQUEST_GROUPS, Binding, FacetSpec, FacetSpecError, load_facets, order
from minetl.services.claude import AiPort
from minetl.services.search import SearchPort

RUNNER_VERSION = 1
ORIGIN = {"rule": "derived", "gis": "derived", "library": "derived", "api": "derived", "infer": "inferred"}
SITE_ID = "site_id"
SUBJECT_BINDING = "sites"


@dataclass(frozen=True)
class Scope:
    """Which sites a run covers. `None` is every site; a set is an on-demand run (exemplars, a request)."""

    site_ids: frozenset[str] | None = None

    @property
    def scope_id(self) -> str:
        if self.site_ids is None:
            return "all"
        return "s-" + hashlib.sha256("\n".join(sorted(self.site_ids)).encode()).hexdigest()[:12]


@dataclass
class RunServices:
    root: Path  # layers: registry/, source/, derived/, state/, ai/, runs/
    catalog_dir: Path
    budget: Budget | None
    ai: AiPort | None = None
    search: SearchPort | None = None
    objects: ObjectStore | None = None
    now: Callable[[], datetime] = lambda: datetime.now(UTC)
    statuses: dict[str, FacetStatus] = field(default_factory=lambda: {})
    tables: dict[str, tuple[pa.Table, str]] = field(default_factory=lambda: {})  # facet id -> (table, sha256)


SERVICES = coco.ContextKey[RunServices]("minetl_facet_services")
DERIVED_LAYER = "derived"
OUT_DIR = coco.ContextKey[Path]("minetl_facet_out")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def output_file(spec: FacetSpec, scope: Scope) -> str:
    base = spec.output_path
    if scope.site_ids is None or spec.outputs.accumulate:
        return base
    return f"{spec.outputs.layer}/scopes/{scope.scope_id}/" + base.split("/", 1)[1]


def _with_missing(specs: Mapping[str, FacetSpec], wanted: set[str], root: Path, scope: Scope) -> set[str]:
    """`wanted`, and every dependency of what is chosen whose output for `scope` was never written: a run without
    upstream still computes what nothing has computed yet."""
    chosen = set(wanted)
    todo = list(wanted)
    while todo:
        spec = specs[todo.pop()]
        for dep in set(spec.depends_on) | {b.facet for b in spec.inputs if b.facet}:
            if dep not in chosen and not (root / output_file(specs[dep], scope)).exists():
                chosen.add(dep)
                todo.append(dep)
    return chosen


def check_spec(spec: FacetSpec) -> None:
    """Executors exist; every binding is read by an executor and every `uses` is a binding."""
    if spec.outputs.layer != DERIVED_LAYER:
        raise FacetSpecError(f"{spec.facet_id}: outputs go to the {DERIVED_LAYER!r} layer, not {spec.outputs.layer!r}")
    names = {b.name for b in spec.inputs}
    used: set[str] = set()
    for ref in spec.executors:
        ex = lookup(ref.kind, ref.name)
        reads = ex.uses(ref.params)
        unknown = reads - names
        if unknown:
            raise FacetSpecError(f"{spec.facet_id}: {ref.kind}:{ref.name} reads unbound inputs {sorted(unknown)}")
        used |= reads
    if names - used:
        raise FacetSpecError(f"{spec.facet_id}: input bindings {sorted(names - used)} are not used by any executor")


class InputResolver:
    """Finds the file or in-run table of each binding, for one scope."""

    def __init__(self, services: RunServices, specs: Mapping[str, FacetSpec], scope: Scope) -> None:
        self._s, self._specs, self._scope = services, specs, scope

    def _path(self, b: Binding) -> Path | None:
        root = self._s.root
        if b.table and "*" in b.table:
            return None  # a glob: `_globbed`
        if b.table:
            return root / f"{b.table}.parquet"
        if b.source:
            return root / "source" / b.source / (f"{b.part}.parquet" if b.part else "data.parquet")
        return None

    def _globbed(self, b: Binding) -> list[Path] | None:
        """`table: harmonised/*/statements`: the files of every source that has one, in name order."""
        if not (b.table and "*" in b.table):
            return None
        return sorted(self._s.root.glob(f"{b.table}.parquet"))

    def _files(self, b: Binding) -> list[Path]:
        return sorted(self._s.catalog_dir.glob(str(b.catalogue)))

    def sha(self, b: Binding) -> str:
        if b.catalogue:
            digest = hashlib.sha256()
            for f in self._files(b):
                digest.update(f.name.encode() + f.read_bytes())
            return digest.hexdigest()
        globbed = self._globbed(b)
        if globbed is not None:
            if not globbed and not b.optional:
                raise FacetFailedError(f"input {b.name!r} matches no file: {b.table}")
            return hashlib.sha256(
                "".join(f"{f.relative_to(self._s.root)}={_sha(f)}\n" for f in globbed).encode()
            ).hexdigest()
        if b.facet:
            held = self._s.tables.get(b.facet)
            if held:
                return held[1]
            path = self._s.root / output_file(self._specs[b.facet], self._scope)
        else:
            path = self._path(b)
        if path is None or not path.exists():
            if b.optional:
                return "absent"
            raise FacetFailedError(f"input {b.name!r} is missing: {path}")
        return _sha(path)

    def table(self, b: Binding, *, subject: bool) -> pa.Table:
        if b.catalogue:
            files = self._files(b)
            return pa.Table.from_pydict({"file": [f.name for f in files], "text": [f.read_text() for f in files]})
        if b.facet:
            held = self._s.tables.get(b.facet)
            table = held[0] if held else pq.read_table(self._s.root / output_file(self._specs[b.facet], self._scope))  # pyright: ignore[reportUnknownMemberType]
        elif (globbed := self._globbed(b)) is not None:
            if not globbed:
                if b.optional:
                    return pa.table({SITE_ID: pa.array([], pa.string())})
                raise FacetFailedError(f"input {b.name!r} matches no file: {b.table}")
            parts = [pq.read_table(f).replace_schema_metadata(None) for f in globbed]  # pyright: ignore[reportUnknownMemberType]
            table = pa.concat_tables(parts, promote_options="permissive")
        else:
            path = self._path(b)
            if path is None or not path.exists():
                if b.optional:
                    return pa.table({SITE_ID: pa.array([], pa.string())})
                raise FacetFailedError(f"input {b.name!r} is missing: {path}")
            table = pq.read_table(path)  # pyright: ignore[reportUnknownMemberType]
        if subject and self._scope.site_ids is not None:
            if SITE_ID not in table.column_names:
                raise FacetFailedError(f"the subject input {b.name!r} has no {SITE_ID} column to scope by")
            table = table.filter(pc.is_in(table[SITE_ID], pa.array(sorted(self._scope.site_ids))))  # pyright: ignore[reportUnknownMemberType]
        return table


def inputs_id(spec: FacetSpec, resolver: InputResolver, scope: Scope, ai_identity: str) -> str:
    parts = [f"runner={RUNNER_VERSION}", f"spec={spec.spec_sha256}", f"scope={scope.scope_id}", f"ai={ai_identity}"]
    parts += [f"{b.name}={resolver.sha(b)}" for b in spec.inputs]
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()


def _merge(spec: FacetSpec, parts: list[tuple[str, pa.Table]], iid: str) -> tuple[pa.Table, dict[str, int]]:
    """Rows of every executor in order; the first row for a key wins; provenance stamped from the executor."""
    schema = spec.outputs.arrow_schema()
    seen: set[tuple[object, ...]] = set()
    rows: dict[str, list[Any]] = {n: [] for n in schema.names}
    by_executor: dict[str, int] = {}
    for label, table in parts:
        kind = label.split(":", 1)[0]
        extra = set(table.column_names) - set(spec.outputs.columns) - {"model", "adapter"}
        missing = set(spec.outputs.columns) - set(table.column_names)
        if extra or missing:
            raise FacetFailedError(
                f"{label} returned columns {sorted(table.column_names)}; output declares {sorted(spec.outputs.columns)}"
            )
        data = {c: cast("list[Any]", table[c].to_pylist()) for c in table.column_names}
        for i in range(table.num_rows):
            key = tuple(data[k][i] for k in spec.outputs.key)
            if key in seen:
                continue
            seen.add(key)
            for c in spec.outputs.columns:
                rows[c].append(data[c][i])
            rows["facet"].append(spec.facet_id)
            rows["facet_version"].append(spec.version)
            rows["inputs_id"].append(iid)
            rows["origin"].append(ORIGIN[kind])
            rows["executor"].append(label)
            rows["model"].append(data["model"][i] if "model" in data else None)
            rows["adapter"].append(data["adapter"][i] if "adapter" in data else None)
            by_executor[label] = by_executor.get(label, 0) + 1
    return pa.Table.from_pydict(
        {n: pa.array(rows[n], type=schema.field(n).type) for n in schema.names}, schema=schema
    ), by_executor


def _prior(spec: FacetSpec, path: Path) -> pa.Table | None:
    """An accumulating or incremental facet's rows so far at its version (none for any other facet)."""
    if not (spec.outputs.accumulate or spec.outputs.incremental):
        return None
    schema = spec.outputs.arrow_schema()
    if not path.exists():
        return schema.empty_table()
    table = pq.read_table(path)  # pyright: ignore[reportUnknownMemberType]
    if set(schema.names) - set(table.column_names):
        return schema.empty_table()  # an older shape: computed again
    table = table.select(schema.names).cast(schema)
    return table.filter(pc.equal(table["facet_version"], pa.scalar(spec.version)))  # pyright: ignore[reportUnknownMemberType, reportArgumentType]


def _accumulated(spec: FacetSpec, new: pa.Table, prior: pa.Table) -> pa.Table:
    """The rows so far, then this run's; this run's row wins for a key it also gives."""
    keys = list(spec.outputs.key)
    fresh = {tuple(r[k] for k in keys) for r in new.select(keys).to_pylist()}
    kept = [i for i, r in enumerate(prior.select(keys).to_pylist()) if tuple(r[k] for k in keys) not in fresh]
    return pa.concat_tables([prior.take(pa.array(kept, pa.int64())), new])


def execute(
    spec: FacetSpec, services: RunServices, resolver: InputResolver, scope: Scope, iid: str
) -> tuple[pa.Table, dict[str, int], bytes]:
    """Blocking. Runs the executors and returns the stamped table, rows per executor and the Parquet bytes."""
    parts: list[tuple[str, pa.Table]] = []
    subject = next((b.name for b in spec.inputs if b.name == SUBJECT_BINDING), None)
    tables = {b.name: resolver.table(b, subject=b.name == subject) for b in spec.inputs}
    prior = _prior(spec, services.root / output_file(spec, scope))
    for ref in spec.executors:
        ex = lookup(ref.kind, ref.name)
        if ref.kind in ("api", "infer") and services.budget is not None:
            services.budget.authorise(spec.budget.level or ref.kind, 0.0)  # HeldError when its level is spent
        ctx = RunContext(
            facet=spec.facet_id,
            catalog_dir=services.catalog_dir,
            now=services.now(),
            budget=services.budget,
            ai=services.ai,
            search=services.search,
            objects=services.objects,
            params=ref.params,
            prior=prior,
        )
        parts.append((f"{ref.kind}:{ref.name}", ex.fn(ctx, {n: tables[n] for n in ex.uses(ref.params)})))
    table, by_executor = _merge(spec, parts, iid)
    if prior is not None and spec.outputs.accumulate:
        table = _accumulated(spec, table, prior)
    meta = {"minetl.facet": spec.facet_id, "minetl.facet_version": spec.version, "minetl.scope": scope.scope_id}
    return table, by_executor, parquet_bytes(table, meta)


class FacetTask:
    """Memo key = identity (facet, version, spec, scope, model); memo state = the hash of every input."""

    def __init__(self, spec: FacetSpec, specs: Mapping[str, FacetSpec], services: RunServices, scope: Scope) -> None:
        self.spec, self.services, self.scope = spec, services, scope
        self.resolver = InputResolver(services, specs, scope)
        ai = services.ai
        self.ai_identity = (
            f"{ai.adapter}/{ai.model}" if ai and any(e.kind == "infer" for e in spec.executors) else "none"
        )
        self.iid: str | None = None
        self.started = time.monotonic()

    def __coco_memo_key__(self) -> object:
        return (
            "facet",
            self.spec.facet_id,
            self.spec.version,
            self.spec.spec_sha256,
            self.scope.scope_id,
            self.ai_identity,
        )

    async def __coco_memo_state__(self, prev_state: Any) -> coco.MemoStateOutcome:
        deps = {b.facet for b in self.spec.inputs if b.facet}
        if any(
            self.services.statuses.get(d) is None
            or self.services.statuses[d].state in (FacetState.FAILED, FacetState.PENDING, FacetState.SKIPPED)
            for d in deps
        ):
            return coco.MemoStateOutcome(state=None, memo_valid=False)  # run, so the facet records why it is skipped
        try:
            self.iid = inputs_id(self.spec, self.resolver, self.scope, self.ai_identity)
        except FacetFailedError:
            return coco.MemoStateOutcome(state=None, memo_valid=False)
        out = self.services.root / output_file(self.spec, self.scope)
        fresh = prev_state == self.iid and out.exists()
        if fresh:
            self.services.tables[self.spec.facet_id] = (pq.read_table(out), _sha(out))  # pyright: ignore[reportUnknownMemberType]
            self.services.statuses[self.spec.facet_id] = FacetStatus(
                facet=self.spec.facet_id,
                version=self.spec.version,
                state=FacetState.UNCHANGED,
                scope=self.scope.scope_id,
                rows=pq.ParquetFile(out).metadata.num_rows,
                inputs_id=self.iid,
                output_sha256=_sha(out),
            )
        return coco.MemoStateOutcome(state=self.iid, memo_valid=fresh)


@coco.fn(memo=True, version=RUNNER_VERSION)
async def run_facet(task: FacetTask, target: localfs.DirTarget) -> None:
    s, spec = task.services, task.spec

    def record(state: FacetState, reason: str = "", **kw: Any) -> None:
        s.statuses[spec.facet_id] = FacetStatus(
            facet=spec.facet_id,
            version=spec.version,
            state=state,
            reason=reason,
            scope=task.scope.scope_id,
            inputs_id=task.iid,
            seconds=round(time.monotonic() - task.started, 2),
            **kw,
        )

    deps = [b.facet for b in spec.inputs if b.facet]
    # A dependency not run here (`upstream=False`) is read as last written; one run here must have ended well.
    bad = [d for d in deps if d in s.statuses and s.statuses[d].state not in (FacetState.OK, FacetState.UNCHANGED)]
    if bad:
        record(FacetState.SKIPPED, f"dependency {bad[0]} is {s.statuses[bad[0]].state.value}")
        raise FacetFailedError(f"skipped: dependency {bad[0]} did not end well")
    task.started = time.monotonic()
    try:
        iid = task.iid or inputs_id(spec, task.resolver, task.scope, task.ai_identity)
        task.iid = iid
        table, by_executor, data = await asyncio.to_thread(execute, spec, s, task.resolver, task.scope, iid)
    except FacetPendingError as exc:
        record(FacetState.PENDING, str(exc))
        raise
    except Exception as exc:
        record(FacetState.FAILED, f"{type(exc).__name__}: {exc}")
        raise
    sha = hashlib.sha256(data).hexdigest()
    s.tables[spec.facet_id] = (table, sha)
    record(FacetState.OK, rows=table.num_rows, by_executor=by_executor, output_sha256=sha)
    target.declare_file(
        filename=Path(output_file(spec, task.scope)).relative_to(DERIVED_LAYER), content=data, create_parent_dirs=True
    )


@coco.fn
async def facet_main(task: FacetTask) -> None:
    out = await localfs.mount_dir_target(OUT_DIR)
    await coco.mount(coco.component_subpath("facet", task.spec.group, task.spec.id), run_facet, task, out)


def with_dependencies(specs: Mapping[str, FacetSpec], wanted: set[str]) -> set[str]:
    out = set(wanted)
    stack = list(wanted)
    while stack:
        spec = specs[stack.pop()]
        for d in {*spec.depends_on}:
            if d not in out:
                out.add(d)
                stack.append(d)
    return out


def run_facets(
    *,
    root: Path,
    catalog_dir: Path,
    facet_ids: set[str] | None = None,
    scope: Scope = Scope(),
    ai: AiPort | None = None,
    search: SearchPort | None = None,
    objects: ObjectStore | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    budget: Budget | None = None,
    full_reprocess: bool = False,
    upstream: bool = True,
) -> FacetRunRecord:
    """Run `facet_ids` and what they depend on (None: every facet outside `REQUEST_GROUPS`) over `scope` into `root`;
    write a run record.

    The seam for the request core's `facet.run` handler: it passes the facets and the site ids of a request.
    `upstream=False` runs only `facet_ids`, reading what they depend on as last written (a dependency never written
    for this scope is still run): for a caller that runs the facets in order (the stages of `dossier.build`), so a
    stage does not compute every earlier stage again.
    """
    started = now()
    load_builtin()
    specs = load_facets(catalog_dir / "minetl" / "facets")
    for spec in specs.values():
        check_spec(spec)
    scheduled = {k for k, s in specs.items() if s.group not in REQUEST_GROUPS}
    wanted = facet_ids if facet_ids is not None else scheduled
    closure = with_dependencies(specs, wanted)
    chosen = closure if upstream else _with_missing(specs, set(wanted), root, scope)
    ordered = [s for s in order({k: v for k, v in specs.items() if k in closure}) if s.facet_id in chosen]
    stamp = started.strftime("%Y-%m-%dt%H%M%Sz")
    services = RunServices(
        root=root, catalog_dir=catalog_dir, budget=budget, ai=ai, search=search, objects=objects, now=now
    )
    tasks = [FacetTask(spec, specs, services, scope) for spec in ordered]

    builder = coco.EnvironmentBuilder()
    builder.provide(SERVICES, services)
    builder.provide(OUT_DIR, root / DERIVED_LAYER)  # only this folder: the Job's other steps own the rest of the root
    # One CocoIndex app (state database) per facet and scope: a run of some facets, or of a scope, never sees the
    # others as deleted, and the dependency order is the order of this loop.
    for task in tasks:
        state_db = root / "state" / "facets" / task.scope.scope_id / task.spec.group / task.spec.id
        state_db.mkdir(parents=True, exist_ok=True)
        env = coco.Environment(
            coco.Settings(db_path=state_db),
            name=str(state_db),
            context_provider=builder._context_provider,  # pyright: ignore[reportPrivateUsage]
        )
        try:
            app = coco.App(coco.AppConfig(name="minetl_facet", environment=env), facet_main, task)
            app.update_blocking(full_reprocess=full_reprocess)
        finally:
            env.close()

    statuses = tuple(
        services.statuses.get(t.spec.facet_id)
        or FacetStatus(
            facet=t.spec.facet_id,
            version=t.spec.version,
            state=FacetState.FAILED,
            reason="no status recorded",
            scope=scope.scope_id,
        )
        for t in tasks
    )
    bad = [s for s in statuses if s.state in (FacetState.FAILED, FacetState.SKIPPED, FacetState.PENDING)]
    outcome = Outcome.OK if not bad else Outcome.FAILED if len(bad) == len(statuses) else Outcome.DEGRADED
    record = FacetRunRecord(
        started_at=started, finished_at=now(), outcome=outcome, scope=scope.scope_id, statuses=statuses
    )
    (root / "runs").mkdir(parents=True, exist_ok=True)
    (root / "runs" / f"{stamp}-facets.json").write_text(record.model_dump_json(indent=2) + "\n")
    return record
