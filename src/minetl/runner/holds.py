"""The holds on publishing. A source whose publisher's terms rule it out is held (`hold_reason`). The holds on a fetch,
for one far smaller than the last or a changed licence text, are `landing.land`'s.

The column hold: a column a facet reads that is gone, or has another type, keeps the source's last good data live.

The statements a source's facets are built from record, in their file's metadata, the columns their mapping read and
each one's type. A newly decoded table is compared with that record, so nothing else is kept: the hold is worked out
again each run, and building the statements anew (`run --accept <source>`) records what is there now.
"""

from __future__ import annotations

import io
import json
import re
from collections.abc import Iterable, Iterator, Mapping
from typing import Any, cast

import pyarrow.parquet as pq

from minetl.contracts import facet_path, table_resource, tables_prefix
from minetl.contracts.metadata import META_COLUMNS
from minetl.core.arrow import is_spoiled
from minetl.core.errors import MinetlError
from minetl.core.sourceinfo import SourceInfo
from minetl.producers.statement import STATEMENT, mapping_tables
from minetl.runner.catalogue import Catalogue, SourcePlan
from minetl.store.files import Files

_NOT_READ = frozenset({"exclude", "absent", "deferred", "unlisted"})
_SLOT = re.compile(r"\{([^}]+)\}")


def hold_reason(info: SourceInfo | None) -> str | None:
    """Why a source's bytes may not be published, or None. Open by default (D177): only the publisher's own terms,
    recorded as `redistribute: no`, hold a catalogued source."""
    if info is None:
        return "not in the catalogue"
    if info.redistribute is False:
        return "the publisher's terms rule out redistribution"
    return None


def _words(value: object) -> Iterator[str]:
    """Every string of a mapping rule, and each column a `{template}` in one names."""
    if isinstance(value, Mapping):
        for item in cast("Mapping[str, object]", value).values():
            yield from _words(item)
    elif isinstance(value, list):
        for item in cast("list[object]", value):
            yield from _words(item)
    elif isinstance(value, str):
        yield value
        for slot in _SLOT.findall(value):
            yield slot.removesuffix(" lower, no space").removesuffix(" int").removesuffix(" tail")


def read_columns(spec: Mapping[str, Any]) -> set[str]:
    """The names a mapping table may read: its columns that are not set aside, and whatever else it names. More than
    the columns: only those a table really has are ever recorded."""
    found = set(_words({k: v for k, v in spec.items() if k != "columns"}))
    for name, rule in cast("Mapping[str, Any]", spec.get("columns") or {}).items():
        rules = cast("list[Any]", rule) if isinstance(rule, list) else [rule]
        if all(isinstance(r, Mapping) and set(cast("Mapping[str, Any]", r)) <= _NOT_READ for r in rules):
            continue
        found.add(name)
        found.update(_words(rules))
    return found


async def columns(store: Files, plan: SourcePlan) -> dict[str, dict[str, str]]:
    """The columns of a source's stored tables that its mapping reads, by mapping table. Footers only."""
    source = plan.entry.source_id
    declared = cast("dict[str, Any]", plan.mapping.get("tables") or {})
    out: dict[str, dict[str, str]] = {}
    for path in sorted(await store.list(tables_prefix(source))):
        if not path.endswith(".parquet"):
            continue
        schema: Any = pq.read_schema(store.local_path(path) or io.BytesIO(await store.read(path)))
        for name, table in mapping_tables(
            {table_resource(path): schema.empty_table()}, plan.entry, plan.mapping
        ).items():
            if name not in declared:
                continue
            read = read_columns(cast("dict[str, Any]", declared[name]))
            out.setdefault(name, {}).update({f.name: str(f.type) for f in table.schema if f.name in read})
    return out


async def column_held(store: Files, catalogue: Catalogue, sources: Iterable[str]) -> frozenset[str]:
    """Those of the sources that the column hold holds."""
    held: set[str] = set()
    for source in sources:
        try:
            plan = catalogue.source(source)
        except MinetlError:  # with an entry, what holds it cannot be known; without one there is nothing to hold
            if catalogue.raw_entry(source):
                held.add(source)
            continue
        if await column_hold(store, plan):
            held.add(source)
    return frozenset(held)


async def column_hold(store: Files, plan: SourcePlan) -> str | None:
    """Why the source's new tables must not be built or published, or None."""
    if plan.mapping_file is None:
        return None
    path = facet_path(STATEMENT.output("statement").name, plan.entry.source_id, 0)
    if not await store.exists(path):
        return None
    try:
        footer: Any = pq.read_metadata(store.local_path(path) or io.BytesIO(await store.read(path)))
    except Exception as exc:
        if not is_spoiled(exc):
            raise
        return None  # it is made again, and with it the record of the columns
    recorded = cast(
        "dict[str, dict[str, str]]",
        json.loads(cast("bytes", (footer.metadata or {}).get(META_COLUMNS.encode(), b"{}"))),
    )
    if not recorded:
        return None
    now = await columns(store, plan)
    declared = cast("dict[str, Any]", plan.mapping.get("tables") or {})
    why: list[str] = []
    for name, before in recorded.items():
        read = read_columns(cast("dict[str, Any]", declared.get(name) or {}))  # a column no longer read holds nothing
        for column, kind in before.items():
            if column not in read:
                continue
            found = now.get(name, {}).get(column)
            if found != kind:
                what = "is gone" if found is None else f"was {kind} and is now {found}"
                why.append(f"column {column} of table {name} {what}")
    return f"{'; '.join(why)} (edit catalog/mappings/{plan.mapping_file.name})" if why else None
