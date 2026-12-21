# ruff: noqa: E501, RUF001  (fixture rows are one line each; conversions are written as published rows write them)
"""The assays stream: values normalised, wide element columns melted, grade texts split, and the shipped facets run on
the recorded samples. No network."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from test_au_sources import _table as source_table  # pyright: ignore[reportPrivateUsage]

from minetl.core.errors import FacetFailedError
from minetl.facets.executors import load_builtin, lookup
from minetl.facets.geochem.values import normalise
from minetl.facets.ports import RunContext
from minetl.facets.runner import run_facets
from minetl.facets.spec import load_facets

CATALOG = Path(__file__).resolve().parents[2] / "catalog"
FACETS = load_facets(CATALOG / "minetl" / "facets")


@pytest.mark.parametrize(
    ("raw", "unit", "cls", "expected"),
    [
        ("12.5", "ppm", "trace", (12.5, "ppm", "none", False, None)),
        (0.22, "ppb", "precious", (0.00022, "g/t", "ppb/1000→g/t", False, None)),
        ("3", "%", "trace", (30000.0, "ppm", "%×10000→ppm", False, None)),
        (16000, "ppm", "major", (1.6, "%", "ppm/10000→%", False, None)),
        ("22", "g/t", "precious", (22.0, "g/t", "none", False, None)),
        ("2", "ppm", "precious", (2.0, "g/t", "ppm→g/t", False, None)),
        ("<0.01", "ppm", "trace", (None, "ppm", "none", True, 0.01)),
        (-10.0, "ppb", "precious", (None, "g/t", "ppb/1000→g/t", True, 0.01)),
        ("0", "%", "major", (0.0, "%", "none", False, None)),
        (">1000", "ppm", "trace", (None, "ppm", "none", False, None)),
        ("0.5", "kg/m3", "major", (500.0, "g/m3", "kg/m3×1000→g/m3", False, None)),
    ],
)
def test_a_value_is_normalised_and_below_detection_is_never_a_zero(
    raw: object, unit: str, cls: str, expected: tuple[Any, ...]
) -> None:
    v = normalise(raw, unit, cls, negative_is_below_detection=True)
    assert (v.value, v.unit, v.conversion, v.below_detection, v.detection_limit) == expected


def test_a_negative_is_a_value_unless_the_publisher_says_otherwise_and_the_text_is_as_written() -> None:
    v = normalise(-0.26, "%", "major")
    assert (v.value, v.below_detection, v.value_published) == (-0.26, False, "-0.26")
    assert normalise(68.0, "ppm", "trace").value_published == "68"
    with pytest.raises(ValueError, match="no conversion"):
        normalise("1", "oz/t", "precious")


def run(facet: str, inputs: dict[str, pa.Table], **override: Any) -> list[dict[str, Any]]:
    load_builtin()
    ref = FACETS[facet].executors[0]
    ctx = RunContext(
        facet=facet, catalog_dir=CATALOG, now=datetime(2026, 12, 22, tzinfo=UTC), params={**ref.params, **override}
    )
    return lookup(ref.kind, ref.name).fn(ctx, inputs).to_pylist()


def catalogue(glob: str) -> pa.Table:
    files = sorted(CATALOG.glob(glob))
    return pa.table({"file": [f.name for f in files], "text": [f.read_text() for f in files]})


ANALYTES, ENTRIES = catalogue("ontology/analyte.yaml"), catalogue("sources/au.yaml")


def test_wide_element_columns_melt_to_one_row_a_sample_and_element() -> None:
    samples = pa.table({
        "FINALISED_GEOCHEMISTRY_ID": ["1-GA", "2-GA"],
        "SAMPLENO": [1, 2],
        "LAT_GDA94": [-17.4, -17.5],
        "LONG_GDA94": [145.2, 145.3],
        "MATERIAL_CLASS": ["stream sediment", "rock"],
        "SAMPLE_TYPE": ["unconsolidated surficial specimen", "borehole specimen"],
        "TOP_DEPTH_M": [None, 3.0],
        "ANALYSIS_DATE_TIME": ["2020-05-14 18:10:13", None],
        "ARS_PPM": [-0.5, None],
        "ARS_METHOD": ["ICPMS-1222", None],
        "AU_PPB": [12.0, None],
        "SIO2_WEIGHT_PERCENT": [None, 49.53],
        "TOTAL_WEIGHT_PERCENT": [99.0, 99.0],
        "REE_PPM": [900.0, None],
        "AG_PERCENTILE": [1.0, 2.0],
    })  # fmt: skip
    pairs = pa.table({"site_id": ["A", "B"], "sample_id": ["1-GA", "1-GA"], "distance_km": [0.1234, 0.4]})
    rows = run(
        "geochem/compilation_assays", {"pairs": pairs, "samples": samples, "analytes": ANALYTES, "entries": ENTRIES}
    )
    assert [(r["site_id"], r["element"], r["value_published"], r["value"], r["unit"], r["below_detection"], r["detection_limit"]) for r in rows] == [
        ("A", "AS", "-0.5", None, "ppm", True, 0.5),
        ("A", "AU", "12", 0.012, "g/t", False, None),
        ("B", "AS", "-0.5", None, "ppm", True, 0.5),
        ("B", "AU", "12", 0.012, "g/t", False, None),
    ]  # fmt: skip
    first = rows[0]
    assert first["assay_id"] == "au_ga_inorganic_geochem:1-GA:AS"
    assert (first["basis"], first["sample_kind"], first["distance_m"]) == (
        "source:au_ga_inorganic_geochem",
        "stream_sediment",
        123.4,
    )
    assert (first["method"], first["unit_published"], first["sample_ref"], first["analysed_on"]) == (
        "ICPMS-1222",
        "PPM",
        "1",
        "2020-05-14",
    )
    assert first["licence"] == "CC-BY-4.0"
    assert "Geoscience Australia" in first["citation"]


def test_a_new_element_column_fails_the_facet_rather_than_being_guessed() -> None:
    samples = pa.table({"FINALISED_GEOCHEMISTRY_ID": ["1"], "XX_PPM": [1.0]})
    pairs = pa.table({"site_id": ["A"], "sample_id": ["1"], "distance_km": [0.1]})
    with pytest.raises(FacetFailedError, match="XX_PPM"):
        run(
            "geochem/compilation_assays", {"pairs": pairs, "samples": samples, "analytes": ANALYTES, "entries": ENTRIES}
        )


def test_grade_texts_split_into_one_row_a_grade_joined_by_the_sites_number() -> None:
    sites = pa.table({"site_id": ["A"]})
    members = pa.table({"site_id": ["A", "Z"], "namespace": ["au_qld_minocc", "au_qld_minocc"], "key": ["36271", "5"]})
    records = pa.table({
        "SITE_NO": [36271, 36271, 5, 999],
        "Commodity Grade": ["1 % CST 22 G/T AG", "0.3 G/M*3 AU BX 2 L/T OIL", "1 % CU", "1 % CU"],
        "REFERENCE": ["BR 12", None, None, None],
    })  # fmt: skip
    rows = run(
        "geochem/occurrence_grade_assays",
        {"sites": sites, "members": members, "records": records, "analytes": ANALYTES, "entries": ENTRIES},
    )
    assert [(r["assay_id"], r["value"], r["unit"], r["unit_published"]) for r in rows] == [
        ("au_qld_minocc_db:resources:36271:1:CST", 1.0, "%", "%"),
        ("au_qld_minocc_db:resources:36271:1:AG", 22.0, "g/t", "G/T"),
        ("au_qld_minocc_db:resources:36271:2:AU", 0.3, "g/m3", "G/M*3"),
    ]
    assert rows[0]["citation"].startswith("BR 12; ")
    assert (rows[0]["sample_kind"], rows[0]["distance_m"]) == ("mine", None)


def test_the_shipped_facets_run_on_the_recorded_samples_into_one_table(tmp_path: Path) -> None:
    compilation, wholerock = source_table("au_ga_inorganic_geochem"), source_table("au_ga_ozchem")
    analysed = next(r for r in wholerock.to_pylist() if r["As"] and r["latitude"])  # some rows hold no analysis
    lons = [compilation["LONG_GDA94"][0].as_py(), float(analysed["longitude"])]
    lats = [compilation["LAT_GDA94"][0].as_py(), float(analysed["latitude"])]
    tables = {
        "registry/sites": pa.table({"site_id": ["A", "B"], "lon": lons, "lat": lats}),
        "registry/site_members": pa.table({"site_id": ["A"], "namespace": ["au_qld_minocc"], "key": ["7"]}),
        "source/au_ga_inorganic_geochem/data": compilation,
        "source/au_ga_ozchem/data": wholerock,
        "source/au_qld_minocc_db/resources": pa.table({"SITE_NO": [7], "Commodity Grade": ["2 % SN"], "REFERENCE": [None]}),
    }  # fmt: skip
    for name, table in tables.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(table, tmp_path / f"{name}.parquet")  # pyright: ignore[reportUnknownMemberType]
    run_facets(root=tmp_path, catalog_dir=CATALOG, facet_ids={"geochem/site_assays"})
    out = pq.read_table(tmp_path / FACETS["geochem/site_assays"].output_path)  # pyright: ignore[reportUnknownMemberType]
    keys = list(zip(out["site_id"].to_pylist(), out["assay_id"].to_pylist(), strict=True))
    assert len(set(keys)) == len(keys)
    assert set(out["source_id"].to_pylist()) == {"au_ga_inorganic_geochem", "au_ga_ozchem", "au_qld_minocc_db"}
    assert not [
        v
        for v, below in zip(out["value"].to_pylist(), out["below_detection"].to_pylist(), strict=True)
        if below and v is not None
    ]
