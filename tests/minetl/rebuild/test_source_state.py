"""Every source says what state it is in and how it has been (`catalog_source`), and every connector kind describes
itself (`catalog_connector`): tasks 7.12 to 7.14."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import jsonschema
import pyarrow.parquet as pq
import pytest
from fakes import FakeArcgis

from minetl.connectors import registry
from minetl.contracts import docs_path, facet_path, source_card_path
from minetl.contracts.records import RunRow
from minetl.core.errors import MinetlError
from minetl.landing.check import REASONS
from minetl.runner.catalogue import Catalogue
from minetl.runner.publish_facets import publish_facets
from minetl.runner.runlog import record
from minetl.sources.catalogue import load_source_infos
from minetl.store.publisher import FilePublisher
from rebuild.test_cycle import AT, BAD, ENTRIES, GOOD, World, catalogue
from rebuild.test_run import CATALOG, _repo, _run  # pyright: ignore[reportPrivateUsage]
from rebuild.test_short_windows import Quiet

BLOCKED, NEVER = "au_x_blocked", "au_x_never"
HEALTH = ("last_checked_at", "last_ok_at", "failing_since", "last_error_class", "last_error", "success_rate_30d")
EXTRA = {
    BLOCKED: {**ENTRIES[GOOD], "not_filled": "blocked"},
    NEVER: {**ENTRIES[GOOD], "kind": "html"},
}


def _table(repo: FilePublisher, folder: Path, name: str = "catalog_source") -> dict[str, dict[str, Any]]:
    rows = pq.read_table(repo.fetch(facet_path(name, "all", 0), folder)).to_pylist()
    return {r["id"]: r for r in rows}


def _world(tmp: Path) -> World:
    world = World(tmp, GOOD, BAD)
    catalogue(world.catalog, GOOD, BAD, extra=EXTRA)
    return world


def test_geometry_the_server_leaves_out_is_counted_in_status_and_the_table(tmp_path: Path) -> None:
    gappy = {**ENTRIES[GOOD], "options": {"page_size": 8, "gappy": True, "geometry_window": 16}}
    world = World(tmp_path, GOOD)
    catalogue(world.catalog, GOOD, extra={GOOD: gappy})
    world.publishers.layer = Quiet(21, lost=(5, 6, 19))
    assert world.run() == 0, world.lines
    said = "the publisher gives no geometry for 3 of the 21 rows stored"
    found = world.states(GOOD)[GOOD]
    assert (found.state, found.reason, found.is_listed) == ("live", said, True)
    row = _table(world.facets_repo, tmp_path / "got")[GOOD]
    assert (row["state"], row["state_reason"]) == ("live", said)


def test_the_table_and_status_give_every_source_the_same_state(tmp_path: Path) -> None:
    world = _world(tmp_path)
    assert world.run() == 0, world.lines
    table = _table(world.facets_repo, tmp_path / "got")
    found = world.states(GOOD, BAD, BLOCKED, NEVER)
    assert set(table) == set(found)
    assert {s: r["state"] for s, r in table.items()} == {s: f.state for s, f in found.items()}
    assert (table[GOOD]["state"], table[GOOD]["state_reason"]) == ("live", None)
    assert (table[BLOCKED]["state"], table[BLOCKED]["state_reason"]) == ("not filled", "blocked")
    assert (table[NEVER]["state"], table[NEVER]["state_reason"]) == ("no reader", "kind html")
    assert (table[BAD]["state"], table[BAD]["state_reason"]) == ("failing", f"transient since {AT:%Y-%m-%d}")

    docs = {s["id"]: s for s in json.loads(world.facets_repo.read(docs_path()))["sources"]}
    for source, row in table.items():
        assert (docs[source]["state"], docs[source]["state_reason"]) == (row["state"], row["state_reason"])
        card = world.facets_repo.read(source_card_path(source)).decode()
        assert f"| Source state | {row['state']} |" in card
        assert f"| Reason | {row['state_reason'] or '-'} |" in card
    # an entry with no row is listed but credited with nothing
    assert BLOCKED not in world.facets_repo.read("README.md").decode()


def test_attempts_alone_make_no_commit_and_a_changed_state_is_published_with_fresh_health(tmp_path: Path) -> None:
    world = _world(tmp_path)
    assert world.run() == 0
    head, first = world.facets_repo.head(), _table(world.facets_repo, tmp_path / "first")
    for days in (8, 40):  # asked again: the good one unchanged, the failing one still failing
        assert world.run(AT + timedelta(days=days)) in (0, 1), world.lines
        assert world.facets_repo.head() == head

    layer = world.publishers.layer
    layer.features[0]["attributes"]["occur_name"] = "Renamed"
    layer.layer = {**layer.layer, "editingInfo": {"lastEditDate": 1_760_000_000_000}}
    later = AT + timedelta(days=60)
    world.run(later)
    after = _table(world.facets_repo, tmp_path / "after")
    assert world.facets_repo.head() != head
    assert after[GOOD]["last_checked_at"] >= later > first[GOOD]["last_checked_at"]
    assert after[BAD]["failing_since"] == first[BAD]["failing_since"] == AT


def _row(source: str, days_ago: int, status: str = "ok", kind: str = "run", **more: Any) -> RunRow:
    at = (AT - timedelta(days=days_ago)).isoformat()
    return RunRow(source, "urn:minetl:run:run/test", kind, at, at, status, **more)


def _health(tmp: Path, rows: Sequence[RunRow]) -> tuple[dict[str, dict[str, Any]], FilePublisher]:
    for row in rows:
        record(tmp / "store", row)
    _run(tmp)
    repo = _repo(tmp)
    publish_facets(tmp / "store", CATALOG, repo)
    return _table(repo, tmp / "got"), repo


def test_the_health_columns_say_what_the_history_holds(tmp_path: Path) -> None:
    def ago(days: int) -> datetime:
        return AT - timedelta(days=days)

    token = "https://example.test/q?token=hunter2 <html>raw</html>"
    failed = {"status": "failed", "message": token}
    table, repo = _health(
        tmp_path,
        [
            _row(GOOD, 40, "failed", error_class="transient"),  # out of the 30 days
            _row(GOOD, 8),
            _row(GOOD, 1, "unchanged"),
            _row(BAD, 10),
            _row(BAD, 2, error_class="transient", watermark={"value": token}, **failed),
            _row(BAD, 1, error_class="changed_shape", failed_units=(token,), **failed),
        ],
    )
    clean, bad = table[GOOD], table[BAD]
    assert [clean[c] for c in HEALTH] == [ago(1), ago(1), None, None, None, 1.0]
    words = REASONS["changed_shape"]  # pyright: ignore[reportArgumentType]
    assert [bad[c] for c in HEALTH] == [ago(1), ago(10), ago(2), "changed_shape", words, pytest.approx(1 / 3)]
    assert (bad["state"], bad["state_reason"]) == ("failing", f"changed_shape since {ago(2):%Y-%m-%d}")

    docs = {s["id"]: s for s in json.loads(repo.read(docs_path()))["sources"]}
    assert docs[BAD]["last_error"] == words and datetime.fromisoformat(docs[BAD]["failing_since"]) == ago(2)
    card = repo.read(source_card_path(BAD)).decode()
    for line in (
        f"| Failing since | {ago(2):%Y-%m-%d %H:%M}Z |",
        f"| Error | {words} |",
        "| Success rate, 30 days | 33% |",
    ):
        assert line in card
    said = [repo.read(path).decode(errors="replace") for path in repo.tree() if path.endswith((".md", ".json"))]
    assert not [text for text in said if "hunter2" in text] and "hunter2" not in repr(table)


def test_a_source_nothing_was_asked_of_has_no_health(tmp_path: Path) -> None:
    table, _ = _health(tmp_path, [_row(GOOD, 1)])
    assert [table[BAD][c] for c in HEALTH] == [None] * len(HEALTH)


def test_a_held_source_says_it_is_held_and_not_what_the_run_wrote_down(tmp_path: Path) -> None:
    table, _ = _health(tmp_path, [_row(GOOD, 1, "held", message="column secret_name is gone")])
    assert table[GOOD]["state"] == "held" and "secret_name" not in table[GOOD]["state_reason"]


def test_every_registered_kind_has_a_row_whose_schema_takes_each_entry_of_it(tmp_path: Path) -> None:
    _run(tmp_path, FakeArcgis())
    repo = _repo(tmp_path)
    publish_facets(tmp_path / "store", CATALOG, repo)
    table = _table(repo, tmp_path / "got", "catalog_connector")
    assert set(table) == registry.kinds()
    found = {c["kind"]: c["storage_modes"] for c in json.loads(repo.read(docs_path()))["connectors"]}
    assert found == {kind: [m.value for m in registry.traits(kind).storage] for kind in table}
    assert all(row["summary"] for row in table.values())

    catalog = Catalogue(CATALOG)
    checked, unread = 0, 0
    bad: list[str] = []
    validators = {k: jsonschema.Draft202012Validator(json.loads(r["options_schema"])) for k, r in table.items()}
    for source in load_source_infos(CATALOG):
        if (kind := catalog.raw_entry(source).get("kind")) not in table:
            continue
        try:  # the options as the loader gives them: a study area is its boxes
            options = catalog.source(source).entry.spec.options
        except MinetlError:
            unread += 1
            continue
        checked += 1
        if not validators[str(kind)].is_valid(json.loads(json.dumps(options, default=str))):
            bad.append(source)
    print(f"options checked={checked} unread={unread} invalid={len(bad)}")
    assert checked and not bad and not unread


def test_a_new_kind_documents_itself(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    registry.kinds()
    new = type(
        "New",
        (),
        {
            "__doc__": "Reads a new protocol.",
            "Options": registry.options_model("file"),
            "traits": registry.traits("file"),
        },
    )
    monkeypatch.setitem(registry._KINDS, "new_kind", new)  # pyright: ignore[reportPrivateUsage]
    _run(tmp_path)
    repo = _repo(tmp_path)
    publish_facets(tmp_path / "store", CATALOG, repo)
    assert _table(repo, tmp_path / "got", "catalog_connector")["new_kind"]["summary"] == "Reads a new protocol."
    found = {c["kind"]: c for c in json.loads(repo.read(docs_path()))["connectors"]}
    assert found["new_kind"]["options_schema"]["type"] == "object"
    assert found["new_kind"]["storage_modes"] == ["keep", "reference", "never"]
