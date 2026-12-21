"""Feature harmonising through the real mapping on rows recorded from the live layers (2026-12-22), and the linking.

The fixture rows are the publisher's own: the openings of two exemplar sites (9 and 14 of them), plus a few rows of
every other layer of the product. Nothing here names a source in code: the mapping and the catalogue entries do.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import yaml

from minetl.core.arrow import parquet_bytes, read_parquet
from minetl.sources.crosswalk import Vocabularies
from minetl.sources.features import (
    LINK_SCHEMA,
    SiteGrid,
    SitePoint,
    TargetIndex,
    harmonise_features,
    join_index,
    resolve_links,
)
from minetl.sources.harmonise import harmonise

ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / "catalog"
FIXTURES = ROOT / "tests" / "fixtures" / "minetl" / "features"
MAPPING = cast("dict[str, Any]", yaml.safe_load((CATALOG / "mappings" / "au_qld_abandonedmines.yaml").read_text()))
SITES = ["36233", "37000", "36321", "36362"]


def layer(name: str) -> pa.Table:
    return read_parquet(FIXTURES / f"{name}.parquet")


def run(names: list[str], source_id: str = "au_qld_x") -> Any:
    return harmonise_features(MAPPING, source_id, {n: layer(n) for n in names}, Vocabularies(CATALOG))


def index_with_sites() -> TargetIndex:
    index = TargetIndex()
    index.add("site", "au_qld_minocc", SITES)
    return index


def rows(table: pa.Table) -> list[dict[str, Any]]:
    return table.to_pylist()


def test_the_openings_of_the_two_exemplar_sites_are_counted_by_their_minocc_id() -> None:
    result = run(["45"])
    links = resolve_links(result.links, index_with_sites())
    by_site = Counter(r["target_key"] for r in rows(links) if r["target_key"] in ("36233", "37000"))
    assert by_site == {"36233": 9, "37000": 14}
    features = {r["feature_uid"]: r for r in rows(result.features)}
    kinds = {
        site: Counter(features[r["feature_uid"]]["working_type_raw"] for r in rows(links) if r["target_key"] == site)
        for site in ("36233", "37000")
    }
    assert kinds == {"36233": {"Portal": 3, "Vertical shaft": 6}, "37000": {"Portal": 2, "Vertical shaft": 12}}


def test_each_link_is_a_site_level_key_link_that_resolves() -> None:
    links = resolve_links(run(["45"]).links, index_with_sites())
    mine = [r for r in rows(links) if r["target_key"] in ("36233", "37000")]
    assert {(r["link_level"], r["link_method"], r["status"], r["confidence"]) for r in mine} == {
        ("site", "key", "resolved", 1.0)
    }


def test_a_zero_or_null_minocc_id_makes_no_link_and_a_key_we_do_not_hold_dangles() -> None:
    result = run(["45"])
    assert result.unlinked["site_working"] >= 2  # the recorded rows whose minocc_id is 0
    index = TargetIndex()
    index.add("site", "au_qld_minocc", ["36233"])
    states = Counter(r["status"] for r in rows(resolve_links(result.links, index)))
    assert states["dangling"] > 0 and states["resolved"] == 9


def test_a_target_nothing_is_held_for_stays_unchecked() -> None:
    states = {r["status"] for r in rows(resolve_links(run(["45"]).links, TargetIndex()))}
    assert states == {"unchecked"}


def test_openings_keep_the_publishers_word_the_term_and_the_fields_the_fixture_asks_for() -> None:
    features = rows(run(["45"]).features)
    portal = next(r for r in features if r["working_type_raw"] == "Portal")
    assert portal["working_type"] is not None and portal["working_type_match"] in ("exact", "close", "broad", "narrow")
    assert {"working_direction", "commodity", "working_ref", "remediation_status"} <= set(portal)
    assert portal["geometry_represents"] == "COLLAR" and portal["namespace"] == "au_qld_mineopenings"
    assert portal["feature_uid"] == f"au_qld_mineopenings:{portal['native_id']}"


def test_an_opening_without_a_position_stays_without_one() -> None:
    table = run(["45"]).features
    assert table["geometry_wkb"].null_count > 0 and "geometry_x" not in table.column_names


def test_a_layer_template_gives_every_shared_layer_the_same_columns_and_zero_years_are_null() -> None:
    result = run(["65", "90", "105", "75"], "au_qld_am")
    assert result.rows == {"65": 10, "90": 10, "105": 10, "75": 10}
    features = rows(result.features)
    assert all(r["namespace"] == "au_qld_am" and r["native_id"] for r in features)
    assert all(r["rehabilitation_year"] in (None, *[str(y) for y in range(1800, 2100)]) for r in features)
    assert "0" not in {r["target_key"] for r in rows(result.links)}, "a zero site reference is no link"
    tailings = [r for r in features if r["source_table"] == "90"]
    assert all(r["tailings_containment"] and r["working_type"] == "TAILINGS" for r in tailings)


def test_polygon_layers_keep_their_geometry_and_say_what_it_represents() -> None:
    result = run(["105", "62", "14"])
    for r in rows(result.features):
        assert r["geometry_wkb"] is not None and r["geometry_represents"] == "OUTLINE"
    underground = [r for r in rows(result.features) if r["source_table"] == "62"]
    assert {r["working_type"] for r in underground} == {"UNDERGROUND_UNSPECIFIED"}


def test_a_working_names_its_program_site_as_a_group_level_link_to_a_place() -> None:
    result = run(["75", "14"])
    index = TargetIndex()
    places = [r["native_id"] for r in rows(result.features) if r["row_kind"] == "place"]
    index.add("place", "au_qld_am_program", places)
    links = [r for r in rows(resolve_links(result.links, index)) if r["relation"] == "working_place"]
    assert links and {(r["link_level"], r["target_kind"]) for r in links} == {("group", "place")}


def test_a_survey_row_is_tied_to_the_opening_it_surveys_by_the_openings_own_reference() -> None:
    both = harmonise_features(MAPPING, "au_qld_x", {"45": layer("45"), "44": layer("44")}, Vocabularies(CATALOG))
    index = index_with_sites()
    join_index(MAPPING, both.features, index)
    subject = [r for r in rows(resolve_links(both.links, index)) if r["relation"] == "statements_subject"]
    assert subject and Counter(r["status"] for r in subject)["resolved"] >= 1
    survey = [r for r in rows(both.features) if r["row_kind"] == "statements"]
    assert survey and all(r["subject_key"] for r in survey)


def test_the_same_rows_give_the_same_bytes_and_nothing_names_the_run() -> None:
    a, b = run(["45", "65"]), run(["45", "65"])
    assert parquet_bytes(a.features, {}) == parquet_bytes(b.features, {})
    assert parquet_bytes(a.links, {}) == parquet_bytes(b.links, {})


def test_the_interpreter_sends_feature_layers_here_and_states_nothing_about_sites() -> None:
    from datetime import UTC, datetime

    result = harmonise(
        {"45": layer("45")},
        MAPPING,
        source_id="au_qld_mineopenings",
        retrieved_at=datetime(2026, 12, 22, tzinfo=UTC),
        vocabs=Vocabularies(CATALOG),
    )
    assert result.statements.num_rows == 0
    assert result.features is not None and result.features.features.num_rows == layer("45").num_rows
    assert next(c for c in result.coverage if c.table == "45").rows == layer("45").num_rows


def test_a_feature_no_key_links_is_linked_to_the_nearest_site_within_the_rule() -> None:
    import shapely

    features = pa.Table.from_pylist(
        [
            {"feature_uid": "x:1", "source_id": "x", "source_table": "t", "source_row": 1,
             "geometry_wkb": shapely.to_wkb(shapely.Point(144.0, -37.0))},
            {"feature_uid": "x:2", "source_id": "x", "source_table": "t", "source_row": 2,
             "geometry_wkb": shapely.to_wkb(shapely.Point(145.0, -37.0))},
        ]
    )  # fmt: skip
    sites = SiteGrid([SitePoint("AMA-A", 144.001, -37.0, "st"), SitePoint("AMA-B", 144.0, -37.003, "st")])
    empty = pa.Table.from_pylist([], schema=LINK_SCHEMA)
    links = rows(resolve_links(empty, TargetIndex(), features=features, nearest={"t": {"within_m": 500}}, sites=sites))
    assert [(r["feature_uid"], r["target_id"], r["link_method"]) for r in links] == [("x:1", "AMA-A", "nearest")]
    assert 80 < links[0]["distance_m"] < 100  # 0.001 degrees of longitude at 37 S


def test_a_geometry_column_is_present_when_the_connector_wrote_geometry_wkb() -> None:
    columns = run(["45"]).columns["45"]
    shapes = [c for c, s in MAPPING["tables"]["45"]["columns"].items() if isinstance(s, dict) and s.get("geometry")]
    assert shapes and all(columns[c] == "harmonised" for c in shapes)
