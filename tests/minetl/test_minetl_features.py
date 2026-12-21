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
from minetl.jobs.features import run_features
from minetl.sources.crosswalk import Vocabularies
from minetl.sources.features import TargetIndex, harmonise_features, join_index, resolve_links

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


def test_the_job_writes_features_and_links_for_each_source_and_resolves_sites(tmp_path: Path) -> None:
    root = tmp_path / "root"
    for table, source in (("45", "au_qld_mineopenings"), ("65", "au_qld_am"), ("75", "au_qld_am")):
        (root / "source" / source).mkdir(parents=True, exist_ok=True)
        (root / "source" / source / f"{table if source == 'au_qld_am' else 'data'}.parquet").write_bytes(
            parquet_bytes(layer(table), {})
        )
    (root / "registry").mkdir()
    (root / "registry" / "sites.parquet").write_bytes(
        parquet_bytes(pa.Table.from_pylist([{"site_key": k} for k in SITES]), {})
    )
    reports = run_features(root, CATALOG, ["au_qld_mineopenings", "au_qld_am"])
    by = {r.source_id: r for r in reports}
    assert by["au_qld_mineopenings"].links["site/resolved"] >= 23
    assert (root / "harmonised" / "au_qld_mineopenings" / "features.parquet").is_file()
    assert (root / "harmonised" / "au_qld_am" / "links.parquet").is_file()
    again = run_features(root, CATALOG, ["au_qld_mineopenings", "au_qld_am"])
    assert all(r.written == [] for r in again), "unchanged files are not rewritten"
