"""S5 group A: what a report's title, permits, stated extent and the publisher's own links may link to, the extents
publishers state, and both as `run` builds and publishes them. Titles are written in the form GSQ uses (CC BY 4.0); the
sites of the producer tests are invented positions."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import shapely
import yaml
from fakes import FakeArcgis

from minetl.contracts import facet_card_path, facet_path, table_path
from minetl.contracts.metadata import META_CONTENT
from minetl.core.arrow import parquet_bytes
from minetl.engine.stamp import stamp, table_hash
from minetl.landing.connector import adapter_of
from minetl.landing.land import land
from minetl.landing.ports import PLAIN
from minetl.landing.raw import StoreRaw
from minetl.producers.extent import EXTENT, extent_rows
from minetl.producers.extent import SCHEMA as EXTENT_SCHEMA
from minetl.producers.resolve import RESOLVE, Params, load_params, site_document_rows, tenement_key, words
from minetl.runner.catalogue import Catalogue
from minetl.runner.publish_facets import FACETS_REPO, publish_facets, verify_facets
from minetl.runner.run import run
from minetl.store.files import FsFiles
from minetl.store.publisher import FilePublisher

pytestmark = pytest.mark.fast

CATALOG = Path(__file__).resolve().parents[3] / "catalog"
SITES_SOURCE = "au_qld_minocc"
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
        "Golden Gate 1:100000 Geology Map Compilation",
        "Golden Gate 1:50000 Mine Map",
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


BOX_S5 = shapely.box(139.5, -21.0, 139.7, -20.8)  # holds s5 alone


def test_a_site_that_only_lies_in_the_stated_extent_has_no_row() -> None:
    assert _link("Annual report", shape=BOX_S5) == {}
    facets = yaml.safe_load((CATALOG / "minetl/rebuild/facets.yaml").read_text())
    assert "extent" not in facets["properties"]["method"]["values"]


def test_a_name_inside_the_stated_extent_names_the_field_its_score_rests_on() -> None:
    row = _link("Carbon Copy East", shape=BOX_S5)["s5"]
    assert (row["method"], row["confidence"]) == ("name", PARAMS.name_in_extent_score)
    assert [(e["method"], e["field"]) for e in row["evidence"]] == [("name", "title"), ("name", "GeoJSONextent")]


def test_a_pair_found_by_tenement_and_extent_is_a_tenement_link() -> None:
    row = _link("Annual report", shape=BOX_S5, permits=["EPM 9"], tenure=(("s5", "epm-9"),))["s5"]
    assert (row["method"], row["confidence"]) == ("tenement", PARAMS.tenement_score)
    assert [e["method"] for e in row["evidence"]] == ["tenement"]


def test_near_m_is_a_catalogue_value() -> None:
    point = shapely.Point(139.609, -20.90)  # about 940 m east of s5
    assert _link("Carbon Copy East", shape=point) == {}
    wider = PARAMS.model_copy(update={"near_m": 1000.0})
    assert list(_link("Carbon Copy East", shape=point, params=wider)) == ["s5"]


def test_an_unnamed_datum_lowers_the_score_and_a_projected_one_is_not_read() -> None:
    unnamed = _link("Carbon Copy East", shape=BOX_S5, crs=None)["s5"]["confidence"]
    assert unnamed == round(PARAMS.name_in_extent_score * PARAMS.unstated_datum, 4)
    assert _link("Carbon Copy East", shape=BOX_S5, crs="EPSG:28354") == {}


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


def _named_links(named: str, shape: Any = None, *, title: str = "Annual report") -> list[dict[str, Any]]:
    documents = pa.table(
        {
            "urn": ["d1"],
            "title": [title],
            "geometry_wkb": pa.array([None if shape is None else shapely.to_wkb(shape)], pa.binary()),
            "crs": ["EPSG:7844"],
        }
    )
    rows = site_document_rows(
        documents, _sites(), _members(), _statements(), params=PARAMS, licence="CC-BY-4.0", named={"d1": named}
    )
    return rows["site_document"].to_pylist()


AROUND_MORGAN = shapely.box(150.3, -23.7, 150.45, -23.6)  # holds s1 and s4


def test_a_mine_the_report_names_is_a_stated_link_that_outranks_every_other_method() -> None:
    (row,) = [r for r in _named_links("MOUNT MORGAN", AROUND_MORGAN, title="Mount Morgan mine") if r["site_id"] == "s1"]
    assert (row["method"], row["confidence"], row["unresolved"]) == ("stated", PARAMS.stated_score, None)
    assert [(e["method"], e["field"]) for e in row["evidence"]] == [
        ("stated", "REPORT_IS_OF_SITE_MINE"),
        ("name", "title"),
        ("name", "geometry_wkb"),
    ]
    assert PARAMS.stated_score > max(PARAMS.tenement_name_score, PARAMS.name_in_extent_score)


@pytest.mark.parametrize(
    ("named", "shape", "why"),
    [
        ("NO SUCH MINE", AROUND_MORGAN, "no site of that name in the stated extent"),
        ("GOLDEN GATE", AROUND_MORGAN, "no site of that name in the stated extent"),
        ("GOLDEN GATE", shapely.box(143.0, -21.0, 149.0, -18.0), "several sites of that name in the stated extent"),
        ("MOUNT MORGAN", None, "no stated extent to match the name in"),
    ],
)
def test_a_named_mine_that_is_not_found_is_kept_and_said_to_be_unresolved(named: str, shape: Any, why: str) -> None:
    (row,) = [r for r in _named_links(named, shape) if r["method"] == "stated"]
    assert (row["site_id"], row["confidence"], row["unresolved"]) == (None, None, why)
    assert (row["link_id"], row["evidence"][0]["as_written"]) == (f"d1|?{named}", named)


def test_each_name_of_a_list_is_its_own_link_and_an_empty_list_names_nothing() -> None:
    rows = _named_links("MOUNT MORGAN;NOWHERE", AROUND_MORGAN)
    assert {(r["site_id"], r["method"]) for r in rows} == {("s1", "stated"), (None, "stated")}
    assert [r for r in _named_links("[]", None)] == []


def test_a_mine_record_that_names_a_report_is_a_stated_link_even_when_no_site_holds_the_record() -> None:
    documents = pa.table({"urn": ["d1"], "native_id": ["cr000012"], "title": ["Annual report"]})
    refs = [("s1", "qdex/cr12"), ("gone", "qdex/cr12"), ("s2", "erms/erms12"), ("s3", "qdex/cr13")]
    n = len(refs)
    statements = pa.table(
        {
            "site_namespace": ["n"] * n,
            "site_key": [k for k, _ in refs],
            "attribute": ["site_document"] * n,
            "v_ref_kind": ["document"] * n,
            "v_ref_key": [r for _, r in refs],
            "statement_id": [f"st{i}" for i in range(n)],
            "source_table": ["Company reports"] * n,
        }
    )
    rows = site_document_rows(
        documents, _sites(), _members(), statements, params=PARAMS, licence="CC-BY-4.0", reference_system="qdex"
    )["site_document"].to_pylist()
    assert [(r["site_id"], r["method"], r["unresolved"]) for r in rows] == [
        ("s1", "stated", None),
        (None, "stated", "no site holds the record that names this report"),
    ]
    assert rows[0]["evidence"][0] == {
        "method": "stated",
        "field": "Company reports",
        "span_start": None,
        "span_end": None,
        "as_written": "n:s1",
        "statement_id": "st0",
    }
    assert rows[1]["link_id"] == "d1|?n:gone"


def test_a_name_that_ends_a_longer_name_names_nothing() -> None:
    sites = pa.table({"site_id": ["h"], "name": ["Hill Prospect"], "lon": [150.0], "lat": [-23.0]})
    members = pa.table({"site_id": ["h"], "namespace": ["n"], "key": ["h"]})

    def linked(title: str) -> list[str]:
        documents = pa.table({"urn": ["d1"], "title": [title]})
        rows = site_document_rows(documents, sites, members, _statements(), params=PARAMS, licence=None)
        return cast("list[str]", rows["site_document"]["site_id"].to_pylist())

    assert linked("EPM 4, Andys Hill prospect, final report") == []
    assert linked("EPM 4, drilling at Hill Prospect") == linked("EPM 4, Hill Prospect") == ["h"]


def _extents(*shapes: Any, crs: list[str | None] | None = None) -> list[dict[str, Any]]:
    documents = pa.table(
        {
            "urn": [f"d{i}" for i in range(len(shapes))],
            "geometry_wkb": pa.array([None if s is None else shapely.to_wkb(s) for s in shapes], pa.binary()),
            "geometry_field": ["GeoJSONextent"] * len(shapes),
            "crs": pa.array(crs or ["EPSG:7844"] * len(shapes), pa.string()),
        }
    )
    return extent_rows(documents, licence="CC-BY-4.0").to_pylist()


def test_a_stated_extent_is_a_row_that_can_be_searched_and_a_record_with_none_has_no_row() -> None:
    box = shapely.box(139.5, -21.0, 139.7, -20.8)
    (row,) = _extents(box, None)  # one shape a record: no second row for the envelope `bbox` repeats
    assert (row["document_id"], row["stated_in"], row["crs_as_stated"]) == ("d0", "GeoJSONextent", "EPSG:7844")
    assert row["bbox"] == pytest.approx([139.5, -21.0, 139.7, -20.8])
    assert shapely.from_wkb(row["geometry"]).intersects(shapely.Point(139.6, -20.9))
    stamped, _ = stamp(
        pa.Table.from_pylist([row], schema=EXTENT_SCHEMA),
        EXTENT.output("document_extent"),
        producer=EXTENT.id,
        producer_version=EXTENT.version,
        input_hash="0" * 64,
        source=None,
        licence=None,
    )
    assert (stamped["id"].to_pylist(), stamped["origin"].to_pylist()) == (["d0|GeoJSONextent"], ["source"])


def test_an_extent_is_converted_to_wgs84_or_recorded_as_unnamed() -> None:
    zone_54 = shapely.Point(500_000, 7_700_000)  # on the central meridian, 141 east
    converted, unnamed = _extents(zone_54, shapely.Point(141.0, -20.8), crs=["EPSG:28354", None])
    assert converted["bbox"][:2] == pytest.approx([141.0, -20.8], abs=0.1)
    assert converted["crs_as_stated"] == "EPSG:28354"
    assert unnamed["crs_as_stated"] is None and unnamed["bbox"][:2] == [141.0, -20.8]
    assert _extents(zone_54, zone_54, crs=[None, "EPSG:999999"]) == []  # no degrees, and a system nobody knows


# -- in `run` ----------------------------------------------------------------------------------------------------------

REPORTS = "au_qld_gsq_reports"


def _documents(store: Path, title: str, shape: Any) -> None:
    table = pa.table(
        {
            "urn": ["urn:d1"],
            "native_id": ["cr000001"],
            "title": [title],
            "permits": pa.array([[]], pa.list_(pa.string())),
            "geometry_wkb": pa.array([shapely.to_wkb(shape)], pa.binary()),
            "geometry_field": ["GeoJSONextent"],
            "crs": ["EPSG:7844"],
        }
    )
    path = store / table_path(REPORTS, "documents", 0)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(parquet_bytes(table, {META_CONTENT: table_hash(table)}))


def _run(tmp: Path, fake: Any) -> Any:
    store = FsFiles(f"file://{tmp / 'store'}")
    raw = StoreRaw(store)
    spec = Catalogue(CATALOG).source(SITES_SOURCE).entry.spec
    none: Any = None

    async def go() -> Any:
        await land(adapter_of(spec, fake, none), raw, PLAIN, now=lambda: datetime.now(UTC))
        return await run(store, raw, tmp / "work", CATALOG, [SITES_SOURCE])

    report = asyncio.run(go())
    assert report.error is None, report.error
    return report


def _calls(report: Any) -> dict[str, int]:
    return {k: v for s in report.stages for k, v in s.counts.calls.items()}


def test_run_publishes_both_facets_calls_nothing_again_and_a_new_site_reruns_only_the_join(tmp_path: Path) -> None:
    fake = FakeArcgis()
    everything = fake.features
    (held_back,) = [f for f in everything if f["attributes"]["occur_name"] == "MUNDERRA"]
    fake.features = [f for f in everything if f is not held_back]
    xs, ys = zip(*((f["geometry"]["x"], f["geometry"]["y"]) for f in everything), strict=True)
    around = cast("Any", shapely.box(min(xs) - 1, min(ys) - 1, max(xs) + 1, max(ys) + 1))
    _documents(tmp_path / "store", "Bantam mine and Munderra mine", around)

    first = _run(tmp_path, fake)
    assert _calls(first)["extent"] == _calls(first)["resolve_mentions"] == 1
    links = tmp_path / "store" / facet_path("site_document", "all", 0)
    before = set(pq.read_table(links)["id"].to_pylist())
    assert before

    assert _run(tmp_path, fake).calls == 0

    fake.features = everything
    third = _run(tmp_path, fake)
    assert "extent" not in _calls(third) and _calls(third)["resolve_mentions"] == 1
    assert len(set(pq.read_table(links)["id"].to_pylist()) - before) == 1

    repo = FilePublisher(tmp_path / "public", FACETS_REPO)
    publish_facets(tmp_path / "store", CATALOG, repo)
    _, rows = verify_facets(repo)
    assert rows["document_extent"] == 1 and rows["site_document"] == len(before) + 1
    card = repo.read(facet_card_path("site_document")).decode()
    assert "Of 30 links of method `name` read by hand" in card and "`tables/<source>/documents`" in card
