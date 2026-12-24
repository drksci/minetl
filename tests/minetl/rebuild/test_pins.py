"""Pins (source-coverage task 1.5): what a recorded check keeps, and that a replay answers nothing else. The answers
here come from a fake publisher; `test_adapter_kinds.py` runs the pins of real ones."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import pytest
from typer.testing import CliRunner

from minetl.connectors.ports import ConnectorSpec
from minetl.core.http import HttpClient, HttpResponse
from minetl.landing import pins
from minetl.landing.check import check
from minetl.landing.connector import adapter_of
from minetl.landing.transport import Recording, Replay
from minetl.publish.stores import LocalObjectStore
from minetl.runner.__main__ import app
from rebuild.serving import Served
from rebuild.test_adapter_ogc_api import ROOT, ROWS, FakeApi
from rebuild.test_cycle import FILES, GOOD, LISTING, Publishers, World, reports

pytestmark = pytest.mark.fast

API = ConnectorSpec(source_id="xx_test_ogc", kind="ogc_api", url=ROOT, options={"collections": list(ROWS)})
CSV = ConnectorSpec(source_id="xx_test_file", kind="file", url="https://x.test/a.csv", options={"format": "csv"})


class Labelled(Served):
    """A document served with headers a connector reads and one it must not keep."""

    def get(self, url: str, params: Mapping[str, str | int] | None = None, **kw: Any) -> HttpResponse:
        reply = super().get(url, params, **kw)
        return reply._replace(headers={"etag": '"1"', "set-cookie": "session=secret"})


def recorded(spec: ConnectorSpec, publisher: object, folder: Path) -> int:
    """What `check --record` does, over a fake publisher."""
    spec = pins.pin_spec(spec)
    http = Recording(cast("HttpClient", publisher), keep=True)
    staging = LocalObjectStore(folder.parent / "staging")

    async def go() -> int:
        assert (await check(adapter_of(spec, http, staging, limit=pins.LIMIT, to_end=True))).is_ok
        assert http.answers is not None
        return await pins.write(folder, spec, http.answers, staging)

    return asyncio.run(go())


def tables(pin: pins.Pin, folder: Path) -> Mapping[str, pa.Table]:
    return asyncio.run(pins.decoded(pin, folder / "landed", LocalObjectStore(folder / "staging")))


def test_a_pin_holds_the_answers_the_settings_and_the_tables(tmp_path: Path) -> None:
    size = recorded(API, FakeApi(), tmp_path / "pin")
    pin = pins.load(tmp_path / "pin")
    assert pin.spec.options["page_size"] == pins.PAGE_SIZE and pin.limit == pins.LIMIT
    assert size == sum(f.stat().st_size for f in (tmp_path / "pin").iterdir()) <= pins.MAX_BYTES
    assert set(pin.tables) == set(ROWS) and not pins.differences(pin.tables, tables(pin, tmp_path))


def test_a_download_and_the_headers_a_connector_reads_are_kept_and_no_cookie(tmp_path: Path) -> None:
    recorded(CSV, Labelled(b"ID,name\n1,a\n"), tmp_path / "pin")
    pin = pins.load(tmp_path / "pin")
    assert [headers for _, headers in pin.answers.values()] == [{"etag": '"1"'}]
    assert tables(pin, tmp_path)["data"].num_rows == 1
    assert "secret" not in "".join(f.read_text() for f in (tmp_path / "pin").iterdir())


def test_a_request_the_pin_does_not_hold_fails_and_names_the_host(tmp_path: Path) -> None:
    recorded(API, FakeApi(), tmp_path / "pin")
    pin = pins.load(tmp_path / "pin")
    replay = Replay(pin.bodies, pin.answers)
    with pytest.raises(RuntimeError, match=r"a request to elsewhere\.test that was not stored"):
        replay.get("https://elsewhere.test/a")
    changed = pins.Pin(pin.spec.model_copy(update={"url": ROOT + "/more"}), pin.limit, pin.bodies, pin.answers, {})
    result = asyncio.run(check(changed.adapter(LocalObjectStore(tmp_path / "staging"))))
    assert not result.is_ok and "that was not stored" in result.detail


def test_a_changed_table_is_named_with_what_differs(tmp_path: Path) -> None:
    recorded(API, FakeApi(), tmp_path / "pin")
    pin = pins.load(tmp_path / "pin")
    first, second = sorted(ROWS)
    found = dict(tables(pin, tmp_path))
    found[first] = found[first].slice(0, 0)
    del found[second]
    assert pins.differences(pin.tables, found) == [f"{second}: the table is not given", f"{first}: rows, sha256 differ"]


def test_a_check_that_cannot_be_replayed_or_is_too_big_writes_no_pin(tmp_path: Path) -> None:
    staging = LocalObjectStore(tmp_path / "staging")
    with pytest.raises(pins.PinError, match="do not replay"):
        asyncio.run(pins.write(tmp_path / "pin", pins.pin_spec(API), {}, staging))
    big = b"ID,name\n" + b"1,abcdefghij\n" * 100_000
    with pytest.raises(pins.PinError, match="over 1000000"):
        recorded(CSV, Served(big), tmp_path / "pin")
    assert not (tmp_path / "pin").exists()


def test_a_folder_that_is_not_a_pin_is_left_as_it_is(tmp_path: Path) -> None:
    (tmp_path / "pin").mkdir()
    (tmp_path / "pin" / "notes").write_text("mine")
    with pytest.raises(pins.PinError, match="not a pin"):
        recorded(API, FakeApi(), tmp_path / "pin")
    assert (tmp_path / "pin" / "notes").read_text() == "mine"


def test_the_manifest_is_readable_and_states_each_request(tmp_path: Path) -> None:
    recorded(API, FakeApi(), tmp_path / "pin")
    manifest = json.loads((tmp_path / "pin" / pins.MANIFEST).read_text())
    assert set(manifest) == {"settings", "limit", "requests", "tables"}
    assert set(manifest["requests"]) == {f.name for f in (tmp_path / "pin").iterdir()} - {pins.MANIFEST}


def test_a_collection_has_no_pin(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = World(tmp_path, GOOD, LISTING, FILES, publishers=Publishers(reports(1)))
    world.run()  # the collection is listed from the other source's stored tables

    def given(*_: object) -> Publishers:
        return world.publishers

    monkeypatch.setattr("minetl.runner.__main__._client", given)
    monkeypatch.setenv("MINETL_STAGING", str(tmp_path / "staged"))
    args = ["check", FILES, "--store", world.url, "--catalog", str(world.catalog), "--work", str(world.work)]
    done = CliRunner().invoke(app, [*args, "--record", str(tmp_path / "pin")])
    assert done.exit_code == 1 and f"{FILES}: no pin, ckan_files is a collection" in done.output, done.output
    assert not (tmp_path / "pin").exists()
