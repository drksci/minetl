"""The engine's components: a step is a producer, a partition and a part."""

from __future__ import annotations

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


def test_two_parts_of_a_partition_share_one_engine(tmp_path: Path) -> None:
    engine = Engine(tmp_path, "pages")
    first = engine.update([_step(0), _step(1)])
    assert first.error is None and not first.failed and first.total_calls == 2
    second = engine.update([_step(0), _step(1)])
    assert second.error is None and second.total_calls == 0
    assert len(list((tmp_path / "files").rglob("*.parquet"))) == 2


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
