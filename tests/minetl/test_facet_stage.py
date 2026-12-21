"""The Job's facets stage: what is planned is read from the catalogue; outputs are addressed by the layout."""

from __future__ import annotations

from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
from test_ingest_job import CONFIG, ROOT

from minetl.core.ids import Urn
from minetl.jobs.facet_stage import plan_facets
from minetl.jobs.minetl_ingest import tables_of
from minetl.publish.layout import store_location, table_location, table_urn_of_folder

KINDS = {"arcgis", "file"}


def test_a_derived_table_has_one_folder_and_comes_back_from_it() -> None:
    urn = Urn.parse("urn:minetl:table:derived/geo/places")
    assert table_location(urn) == ("derived", "facets/geo/places")
    assert table_urn_of_folder("derived", "facets/geo/places") == urn
    assert store_location(urn) == ("derived", "facets/geo/places/part-00000.parquet")


def test_the_plan_is_read_from_the_catalogue() -> None:
    plan = plan_facets(ROOT / "catalog", KINDS)
    assert {"geo/places", "geo/site_places", "derive/work_extent", "hydrology/nearest_geofabric_stream"} <= set(
        plan.facet_ids
    )
    assert "answered by on-demand requests" in plan.skipped["discovery/link_judgement"]
    assert "terrain/site_terrain" in plan.skipped  # reads a table the Job does not build
    assert "au_qld_place_names" in plan.sources and "au_qld_minocc" in plan.sources_of("derive/work_extent", ())
    nothing = plan_facets(ROOT / "catalog", set())  # no extractor at all: nothing that reads a source is planned
    assert not any(b.source for s in nothing.specs.values() for b in s.inputs)


def test_planned_facet_outputs_become_derived_tables_resting_on_their_sources(tmp_path: Path) -> None:
    plan = plan_facets(ROOT / "catalog", KINDS)
    spec = plan.specs["derive/work_extent"]
    file = tmp_path / spec.output_path
    file.parent.mkdir(parents=True)
    pq.write_table(pa.table({"site_id": ["a"]}), file)  # pyright: ignore[reportUnknownMemberType]
    tables = tables_of(tmp_path, CONFIG, {}, plan)
    (derived,) = tables
    assert str(derived.table) == "urn:minetl:table:derived/derive/work-extent"
    assert derived.path == "facets/derive/work-extent/part-00000.parquet"
    assert set(derived.source_ids) == {"au_qld_minocc", *CONFIG.sources}
