"""The engine's components: a step is a producer, a partition and a part."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import pytest

from minetl.contracts import Origin, input_hash
from minetl.engine import app as engine_app
from minetl.engine.app import Engine, Step
from minetl.producers.spec import Output, ProducerSpec
from minetl.runner.publish_facets import publish_facets
from rebuild.test_run import CATALOG, _repo, _run  # pyright: ignore[reportPrivateUsage]

PAGES = ProducerSpec(id="pages", version=1, outputs=(Output("pages", id=("note_id",), origin=Origin.DERIVED),))


def _step(part: int) -> Step:
    async def load() -> int:
        return part

    def compute(n: int) -> dict[str, pa.Table]:
        return {"pages": pa.table({"note_id": [f"page-{n}"]})}

    return Step(PAGES, "all", input_hash({}, {"part": part}), load, compute, part=part)


def test_importing_the_engine_turns_off_cocoindex_usage_tracking() -> None:
    name = "COCOINDEX_DISABLE_USAGE_TRACKING"
    env = {k: v for k, v in os.environ.items() if k != name} | {"PYTHONPATH": os.pathsep.join(p for p in sys.path if p)}
    code = f"import os, minetl.engine.app; print(os.environ.get({name!r}))"
    said = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True)
    assert said.stdout == "1\n"


def test_two_parts_of_a_partition_share_one_engine(tmp_path: Path) -> None:
    engine = Engine(tmp_path, "pages")
    first = engine.update([_step(0), _step(1)])
    assert first.error is None and not first.failed and first.total_calls == 2
    second = engine.update([_step(0), _step(1)])
    assert second.error is None and second.total_calls == 0
    assert len(list((tmp_path / "files").rglob("*.parquet"))) == 2


def test_one_at_a_time_a_part_is_not_loaded_until_the_one_before_is_written(tmp_path: Path) -> None:
    engine = Engine(tmp_path, "pages")
    written: list[int] = []  # the staging files there when each part was loaded

    def seen(part: int) -> Step:
        step = _step(part)

        async def load() -> int:
            written.append(len(list((tmp_path / "files").rglob("*.parquet"))))
            return part

        return Step(PAGES, "all", step.input_hash, load, step.compute, part=part)

    counts = engine.update([seen(0), seen(1), seen(2)], one_at_a_time=True)
    assert counts.error is None and not counts.failed and counts.total_calls == 3
    assert written == [0, 1, 2]


def test_a_step_cancelled_between_its_load_and_its_compute_holds_back_no_other(tmp_path: Path) -> None:
    loaded: list[int] = []

    async def cancelled() -> int:
        loaded.append(0)
        await asyncio.sleep(0)
        raise asyncio.CancelledError  # after its inputs are read, before anything is computed

    async def load() -> int:
        loaded.append(1)
        return 1

    steps = [Step(PAGES, "all", "a" * 64, cancelled, _step(0).compute, part=0), _step(1)]
    steps[1] = Step(PAGES, "all", steps[1].input_hash, load, steps[1].compute, part=1)
    counts = Engine(tmp_path, "pages").update(steps, one_at_a_time=True)
    assert loaded == [0, 1] and counts.total_calls == 1
    assert len(list((tmp_path / "files").rglob("*.parquet"))) == 1


def test_state_from_before_parts_were_in_the_path_costs_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Part 0 was mounted without its part. Its state is left behind, and what is published is reused."""
    real = cast("Callable[..., Any]", engine_app.coco.component_subpath)  # pyright: ignore[reportUnknownMemberType]

    def as_before(producer: str, partition: str, part: int) -> Any:
        return real(producer, partition, *([part] if part else []))

    with monkeypatch.context() as before:
        before.setattr(engine_app.coco, "component_subpath", as_before)
        _run(tmp_path)
    repo = _repo(tmp_path)
    head = publish_facets(tmp_path / "store", CATALOG, repo).commit
    published = {p: p.read_bytes() for p in (tmp_path / "store" / "facets").rglob("*.parquet")}

    _, after = _run(tmp_path)
    assert after.error is None and after.calls == 0 and after.written == 0
    reused = {producer: n for s in after.stages for producer, n in s.counts.reused.items()}
    assert reused == {"statement": 1, "site": 1}, "from the published files, not the moved state"
    assert {p: p.read_bytes() for p in (tmp_path / "store" / "facets").rglob("*.parquet")} == published
    assert head and publish_facets(tmp_path / "store", CATALOG, repo).commit is None
