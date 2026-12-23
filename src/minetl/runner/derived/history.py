"""Publishes the history of the attempts made on each source, one row an attempt.

The `run` facet, from the run history (`runner/runlog.py`). The history grows on every run, and on its own it must
not make a commit. So the step's input hash is the published content of every other facet, not the history: the rows
are made again when something else in the commit changed, and otherwise the published ones stay. The newest row
therefore says how old they are. This producer is the last of `REGISTRY`, so that what it hashes is this run's.

Nothing private leaves: a row's message is our fixed words for its error class, never the one the history holds, and the
watermark and the failed files, which hold what a publisher sent, are left out.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any

import pyarrow as pa

from minetl.contracts import Origin, input_hash
from minetl.contracts.columns import NOT_STATED_LICENCE
from minetl.contracts.paths import ALL
from minetl.contracts.records import RunRow
from minetl.contracts.states import Cost, RunStatus, Unclassed
from minetl.engine.app import Step
from minetl.landing.check import REASONS
from minetl.producers.site import SITE
from minetl.producers.spec import Output, ProducerSpec
from minetl.producers.statement import STATEMENT
from minetl.runner import derived
from minetl.runner.derived.reader import Reader

RUN = ProducerSpec(
    id="run",
    version=2,
    outputs=(Output("run", id=("source", "run_id", "kind", "started_at"), origin=Origin.DERIVED),),
    cost=Cost.CPU,  # not free: with the engine's state lost, the published rows are kept rather than made again
)
WORDS = {kind.value: words for kind, words in REASONS.items()} | {
    Unclassed.ERROR.value: "the run could not finish this"
}
HELD = "held until a person has looked at it"

_TEXT, _COUNT, _NUMBER = pa.string(), pa.int64(), pa.float64()
_TIME = pa.timestamp("us", tz="UTC")
SCHEMA = pa.schema(
    [
        ("source", _TEXT),
        ("run_id", _TEXT),
        ("kind", _TEXT),
        ("started_at", _TIME),
        ("ended_at", _TIME),
        ("outcome", _TEXT),  # the record's `status`; a site's `status` is another thing
        ("error_class", _TEXT),
        ("message", _TEXT),
        ("unit_count", _COUNT),
        ("changed_unit_count", _COUNT),
        ("held_unit_count", _COUNT),
        ("row_count", _COUNT),
        ("byte_count", _COUNT),
        ("request_count", _COUNT),
        ("retry_count", _COUNT),
        ("cpu_seconds", _NUMBER),
        ("peak_memory_bytes", _COUNT),
        ("model_token_count", _COUNT),  # `token_count` is a chunk's
        ("cost_usd", _NUMBER),
        ("snapshot_id", _TEXT),
        ("edition", _TEXT),
        ("licence", _TEXT),
    ]
)


def _published(row: RunRow) -> dict[str, Any]:
    error = row.error_class if row.error_class in WORDS else None
    message = HELD if row.status == RunStatus.HELD else WORDS[error] if error else None
    said = {
        "run_id": row.run,
        "started_at": datetime.fromisoformat(row.started_at),
        "ended_at": datetime.fromisoformat(row.ended_at),
        "outcome": row.status,
        "error_class": error,
        "message": message,
        "model_token_count": row.token_count,
        "licence": NOT_STATED_LICENCE,
    }
    return {name: said[name] if name in said else getattr(row, name) for name in SCHEMA.names}


def table(history: Sequence[RunRow]) -> pa.Table:
    """The rows to publish, in the order they were recorded. Of two with one identity, the later stands."""
    found = {(r.source, r.run, r.kind, r.started_at): r for r in history}
    return pa.Table.from_pylist([_published(r) for r in found.values()], schema=SCHEMA)


async def run_steps(reader: Reader) -> Sequence[Step]:
    if not await reader.history():
        return []
    specs = (STATEMENT, SITE, *(e.spec for e in derived.REGISTRY if e.spec.id != RUN.id))
    read: dict[str, str] = {}
    for output in (o for spec in specs for o in spec.outputs):
        for paths in (await reader.facet(output.name)).values():
            for path in paths:
                read[path] = await reader.content(path)

    async def load() -> Sequence[RunRow]:
        return await reader.history()

    return [
        Step(
            producer=RUN,
            partition=ALL,
            input_hash=input_hash(read, {}),
            load=load,
            compute=lambda history: {"run": table(history)},
        )
    ]
