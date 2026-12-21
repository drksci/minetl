"""The contract of a facet's executor (D151). The facet itself is a YAML file (`spec.py`); an executor is code.

Contract: given the tables of the facet's declared inputs, return rows of the facet's output table.
Invariants: pure in its inputs (the run context supplies the clock, the AI port and the budget meter, nothing else);
writes materialised rows only and never a `source` value; rows carry the output columns the spec declares and nothing
else (the runner adds `facet`, `facet_version`, `inputs_id`, `origin`, `executor`, `model` and `adapter`).
Errors: `FacetFailedError` with the reason; the runner then writes nothing. Versioning: the facet's `version`.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import pyarrow as pa

from minetl.core.objects import ObjectStore
from minetl.core.telemetry import Budget
from minetl.services.claude import AiPort
from minetl.services.search import SearchPort

EXECUTOR_KINDS = ("rule", "gis", "library", "api", "infer")  # procedural first, a model last (D134)


@dataclass(frozen=True)
class RunContext:
    """Everything an executor may touch besides its input tables."""

    facet: str  # the facet's machine id, `group/name`
    catalog_dir: Path  # for lexicons and other configuration an executor reads
    now: datetime
    budget: Budget | None = None
    ai: AiPort | None = None
    search: SearchPort | None = None
    objects: ObjectStore | None = None  # stored originals, read by path (an executor never writes)
    params: Mapping[str, Any] = field(default_factory=lambda: {})
    prior: pa.Table | None = None  # an accumulating facet's rows so far at its version (`outputs.accumulate`)


ExecutorFn = Callable[[RunContext, Mapping[str, pa.Table]], pa.Table]


@dataclass(frozen=True)
class Executor:
    kind: str
    name: str
    uses: Callable[[Mapping[str, Any]], frozenset[str]]  # bindings read, from the facet's params for this executor
    fn: ExecutorFn
