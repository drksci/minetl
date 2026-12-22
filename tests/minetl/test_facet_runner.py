"""EN1: the facet runner. Toy facets over a temporary root; no network."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml

from minetl.core.errors import HeldError
from minetl.core.status import FacetRunRecord
from minetl.facets.executors import executor
from minetl.facets.ports import RunContext
from minetl.facets.runner import Scope, check_spec, run_facets
from minetl.facets.runner_errors import FacetPendingError
from minetl.facets.spec import FacetSpecError, load_facets, order
from minetl.services.claude import AiRequest, SessionAdapter

CALLS: list[str] = []


@executor("rule", "t_upper", uses=["sites"])
def t_upper(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    CALLS.append("upper")
    sites = inputs["sites"]
    names = [str(n).upper() for n in sites["name"].to_pylist()]
    return pa.Table.from_pydict({"site_id": sites["site_id"], "shout": names})


@executor("rule", "t_len", uses=["upper"])
def t_len(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    CALLS.append("len")
    up = inputs["upper"]
    return pa.Table.from_pydict({"site_id": up["site_id"], "n": [len(str(s)) for s in up["shout"].to_pylist()]})


@executor("rule", "t_once", uses=["sites"])
def t_once(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    assert ctx.prior is not None
    done = set(ctx.prior["name"].to_pylist())
    names = [str(n) for n in inputs["sites"]["name"].to_pylist() if n not in done]
    CALLS.extend(names)
    return pa.Table.from_pydict({"name": names, "shout": [n.upper() for n in names]})


@executor("rule", "t_incr", uses=["sites"])
def t_incr(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    assert ctx.prior is not None
    kept = {str(n): str(v) for n, v in zip(ctx.prior["name"].to_pylist(), ctx.prior["shout"].to_pylist(), strict=True)}
    names = [str(n) for n in inputs["sites"]["name"].to_pylist()]
    CALLS.extend(n for n in names if n not in kept)
    return pa.Table.from_pydict({"name": names, "shout": [kept.get(n, n.upper()) for n in names]})


@executor("api", "t_late", uses=["sites"])
def t_late(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    sites = inputs["sites"]
    return pa.Table.from_pydict({"site_id": sites["site_id"], "shout": ["LATE"] * sites.num_rows})


@executor("infer", "t_ask", uses=["sites"])
def t_ask(ctx: RunContext, inputs: Mapping[str, pa.Table]) -> pa.Table:
    assert ctx.ai is not None
    sites = inputs["sites"]
    reqs = [
        AiRequest(
            subject=f"urn:minetl:site:{str(i).lower()}",
            input_hash=str(n),
            prompt_version="1",
            system="s",
            input=str(n),
            output_schema={"type": "object", "properties": {"kind": {"type": "string"}}, "required": ["kind"]},
        )
        for i, n in zip(sites["site_id"].to_pylist(), sites["name"].to_pylist(), strict=True)
    ]
    got = ctx.ai.submit(reqs)
    if got.pending.custom_ids:
        raise FacetPendingError(f"{len(got.pending.custom_ids)} answers wanted in {got.pending.requests_path}")
    return pa.Table.from_pydict(
        {
            "site_id": sites["site_id"],
            "shout": [got.answers[r.custom_id].output["kind"] for r in reqs],
            "model": [got.answers[r.custom_id].model for r in reqs],
            "adapter": ["session"] * len(reqs),
        }
    )


def facet(group: str, name: str, **over: object) -> dict[str, object]:
    base: dict[str, object] = {
        "id": name,
        "group": group,
        "version": "1",
        "title": name,
        "inputs": [{"name": "sites", "table": "registry/sites"}],
        "executors": [{"kind": "rule", "name": "t_upper"}],
        "outputs": {"table": "out", "key": ["site_id"], "columns": {"site_id": "string", "shout": "string"}},
    }
    base.update(over)
    return base


class World:
    def __init__(self, tmp: Path) -> None:
        self.root = tmp / "root"
        self.catalog = tmp / "catalog"
        (self.catalog / "minetl" / "facets").mkdir(parents=True)
        (self.root / "registry").mkdir(parents=True)
        self.sites(["Vulcan", "Norman"])

    def sites(self, names: list[str]) -> None:
        t = pa.Table.from_pydict({"site_id": [f"S{i}" for i in range(len(names))], "name": names})
        pq.write_table(t, self.root / "registry" / "sites.parquet")  # pyright: ignore[reportUnknownMemberType]

    def facet(self, group: str, name: str, **over: object) -> None:
        d = self.catalog / "minetl" / "facets" / group
        d.mkdir(exist_ok=True)
        (d / f"{name}.yaml").write_text(yaml.safe_dump(facet(group, name, **over)))

    def run(self, ids: set[str] | None = None, scope: Scope | None = None, **kw: object) -> FacetRunRecord:
        return run_facets(
            root=self.root,
            catalog_dir=self.catalog,
            facet_ids=ids,
            scope=scope or Scope(),
            now=lambda: datetime(2026, 12, 22, tzinfo=UTC),
            **kw,  # pyright: ignore[reportArgumentType]
        )


@pytest.fixture
def world(tmp_path: Path) -> World:
    CALLS.clear()
    return World(tmp_path)


def states(record: FacetRunRecord) -> dict[str, str]:
    return {s.facet: s.state.value for s in record.statuses}


def test_a_second_run_does_nothing_and_a_changed_input_reruns(world: World) -> None:
    world.facet("toy", "upper")
    assert states(world.run()) == {"toy/upper": "ok"}
    out = pq.read_table(world.root / "derived/toy/upper/out.parquet")  # pyright: ignore[reportUnknownMemberType]
    assert out["shout"].to_pylist() == ["VULCAN", "NORMAN"]
    assert out["origin"].to_pylist() == ["derived", "derived"]
    assert out["facet_version"].to_pylist() == ["1", "1"]
    assert CALLS == ["upper"]
    assert states(world.run()) == {"toy/upper": "unchanged"}
    assert CALLS == ["upper"]
    world.sites(["Vulcan", "Norman", "Kidston"])
    assert states(world.run()) == {"toy/upper": "ok"}
    assert CALLS == ["upper", "upper"]


def test_dependencies_run_first_and_flow_through(world: World) -> None:
    world.facet("toy", "upper")
    world.facet(
        "toy",
        "len",
        inputs=[{"name": "upper", "facet": "toy/upper"}],
        depends_on=["toy/upper"],
        executors=[{"kind": "rule", "name": "t_len"}],
        outputs={"table": "out", "key": ["site_id"], "columns": {"site_id": "string", "n": "int"}},
    )
    record = world.run({"toy/len"})  # asking for the dependent pulls in its dependency
    assert states(record) == {"toy/upper": "ok", "toy/len": "ok"}
    assert CALLS == ["upper", "len"]
    assert states(world.run()) == {"toy/upper": "unchanged", "toy/len": "unchanged"}
    world.sites(["Vulcan"])
    assert states(world.run()) == {"toy/upper": "ok", "toy/len": "ok"}


def test_a_run_without_upstream_reads_its_dependencies_as_written(world: World) -> None:
    world.facet("toy", "upper")
    world.facet(
        "toy",
        "len",
        inputs=[{"name": "upper", "facet": "toy/upper"}],
        depends_on=["toy/upper"],
        executors=[{"kind": "rule", "name": "t_len"}],
        outputs={"table": "out", "key": ["site_id"], "columns": {"site_id": "string", "n": "int"}},
    )
    assert states(world.run({"toy/len"}, upstream=False)) == {"toy/upper": "ok", "toy/len": "ok"}, "never written: run"
    CALLS.clear()
    world.sites(["Vulcan"])  # the dependency is stale now, and is not run again
    assert states(world.run({"toy/len"}, upstream=False)) == {"toy/len": "ok"}
    assert CALLS == ["len"]


def test_an_accumulating_facet_computes_each_key_once_across_scopes(world: World) -> None:
    world.facet(
        "toy",
        "once",
        executors=[{"kind": "rule", "name": "t_once"}],
        outputs={"table": "out", "key": ["name"], "columns": {"name": "string", "shout": "string"}, "accumulate": True},
    )
    CALLS.clear()
    assert states(world.run(scope=Scope(frozenset({"S0"})))) == {"toy/once": "ok"}
    assert states(world.run(scope=Scope(frozenset({"S0", "S1"})))) == {"toy/once": "ok"}
    assert states(world.run(scope=Scope(frozenset({"S0"})))) == {"toy/once": "unchanged"}
    assert CALLS == ["Vulcan", "Norman"], "each key computed once, whatever the scope"
    out = pq.read_table(world.root / "derived" / "toy" / "once" / "out.parquet")  # pyright: ignore[reportUnknownMemberType]
    assert sorted(out["name"].to_pylist()) == ["Norman", "Vulcan"], "one table for every scope"
    assert not (world.root / "derived" / "scopes").exists()


def test_the_dag_is_ordered_and_a_cycle_or_unknown_dependency_fails(world: World) -> None:
    world.facet(
        "toy",
        "a",
        depends_on=["toy/b"],
        inputs=[{"name": "sites", "table": "registry/sites"}, {"name": "upper", "facet": "toy/b"}],
    )
    world.facet(
        "toy",
        "b",
        depends_on=["toy/a"],
        inputs=[{"name": "sites", "table": "registry/sites"}, {"name": "upper", "facet": "toy/a"}],
    )
    with pytest.raises(FacetSpecError, match="cycle"):
        order(load_facets(world.catalog / "minetl" / "facets"))
    world.facet("toy", "b", depends_on=["toy/zzz"])
    with pytest.raises(FacetSpecError, match="unknown"):
        order(load_facets(world.catalog / "minetl" / "facets"))


def test_an_unused_binding_fails(world: World) -> None:
    world.facet(
        "toy",
        "upper",
        inputs=[{"name": "sites", "table": "registry/sites"}, {"name": "spare", "table": "registry/other"}],
    )
    spec = load_facets(world.catalog / "minetl" / "facets")["toy/upper"]
    with pytest.raises(FacetSpecError, match="not used"):
        check_spec(spec)


def test_executors_out_of_order_fail(world: World) -> None:
    world.facet("toy", "upper", executors=[{"kind": "api", "name": "t_late"}, {"kind": "rule", "name": "t_upper"}])
    with pytest.raises(FacetSpecError, match="procedural first"):
        load_facets(world.catalog / "minetl" / "facets")


def test_an_earlier_executor_wins_for_a_key(world: World) -> None:
    world.facet("toy", "upper", executors=[{"kind": "rule", "name": "t_upper"}, {"kind": "api", "name": "t_late"}])
    world.run()
    out = pq.read_table(world.root / "derived/toy/upper/out.parquet")  # pyright: ignore[reportUnknownMemberType]
    assert out["shout"].to_pylist() == ["VULCAN", "NORMAN"]
    assert set(out["executor"].to_pylist()) == {"rule:t_upper"}


def test_a_scoped_run_writes_beside_the_full_output_and_filters_sites(world: World) -> None:
    world.facet("toy", "upper")
    world.run()
    scope = Scope(frozenset({"S1"}))
    world.run(scope=scope)
    scoped = pq.read_table(world.root / f"derived/scopes/{scope.scope_id}/toy/upper/out.parquet")  # pyright: ignore[reportUnknownMemberType]
    assert scoped["site_id"].to_pylist() == ["S1"]
    full = pq.read_table(world.root / "derived/toy/upper/out.parquet")  # pyright: ignore[reportUnknownMemberType]
    assert full.num_rows == 2


def test_a_failure_declares_nothing_and_keeps_the_last_good_file(world: World) -> None:
    world.facet("toy", "upper")
    world.run()
    good = (world.root / "derived/toy/upper/out.parquet").read_bytes()
    world.facet(
        "toy",
        "upper",
        executors=[{"kind": "rule", "name": "t_len"}],
        inputs=[{"name": "upper", "table": "registry/missing"}],
    )
    record = world.run()
    assert states(record) == {"toy/upper": "failed"}
    assert (world.root / "derived/toy/upper/out.parquet").read_bytes() == good


def test_infer_is_pending_until_the_session_answers_then_memoised(world: World) -> None:
    world.facet(
        "toy",
        "ask",
        executors=[{"kind": "infer", "name": "t_ask"}],
        budget={"level": "model"},
    )
    ai = SessionAdapter(world.root)
    assert states(world.run(ai=ai)) == {"toy/ask": "pending"}
    lines = [json.loads(x) for x in (world.root / "ai" / "requests.jsonl").read_text().splitlines()]
    assert len(lines) == 2 and lines[0]["params"]["model"] == "claude-sonnet-5-5"
    with (world.root / "ai" / "responses.jsonl").open("w") as fh:
        for line in lines:
            msg = {
                "model": "claude-sonnet-5-5",
                "content": [{"type": "text", "text": json.dumps({"kind": "mine"})}],
                "usage": {"input_tokens": 10, "output_tokens": 3},
            }
            fh.write(
                json.dumps({"custom_id": line["custom_id"], "result": {"type": "succeeded", "message": msg}}) + "\n"
            )
    assert states(world.run(ai=ai)) == {"toy/ask": "ok"}
    out = pq.read_table(world.root / "derived/toy/ask/out.parquet")  # pyright: ignore[reportUnknownMemberType]
    assert set(out["origin"].to_pylist()) == {"inferred"}
    assert set(out["adapter"].to_pylist()) == {"session"}
    assert set(out["model"].to_pylist()) == {"claude-sonnet-5-5"}
    assert states(world.run(ai=ai)) == {"toy/ask": "unchanged"}


def test_an_answer_that_breaks_its_schema_is_never_imported(world: World) -> None:
    world.facet("toy", "ask", executors=[{"kind": "infer", "name": "t_ask"}])
    ai = SessionAdapter(world.root)
    world.run(ai=ai)
    lines = [json.loads(x) for x in (world.root / "ai" / "requests.jsonl").read_text().splitlines()]
    msg = {"model": "m", "content": [{"type": "text", "text": json.dumps({"wrong": 1})}]}
    (world.root / "ai" / "responses.jsonl").write_text(
        "".join(
            json.dumps({"custom_id": x["custom_id"], "result": {"type": "succeeded", "message": msg}}) + "\n"
            for x in lines
        )
    )
    assert states(world.run(ai=ai)) == {"toy/ask": "failed"}
    assert not (world.root / "derived/toy/ask/out.parquet").exists()


def test_an_infer_facet_is_held_when_its_budget_level_is_spent(world: World) -> None:
    class Spent:
        def authorise(
            self, level: str, estimate: float, *, consumer: str | None = None, request: str | None = None
        ) -> None:
            raise HeldError(f"{level}: over its cap")

    executors: list[dict[str, Any]] = [{"kind": "infer", "name": "t_ask", "params": {}}]
    world.facet("toy", "ask", executors=executors, budget={"level": "model"})
    record = world.run({"toy/ask"}, budget=Spent())
    states_ = states(record)
    assert states_ == {"toy/ask": "failed"}


def test_the_batch_adapter_is_a_stub_that_builds_the_same_requests(world: World) -> None:
    from minetl.core.errors import MinetlError
    from minetl.services.claude import BatchAdapter

    req = AiRequest(
        subject="urn:minetl:site:x",
        input_hash="h",
        prompt_version="1",
        system="s",
        input="i",
        output_schema={"type": "object"},
    )
    batch = BatchAdapter("claude-sonnet-5-5", None)
    assert batch.build([req])[0]["custom_id"] == req.custom_id
    with pytest.raises(MinetlError, match="ANTHROPIC_API_KEY"):
        batch.submit([req])


def test_an_incremental_facet_is_given_its_last_rows_and_keeps_only_what_it_returns(world: World) -> None:
    world.facet(
        "toy",
        "incr",
        executors=[{"kind": "rule", "name": "t_incr"}],
        outputs={
            "table": "out",
            "key": ["name"],
            "columns": {"name": "string", "shout": "string"},
            "incremental": True,
        },
    )
    CALLS.clear()
    assert states(world.run()) == {"toy/incr": "ok"}
    world.sites(["Vulcan", "Kidston"])  # Norman gone, Kidston new
    assert states(world.run()) == {"toy/incr": "ok"}
    assert CALLS == ["Vulcan", "Norman", "Kidston"], "a row is computed once while its inputs stand"
    out = pq.read_table(world.root / "derived" / "toy" / "incr" / "out.parquet")  # pyright: ignore[reportUnknownMemberType]
    assert sorted(out["name"].to_pylist()) == ["Kidston", "Vulcan"], "a row not returned is gone"


def test_a_table_is_not_both_accumulating_and_incremental(world: World) -> None:
    world.facet(
        "toy",
        "both",
        outputs={
            "table": "out",
            "key": ["name"],
            "columns": {"name": "string"},
            "accumulate": True,
            "incremental": True,
        },
    )
    with pytest.raises(FacetSpecError, match="not both"):
        load_facets(world.catalog / "minetl" / "facets")
