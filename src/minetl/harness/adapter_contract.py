"""The contract every adapter passes, run against a fake or a pin (never the network).

A connector's own test file calls `assert_adapter_contract` with a factory that builds its adapter over recorded
responses. It checks what the rest of the system relies on and no connector may get wrong:

1. listing is stable: two listings give the same unit ids in the same order, all unique and well formed;
2. bodies are kept as served: each stored body's hash is its name, and landing twice stores nothing new and gives the
   same snapshot id;
3. parse needs no network and is deterministic: stored bodies give the same tables twice, with at least one row;
4. `check` says ok on a working source, with a change marker or without one (a kind need give none), and names an
   error class on a broken one, a failed marker request included, without raising;
5. a failure part-way writes no snapshot: the previous one stays current;
6. boundaries are stable (when `make_grown` is given: the same source with records added): the units that existed
   keep their ids, and all but the last two keep their bytes, so growth refetches a little and shifts nothing.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

from minetl.contracts import ErrorClass, sha256_hex
from minetl.contracts.names import check_name
from minetl.contracts.sizes import MAX_UNITS_CHANGED_BY_GROWTH
from minetl.contracts.states import Part
from minetl.landing.check import check
from minetl.landing.land import land
from minetl.landing.ports import PLAIN, Adapter, UnitRecord
from minetl.landing.raw import StoreRaw
from minetl.store.files import FsFiles


async def _bodies(raw: StoreRaw, source: str, units: Sequence[UnitRecord]) -> list[tuple[UnitRecord, bytes | Path]]:
    return [(u, await raw.body(source, u)) for u in units]


async def _listing(adapter: Adapter) -> list[str]:
    """Unit ids as `land` sees them: the change marker is read first, then the units are listed."""
    await adapter.probe()
    return [u.unit_id async for u in adapter.units(PLAIN)]


async def assert_adapter_contract(
    make: Callable[[], Adapter],
    make_broken: Callable[[], Adapter],
    tmp: Path,
    *,
    expect_columns: Sequence[str] = (),
    make_grown: Callable[[], Adapter] | None = None,
) -> None:
    """`make` builds the adapter over recorded responses; `make_broken` builds one whose transport fails."""
    source = make().source

    # 1. listing
    first = await _listing(make())
    second = await _listing(make())
    assert first, "the adapter listed no units"
    assert first == second, "two listings gave different units"
    assert len(set(first)) == len(first), "a unit id is repeated"
    for uid in first:
        src, resource, rest = uid.split("/", 2)
        assert src == source and check_name(resource) and ":" in rest, uid

    # 2. bodies and snapshots
    store = FsFiles(f"file://{tmp / 'store'}")
    raw = StoreRaw(store)
    one = await land(make(), raw, PLAIN)
    assert [u.unit_id for u in one.units] == first
    for unit, held in await _bodies(raw, source, one.stored):
        body = held.read_bytes() if isinstance(held, Path) else held
        assert sha256_hex(body) == unit.sha256 and len(body) == unit.byte_count
    files_before = await store.list("")
    two = await land(make(), raw, PLAIN)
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
        await land(make_broken(), empty, PLAIN)
    except Exception:
        pass
    else:
        raise AssertionError("landing through a broken transport did not fail")
    assert await empty.snapshot(source) is None

    # 6. stable boundaries
    if make_grown is not None:
        grown = await land(make_grown(), raw, PLAIN)
        before = {u.unit_id: u.sha256 for u in one.units if u.part == Part.ROWS}
        after = {u.unit_id: u.sha256 for u in grown.units if u.part == Part.ROWS}
        assert set(before) <= set(after), "a unit that existed is gone after the source grew"
        changed = [u for u in before if after[u] != before[u]]
        assert len(changed) <= MAX_UNITS_CHANGED_BY_GROWTH, f"growth changed {len(changed)} existing units"
