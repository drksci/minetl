"""`resolve_mentions`: what a report's title, permits and stated extent may link to. Titles are written in the form
GSQ uses (CC BY 4.0); the sites are invented positions."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pyarrow as pa
import pytest
import shapely

from minetl.engine.stamp import stamp
from minetl.producers.resolve import RESOLVE, Params, load_params, site_document_rows, tenement_key, words

pytestmark = pytest.mark.fast

CATALOG = Path(__file__).resolve().parents[3] / "catalog"
PARAMS = load_params(CATALOG)

SITES: list[tuple[str, str, float | None, float | None]] = [
    ("s1", "Mount Morgan", 150.38, -23.65),
    ("s2", "Golden Gate", 143.55, -18.35),
    ("s3", "Golden Gate", 148.20, -20.05),
    ("s4", "Gold Mine", 150.40, -23.66),
    ("s5", "Carbon Copy East", 139.60, -20.90),
]


def _sites() -> pa.Table:
    ids, names, lons, lats = zip(*SITES, strict=True)
    licence = ["CC-BY-4.0"] * len(ids)
    return pa.table({"site_id": ids, "name": names, "lon": lons, "lat": lats, "licence": licence})


def _members() -> pa.Table:
    ids = [s[0] for s in SITES]
    return pa.table({"site_id": ids, "namespace": ["n"] * len(ids), "key": ids})


def _statements(*tenure: tuple[str, str]) -> pa.Table:
    """(site key, tenement as the mapping keys it)."""
    n = len(tenure)
    return pa.table(
        {
            "site_namespace": pa.array(["n"] * n, pa.string()),
            "site_key": pa.array([s for s, _ in tenure], pa.string()),
            "attribute": pa.array(["site_tenure"] * n, pa.string()),
            "v_ref_kind": pa.array(["tenure"] * n, pa.string()),
            "v_ref_key": pa.array([t for _, t in tenure], pa.string()),
            "statement_id": pa.array([f"st{i}" for i in range(n)], pa.string()),
        }
    )


def _link(
    title: str,
    *,
    permits: list[str] | None = None,
    shape: Any = None,
    crs: str | None = "EPSG:7844",
    tenure: tuple[tuple[str, str], ...] = (),
    params: Params = PARAMS,
) -> dict[str, dict[str, Any]]:
    documents = pa.table(
        {
            "urn": ["d1"],
            "title": [title],
            "permits": pa.array([permits or []], pa.list_(pa.string())),
            "geometry_wkb": pa.array([None if shape is None else shapely.to_wkb(shape)], pa.binary()),
            "geometry_field": ["GeoJSONextent"],
            "crs": pa.array([crs], pa.string()),
        }
    )
    out = site_document_rows(documents, _sites(), _members(), _statements(*tenure), params=params, licence="CC-BY-4.0")[
        "site_document"
    ]
    return {r["site_id"]: r for r in out.to_pylist()}


def test_mt_and_mount_are_one_word_and_the_span_is_the_text_as_written() -> None:
    title = "EPM 1, Mt Morgan mine, annual report"
    row = _link(title)["s1"]
    assert (row["method"], row["confidence"]) == ("name", PARAMS.name_score)
    found = row["evidence"][0]
    assert title[found["span_start"] : found["span_end"]] == found["as_written"] == "Mt Morgan"
    assert [w.text for w in words("MOUNT MORGAN")] == [w.text for w in words("Mt. Morgan")]


def test_a_name_of_generic_words_names_nothing() -> None:
    assert _link("Report on a gold mine") == {}


@pytest.mark.parametrize(
    "title",
    [
        "Golden Gate 1:100 000 sheet area",
        "Ore deposits of the Golden Gate goldfield",
        "EPM 2, Mount Golden Gate, final report",
        "EPM 3, Golden Gate Mines Ltd, final report",
    ],
)
def test_a_name_that_is_part_of_an_area_or_another_name_names_nothing(title: str) -> None:
    assert _link(title) == {}


def test_without_an_extent_or_a_tenement_a_name_must_be_spoken_of_as_a_mine() -> None:
    assert _link("Mount Morgan water supply") == {}
    assert list(_link("Geology of the Mount Morgan deposit")) == ["s1"]


def test_a_tenement_is_one_however_it_is_written() -> None:
    assert tenement_key("EPM 107") == tenement_key("EPM107") == tenement_key("epm-107") == "epm-107"
    assert tenement_key("ATP APPLICATION") is None


def test_tenement_and_name_together_score_highest() -> None:
    row = _link("ML 1234, Mount Morgan", permits=["ML 1234"], tenure=(("s1", "ml-1234"),))["s1"]
    assert (row["method"], row["confidence"]) == ("tenement_name", PARAMS.tenement_name_score)
    assert {(e["method"], e["field"]) for e in row["evidence"]} == {("name", "title"), ("tenement", "permits")}
    assert [e["statement_id"] for e in row["evidence"] if e["method"] == "tenement"] == ["st0"]


def test_a_tenement_alone_scores_less_the_more_sites_it_holds() -> None:
    one = _link("Annual report", permits=["EPM 9"], tenure=(("s1", "epm-9"),))
    two = _link("Annual report", permits=["EPM 9"], tenure=(("s1", "epm-9"), ("s5", "epm-9")))
    assert one["s1"]["confidence"] == PARAMS.tenement_score
    assert two["s1"]["confidence"] == round(PARAMS.tenement_score / 2**0.5, 4)


def test_a_shared_name_is_settled_by_the_stated_extent() -> None:
    title = "Golden Gate mine, final report"
    without = _link(title)
    assert {s: r["confidence"] for s, r in without.items()} == {s: PARAMS.name_score / 2 for s in ("s2", "s3")}
    near = _link(title, shape=shapely.box(143.0, -19.0, 144.0, -18.0))
    assert list(near) == ["s2"]
    assert near["s2"]["confidence"] == PARAMS.name_in_extent_score


def test_a_name_outside_the_stated_extent_is_another_place_unless_the_tenement_agrees() -> None:
    elsewhere = shapely.box(145.0, -26.0, 145.1, -25.9)
    assert _link("Mount Morgan mine", shape=elsewhere) == {}
    held = _link("Mount Morgan", shape=elsewhere, permits=["ML 7"], tenure=(("s1", "ml-7"),))
    assert held["s1"]["method"] == "tenement_name"


def test_a_one_site_extent_links_at_extent_score_and_a_wide_one_links_nothing() -> None:
    box = shapely.box(139.5, -21.0, 139.7, -20.8)
    row = _link("Annual report", shape=box)["s5"]
    assert (row["method"], row["confidence"]) == ("extent", PARAMS.extent_score)
    assert row["evidence"][0]["field"] == "GeoJSONextent"
    assert _link("Annual report", shape=box, params=PARAMS.model_copy(update={"extent_max_sites": 0})) == {}


def test_near_m_is_a_catalogue_value() -> None:
    point = shapely.Point(139.609, -20.90)  # about 940 m east of s5
    assert _link("Annual report", shape=point) == {}
    wider = PARAMS.model_copy(update={"near_m": 1000.0})
    assert list(_link("Annual report", shape=point, params=wider)) == ["s5"]


def test_an_unnamed_datum_lowers_the_score_and_a_projected_one_is_not_read() -> None:
    box = shapely.box(139.5, -21.0, 139.7, -20.8)
    unnamed = _link("Annual report", shape=box, crs=None)["s5"]["confidence"]
    assert unnamed == round(PARAMS.extent_score * PARAMS.unstated_datum, 4)
    assert _link("Annual report", shape=box, crs="EPSG:28354") == {}


def test_rows_stamp_as_a_derived_facet_and_carry_both_licences() -> None:
    rows = site_document_rows(
        pa.table({"urn": ["d1"], "title": ["Mount Morgan mine"]}),
        _sites(),
        _members(),
        _statements(),
        params=PARAMS,
        licence="CC-BY-SA-4.0",
    )["site_document"]
    assert rows["licence"].to_pylist() == ["CC-BY-4.0 AND CC-BY-SA-4.0"]
    stamped, _ = stamp(
        rows,
        RESOLVE.output("site_document"),
        source="au_qld_gsq_reports",
        licence=None,
        producer=RESOLVE.id,
        producer_version=RESOLVE.version,
        input_hash="0" * 64,
    )
    assert stamped["id"].to_pylist() == ["d1|s1"]
    assert stamped["origin"].to_pylist() == ["derived"]
