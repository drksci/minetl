"""The `example_files` connector kind: one JSON log for each drill hole that another source lists."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from typing import Any, ClassVar

import pyarrow as pa

from minetl.connectors.drive import json_answer
from minetl.connectors.kind import LISTED, Ask, Body, Collection, Get, Traits, Unit
from minetl.connectors.mirrored import Storage
from minetl.connectors.ports import DATA, JSON
from minetl.connectors.registry import connector
from minetl.contracts.types import Missing
from minetl.core.errors import ChangedShapeError, TransientError

LOGS = "logs"
NAMES = ("file_id", "sha256", "depth_m", "rock", "layer", "layer_missing")
ROWS = pa.schema([(name, pa.float64() if name == "depth_m" else pa.string()) for name in NAMES])


def _layers(body: Body) -> list[dict[str, Any]]:
    """The layers of one log; for a log that cannot be read, one row that says so, so that the others are kept."""
    try:
        layers = json_answer(body.read(), "a log is cut short")["layers"]
        return [{"depth_m": x.get("depth_m"), "rock": x.get("rock"), "layer": json.dumps(x)} for x in layers]
    except (ChangedShapeError, TransientError, KeyError, TypeError, AttributeError):
        return [{"layer_missing": Missing.INVALID.value}]


@connector("example_files")
class ExampleFiles(Collection):
    """The drill logs that another source lists."""

    traits = Traits(storage=(Storage.KEEP,))
    inputs: ClassVar[Mapping[str, tuple[str, ...]]] = {DATA: ("id", "log_url", "edited")}  # read of the listing
    parse_version = "1"  # raise it when `parse` changes, and the stored files are decoded again

    # the listing is already in the store, so nothing is asked of the publisher here
    def units(self, get: Get) -> Iterable[Unit]:
        for table in self.context.known[LISTED][DATA]:
            for row in table.to_pylist():
                ask = Ask(row["log_url"], max_bytes=self.options.max_bytes)
                yield Unit(LOGS, str(row["id"]), ask, JSON, version=row["edited"])  # same version: not fetched again

    def parse(self, bodies: Iterable[Body]) -> Mapping[str, pa.Table]:
        rows = [{**layer, "file_id": body.key, "sha256": body.sha256} for body in bodies for layer in _layers(body)]
        return {LOGS: pa.Table.from_pylist(rows, schema=ROWS)}
