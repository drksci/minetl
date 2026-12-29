"""The connectors and settings that the guide shows work: each example connector passes the contract every connector
passes, and each block of YAML in the guide is one the program accepts."""

from __future__ import annotations

import asyncio
import importlib
import json
import re
import sys
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml

import minetl.runner.report_files  # noqa: F401  # pyright: ignore[reportUnusedImport]  registers `ckan_files`
from minetl.connectors import registry
from minetl.contracts import table_path
from minetl.contracts.metadata import META_SNAPSHOT
from minetl.contracts.names import check_source_id
from minetl.core.errors import OptionsError, TransientError
from minetl.core.http import FetchConfig, HttpResponse
from minetl.harness.adapter_contract import assert_adapter_contract
from minetl.landing.collection import collection_of
from minetl.runner import guide
from minetl.runner.catalogue import Catalogue, unknown_keys
from minetl.sources.catalogue import SourceEntry
from minetl.store.files import FsFiles
from rebuild.serving import Down, Served, adapter, connector, parsed_from_store, source_spec

pytestmark = pytest.mark.fast

ROOT = Path(__file__).resolve().parents[3]
URL = "https://register.test/register/records"
EXAMPLES = ("pages", "document", "files")


@pytest.fixture(autouse=True)
def examples(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The example connectors, registered for one test and no longer."""
    registry.kinds()
    monkeypatch.setattr(registry, "_KINDS", dict(registry._KINDS))  # pyright: ignore[reportPrivateUsage]
    for name in EXAMPLES:
        sys.modules.pop(f"rebuild.examples.{name}", None)
        importlib.import_module(f"rebuild.examples.{name}")
    yield


def _records(count: int) -> list[dict[str, Any]]:
    return [{"id": n, "name": f"mine {n}", "lon": 145.0, "lat": -17.0} for n in range(count)]


class Register:
    """The made-up publisher. A page of more than `most` records fails, as an overloaded server's does."""

    def __init__(self, count: int = 5, most: int = 100, *, says_total: bool = True) -> None:
        self.count, self.most, self.says_total = count, most, says_total
        self.limits: list[int] = []

    def get(self, url: str, params: Mapping[str, str | int] | None = None, **_: Any) -> HttpResponse:
        asked = params or {}
        offset, limit = int(asked["offset"]), int(asked["limit"])
        self.limits.append(limit)
        if limit > self.most:
            raise TransientError("HTTP 504", status=504)
        page: dict[str, Any] = {"records": _records(self.count)[offset : offset + limit]}
        if self.says_total:
            page["total"] = self.count
        return HttpResponse(200, {}, json.dumps(page).encode())


def _pages(served: object, **options: Any) -> Any:
    return adapter(source_spec("example_pages", URL, page_size=2, min_page_size=1, **options), served)


def test_the_paged_example_passes_the_contract_and_growth_shifts_nothing(tmp_path: Path) -> None:
    asyncio.run(
        assert_adapter_contract(
            lambda: _pages(Register(says_total=False)),
            lambda: _pages(Down()),
            tmp_path,
            expect_columns=("name", "lat"),
            make_grown=lambda: _pages(Register(7, says_total=False)),
        )
    )


def test_the_paged_example_asks_for_a_failing_page_at_half_the_size(tmp_path: Path) -> None:
    register = Register(5, most=1)
    tables = parsed_from_store(_pages(register), _pages(Down()), tmp_path)
    assert tables["data"].num_rows == 5 and {1, 2} == set(register.limits)


def test_the_document_example_passes_the_contract(tmp_path: Path) -> None:
    spec = source_spec("example_document", URL)
    body = json.dumps([*_records(3), {"id": 9, "name": "late", "found": "1871"}]).encode()  # a field the first lacks
    names = ("name", "found")
    good, down = lambda: adapter(spec, Served(body)), lambda: adapter(spec, Down())
    asyncio.run(assert_adapter_contract(good, down, tmp_path, expect_columns=names))
    with pytest.raises(OptionsError):
        connector(source_spec("example_document", URL, page_size=5), Served(body))


def test_the_files_example_passes_the_contract(tmp_path: Path) -> None:
    listing = pa.table({"id": ["a", "b"], "log_url": [f"{URL}/a", f"{URL}/b"], "edited": ["1", "1"]})
    path = tmp_path / "listing" / table_path("xx_test_holes", "data", 0)
    path.parent.mkdir(parents=True)
    pq.write_table(listing.replace_schema_metadata({META_SNAPSHOT: "a-snapshot"}), path)
    store = FsFiles(f"file://{tmp_path / 'listing'}")
    spec = source_spec("example_files", URL, **{"from": "xx_test_holes"})
    log = json.dumps({"layers": [{"depth_m": 1.5, "rock": "slate"}]}).encode()

    def over(http: object) -> Callable[[], Any]:
        return lambda: cast("Any", collection_of(spec, cast("Any", http), cast("Any", None), store))

    asyncio.run(assert_adapter_contract(over(Served(log)), over(Down()), tmp_path, expect_columns=("rock", "sha256")))
    bad = parsed_from_store(over(Served(b'{"layers": 5}'))(), over(Down())(), tmp_path / "bad")["logs"]
    assert bad.column("layer_missing").to_pylist() == ["invalid"] * 2


SHOWN = [
    (page.name, block)
    for page in sorted((ROOT / guide.GUIDE).rglob("*.md"))
    for block in re.findall(r"^```yaml[^\n]*\n(.*?)^```", page.read_text(), re.M | re.S)
]


@pytest.mark.parametrize(("page", "block"), SHOWN, ids=[f"{p}-{i}" for i, (p, _) in enumerate(SHOWN)])
def test_every_yaml_block_of_the_guide_is_accepted(page: str, block: str) -> None:
    shown = cast("dict[str, Any]", yaml.safe_load(block))
    if set(shown) <= FetchConfig.model_fields.keys():
        FetchConfig.model_validate(shown)
        return
    for source, entry in shown.items():
        assert not unknown_keys(entry), f"{page}: {source}"
        check_source_id(source)
        read = Catalogue(ROOT / "catalog")._with_envelopes(entry)  # pyright: ignore[reportPrivateUsage]
        spec = SourceEntry.model_validate({**read, "source_id": source}).spec
        connector(spec, Served(b""))  # its options are checked by its connector


def test_the_guide_shows_the_shape_and_words_of_every_part_of_the_base_class() -> None:
    page = (ROOT / guide.GUIDE / "interface.md").read_text()
    for cls, words in guide.MEMBERS.items():
        assert words.keys() == guide.members(cls), cls.__name__
        assert all(f"| `{name}" in page for name in words)
    for cls, words in guide.FIELDS.items():
        assert list(words) == guide.field_names(cls), cls.__name__
