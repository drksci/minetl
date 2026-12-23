"""An existing rule file as a declared producer (`runner/derived/rule.py`)."""

from __future__ import annotations

import asyncio
import logging
import shutil
from pathlib import Path

import pyarrow as pa
import pytest
import yaml

from minetl.contracts import facet_card_path, facet_path, table_path
from minetl.contracts.columns import NOT_STATED_LICENCE
from minetl.contracts.metadata import META_CONTENT
from minetl.core.arrow import parquet_bytes
from minetl.facets.spec import FacetSpecError
from minetl.runner import derived
from minetl.runner.catalogue import Catalogue
from minetl.runner.derived import history
from minetl.runner.derived.rule import declared
from minetl.runner.publish_facets import _catalog_hash, publish_facets  # pyright: ignore[reportPrivateUsage]
from minetl.runner.run import StoreReader
from minetl.store.files import FsFiles
from rebuild.test_run import _facet, _files, _repo, _run  # pyright: ignore[reportPrivateUsage]

pytestmark = pytest.mark.fast

CATALOG = Path(__file__).resolve().parents[3] / "catalog"


def _calls(report: object) -> list[tuple[str, int]]:
    return [(s.name, s.counts.total_calls) for s in report.stages if s.counts.total_calls]  # type: ignore[attr-defined]


def test_run_builds_publishes_and_cards_a_declared_table_and_calls_it_again_only_for_a_change(tmp_path: Path) -> None:
    catalog = tmp_path / "catalog"
    shutil.copytree(CATALOG, catalog)
    _, first = _run(tmp_path, catalog=catalog)
    assert first.error is None, first.error
    assert {("vocabulary", 1), ("site_neighbours", 1)} <= set(_calls(first))

    terms = _facet(tmp_path, "vocabulary")
    assert terms.num_rows > 0 and terms["id"].to_pylist()[0] == "|".join(
        (terms["vocabulary_id"].to_pylist()[0], terms["term_id"].to_pylist()[0])
    )
    assert set(terms["licence"].to_pylist()) == {NOT_STATED_LICENCE}  # our own words
    near = _facet(tmp_path, "site_neighbours")
    sites = set(_facet(tmp_path, "site")["id"].to_pylist())
    assert near.num_rows > 0 and set(near["site_id"].to_pylist()) | set(near["neighbour_id"].to_pylist()) <= sites
    assert set(near["licence"].to_pylist()) == {"CC-BY-4.0"}

    repo = _repo(tmp_path)
    publish_facets(tmp_path / "store", catalog, repo)
    files = _files(repo)
    for table in ("vocabulary", "site_neighbours"):
        assert facet_path(table, "all", 0) in files and facet_card_path(table) in files

    _, second = _run(tmp_path, catalog=catalog)
    assert second.calls == 0 and second.written == 0

    rule = catalog / "minetl" / "facets" / "geo" / "site_neighbours.yaml"
    rule.write_text(rule.read_text().replace("max_km: 10", "max_km: 9"))
    _, third = _run(tmp_path, catalog=catalog)
    assert third.error is None and _calls(third) == [("site_neighbours", 1)]


def _put_table(tmp: Path, source: str, table: str, rows: pa.Table) -> None:
    path = tmp / "store" / table_path(source, table, 0)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(parquet_bytes(rows, {META_CONTENT: f"{source}/{table}/{rows.num_rows}"}))


def test_a_licence_is_that_of_the_sources_read_and_a_facet_hands_it_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalog = tmp_path / "catalog"
    shutil.copytree(CATALOG, catalog)
    further = {  # reads another declared table: its key is `id` as published and `site_id` to the rule
        "id": "far_city",
        "group": "geo",
        "version": "1",
        "title": "A test table",
        "inputs": [{"name": "cities", "facet": "geo/nearest_cities"}],
        "depends_on": ["geo/nearest_cities"],
        "executors": [
            {"kind": "rule", "name": "project", "params": {"records": "cities", "columns": {"site_id": "site_id"}}}
        ],
        "outputs": {"table": "far_city", "key": ["site_id"], "columns": {"site_id": "string"}},
    }
    (catalog / "minetl" / "facets" / "geo" / "far_city.yaml").write_text(yaml.safe_dump(further))
    added = (declared("geo/nearest_cities", catalog), declared("geo/far_city", catalog))
    assert [e.after for e in added] == [("site",), ("nearest_cities",)]
    others = tuple(e for e in derived.REGISTRY if e.spec.id != history.RUN.id)
    monkeypatch.setattr(derived, "REGISTRY", (*others, *added))

    _run(tmp_path, catalog=catalog)
    city = {"osm_id": ["n1"], "name": ["Town"], "place": ["city"], "lon": [145.0], "lat": [-17.0], "other": ["x"]}
    _put_table(tmp_path, "au_nat_osm", "places", pa.table(city))
    _, built = _run(tmp_path, catalog=catalog)
    assert built.error is None, built.error

    for table in ("nearest_cities", "far_city"):
        assert set(_facet(tmp_path, table)["licence"].to_pylist()) == {"CC-BY-4.0 AND ODbL-1.0"}
    assert _facet(tmp_path, "far_city")["id"].to_pylist() == _facet(tmp_path, "nearest_cities")["id"].to_pylist()
    for table in ("vocabulary", "site_neighbours", "site"):  # built from nothing of OpenStreetMap
        assert not any("ODbL" in (one or "") for one in _facet(tmp_path, table)["licence"].to_pylist())


def test_an_input_that_is_not_published_builds_nothing_and_is_named(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    reader = StoreReader(FsFiles(f"file://{tmp_path}"), Catalogue(CATALOG))
    with caplog.at_level(logging.WARNING):
        assert asyncio.run(declared("geo/nearest_cities").steps(reader)) == []
    assert "geo/nearest_cities: not built" in caplog.text
    assert "sites (registry/sites)" in caplog.text and "points (au_nat_osm places)" in caplog.text


@pytest.mark.parametrize(
    ("facet", "named"),
    [("terrain/site_terrain", "'products'.*imagery/terrain_products"), ("terrain/site_scene", "imagery/elevation")],
)
def test_an_input_of_a_kind_no_producer_reads_is_refused_when_declared(facet: str, named: str) -> None:
    with pytest.raises(FacetSpecError, match=f"{facet}.*{named}"):
        declared(facet)


def test_a_table_is_built_after_everything_it_reads() -> None:
    assert declared("geo/vocabulary").after == ()
    assert declared("geo/site_places").after == ("site", "places")
    assert declared("ground/site_ground").after == ("site", "site_terrain", "nearest_state_watercourse")


def test_the_manifest_hash_covers_the_rule_files(tmp_path: Path) -> None:
    catalog = tmp_path / "catalog"
    shutil.copytree(CATALOG, catalog)
    for name in ("minetl/facets/geo/site_neighbours.yaml", "minetl/rules/au_qld_fossicking.yaml"):
        before = _catalog_hash(catalog)
        (catalog / name).write_text((catalog / name).read_text() + "# changed\n")
        assert _catalog_hash(catalog) != before


def test_every_rule_of_an_app_table_is_one_line(tmp_path: Path) -> None:
    for facet in ("geo/site_geography", "discovery/heritage_links", "access/site_land", "access/site_access"):
        declared(facet)
    for facet in ("geo/places", "geo/place_places", "places/site_public_places"):
        declared(facet)
    declared("hydrology/nearest_state_watercourse")
