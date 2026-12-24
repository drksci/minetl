"""Pins: the answers one `check` of a real source received, as served, with the settings it was read under and the
tables it came to. `check --record` writes one and the adapter contract suite runs each kind on its own, with no
network. The sample limits what is asked; the tables are of every row the answers hold.

A pin is a folder of one file for each answer, named by its request (`landing.transport.request_key`), and `pin.json`.
It is not a landing root: a landing root holds the stored units, and cannot prove the listing or the change marker.
"""

from __future__ import annotations

import json
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pyarrow as pa

from minetl.connectors import registry
from minetl.connectors.ports import ConnectorSpec
from minetl.contracts import jcs, row_hash, sha256_hex
from minetl.core.http import HttpClient, HttpResponse
from minetl.core.objects import ObjectStore
from minetl.landing.check import check
from minetl.landing.connector import ConnectorAdapter, adapter_of
from minetl.landing.land import land
from minetl.landing.ports import PLAIN
from minetl.landing.raw import StoreRaw
from minetl.landing.transport import Replay
from minetl.store.files import FsFiles

MANIFEST = "pin.json"
MAX_BYTES = 1_000_000
PAGE_SIZE = 5  # a paged source is recorded with pages this small, so that two of them make a pin
LIMIT = 1  # the sample a pin is read with, to the end of its paging, as `check` reads
_HEADERS = ("content-length", "content-range", "content-type", "etag", "last-modified")  # what a connector reads


class PinError(RuntimeError):
    """A pin cannot be written: nothing of it is kept."""


@dataclass(frozen=True)
class Pin:
    spec: ConnectorSpec
    limit: int
    bodies: Mapping[str, bytes]
    answers: Mapping[str, tuple[int, Mapping[str, str]]]  # request key -> status, headers
    tables: Mapping[str, Any]  # as `described` wrote them

    def adapter(self, staging: ObjectStore, http: HttpClient | None = None) -> ConnectorAdapter:
        """The source's adapter over this pin's answers, or over `http` (a transport that fails, in the suite)."""
        transport = http or Replay(self.bodies, self.answers)
        return adapter_of(self.spec, transport, staging, limit=self.limit, to_end=True)


def pin_spec(spec: ConnectorSpec) -> ConnectorSpec:
    """The settings a source is recorded under: those of its entry, a paged kind's pages made small."""
    if "page_size" not in registry.options_model(spec.kind).model_fields:
        return spec
    return spec.model_copy(update={"options": {**spec.options, "page_size": PAGE_SIZE}})


def described(tables: Mapping[str, pa.Table]) -> dict[str, Any]:
    """What a pin states of each table: its columns and types, its row count and a hash of its rows in order."""
    return {
        name: {
            "columns": [[field.name, str(field.type)] for field in table.schema],
            "rows": table.num_rows,
            "sha256": sha256_hex(jcs([row_hash(row) for row in table.to_pylist()])),
        }
        for name, table in sorted(tables.items())
    }


def differences(expected: Mapping[str, Any], tables: Mapping[str, pa.Table]) -> list[str]:
    """Where the tables are not those the pin states: a line for each, naming the table and what differs."""
    found = described(tables)
    out = [f"{name}: the table is not given" for name in sorted(expected.keys() - found.keys())]
    out += [f"{name}: a table the pin does not state" for name in sorted(found.keys() - expected.keys())]
    for name in sorted(expected.keys() & found.keys()):
        if different := [what for what in ("columns", "rows", "sha256") if expected[name][what] != found[name][what]]:
            out.append(f"{name}: {', '.join(different)} differ")
    return out


async def decoded(pin: Pin, folder: Path, staging: ObjectStore) -> Mapping[str, pa.Table]:
    """The pin's source landed under `folder` and every body of it parsed, through the production code."""
    adapter = pin.adapter(staging)
    raw = StoreRaw(FsFiles(f"file://{folder}"))
    snapshot = await land(adapter, raw, PLAIN)
    uncut = adapter_of(pin.spec, Replay({}), staging)  # no sample: the adapter that asked would cut the tables
    return uncut.parse([(u, await raw.body(uncut.source, u)) for u in snapshot.stored])


async def write(folder: Path, spec: ConnectorSpec, answers: Mapping[str, HttpResponse], staging: ObjectStore) -> int:
    """Write the answers of a check that was ok as a pin, having read the source again from them alone; the bytes it
    takes. A folder that holds something other than a pin is left as it is."""
    if registry.is_collection(spec.kind):
        raise PinError(f"{spec.kind} is a collection, listed from another source's tables, which a pin does not hold")
    if folder.exists() and any(folder.iterdir()) and not (folder / MANIFEST).is_file():
        raise PinError(f"{folder} holds something that is not a pin")
    pin = Pin(
        spec,
        LIMIT,
        {key: reply.body for key, reply in answers.items()},
        {
            key: (reply.status, {h: reply.headers[h] for h in _HEADERS if h in reply.headers})
            for key, reply in answers.items()
        },
        {},
    )
    result = await check(pin.adapter(staging))
    if not result.is_ok:
        raise PinError(f"the answers do not replay: {result.reason} [{result.detail}]")
    with tempfile.TemporaryDirectory() as scratch:
        tables = described(await decoded(pin, Path(scratch), staging))
    manifest = {
        "settings": pin.spec.model_dump(mode="json", exclude_defaults=True),
        "limit": pin.limit,
        "requests": {key: {"status": s, "headers": dict(h)} for key, (s, h) in sorted(pin.answers.items())},
        "tables": tables,
    }
    text = json.dumps(manifest, indent=1, ensure_ascii=False, sort_keys=True) + "\n"
    if str(Path.home()) in text:
        raise PinError("the settings name a folder of this machine")
    size = len(text.encode()) + sum(len(body) for body in pin.bodies.values())
    if size > MAX_BYTES:
        raise PinError(f"the pin would take {size} bytes, over {MAX_BYTES}")
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.iterdir():
        old.unlink()
    for key, body in pin.bodies.items():
        (folder / key).write_bytes(body)
    (folder / MANIFEST).write_text(text)
    return size


def load(folder: Path) -> Pin:
    manifest = cast("dict[str, Any]", json.loads((folder / MANIFEST).read_text()))
    requests = cast("dict[str, dict[str, Any]]", manifest["requests"])
    return Pin(
        ConnectorSpec.model_validate(manifest["settings"]),
        int(manifest["limit"]),
        {key: (folder / key).read_bytes() for key in requests},
        {key: (int(r["status"]), cast("dict[str, str]", r["headers"])) for key, r in requests.items()},
        cast("dict[str, Any]", manifest["tables"]),
    )
