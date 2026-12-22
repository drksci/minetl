"""The contract every adapter passes, run against a fake or a pin (never the network).

A connector's own test file calls `assert_adapter_contract` with a factory that builds its adapter over recorded
responses. It checks what the rest of the system relies on and no connector may get wrong:

1. listing is stable: two listings give the same unit ids in the same order, all unique and well formed;
2. bodies are kept as served: each stored body's hash is its name, and landing twice stores nothing new and gives the
   same snapshot id;
3. parse needs no network and is deterministic: stored bodies give the same tables twice, with at least one row;
4. `check` says ok on a working source and names an error class on a broken one, without raising;
5. a failure part-way writes no snapshot: the previous one stays current.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

from minetl.contracts import ErrorClass, sha256_hex
from minetl.contracts.names import check_name
from minetl.landing.check import check
from minetl.landing.land import land
from minetl.landing.ports import Adapter, UnitRecord
from minetl.landing.raw import StoreRaw
from minetl.store.files import FsFiles


async def _bodies(raw: StoreRaw, source: str, units: Sequence[UnitRecord]) -> list[tuple[UnitRecord, bytes]]:
    return [(u, await raw.open(source, u.sha256, u.ext)) for u in units]


async def assert_adapter_contract(
    make: Callable[[], Adapter],
    make_broken: Callable[[], Adapter],
    tmp: Path,
    *,
    expect_columns: Sequence[str] = (),
) -> None:
    """`make` builds the adapter over recorded responses; `make_broken` builds one whose transport fails."""
    source = make().source

    # 1. listing
    first = [u.unit_id async for u in make().units()]
    second = [u.unit_id async for u in make().units()]
    assert first, "the adapter listed no units"
    assert first == second, "two listings gave different units"
    assert len(set(first)) == len(first), "a unit id is repeated"
    for uid in first:
        src, resource, rest = uid.split("/", 2)
        assert src == source and check_name(resource) and ":" in rest, uid

    # 2. bodies and snapshots
    store = FsFiles(f"file://{tmp / 'store'}")
    raw = StoreRaw(store)
    one = await land(make(), raw)
    assert [u.unit_id for u in one.units] == first
    for unit, body in await _bodies(raw, source, one.stored):
        assert sha256_hex(body) == unit.sha256 and len(body) == unit.byte_count
    files_before = await store.list("")
    two = await land(make(), raw)
    assert two.snapshot_id == one.snapshot_id, "an unchanged source gave a new snapshot"
    assert await store.list("") == files_before, "landing an unchanged source wrote files"
    latest = await raw.snapshot(source)
    assert latest is not None and latest.snapshot_id == one.snapshot_id

    # 3. parse
    bodies = await _bodies(raw, source, one.stored)
    tables = make_broken().parse(bodies)  # the broken transport proves parse never uses it
    again = make_broken().parse(bodies)
    assert tables and sum(t.num_rows for t in tables.values()) > 0, "parse gave no rows"
    assert set(tables) == set(again) and all(tables[n].equals(again[n]) for n in tables), "parse is not deterministic"

    # 4. check
    ok = await check(make(), expect_columns=expect_columns)
    assert ok.is_ok, ok.reason
    bad = await check(make_broken())
    assert not bad.is_ok and bad.error_class in {e.value for e in ErrorClass}, bad
    absent = await check(make(), expect_columns=("a_column_no_publisher_has",))
    assert not absent.is_ok and absent.error_class == ErrorClass.CHANGED_SHAPE.value

    # 5. a failure writes no snapshot
    empty = StoreRaw(FsFiles(f"file://{tmp / 'broken'}"))
    try:
        await land(make_broken(), empty)
    except Exception:
        pass
    else:
        raise AssertionError("landing through a broken transport did not fail")
    assert await empty.snapshot(source) is None
