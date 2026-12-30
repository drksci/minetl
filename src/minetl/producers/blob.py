"""A file, by its content, and each address that offers it.

`blob`: a row for each content that is stored. `blob_origin`: a row for each address at which a publisher offers a
file, with the SHA-256 of its content once that address's file has been fetched. The same bytes at two addresses are one
blob and two origins. Both are made from what is stored; nothing is asked of anyone."""

from __future__ import annotations

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false
# (pyarrow ships partial types)
from collections.abc import Iterable, Mapping, Sequence

import pyarrow as pa
import pyarrow.compute as pc

from minetl.contracts import Origin, sha256_hex
from minetl.contracts.columns import NOT_STATED_LICENCE
from minetl.contracts.states import Cost
from minetl.landing.ports import UnitRecord
from minetl.producers.spec import Output, ProducerSpec

BLOB = ProducerSpec(
    id="blob", version=1, outputs=(Output("blob", id=("blob_id",), origin=Origin.DERIVED),), cost=Cost.CPU
)
BLOB_ORIGIN = ProducerSpec(
    id="blob_origin", version=1, outputs=(Output("blob_origin", id=("origin_id",)),), cost=Cost.CPU
)
_TEXT = pa.string()
_SLICE = 100_000
BLOB_SCHEMA = pa.schema(
    [("blob_id", _TEXT), ("sha256", _TEXT), ("media_type", _TEXT), ("byte_count", pa.int64()),
     ("storage", _TEXT), ("licence", _TEXT)]
)  # fmt: skip


def blob_rows(held: Iterable[tuple[UnitRecord, str, str]]) -> pa.Table:
    """A row for each content of these stored files, each with what is kept of it and the licence of its source. Of two
    records of one content, the first by media type stands. Its licence is every one that a source holding it states,
    and `NOT_STATED_LICENCE` only when none states one."""
    found: dict[str, tuple[str, int, str]] = {}
    stated: dict[str, set[str]] = {}
    for unit, storage, licence in held:
        said = (unit.media_type, unit.byte_count, storage)
        found[unit.sha256] = min(found.get(unit.sha256, said), said)
        stated.setdefault(unit.sha256, set()).update(licence.split(" AND "))
    rows = [
        {
            "blob_id": sha,
            "sha256": sha,
            "media_type": media,
            "byte_count": size,
            "storage": storage,
            "licence": " AND ".join(sorted(stated[sha] - {NOT_STATED_LICENCE})) or NOT_STATED_LICENCE,
        }
        for sha, (media, size, storage) in sorted(found.items())
    ]
    return pa.Table.from_pylist(rows, schema=BLOB_SCHEMA)


def origin_rows(offers: Sequence[pa.Table], fetched: Mapping[str, str], *, source: str, licence: str) -> pa.Table:
    """A row for each address that `offers` (`url`, `marker`) lists, once; `fetched` is address -> SHA-256. Of two
    markers of one address the first in order stands."""
    listed = pa.concat_tables([t.select(["url", "marker"]) for t in offers]) if offers else None
    if listed is None:
        listed = pa.table({"url": pa.array([], _TEXT), "marker": pa.array([], _TEXT)})
    # a null is dropped with the empty
    listed = listed.filter(pc.greater(pc.utf8_length(listed["url"]), 0))  # pyright: ignore[reportCallIssue, reportArgumentType]
    listed = listed.sort_by([("url", "ascending"), ("marker", "ascending")]).combine_chunks()
    if listed.num_rows:
        url = listed["url"].chunk(0)
        is_first = pa.concat_arrays([pa.array([True]), pc.not_equal(url[1:], url[:-1])])
        listed = listed.filter(is_first)
    urls = listed["url"]
    keys = pa.array(list(fetched), _TEXT)
    hashes = pa.array([fetched[k] for k in fetched], _TEXT)
    n = listed.num_rows
    ids = [  # a slice at a time, so that a million addresses are not all strings of Python at once
        pa.array([sha256_hex(f"{source}\n{u}".encode()) for u in urls.slice(i, _SLICE).to_pylist()], _TEXT)
        for i in range(0, n, _SLICE)
    ]
    return pa.table(
        {
            "origin_id": pa.chunked_array(ids, _TEXT),
            "source": pa.repeat(pa.scalar(source, _TEXT), n),
            "url": urls,
            "marker": listed["marker"],
            "sha256": hashes.take(pc.index_in(urls, value_set=keys)),
            "licence": pa.repeat(pa.scalar(licence, _TEXT), n),
        }
    )
