import json

from ama import fetch, gold, schema, transform

MAPPING = {
    "fields": {
        "name": {"from": "n"},
        "alt_names": {"from": "syn", "op": "split", "sep": ";"},
        "status": {"from": "st", "op": "map", "map": "status"},
        "status_raw": {"from": "st"},
        "commodity_codes": {"from": "c", "op": "split", "sep": ","},
        "has_production": {"from": "p", "op": "yn"},
        "lon": {"from": "x"},
        "lat": {"from": "y"},
    },
    "constants": {"coord_crs_src": "EPSG:7844"},
    "maps": {"status": {"Abandoned": "ABANDONED"}},
}


def rec(i, **p):
    base = {"n": f"Mine {i}", "syn": "B; A;", "st": "Abandoned", "c": "cu, Au", "p": "Y", "x": 138.0, "y": -30.0}
    return {"id": str(i), "geometry": [138.0, -30.0], "properties": {**base, **p}}


def test_silver_is_schema_exact_and_deterministic():
    recs = [rec(2), rec(1), rec(1, c="U")]
    t = transform.silver_table("src", recs, MAPPING)
    assert t.schema.equals(schema.SILVER)
    rows = t.to_pylist()
    assert [r["site_uid"] for r in rows] == ["src:1", "src:2"]
    assert rows[0]["source_rows"] == 2 and rows[1]["source_rows"] == 1
    assert rows[0]["alt_names"] == ["A", "B"]
    assert rows[0]["commodity_codes"] == ["AU", "CU"]
    assert rows[0]["has_production"] is True
    assert transform.to_parquet(t) == transform.to_parquet(transform.silver_table("src", recs, MAPPING))


def test_unmapped_status_becomes_unknown_but_raw_is_kept():
    row = transform.silver_table("src", [rec(1, st="Brand new value")], MAPPING).to_pylist()[0]
    assert row["status"] == "UNKNOWN" and row["status_raw"] == "Brand new value"


def test_bronze_keeps_every_row_and_source_column():
    recs = [rec(1), rec(1, c="U")]
    t = transform.bronze_table("src", recs, fetch.infer_schema(recs))
    assert t.num_rows == 2
    assert set(recs[0]["properties"]) <= set(t.schema.names)


def test_schema_inference_widens():
    recs = [{"properties": {"a": 1, "b": 1, "c": None}}, {"properties": {"a": 2.5, "b": "x", "c": None}}]
    assert fetch.infer_schema(recs) == {"a": "float", "b": "string", "c": "null"}


def test_bucket_and_ama_id_are_stable():
    assert fetch.bucket_of("17", 8) == fetch.bucket_of("17", 8)
    assert 0 <= fetch.bucket_of("17", 8) < 8
    assert gold.ama_id("au_sa_mindep:17") == gold.ama_id("au_sa_mindep:17")
    assert gold.ama_id("au_sa_mindep:17").startswith("AMA-") and len(gold.ama_id("x")) == 14
    json.dumps(gold.ama_id("x"))


def _op(spec, props):
    return transform._apply(spec, props, {})


def test_op_int_float_upper():
    assert _op({"from": "a", "op": "int"}, {"a": "12"}) == 12
    assert _op({"from": "a", "op": "int"}, {"a": 12.0}) == 12
    assert _op({"from": "a", "op": "int"}, {"a": "x"}) is None
    assert _op({"from": "a", "op": "int"}, {}) is None
    assert _op({"from": "a", "op": "float"}, {"a": "1.5"}) == 1.5
    assert _op({"from": "a", "op": "float"}, {"a": " "}) is None
    assert _op({"from": "a", "op": "upper"}, {"a": " cu "}) == "CU"
    assert _op({"from": "a", "op": "upper"}, {"a": None}) is None


def test_list_valued_from_takes_first_non_null():
    spec = {"from": ["a", "b", "c"]}
    assert _op(spec, {"a": None, "b": "  ", "c": "z"}) == "z"
    assert _op(spec, {"a": "first", "b": "second"}) == "first"
    assert _op(spec, {}) is None
    assert _op({"from": ["a", "b"], "op": "float"}, {"b": "2"}) == 2.0


def test_reserved_lon_lat_come_from_geometry():
    m = {**MAPPING, "fields": {**MAPPING["fields"], "lon": {"from": "_lon"}, "lat": {"from": "_lat"}}}
    r = rec(1, x=None, y=None)
    r["geometry"] = [133.5, -23.5]
    row = transform.silver_table("src", [r], m).to_pylist()[0]
    assert (row["lon"], row["lat"]) == (133.5, -23.5)


def test_provenance_columns_come_from_the_catalogue_entry():
    src = {"country": "AU", "admin1": "AU-SA", "licence": "CC-BY-4.0"}
    row = transform.silver_table("au_sa_x", [rec(1)], MAPPING, src).to_pylist()[0]
    assert (row["country"], row["admin1"], row["licence"]) == ("AU", "AU-SA", "CC-BY-4.0")


def test_codes_op_keeps_leading_letters_of_each_part():
    spec = {"from": "c", "op": "codes", "sep": ";"}
    apply = transform._apply
    assert apply(spec, {"c": "Au(vs);Ag(vs)"}, {}) == ["AG", "AU"]
    assert apply(spec, {"c": " cu ; Cu(x); ;(zz); 12;Pb "}, {}) == ["CU", "PB"]
    assert apply(spec, {"c": None}, {}) == [] and apply(spec, {"c": "  "}, {}) == []
    # A quoted pair split on its comma: the quote sits on the first and last part.
    assert apply({**spec, "sep": ","}, {"c": '"BA,BX"'}, {}) == ["BA", "BX"]
    assert apply({**spec, "sep": ","}, {"c": "DS-Granite"}, {}) == ["DS"]


def test_lookup_op_gives_null_for_values_without_an_entry():
    m = {
        **MAPPING,
        "fields": {**MAPPING["fields"], "admin1_reported": {"from": "state", "op": "lookup", "map": "admin1"}},
        "maps": {**MAPPING["maps"], "admin1": {"WA": "AU-WA", "IOT": None}},
    }
    src = {"country": "AU", "admin1": None, "licence": "L", "bbox": [96.0, -55.0, 168.0, -8.0]}
    recs = [
        rec(1, state="WA"),
        rec(2, state="IOT"),
        rec(3, state="  "),
        rec(4, state="XX"),
        rec(5, state="WA", x=0, y=0),
    ]
    recs[4]["geometry"] = [10.0, 50.0]  # outside the country box: no region of this country
    got = {r["native_id"]: r["admin1_reported"] for r in transform.silver_table("src", recs, m, src).to_pylist()}
    assert got == {"1": "AU-WA", "2": None, "3": None, "4": None, "5": None}
