# ruff: noqa: E501
"""The land, access, ground and places facets (procedural, no model), on recorded layer pages and small tables."""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import shapely

from minetl.connectors.arcgis_layer import LayerInfo
from minetl.connectors.arcgis_table import build_table
from minetl.facets.executors import load_builtin, lookup
from minetl.facets.ports import RunContext
from minetl.facets.spec import FacetSpec, load_facets
from minetl.sources.catalogue import load_entry

ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / "catalog"
FIXTURES = ROOT / "tests" / "fixtures" / "minetl"
SPECS = load_facets(CATALOG / "minetl" / "facets")


def layer_table(source: str, part: str) -> pa.Table:
    layer = json.loads((FIXTURES / source / f"{part}-layer.json").read_text())
    features = json.loads((FIXTURES / source / f"{part}-features.json").read_text())["features"]
    return build_table(LayerInfo.parse(json.dumps(layer).encode(), None), [json.dumps({"features": features}).encode()])


def spec(facet_id: str) -> FacetSpec:
    return SPECS[facet_id]


def run(facet_id: str, index: int, inputs: dict[str, pa.Table]) -> pa.Table:
    load_builtin()
    ref = spec(facet_id).executors[index]
    ctx = RunContext(facet=facet_id, catalog_dir=CATALOG, now=datetime(2026, 12, 22, tzinfo=UTC), params=ref.params)
    return lookup(ref.kind, ref.name).fn(ctx, {n: inputs[n] for n in lookup(ref.kind, ref.name).uses(ref.params)})


def catalogue(*names: str) -> pa.Table:
    return pa.Table.from_pydict(
        {"file": list(names), "text": [(CATALOG / "minetl" / "rules" / n).read_text() for n in names]}
    )


# -- the sources --------------------------------------------------------------------------------------------------


def test_the_protected_areas_page_has_the_expected_rows_and_estate_types() -> None:
    table = layer_table("au_qld_protected_areas", "data")
    assert table.num_rows == 11
    assert Counter(table["esttype"].to_pylist()) == {"RR": 1, "CP": 2, "SF": 2, "NP": 2, "TR": 2, "NY": 2}
    assert "Palmer Goldfield Resources Reserve" in table["estatename"].to_pylist()
    assert all(b is not None for b in table["geometry_wkb"].to_pylist())


def test_the_fossicking_pages_have_the_expected_rows_per_layer() -> None:
    counts = {part: layer_table("au_qld_fossicking_areas", part).num_rows for part in ("11", "15", "20")}
    assert counts == {"11": 3, "15": 3, "20": 4}
    assert set(layer_table("au_qld_fossicking_areas", "15")["parcel_type"].to_pylist()) == {
        "Designated fossicking land"
    }


def test_the_new_entries_record_their_licence_evidence() -> None:
    import yaml

    raw = yaml.safe_load((CATALOG / "sources" / "au.yaml").read_text())
    for source_id, layers in (("au_qld_protected_areas", ()), ("au_qld_fossicking_areas", ("11", "15", "20"))):
        entry, loaded = raw[source_id], load_entry(CATALOG, source_id)
        assert (loaded.kind, entry["licence"], entry["redistribute"]) == ("arcgis", "CC-BY-4.0", True)
        assert entry["licence_evidence"] == "confirmed" and "data.qld.gov.au" in entry["licence_statement"]
        assert entry["role"] == "enrichment" and tuple(loaded.options.get("layers", ())) == layers


# -- site_land ----------------------------------------------------------------------------------------------------


def inside(table: pa.Table, column: str, value: str) -> tuple[float, float]:
    rows = table.to_pylist()
    row = next(r for r in rows if r[column] == value)
    point = cast("Any", shapely.from_wkb(row["geometry_wkb"])).representative_point()
    return point.x, point.y


def tenements(box: tuple[float, float, float, float]) -> pa.Table:
    wkb = shapely.to_wkb(shapely.box(*box))
    rows = [
        ("ML1", "ML 1", "Mining lease", "Granted", "Gold Pty Ltd", "2001-02-03", None, "2030-01-01"),
        ("ML2", "ML 2", "Mining lease", "Application", "Wallace, Ian Earl", None, "2025-05-05", None),
        (
            "EPM3",
            "EPM 3",
            "Exploration permit minerals",
            "Granted",
            "A Pty Ltd; Smith, Jo",
            "2020-01-01",
            "2019-01-01",
            "2026-01-01",
        ),
    ]
    cols = ("fileid", "tenname", "tentype", "tenstatus", "tenowner", "grantdate", "appdate", "expiredate")
    data: dict[str, list[Any]] = {c: [r[i] for r in rows] for i, c in enumerate(cols)}
    data["geometry_wkb"] = [wkb] * len(rows)
    return pa.Table.from_pydict(data)


def site_land() -> pa.Table:
    protected = layer_table("au_qld_protected_areas", "data")
    areas = layer_table("au_qld_fossicking_areas", "11")
    designated = layer_table("au_qld_fossicking_areas", "15")
    permission = layer_table("au_qld_fossicking_areas", "20")
    where = {
        "prohibited": inside(protected, "estatename", "Palmer Goldfield Resources Reserve"),
        "designated": inside(designated, "parcel_name", "Sapphire"),
        "permission": inside(permission, "parcel_name", "McDonald Flat"),
    }
    sites = pa.Table.from_pydict(
        {
            "site_id": ["reserve", "designated", "permission", "bush", "unlocated"],
            "lon": [*(where[k][0] for k in ("prohibited", "designated", "permission")), 100.0, None],
            "lat": [*(where[k][1] for k in ("prohibited", "designated", "permission")), -80.0, None],
        }
    )
    boxes = tenements(
        (
            where["designated"][0] - 0.2,
            where["designated"][1] - 0.2,
            where["designated"][0] + 0.2,
            where["designated"][1] + 0.2,
        )
    )
    heritage = pa.Table.from_pydict(
        {"site_id": ["designated", "bush"], "record_id": ["600123", "600124"], "title": ["A Mine Heritage Place", "Weak"],
         "url": ["https://example.org/h/600123", None], "source_id": ["au_qld_heritage_register"] * 2, "link_level": ["field", "region"]}
    )  # fmt: skip
    inputs = {
        "sites": sites, "tenements": boxes, "protected": protected, "fossicking_areas": areas, "designated": designated,
        "permission_areas": permission, "heritage": heritage,
    }  # fmt: skip
    parts = [run("access/site_land", 0, inputs), run("access/site_land", 1, inputs)]
    return pa.concat_tables([t.select(parts[1].column_names) for t in parts])


def test_site_land_rows_name_the_layer_class_status_and_snapshot() -> None:
    land = site_land()
    rows = land.to_pylist()
    assert list(land.column_names) == [
        "site_id",
        "layer",
        "area_id",
        "name",
        "class",
        "status",
        "holder",
        "date_from",
        "date_to",
        "source_id",
        "retrieved",
        "url",
    ]
    by = {(r["site_id"], r["layer"], r["class"]): r for r in rows}
    assert by[("reserve", "protected_area", "resources_reserve")]["name"] == "Palmer Goldfield Resources Reserve"
    assert by[("reserve", "protected_area", "resources_reserve")]["status"] == "listed"
    assert by[("reserve", "protected_area", "resources_reserve")]["date_from"] == "2016-07-01"
    assert by[("designated", "fossicking_area", "designated_fossicking_land")]["url"].startswith(
        "https://www.qld.gov.au/"
    )
    assert by[("permission", "general_permission_area", "general_permission_area")]["status"] == "current"
    assert all(r["retrieved"] == "2026-12-22" and r["source_id"] for r in rows)
    assert not [r for r in rows if r["site_id"] in ("bush", "unlocated") and r["layer"] != "heritage_place"]
    heritage = [r for r in rows if r["layer"] == "heritage_place"]
    assert [(r["site_id"], r["area_id"], r["status"]) for r in heritage] == [("designated", "600123", "listed")], (
        "a region-level link is not published; a field-level one is"
    )


def test_a_tenement_holder_is_published_only_when_it_is_a_company() -> None:
    land = site_land()
    ten = {r["area_id"]: r for r in land.to_pylist() if r["layer"] == "tenement" and r["site_id"] == "designated"}
    assert ten["ML1"]["holder"] == "Gold Pty Ltd" and ten["ML1"]["class"] == "ML" and ten["ML1"]["status"] == "granted"
    assert ten["ML1"]["date_from"] == "2001-02-03" and ten["ML1"]["date_to"] == "2030-01-01"
    assert (
        ten["ML2"]["holder"] is None
        and ten["ML2"]["status"] == "application"
        and ten["ML2"]["date_from"] == "2025-05-05"
    )
    assert ten["EPM3"]["holder"] is None, "one holder of two is a person: the whole value is withheld"


# -- site_access --------------------------------------------------------------------------------------------------


def land_row(
    site: str, layer: str, cls: str, name: str, status: str = "current", area: str | None = None
) -> dict[str, str]:
    return {
        "site_id": site,
        "layer": layer,
        "area_id": area or name,
        "name": name,
        "class": cls,
        "status": status,
        "holder": "",
        "date_from": "",
        "date_to": "",
        "source_id": "s",
        "retrieved": "2026-12-22",
        "url": "",
    }


def access(rows: list[dict[str, str]], site_ids: list[str]) -> dict[str, dict[str, Any]]:
    land = (
        pa.Table.from_pylist(rows)
        if rows
        else pa.Table.from_pylist([land_row("x", "tenement", "EPM", "n")]).slice(0, 0)
    )
    out = run(
        "access/site_access",
        0,
        {
            "sites": pa.Table.from_pydict({"site_id": site_ids}),
            "land": land,
            "rules": catalogue("au_qld_fossicking.yaml"),
        },
    )
    return {r["site_id"]: r for r in out.to_pylist()}


def test_access_classes_follow_the_cited_rules_in_precedence_order() -> None:
    rows = [
        land_row("park", "protected_area", "national_park", "Lakefield National Park", "listed"),
        land_row("rr", "protected_area", "resources_reserve", "Palmer Goldfield Resources Reserve", "listed"),
        land_row("rr_gpa", "protected_area", "resources_reserve", "Some Reserve", "listed"),
        land_row("rr_gpa", "general_permission_area", "general_permission_area", "Some GPA"),
        land_row("forest", "protected_area", "state_forest", "Durikai State Forest", "listed"),
        land_row("ml", "tenement", "ML", "ML 1", "granted"),
        land_row("ml", "fossicking_area", "designated_fossicking_land", "Rubyvale"),
        land_row("mla", "tenement", "ML", "ML 2", "application"),
        land_row("dfl", "fossicking_area", "designated_fossicking_land", "Sapphire"),
        land_row("fa", "fossicking_area", "fossicking_area", "Big Bessie"),
        land_row("gpa", "general_permission_area", "general_permission_area", "McDonald Flat"),
        land_row("ep", "tenement", "EPM", "EPM 3", "granted"),
        land_row("herit", "heritage_place", "heritage_register", "A Mine", "listed", "600123"),
    ]
    got = access(rows, ["park", "rr", "rr_gpa", "forest", "ml", "mla", "dfl", "fa", "gpa", "ep", "herit", "none"])
    classes = {k: v["access_class"] for k, v in got.items()}
    assert classes == {
        "park": "prohibited", "rr": "prohibited", "rr_gpa": "general_permission", "forest": "prohibited",
        "ml": "holder_consent", "mla": "holder_consent", "dfl": "designated", "fa": "designated",
        "gpa": "general_permission", "ep": "unknown", "herit": "unknown", "none": "unknown",
    }  # fmt: skip
    assert got["park"]["reasons"] == ["protected_area"] and "does not apply" in got["park"]["reasons_text"][0]
    assert got["ml"]["reasons"] == ["mining_tenure_granted", "designated_fossicking_land"], (
        "every rule that holds is listed, the first decides"
    )
    assert got["ep"]["reasons"] == ["exploration_permit", "land_not_decided"]
    assert got["herit"]["reasons"] == ["heritage_place", "land_not_decided"]
    assert got["none"]["reasons"] == ["land_not_decided"] and "no cadastral tenure layer" in got["none"]["summary"]
    assert "Palmer Goldfield Resources Reserve" in got["rr"]["summary"] and "ML 1" in got["ml"]["summary"]
    assert {v["as_of"] for v in got.values()} == {"2026-12-22"} and {v["rules_version"] for v in got.values()} == {
        "au_qld_fossicking@1"
    }


def test_the_rules_cite_a_section_or_say_so_and_never_promise_the_way_is_free() -> None:
    text = (CATALOG / "minetl" / "rules" / "au_qld_fossicking.yaml").read_text()
    spoken = "\n".join(re.findall(r'(?:sentence|safe|\b[a-z_]+): "([^"]+)"', text))
    assert not re.search(r"\b(safe|safely|open|accessible|explorable)\b", spoken, re.I), (
        "wording must not promise anything"
    )
    import yaml

    doc = yaml.safe_load(text)
    for rule in doc["rules"]:
        assert re.search(r"(Act 1994|Regulation 2019|Parks and Wildlife)", rule["cite"]), rule["id"]
        assert rule["sentence"]


# -- site_ground --------------------------------------------------------------------------------------------------


def ground(
    sites: list[dict[str, Any]],
    terrain: list[dict[str, Any]],
    near: list[dict[str, Any]],
    streams: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    inputs = {
        "sites": pa.Table.from_pylist(sites),
        "terrain": pa.Table.from_pylist(
            terrain,
            schema=pa.schema([("site_id", pa.string()), ("slope_max_deg", pa.float64()), ("relief_m", pa.float64())]),
        ),
        "near": pa.Table.from_pylist(
            near,
            schema=pa.schema([("site_id", pa.string()), ("feature_id", pa.string()), ("distance_m", pa.float64())]),
        ),
        "streams": pa.Table.from_pylist(
            streams, schema=pa.schema([("objectid", pa.int64()), ("stream_order", pa.int16())])
        ),
        "rules": catalogue("ground_advice.yaml"),
    }
    return {r["site_id"]: r for r in run("ground/site_ground", 0, inputs).to_pylist()}


def site(
    sid: str, commodity: str = "AU", name: str = "X", description: str | None = None, work_extent: str | None = None
) -> dict[str, Any]:
    return {
        "site_id": sid,
        "name": name,
        "primary_commodity_code": commodity,
        "description": description,
        "work_extent": work_extent,
    }


def test_ground_type_comes_from_the_keys_that_decided_it() -> None:
    got = ground(
        [site("tail", description="Mullock heap and a shaft"), site("deep", name="Herberton Deep Lead"), site("flat"), site("bench"), site("slope"), site("none"), site("reef", description="Quartz reef outcrop"), site("gem", "SAPH", description="Alluvial sapphire workings")],
        [{"site_id": s, "slope_max_deg": v, "relief_m": 5.0} for s, v in (("flat", 3.0), ("bench", 4.0), ("slope", 18.0))],
        [{"site_id": "flat", "feature_id": "7", "distance_m": 80.0}, {"site_id": "bench", "feature_id": "8", "distance_m": 300.0}, {"site_id": "slope", "feature_id": "9", "distance_m": 600.0}],
        [{"objectid": 7, "stream_order": 3}, {"objectid": 8, "stream_order": 1}, {"objectid": 9, "stream_order": 1}],
    )  # fmt: skip
    assert {k: v["ground_type"] for k, v in got.items()} == {
        "tail": "mullock_and_tailings", "deep": "deep_lead", "flat": "alluvial_flat", "bench": "bench_or_terrace",
        "slope": "eluvial_slope", "none": "unknown", "reef": "reef_outcrop", "gem": "alluvial_flat",
    }  # fmt: skip
    assert got["flat"]["setting"] == ["stream_distance", "slope"] and got["tail"]["setting"] == ["text_mullock"]
    assert (
        got["flat"]["methods"] == ["pan", "sieve_and_classifier", "detector"]
        and "sieve_and_classifier" in got["gem"]["methods"]
    )
    assert "watercourse_close" not in got["flat"]["advice_ids"] and "stream_order_larger" in got["flat"]["advice_ids"]
    assert got["tail"]["advice_ids"][:2] == ["type_mullock_and_tailings", "hazard_old_workings"]
    assert all(
        v["basis"] == "rule:ground_v1" and {"limit_hand_tools", "limit_digging_depth"} <= set(v["advice_ids"])
        for v in got.values()
    )
    assert len(got["flat"]["advice"]) == len(got["flat"]["advice_ids"]) and "order 3" in " ".join(got["flat"]["advice"])


# -- places -------------------------------------------------------------------------------------------------------


GAZETTEER = pa.Table.from_pydict({
    "place_id": ["1", "2", "3", "4", "5"], "name": ["Mount Carbine", "Mutchilba", "Suburb", "Far", "Maytown"],
    "feature_class": ["town", "locality", "suburb", "town", "locality"], "lon": [145.1, 144.9, 145.1, 150.0, 144.2],
    "lat": [-16.5, -16.4, -16.5, -25.0, -15.9], "source_id": ["au_nat_osm"] * 5,
})  # fmt: skip


def test_public_places_carry_position_source_and_compass_bearing() -> None:
    sites = pa.Table.from_pydict({"site_id": ["a"], "lon": [145.0], "lat": [-16.5]})
    rows = run("places/site_public_places", 0, {"sites": sites, "places": GAZETTEER}).to_pylist()
    assert [(r["place_id"], r["kind"], r["bearing"]) for r in rows] == [("1", "town", "E"), ("2", "locality", "NW")]
    assert rows[0] == {
        "site_id": "a", "place_id": "1", "name": "Mount Carbine", "kind": "town", "lon": 145.1, "lat": -16.5,
        "distance_km": rows[0]["distance_km"], "bearing": "E", "source_id": "au_nat_osm",
    }  # fmt: skip
    assert 10 < rows[0]["distance_km"] < 11.5


def test_area_waypoints_are_the_places_in_each_area_plus_the_margin() -> None:
    areas = pa.Table.from_pydict(
        {"file": ["study_areas.yaml"], "text": [(CATALOG / "minetl" / "study_areas.yaml").read_text()]}
    )
    rows = run("places/area_waypoints", 0, {"places": GAZETTEER, "areas": areas}).to_pylist()
    got = {(r["area_id"], r["place_id"]) for r in rows}
    assert ("palmer-river", "5") in got, "Maytown lies inside the Palmer River envelope"
    assert not {("palmer-river", "1"), ("palmer-river", "2")} & got and not [
        r for r in rows if r["place_id"] in ("3", "4")
    ]
    assert set(rows[0]) == {"area_id", "place_id", "name", "kind", "lon", "lat", "source_id"}


def test_the_nearest_city_is_the_nearest_place_tagged_city_at_any_distance() -> None:
    sites = pa.Table.from_pydict({"site_id": ["a"], "lon": [145.196235], "lat": [-17.43]})
    points = pa.Table.from_pydict({
        "osm_id": ["n1", "n2", "n3"], "name": ["Irvinebank", "Cairns", "Townsville"], "place": ["town", "city", "city"],
        "lon": [145.2038648, 145.7736, 146.8169], "lat": [-17.43, -16.9206, -19.2590],
    })  # fmt: skip
    (row,) = run("geo/nearest_cities", 0, {"sites": sites, "points": points}).to_pylist()
    assert (row["site_id"], row["place_id"], row["name"], row["bearing"]) == ("a", "n2", "Cairns", "NE")
    assert set(row) == {"site_id", "place_id", "name", "distance_km", "bearing_deg", "bearing"}
    assert 80 < row["distance_km"] < 90
