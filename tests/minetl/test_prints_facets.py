"""The prints stream's rule facet, the dossier's `posters` section and the push of its files (docs/minetl/PRINTS.md)."""

from __future__ import annotations

import io
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import jsonschema
import pyarrow as pa
import pyarrow.parquet as pq
import yaml
from PIL import Image

from minetl.core.status import Destination
from minetl.facets.executors import load_builtin, lookup
from minetl.facets.ports import RunContext
from minetl.jobs.dossier import print_blobs
from minetl.jobs.wiring import local_buckets
from minetl.publish.artifacts import ArtifactStore

CATALOG = Path("catalog")
SITE = "AMA-A"
DOC = "urn:minetl:document:au/qld/gsq-reports/cr019584"


def ctx(objects: Any = None, **params: Any) -> RunContext:
    return RunContext(facet="dossier/t", catalog_dir=CATALOG, now=datetime(2026, 12, 22, tzinfo=UTC), objects=objects,
                      params=params)  # fmt: skip


class Originals:
    def __init__(self, files: dict[str, bytes]) -> None:
        self.files = files

    def get(self, path: str) -> bytes | None:
        return self.files.get(path.rsplit("/", 1)[1])


def tiff(w: int, h: int) -> bytes:
    buf = io.BytesIO()
    Image.new("L", (w, h), 255).save(buf, format="TIFF", compression="tiff_deflate")
    return buf.getvalue()


def candidates(figures: list[dict[str, Any]], plans: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    load_builtin()
    spec = yaml.safe_load((CATALOG / "minetl/facets/dossier/print_candidates.yaml").read_text())
    base: dict[str, Any] = {
        "site_id": SITE, "destination": "public", "page": 1, "crop": None, "plan_ids": [], "document_urn": DOC,
        "source_id": "au_qld_gsq_reports", "licence": "CC-BY", "attribution": "GSQ", "caption": "",
    }  # fmt: skip
    rows: list[dict[str, Any]] = [
        base | {"figure_urn": f"urn:minetl:original:sha256/{f['n']}", "file_urn": f"{DOC}/{f['n']}",
                "kind": "level_plan"} | f
        for f in figures
    ]  # fmt: skip
    inputs = {
        "sites": pa.Table.from_pylist([{"site_id": SITE, "name": "FIXTURE TIN", "locality": "Nowhere",
                                        "primary_commodity_code": "SN"}]),
        "commodities": pa.table({"text": [(CATALOG / "ontology/commodity.yaml").read_text()]}),
        "figures": pa.Table.from_pylist(rows),
        "fetched": pa.Table.from_pylist([{"site_id": SITE, "file_urn": r["file_urn"], "sha256": r["n"]} for r in rows]),
        "measures": pa.Table.from_pylist([
            {"site_id": SITE, "file_urn": r["file_urn"], "page": 1, "ink": r.get("ink", 0.03), "midtone": 0.05,
             "features": r.get("features", ["SCALE_STATED", "LEVEL_LABELS", "TITLE_BLOCK"]), "kind": "LEVEL_PLAN",
             "kind_basis": "ocr_rule", "ocr_chars": 100} for r in rows]),
        "plans": pa.Table.from_pylist(plans or [], pa.schema([("site_id", pa.string()), ("item_id", pa.string()),
                                                            ("payload", pa.string())])),
        "documents": pa.Table.from_pylist([{"site_id": SITE, "document_id": DOC, "record_id": "cr019584",
                                            "title": "Fixture Tin Report"}]),
    }  # fmt: skip
    originals = Originals({r["n"]: tiff(*r.get("size", (4000, 3000))) for r in rows})
    params = spec["executors"][0]["params"]
    return lookup("rule", "print_candidates").fn(ctx(originals, **params), inputs).to_pylist()


def test_only_the_best_plan_sheets_of_a_site_are_eligible() -> None:
    plan = {"site_id": SITE, "item_id": f"{DOC}/good/p1", "payload": json.dumps({
        "id": "p1", "title": "No. 2 level plan, August 1966", "elements": [{}] * 10,
        "poster": {"score": 0.9, "reasons": ["handsome"]}})}  # fmt: skip
    rows = {r["sheet_id"].rsplit("/", 1)[1]: r for r in candidates([
        {"n": "good", "plan_ids": ["p1"]},
        {"n": "also", "crop": [0.0, 0.0, 0.5, 1.0]},
        {"n": "third", "features": ["SCALE_STATED"]},
        {"n": "blank", "ink": 0.0, "features": []},
        {"n": "tiny", "size": (600, 800), "features": []},
        {"n": "shot", "kind": "imagery"},
        {"n": "held", "destination": "withheld"},
    ], [plan])}  # fmt: skip
    assert set(rows) == {"good", "also", "third", "blank", "tiny"}  # public plan kinds only
    assert [rows[k]["eligible"] for k in ("good", "also", "third", "blank", "tiny")] == [
        True,
        True,
        False,
        False,
        False,
    ]
    good = rows["good"]
    assert good["rank"] == 1 and good["poster_score"] == 0.9  # the untagged "also" pre-scores higher
    assert "handsome" in good["reasons"]
    assert (good["plan"], good["date"], good["title"]) == (
        "No. 2 level plan, August 1966",
        "August 1966",
        "Fixture Tin",
    )
    assert good["credit"] == "Source: CR 19584, Fixture Tin Report, Geological Survey of Queensland · CC BY 4.0"
    assert good["licence"] == "CC-BY-4.0" and good["source_sha256"] == "good"
    assert (good["place"], good["commodity"]) == ("Nowhere", "Tin")
    assert (rows["also"]["width"], rows["also"]["height"]) == (2000, 3000)  # the crop's pixels in the original
    assert rows["also"]["plan"] == "Level plan" and rows["also"]["date"] is None


def test_a_plan_the_model_scored_low_is_not_eligible() -> None:
    plan = {"site_id": SITE, "item_id": f"{DOC}/dull/p1",
            "payload": json.dumps({"id": "p1", "poster": {"score": 0.2}})}  # fmt: skip
    (row,) = candidates([{"n": "dull", "plan_ids": ["p1"]}], [plan])
    assert not row["eligible"] and row["poster_score"] == 0.2


def prints_row(sheet: str, variant: str, order: int, score: float) -> dict[str, Any]:
    h = f"{order}" * 64
    return {"site_id": SITE, "sheet_id": f"urn:minetl:original:sha256/{sheet * 64}", "file_urn": "urn:x",
            "source_sha256": h, "vector_sha256": h, "variant": variant, "label": variant.title(),
            "variant_kind": "colour", "order": order, "poster_score": score, "prescore": score, "svg_sha256": h,
            "print_sha256": h, "print_w": 7016, "print_h": 4961, "preview_sha256": h, "preview_w": 1200,
            "preview_h": 849, "title": "Fixture Tin", "plan": "Level plan", "date": None, "credit": "Source: x",
            "licence": "CC-BY-4.0", "style_version": "1", "renderer_version": "1", "tuning_basis": "rule:defaults",
            "print_size": "A2", "print_dpi": 300, "orientation": "landscape", "heat": None,
            "palette": json.dumps(dict.fromkeys(["paper", "line", "line2", "accent", "text"], "#000000"))}  # fmt: skip


def dossier(prints: list[dict[str, Any]] | None) -> dict[str, Any]:
    load_builtin()
    empty = pa.table({"site_id": pa.array([], pa.string())})
    figure = {"site_id": SITE, "figure_urn": "urn:f", "sha256": "a" * 64, "kind": "level_plan", "destination": "public"}
    names = ["candidates", "fetched", "figures", "triage", "digest", "plans", "surface", "workings", "history"]
    sections = {n: n for n in [*names, "openings"]}
    inputs = dict.fromkeys(sections, empty) | {
        "figures": pa.Table.from_pylist([figure]),
        "sites": pa.Table.from_pylist([{"site_id": SITE, "name": "Fixture"}]),
    }
    if prints is not None:
        sections["prints"] = "prints"
        inputs["prints"] = pa.Table.from_pylist(prints) if prints else empty
    out = lookup("rule", "site_dossier").fn(ctx(sections=sections), inputs)
    return json.loads(out["document"][0].as_py())


def test_the_posters_section_is_one_item_a_sheet_before_the_figures() -> None:
    doc = dossier([prints_row("b", "cyanotype", 1, 0.4), prints_row("b", "original", 0, 0.4),
                   prints_row("c", "original", 0, 0.8)])  # fmt: skip
    assert [s["type"] for s in doc["sections"]] == ["posters", "figures"]
    posters = doc["sections"][0]
    schema = json.loads((CATALOG / "minetl/schemas/plan_prints.schema.json").read_text())
    jsonschema.validate(posters, {"$defs": schema["$defs"], "$ref": "#/$defs/posters_section"})
    assert [i["poster_score"] for i in posters["items"]] == [0.8, 0.4]
    assert [v["key"] for v in posters["items"][1]["variants"]] == ["original", "cyanotype"]
    assert posters["items"][0]["variants"][0]["print"] == {
        "sha256": "0" * 64,
        "path": f"blobs/00/{'0' * 64}.png",
        "media_type": "image/png",
        "w": 7016,
        "h": 4961,
    }
    for row in (prints_row("b", "original", 0, 0.4),):
        jsonschema.validate(row, schema)


def test_a_site_without_prints_is_assembled_as_before() -> None:
    assert dossier([]) == dossier(None)


def test_the_files_the_posters_name_are_pushed_from_the_artifact_store(tmp_path: Path) -> None:
    store = ArtifactStore(local_buckets(tmp_path))
    kinds = {"vector_sha256": "svg", "svg_sha256": "svg", "print_sha256": "png", "preview_sha256": "webp"}
    row = prints_row("b", "original", 0, 0.5)
    for column, ext in kinds.items():
        row[column] = store.put(column.encode(), product="dossier-prints", media_type="x", ext=ext,
                                destination=Destination.PUBLIC).sha256  # fmt: skip
    table = tmp_path / "derived/dossier/dossier_prints/dossier_prints.parquet"
    table.parent.mkdir(parents=True)
    pq.write_table(pa.Table.from_pylist([row]), table)  # pyright: ignore[reportUnknownMemberType]
    blobs = print_blobs(tmp_path, [SITE])
    assert sorted((b.ext, b.read()) for b in blobs) == sorted((e, c.encode()) for c, e in kinds.items())
    assert print_blobs(tmp_path, ["AMA-B"]) == []
