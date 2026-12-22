# ruff: noqa: E501  (fixture rows are one line each)
"""The generic executors and the shipped facet files, on small fixtures. No network."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pytest
import shapely

from minetl.connectors.file_tables import csv_table, sparql_json_table, xml_table
from minetl.core.links import LinkLevel, LinkMethod, clamp
from minetl.facets.executors import load_builtin, lookup
from minetl.facets.ports import RunContext
from minetl.facets.runner import check_spec
from minetl.facets.spec import load_facets, order

CATALOG = Path(__file__).resolve().parents[2] / "catalog"


def ctx(tmp_path: Path, **params: Any) -> RunContext:
    return RunContext(
        facet="t/t", catalog_dir=CATALOG, now=datetime(2026, 12, 22, tzinfo=UTC),
        params=params,
    )  # fmt: skip


def run(kind: str, name: str, tmp_path: Path, inputs: dict[str, pa.Table], **params: Any) -> list[dict[str, Any]]:
    load_builtin()
    return lookup(kind, name).fn(ctx(tmp_path, **params), inputs).to_pylist()


SITES = pa.Table.from_pydict({
    "site_id": ["A", "B", "C", "D"],
    "site_namespace": ["ns", "ns", "ns", "ns"],
    "site_key": ["001", "2", "3", "4"],
    "name": ["VULCAN TIN", "VULCAN", "GREAT SOUTHERN TIN", "UNNAMED 084722"],
    "lon": [145.196, 150.0, 145.21, 145.3],
    "lat": [-17.427, -23.0, -17.43, -17.4],
})  # fmt: skip
AREAS = pa.Table.from_pydict({"site_id": ["A", "B", "C", "D"], "lga": ["Mareeba Shire"] * 2 + ["Mareeba Shire", None],
                  "locality": ["Irvinebank", "Gladstone", "Irvinebank", None], "mining_district": [None] * 4})  # fmt: skip


def test_the_footprint_method_can_never_claim_a_site_link() -> None:
    assert clamp(LinkMethod.FOOTPRINT, LinkLevel.SITE) is LinkLevel.FIELD
    assert clamp(LinkMethod.KEY, LinkLevel.SITE) is LinkLevel.SITE


def test_link_by_name_rare_names_link_and_shared_names_need_the_area(tmp_path: Path) -> None:
    records = pa.Table.from_pydict({
        "id": ["r1", "r2", "r3"],
        "title": ["Great Southern Tin Mine, Irvinebank", "Vulcan Mine Irvinebank annual report", "Vulcan Mine Gladstone"],
    })  # fmt: skip
    rows = run(
        "rule", "link_by_name", tmp_path,
        {"sites": SITES, "all_sites": SITES, "areas": AREAS, "records": records},
        records="records", source_id="s", record_kind="report", record_id="id",
        name_columns=["title"], area_columns=["title"], title="{title}",
    )  # fmt: skip
    got = {(r["site_id"], r["record_id"]): r for r in rows}
    assert got[("C", "r1")]["link_method"] == "title_phrase" and got[("C", "r1")]["confidence"] > 0.8
    # "vulcan" is shared by sites A and B: it links only where the record names the site's own area
    assert got[("A", "r2")]["link_method"] == "name_area"
    assert ("B", "r2") not in got and ("A", "r3") not in got
    assert got[("B", "r3")]["link_method"] == "name_area"
    assert not any(r["site_id"] == "D" for r in rows), "an unnamed site is never matched by name"


def test_link_by_name_with_a_position_drops_a_same_named_mine_elsewhere(tmp_path: Path) -> None:
    records = pa.Table.from_pydict(
        {"id": ["near", "far"], "mine": ["Vulcan", "Vulcan"], "lon": ["145.197", "151.0"], "lat": ["-17.428", "-25.0"]}
    )
    rows = run(
        "rule", "link_by_name", tmp_path, {"sites": SITES, "all_sites": SITES, "areas": AREAS, "records": records},
        records="records", source_id="s", record_kind="accident", record_id="id", name_columns=["mine"],
        position={"lon": "lon", "lat": "lat", "max_km": 1.5},
    )  # fmt: skip
    assert [(r["site_id"], r["record_id"], r["link_method"]) for r in rows] == [("A", "near", "name_position")]
    assert rows[0]["distance_km"] < 0.5


def test_link_by_key_joins_on_the_publishers_number(tmp_path: Path) -> None:
    records = pa.Table.from_pydict(
        {"ref": ["x", "y"], "SITE_NO": ["000001", "999"], "cite": ["Report 12", "Report 13"]}
    )
    rows = run(
        "rule", "link_by_key", tmp_path, {"sites": SITES, "records": records},
        records="records", source_id="s", record_kind="report", record_id="ref", key_column="SITE_NO", namespace="ns",
        title="{cite}",
    )  # fmt: skip
    assert [(r["site_id"], r["link_method"], r["link_level"], r["confidence"]) for r in rows] == [
        ("A", "key", "site", 1.0)
    ]


def _square(x: float, y: float, size: float = 0.1) -> bytes:
    return shapely.to_wkb(shapely.box(x, y, x + size, y + size))


def test_areas_of_names_the_smallest_polygon_with_its_edition(tmp_path: Path) -> None:
    lga = pa.Table.from_pydict(
        {
            "lga": ["Big", "Small"],
            "code": ["1", "2"],
            "geometry_wkb": [_square(145, -18, 1), _square(145.1, -17.5, 0.2)],
        }
    )
    rows = run(
        "gis", "areas_of", tmp_path, {"sites": SITES, "lga": lga},
        layers=[{"binding": "lga", "name_column": "lga", "code_column": "code", "name_out": "lga", "code_out": "lga_code", "edition_out": "lga_edition", "edition": "2026-12-07"}],
    )  # fmt: skip
    by = {r["site_id"]: r for r in rows}
    assert by["A"]["lga"] == "Small" and by["A"]["lga_code"] == "2" and by["A"]["lga_edition"] == "2026-12-07"
    assert by["B"]["lga"] is None and len(rows) == 4


def test_overlaps_links_every_covering_polygon(tmp_path: Path) -> None:
    poly = pa.Table.from_pydict(
        {
            "fileid": ["ML1", "EPM2"],
            "tenname": ["a", "b"],
            "geometry_wkb": [_square(145, -18, 1), _square(145.1, -17.5, 0.2)],
        }
    )
    rows = run(
        "gis",
        "overlaps",
        tmp_path,
        {"sites": SITES, "polygons": poly},
        polygons="polygons",
        source_id="s",
        record_kind="tenement",
        record_id="fileid",
        title="{tenname}",
    )
    assert {(r["site_id"], r["record_id"]) for r in rows if r["site_id"] == "A"} == {("A", "ML1"), ("A", "EPM2")}
    assert all(r["link_method"] == "position" for r in rows)


def test_near_ranks_by_distance_with_a_bearing_and_respects_the_radius(tmp_path: Path) -> None:
    places = pa.Table.from_pydict({"place_id": ["p1", "p2", "p3", "p4"], "name": ["Irvinebank", "Herberton", "Chillagoe", "Gladstone"],
                       "feature_class": ["town", "town", "town", "locality"], "lon": [145.205, 145.384, 144.524, 151.26], "lat": [-17.427, -17.381, -17.155, -23.84]})  # fmt: skip
    rows = run("gis", "near", tmp_path, {"sites": SITES.slice(0, 1), "places": places}, subject="sites", target="places",
               target_name="name", k=3, classes=["town"], edition="g1")  # fmt: skip
    assert [r["target_name"] for r in rows] == ["Irvinebank", "Herberton", "Chillagoe"]
    assert rows[0]["distance_km"] < 1.5 and rows[1]["bearing"] in {"E", "ENE", "ESE"} and rows[0]["edition"] == "g1"
    within = run(
        "gis",
        "near",
        tmp_path,
        {"sites": SITES.slice(0, 1), "places": places},
        subject="sites",
        target="places",
        k=9,
        max_km=30,
    )
    assert [r["target_id"] for r in within] == ["p1", "p2"], "Chillagoe is 60 km away; the radius leaves it out"


def test_near_can_list_a_tables_own_neighbours_without_itself(tmp_path: Path) -> None:
    rows = run(
        "gis",
        "near",
        tmp_path,
        {"sites": SITES, "all": SITES},
        subject="sites",
        target="all",
        target_id="site_id",
        k=5,
        max_km=10,
        exclude_self=True,
    )
    assert {(r["subject_id"], r["target_id"]) for r in rows} == {("A", "C"), ("C", "A")}


def test_dimensions_uses_the_one_parser_and_keeps_the_qualifier(tmp_path: Path) -> None:
    texts = pa.Table.from_pydict(
        {"site_no": [1, 2, 3], "work_extent": ["107 LONG, 2 WIDE AND 120 DEEP", "~453 DEEP", "UNKNOWN"]}
    )
    rows = {
        r["site_id"]: r
        for r in run(
            "rule",
            "dimensions",
            tmp_path,
            {"sites": SITES, "texts": texts},
            namespace="ns",
            key_column="site_no",
            text_column="work_extent",
        )
    }
    assert (rows["A"]["depth_m"], rows["A"]["length_m"], rows["A"]["width_m"]) == (120.0, 107.0, 2.0)
    assert (
        rows["B"]["depth_m"] == 453.0
        and rows["B"]["depth_qualifier"] == "approx"
        and rows["B"]["length_m"] is None
        and "C" not in rows
    )


def test_match_near_takes_a_value_only_from_a_same_named_record_nearby(tmp_path: Path) -> None:
    subjects = pa.Table.from_pydict(
        {
            "place_id": ["p1", "p2"],
            "name": ["Herberton", "Chillagoe"],
            "lon": [145.384, 144.524],
            "lat": [-17.381, -17.155],
        }
    )
    records = pa.Table.from_pydict(
        {
            "item": ["Q1", "Q2"],
            "itemLabel": ["Herberton", "Chillagoe"],
            "coord": ["Point(145.39 -17.38)", "Point(150.0 -23.0)"],
            "pop": ["900", "300"],
        }
    )
    rows = run("rule", "match_near", tmp_path, {"s": subjects, "r": records}, subject="s", records="r", record_name="itemLabel", record_wkt="coord",
               record_id="item", max_km=15, take={"population": "pop"}, types={"population": "float"}, carry=["place_id", "name"])  # fmt: skip
    got = {r["place_id"]: r for r in rows}
    assert got["p1"]["population"] == 900.0 and got["p1"]["record_id"] == "Q1"
    assert got["p2"]["population"] is None and got["p2"]["record_id"] is None


def test_vocabulary_flattens_the_ontology_files(tmp_path: Path) -> None:
    files = pa.Table.from_pydict(
        {
            "file": ["x.yaml"],
            "text": [
                "name: x\nversion: 2\nterms:\n  A: {label: Alpha, description: first, group: G}\n  B: {label: Beta}\n"
            ],
        }
    )
    rows = run("rule", "vocabulary", tmp_path, {"f": files}, files="f")
    assert [(r["vocabulary_id"], r["term_id"], r["label"], r["parent"], r["version"]) for r in rows] == [
        ("x", "A", "Alpha", "G", "2"),
        ("x", "B", "Beta", None, "2"),
    ]


def test_fill_rates_count_null_empty_and_empty_lists_as_unfilled(tmp_path: Path) -> None:
    t = pa.Table.from_pydict({"g": ["x", "x", "y"], "a": ["v", "", None], "b": [[1], [], [2]]})
    rows = run("rule", "fill_rates", tmp_path, {"t": t}, tables=[{"binding": "t", "group_by": "g"}])
    overall = {r["column"]: (r["filled"], r["rows"]) for r in rows if r["group"] is None}
    assert overall == {"a": (1, 3), "b": (2, 3)}


def test_project_maps_columns_values_and_constants(tmp_path: Path) -> None:
    t = pa.Table.from_pydict({"ref": ["1", "2", "3"], "ty": ["POPL", "SUB", "POPL"], "status": ["Y", "Y", "N"]})
    rows = run("rule", "project", tmp_path, {"t": t}, records="t", columns={"place_id": "ref", "feature_class": "ty"},
               value_maps={"feature_class": {"POPL": "town"}}, constants={"state": "Queensland"}, drop_when={"status": ["N"]})  # fmt: skip
    assert rows == [
        {"place_id": "1", "feature_class": "town", "state": "Queensland"},
        {"place_id": "2", "feature_class": "SUB", "state": "Queensland"},
    ]


def test_document_tables_keep_what_was_served() -> None:
    t = csv_table(b"Name,Notes\nVulcan,\n")
    assert t.to_pylist() == [{"Name": "Vulcan", "Notes": None}]
    x = xml_table(
        b'<r xmlns="urn:x"><place><id>1</id><name>A</name><alt>a1</alt><alt>a2</alt></place><place><id>2</id><name>B</name></place></r>',
        record_tag="place",
    )
    assert x.to_pylist()[0] == {"alt": ["a1", "a2"], "id": "1", "name": "A"} and x.to_pylist()[1]["alt"] == []
    sp = json.dumps({"head": {"vars": ["item", "qhr"]}, "results": {"bindings": [{"item": {"value": "Q1"}}]}}).encode()
    assert sparql_json_table(sp).to_pylist() == [{"item": "Q1", "qhr": None}]


def test_every_shipped_facet_validates_and_forms_a_dag() -> None:
    load_builtin()
    specs = load_facets(CATALOG / "minetl" / "facets")
    assert len(specs) >= 10
    for spec in specs.values():
        check_spec(spec)
    assert [s.facet_id for s in order(specs)].index("geo/site_geography") < [s.facet_id for s in order(specs)].index(
        "discovery/heritage_links"
    )


def test_a_discovery_facet_without_the_links_columns_would_be_caught() -> None:
    specs = load_facets(CATALOG / "minetl" / "facets")
    for fid, spec in specs.items():
        if spec.group == "discovery":
            assert list(spec.outputs.columns)[:3] == ["site_id", "source_id", "record_kind"], fid


def test_unknown_executor_names_are_refused() -> None:
    from minetl.core.errors import MinetlError

    with pytest.raises(MinetlError):
        lookup("rule", "no_such_executor")


def test_site_profile_collects_statements_per_site(tmp_path: Path) -> None:
    sites = pa.table({"site_id": ["a", "b"], "site_key": ["1", "2"], "name": ["Alpha", "Beta"]})
    # site a has two records: its own (ns 1) and another source's (other 9), joined by the registry
    members = pa.table({"site_id": ["a", "a", "b"], "namespace": ["ns", "other", "ns"], "key": ["1", "9", "2"]})

    def statement(key: str, attribute: str, ns: str = "ns", **kw: object) -> dict[str, object]:
        base: dict[str, object] = {
            "site_namespace": ns, "site_key": key, "attribute": attribute, "source_table": "T", "of_term": None, "v_text": None,
            "v_term_code": None, "v_num": None, "v_start": None, "v_end": None, "origin": "source", "confidence": 1.0,
        }  # fmt: skip
        return base | kw

    rows = [
        statement("1", "name", v_text="Alpha"),
        statement("1", "name", v_text="Old Alpha"),
        statement("9", "working_presence", "other", of_term="working_type:SHAFT", v_term_code="PRESENT"),
        statement("2", "working_presence", "other", of_term="working_type:PIT", v_term_code="PRESENT"),
        statement("1", "working_presence", of_term="working_type:ADIT", v_term_code="ABSENT"),
        statement("2", "activity_period", v_start="1902-01-01", v_end="1911"),
        statement("2", "activity_period", v_start="1895", v_end=None),
        statement("2", "commodity_amount", v_num=0.0, source_table="Total_Ores_Prod"),
    ]
    stmts = pa.Table.from_pylist(rows)
    columns = [
        {"name": "alt_names", "attributes": ["name"], "agg": "list", "except_name": True},
        {"name": "working_type_codes", "attributes": ["working_presence"], "take": "of_term_code", "term_code": "PRESENT", "agg": "list", "provenance": True},
        {"name": "first_year", "attributes": ["activity_period"], "take": "v_start", "agg": "min_year"},
        {"name": "last_year", "attributes": ["activity_period"], "take": "v_end", "agg": "max_year"},
        {"name": "has_production", "attributes": ["commodity_amount"], "take": "v_num", "agg": "positive"},
    ]  # fmt: skip
    out = run(
        "rule",
        "site_profile",
        tmp_path,
        {"sites": sites, "members": members, "stmts": stmts},
        sites="sites",
        members="members",
        statements=["stmts"],
        columns=columns,
    )
    got = {r["site_id"]: r for r in out}
    assert got["a"]["alt_names"] == ["Old Alpha"] and got["a"]["working_type_codes"] == ["SHAFT"]
    assert got["a"]["working_type_codes__origin"] == "source" and got["a"]["working_type_codes__confidence"] == 1.0
    assert got["b"]["first_year"] == 1895 and got["b"]["last_year"] == 1911
    assert got["b"]["working_type_codes"] is None  # key 2 of namespace `other` is no record of b
    assert got["b"]["has_production"] is None  # an amount of zero is not production, and absence is unknown, not false


def test_a_report_under_a_sites_tenement_links_where_it_names_the_site(tmp_path: Path) -> None:
    """The shipped facet file's params, then on to the dossier candidates and the plan count."""
    specs = load_facets(CATALOG / "minetl" / "facets")
    params = specs["discovery/permit_report_links"].executors[0].params
    sites = pa.Table.from_pydict({
        "site_id": ["L", "N", "T1", "T2", "X"],
        "name": ["LANCELOT TIN MINE", "NOWHERE REEF", "TWIN", "TWIN MINE", "THE TIN MINE"],
    })  # fmt: skip
    names = pa.Table.from_pydict({"site_id": ["N"], "attribute": ["name"], "values": [["NOWHERE", "ARBOUIN"]]})
    tenements = pa.Table.from_pydict({
        "site_id": ["L", "N", "T1", "T2", "X"],
        "record_id": ["EPM107"] * 5,
    })  # fmt: skip
    urn = "urn:minetl:document:gsq/{}".format
    ids = ["cr1", "cr2", "cr3"]
    documents = pa.Table.from_pydict({
        "urn": [urn(i) for i in ids],
        "native_id": ids,
        "title": ["EPM 107, ANNUAL REPORT", "EPM 107, ANNUAL REPORT", "LANCELOT AND TWIN MINES"],
        "permits": [["EPM 107"], ["EPM 107"], ["EPM 999"]],  # cr3 names the site under a tenement elsewhere
        "landing_url": [f"https://x/{i}" for i in ids],
    })  # fmt: skip
    files = pa.Table.from_pydict({
        "urn": [urn(f"{i}/1") for i in ids],
        "document_urn": [urn(i) for i in ids],
        "file_id": ["1"] * 3,
        "name": ["PLATE 19: LANCELOT TIN MINE PLAN OF WORKINGS", "GEOLOGICAL MAP, THE TIN DISTRICT", "PLAN"],
        "format": ["pdf"] * 3,
        "size_bytes": [1] * 3,
    })  # fmt: skip
    absent = pa.table({"site_id": pa.array([], pa.string())})  # what the runner gives for a missing optional table
    inputs = {
        "sites": sites, "all_sites": sites, "names": names, "tenements": tenements, "records": documents,
        "files": files, "fetched": absent, "pages": absent,
    }  # fmt: skip
    got = run("rule", "link_by_permit_name", tmp_path, inputs, **params)
    assert [(r["site_id"], r["record_id"], r["link_method"], r["link_level"], r["confidence"]) for r in got] == [
        ("L", "cr1", "permit_name", "site", 0.75)
    ], "cr2 names no site; cr3 is filed under no tenement of the sites"
    assert got[0]["evidence"].startswith('permit=EPM 107; name=lancelot; in file name "PLATE 19')

    fetched = pa.Table.from_pydict({"document_urn": [urn("cr2")], "sha256": ["ab"]})
    pages = pa.Table.from_pydict(
        {"sha256": ["ab"], "page": [3], "text": ["the Arbouin adit and the Twin shaft, Lancelot-south"]}
    )
    paged = run("rule", "link_by_permit_name", tmp_path, {**inputs, "fetched": fetched, "pages": pages}, **params)
    levels = {(r["site_id"], r["link_level"]) for r in paged if r["record_id"] == "cr2"}
    assert levels == {("L", "site"), ("N", "site"), ("T1", "group"), ("T2", "group")}

    load_builtin()
    links = lookup("rule", "link_by_permit_name").fn(ctx(tmp_path, **params), inputs)
    none = links.slice(0, 0)
    candidates = specs["dossier/document_candidates"].executors[0].params
    documents = documents.append_column("notes", pa.nulls(3, pa.string())).append_column(
        "is_open", pa.array([True] * 3)
    )
    rows = run(
        "rule", "document_candidates", tmp_path,
        {"sites": sites.slice(0, 1), "company_reports": none, "biblio": none, "permit_reports": links,
         "documents": documents.filter(pa.array([True, True, False])), "files": files,
         "overrides": pa.table({c: pa.array([], pa.string()) for c in ("site_id", "kind", "ref", "value", "reason")})},
        **candidates,
    )  # fmt: skip
    assert [(r["document_id"], r["link_method"], r["n_files"]) for r in rows] == [(urn("cr1"), "permit_name", 1)]
    plan_params = specs["dossier/plan_files"].executors[0].params
    counted = run("rule", "plan_files", tmp_path, {"candidates": pa.Table.from_pylist(rows)}, **plan_params)
    assert [(r["site_id"], r["n_plan_files"]) for r in counted] == [("L", 1)]
