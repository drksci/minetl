"""Stage: lossless Parquet from synthetic evidence."""

from __future__ import annotations

import datetime as dt
import json

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import shapely

from ama.stage import extract, stage
from ama.stage.manifest_reader import Unit
from stage_fixtures import make_ctx, point, rec


def staged(records, fields=(), crs=None, key=(), tmp=None, ids=True):
    ex = extract.Extracted(
        name="t",
        columns=None,
        rows=[r["properties"] for r in records],
        ids=[r["id"] for r in records] if ids else None,
        geoms=[shapely.to_wkb(shapely.geometry.shape(r["geometry"])) if r["geometry"] else None for r in records]
        if any(r["geometry"] for r in records)
        else None,
        crs=crs,
    )
    unit = Unit(
        product="p",
        kind="service",
        key="k",
        objects=("0" * 64,),
        table="t",
        fields=tuple(fields),
        crs=crs,
        key_columns=tuple(key),
    )
    return stage.build(ex, unit)


def test_round_trip_every_column_and_row_with_odd_values_and_nulls():
    rows = [
        rec(
            "1",
            {
                "name": "Ünïcode 礦山",
                "n": 1,
                "x": 1.5,
                "flag": True,
                "empty": "",
                "ws": "  pad  ",
                "nl": 'a\nb\t"c"',
                "nothing": None,
            },
        ),
        rec(
            "2",
            {
                "name": None,
                "n": -2,
                "x": None,
                "flag": False,
                "empty": None,
                "ws": "",
                "nl": "'; DROP",
                "nothing": None,
            },
        ),
        rec("3", {"name": "z", "n": None, "x": 3, "flag": None, "empty": "", "ws": " ", "nl": "\r\n", "nothing": None}),
    ]
    table, facts = staged(rows)
    assert table.num_rows == 3 and facts["row_key"] == "publisher_id"
    got = {r["_row"]: r for r in table.to_pylist()}
    for r in rows:
        for k, v in r["properties"].items():
            gv = got[r["id"]][k]
            assert gv == (float(v) if k == "x" and v is not None else v), (k, v, gv)
    assert table.schema.field("n").type == "int64" and table.schema.field("x").type == "double"
    assert [c for c in table.column_names if not c.startswith("_")] == sorted(
        rows[0]["properties"]
    )  # no declaration: sorted names
    assert facts["misfits"] == {}


def test_declared_columns_keep_publisher_order_and_types():
    rows = [rec("a", {"B": "1", "A": 2}), rec("b", {"B": "x", "A": 3.0})]
    fields = [("B", "esriFieldTypeInteger"), ("A", "esriFieldTypeDouble"), ("Z", "esriFieldTypeString")]
    table, facts = staged(rows, fields)
    assert table.column_names[:3] == ["B", "A", "Z"]  # publisher's order, including a declared column with no values
    assert str(table.schema.field("B").type) == "int64" and str(table.schema.field("A").type) == "double"
    assert table.column("Z").null_count == 2


def test_type_misfit_is_kept_as_text_in_a_raw_sibling():
    rows = [
        rec("1", {"n": 5}),
        rec("2", {"n": "not a number"}),
        rec("3", {"n": 3.5}),
        rec("4", {"n": 2**70}),
        rec("5", {"n": True}),
    ]
    table, facts = staged(rows, [("n", "esriFieldTypeInteger")])
    by = {r["_row"]: r for r in table.to_pylist()}
    assert by["1"]["n"] == 5 and by["1"]["n__raw"] is None
    assert by["2"]["n"] is None and by["2"]["n__raw"] == "not a number"
    assert by["3"]["n"] is None and by["3"]["n__raw"] == "3.5"
    assert by["4"]["n"] is None and by["4"]["n__raw"] == str(2**70)
    assert by["5"]["n"] is None and by["5"]["n__raw"] == "true"
    assert facts["misfits"] == {"n": 4}
    # no raw column when nothing misfit
    assert "m__raw" not in staged([rec("1", {"m": 1})])[0].column_names


def test_dates_epoch_ms_and_iso_text():
    rows = [
        rec("1", {"d": 1_500_000_000_000}),
        rec("2", {"d": "2017-04-01T10:00:00Z"}),
        rec("3", {"d": "2017-04-01"}),
        rec("4", {"d": "yesterday"}),
    ]
    table, _ = staged(rows, [("d", "esriFieldTypeDate")])
    by = {r["_row"]: r for r in table.to_pylist()}
    assert by["1"]["d"] == dt.datetime(2017, 7, 14, 2, 40, tzinfo=dt.timezone.utc)
    assert by["2"]["d"] == dt.datetime(2017, 4, 1, 10, tzinfo=dt.timezone.utc) and by["3"]["d"].day == 1
    assert by["4"]["d"] is None and by["4"]["d__raw"] == "yesterday"


def test_inferred_mixed_column_goes_with_the_majority_and_keeps_the_rest():
    rows = [rec(str(i), {"v": i}) for i in range(5)] + [rec("x", {"v": "oops"})]
    table, facts = staged(rows)
    assert str(table.schema.field("v").type) == "int64" and facts["misfits"] == {"v": 1}
    assert {r["_row"]: r["v__raw"] for r in table.to_pylist()}["x"] == "oops"


def test_text_from_csv_is_typed_only_where_it_round_trips():
    ex = extract.Extracted(
        name="t",
        columns=["ids", "codes", "dec"],
        text_typed=True,
        rows=[
            {"ids": "1", "codes": "007", "dec": "1.5"},
            {"ids": "-20", "codes": "8", "dec": "2.25"},
            {"ids": None, "codes": "9", "dec": "10"},
        ],
    )
    table, _ = stage.build(ex, None)
    assert [str(table.schema.field(c).type) for c in ("ids", "codes", "dec")] == ["int64", "string", "double"]
    assert sorted(r["codes"] for r in table.to_pylist()) == ["007", "8", "9"]  # leading zeros survive


def test_mixed_geometry_types_wkb_crs_and_lonlat():
    rows = [
        rec("1", {"a": 1}, point(149.0, -35.0)),
        rec("2", {"a": 2}, {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]]}),
        rec("3", {"a": 3}, {"type": "LineString", "coordinates": [[0, 0], [1, 1]]}),
        rec("4", {"a": 4}, None),
    ]
    table, facts = staged(rows, crs="EPSG:4283")
    g = {r["_row"]: r for r in table.to_pylist()}
    assert shapely.from_wkb(g["2"]["_geometry"]).geom_type == "Polygon" and g["4"]["_geometry"] is None
    assert g["1"]["_crs"] == "EPSG:4283"
    assert g["1"]["_lon"] == pytest.approx(149.0, abs=1e-3) and g["1"]["_lat"] == pytest.approx(-35.0, abs=1e-3)
    assert g["2"]["_lon"] is None and g["3"]["_lat"] is None  # only points get lon, lat
    assert (
        facts["geometry"]["types"] == ["LineString", "Point", "Polygon"]
        and facts["geometry"]["rows_with_geometry"] == 3
    )
    geo = json.loads(table.schema.metadata[b"geo"])
    assert geo["version"] == "1.1.0" and geo["primary_column"] == "_geometry"
    col = geo["columns"]["_geometry"]
    assert (
        col["encoding"] == "WKB"
        and col["geometry_types"] == ["LineString", "Point", "Polygon"]
        and col["crs"]["id"]["code"] == 4283
    )
    assert col["bbox"][0] == 0.0


def test_projected_point_is_reprojected_to_wgs84_and_unknown_crs_gives_null():
    x, y = 700000.0, 6000000.0  # MGA zone 55, near Canberra
    table, _ = staged([rec("1", {"a": 1}, point(x, y))], crs="EPSG:28355")
    r = table.to_pylist()[0]
    assert 147 < r["_lon"] < 150 and -37 < r["_lat"] < -34
    table, _ = staged([rec("1", {"a": 1}, point(x, y))], crs=None)
    assert table.to_pylist()[0]["_lon"] is None and table.to_pylist()[0]["_crs"] is None


def test_row_key_publisher_id_then_declared_composite_then_hash():
    rows = [rec(None, {"a": "x", "b": 1}), rec(None, {"a": "x", "b": 2}), rec(None, {"a": "y", "b": 1})]
    t1, f1 = staged(rows, key=("a", "b"))
    assert f1["row_key"] == "declared:a+b" and sorted(t1.column("_row").to_pylist()) == ["x|1", "x|2", "y|1"]
    t2, f2 = staged(rows)  # a is not unique alone and there is no declared key
    assert f2["row_key"] == "hash"
    keys = t2.column("_row").to_pylist()
    assert len(set(keys)) == 3 and keys == sorted(keys)
    # duplicates of the whole row stay distinct and stable
    t3, _ = staged([rec(None, {"a": 1}), rec(None, {"a": 1}), rec(None, {"a": 2})])
    k3 = t3.column("_row").to_pylist()
    assert len(set(k3)) == 3 and sum(k.endswith("-2") for k in k3) == 1
    # a duplicate publisher id falls through to the next rule
    t4, f4 = staged([rec("1", {"a": 1}), rec("1", {"a": 2})])
    assert f4["row_key"] == "hash"


def test_row_key_is_stable_across_row_order():
    rows = [rec(None, {"a": i, "b": str(i)}, point(i, i)) for i in range(20)]
    k1 = staged(rows, crs="EPSG:4326")[0].column("_row").to_pylist()
    k2 = staged(list(reversed(rows)), crs="EPSG:4326")[0].column("_row").to_pylist()
    assert k1 == k2


def test_publisher_column_named_like_an_added_column_is_kept_under_another_name():
    table, facts = staged([rec("1", {"_row": "mine", "a": 1})])
    assert (
        facts["renamed"] == {"_row": "_row__src"}
        and table.to_pylist()[0]["_row__src"] == "mine"
        and table.to_pylist()[0]["_row"] == "1"
    )


def test_parts_are_split_under_the_limit_and_bytes_are_identical(tmp_path, monkeypatch):
    ctx = make_ctx(tmp_path)
    rows = [rec(str(i), {"t": f"value number {i} " * 20}) for i in range(400)]
    table, _ = staged(rows)
    monkeypatch.setattr(stage, "MAX_PART_BYTES", 2500)
    files = stage.write_parts(ctx, "p", "t", table)
    assert len(files) > 1 and all(f["bytes"] <= 2500 for f in files) and sum(f["rows"] for f in files) == 400
    again = stage.write_parts(ctx, "p", "t", table)
    assert again == files
    keys = []
    for f in files:
        fs, path = ctx.store.resolve(f"ama://stage/p/t/{f['name']}")
        keys += pq.read_table(path, filesystem=fs).column("_row").to_pylist()
    assert keys == sorted(keys) and len(keys) == 400
    # fewer parts on a later run removes the stale ones
    monkeypatch.setattr(stage, "MAX_PART_BYTES", 25 * 1024 * 1024)
    one = stage.write_parts(ctx, "p", "t", table)
    assert len(one) == 1 and stage.list_keys(ctx, "ama://stage/p/t") == ["part-0000.parquet"]


def test_ord_is_the_file_row_order_for_extracted_tables_and_null_for_service_tables():
    rows = [rec(str(i), {"a": i}) for i in (5, 3, 9)]
    service, _ = staged(rows)
    assert service.column("_ord").to_pylist() == [None, None, None]  # a service's paging order is not the publisher's
    ex = extract.Extracted(
        name="t", columns=None, rows=[r["properties"] for r in rows], ids=[r["id"] for r in rows], geoms=None, crs=None
    )
    original, _ = stage.build(ex, None)
    by_row = {r["_row"]: r["_ord"] for r in original.to_pylist()}
    assert by_row == {"5": 0, "3": 1, "9": 2}  # `_row` stays the sort key; `_ord` is the order the rows had in the file
    assert original.column("_row").to_pylist() == sorted(by_row) and original.schema.field("_ord").type == pa.int64()
