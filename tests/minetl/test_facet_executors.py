# ruff: noqa: E501  (fixture rows are one line each)
"""The generic executors and the shipped facet files, on small fixtures. No network."""

from __future__ import annotations

import json
import subprocess
import sys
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


def test_gazetteer_makes_one_place_of_a_point_and_an_area_and_fills_population_from_the_item(tmp_path: Path) -> None:
    points = pa.Table.from_pydict(
        {
            "osm_id": ["n1", "w2", "n3", "n4"],
            "name": ["Herberton", "Herberton", "Chillagoe", "Nowhere"],
            "place": ["village", "locality", "hamlet", "isolated_dwelling"],
            "lon": [145.384, 145.39, 144.524, 145.0],
            "lat": [-17.381, -17.39, -17.155, -17.0],
            "population": [None, "1,200", None, None],
            "wikidata": ["Q1", None, None, None],
            "alt_name": [None, "Old Herberton", None, None],
        }
    )
    ring = [[140, -20], [150, -20], [150, -15], [140, -15], [140, -20]]
    boundaries = pa.Table.from_pydict(
        {"name": ["Queensland"], "admin_level": ["4"], "geometry_wkb": [shapely.to_wkb(shapely.Polygon(ring))]}
    )
    items = pa.Table.from_pydict(
        {
            "item": ["http://www.wikidata.org/entity/Q2"],
            "itemLabel": ["Chillagoe"],
            "coord": ["Point(144.52 -17.15)"],
            "pop": ["192"],
        }
    )
    rows = run("gis", "gazetteer", tmp_path, {"p": points, "b": boundaries, "i": items}, points="p", boundaries="b", items="i",
               source_id="x", class_column="place", classes={"village": "town", "hamlet": "town", "locality": "locality"},
               order=["town", "locality"], levels={"state": "4"}, other_names=["alt_name"], merge_km=5, match_km=15)  # fmt: skip
    got = {r["name"]: r for r in rows}
    assert len(rows) == 2 and got["Herberton"]["place_id"] == "n1" and got["Herberton"]["feature_class"] == "town"
    assert (got["Herberton"]["population"], got["Herberton"]["alt_names"]) == (1200.0, "Old Herberton")
    assert (got["Chillagoe"]["population"], got["Chillagoe"]["record_id"]) == (192.0, "Q2")
    assert got["Chillagoe"]["state"] == "Queensland"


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


def test_project_maps_columns_values_and_constants(tmp_path: Path) -> None:
    t = pa.Table.from_pydict({"ref": ["1", "2", "3"], "ty": ["POPL", "SUB", "POPL"], "status": ["Y", "Y", "N"]})
    rows = run("rule", "project", tmp_path, {"t": t}, records="t", columns={"place_id": "ref", "feature_class": "ty"},
               value_maps={"feature_class": {"POPL": "town"}}, constants={"state": "Queensland"}, drop_when={"status": ["N"]})  # fmt: skip
    assert rows == [
        {"place_id": "1", "feature_class": "town", "state": "Queensland"},
        {"place_id": "2", "feature_class": "SUB", "state": "Queensland"},
    ]


_LOOK_UP_ALL = """
import sys
from pathlib import Path
from minetl.facets.executors import load_builtin, lookup
from minetl.facets.spec import load_facets

load_builtin()
refs = {(e.kind, e.name) for spec in load_facets(Path(sys.argv[1])).values() for e in spec.executors}
assert ("rule", "dossier_qa") in refs
for kind, name in sorted(refs):
    lookup(kind, name)
"""


def test_load_builtin_registers_every_executor_the_catalogue_names() -> None:
    """In a fresh process, as the scheduled Job runs: here another test's import could register a module that
    `BUILTIN_MODULES` lacks, and the Job would fail where the tests pass."""
    facets = Path(__file__).parents[2] / "catalog" / "minetl" / "facets"
    done = subprocess.run(
        [sys.executable, "-c", _LOOK_UP_ALL, str(facets)], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stderr
