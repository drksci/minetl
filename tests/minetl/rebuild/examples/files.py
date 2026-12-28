"""The `example_files` connector kind: one JSON log for each drill hole that another source lists."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, ClassVar

import pyarrow as pa

from minetl.connectors.drive import json_answer
from minetl.connectors.kind import LISTED, Ask, Body, Collection, Get, Traits, Unit
from minetl.connectors.mirrored import Storage
from minetl.connectors.ports import DATA, JSON
from minetl.connectors.registry import connector

LOGS = "logs"
ROWS = pa.schema([("file_id", pa.string()), ("sha256", pa.string()), ("depth_m", pa.float64()), ("rock", pa.string())])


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
        rows: list[dict[str, Any]] = []
        for body in bodies:
            for layer in json_answer(body.read(), "a log is cut short")["layers"]:
                rows.append({"file_id": body.key, "sha256": body.sha256, **layer})
        return {LOGS: pa.Table.from_pylist(rows, schema=ROWS)}
