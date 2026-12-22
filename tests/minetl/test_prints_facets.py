"""The dossier's `posters` section and the push of its files (docs/minetl/PRINTS.md)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import jsonschema
import pyarrow as pa
import pyarrow.parquet as pq

from minetl.core.status import Destination
from minetl.facets.executors import load_builtin, lookup
from minetl.facets.ports import RunContext
from minetl.jobs.dossier import print_blobs
from minetl.jobs.wiring import local_buckets
from minetl.publish.artifacts import ArtifactStore

CATALOG = Path("catalog")
SITE = "AMA-A"


def ctx(**params: Any) -> RunContext:
    now = datetime(2026, 12, 22, tzinfo=UTC)
    return RunContext(facet="dossier/t", catalog_dir=CATALOG, now=now, params=params)


def prints_row(sheet: str, variant: str, order: int, score: float) -> dict[str, Any]:
    h = f"{order}" * 64
    return {"site_id": SITE, "sheet_id": f"urn:minetl:original:sha256/{sheet * 64}", "file_urn": "urn:x",
            "source_sha256": h, "vector_sha256": h, "variant": variant, "label": variant.title(),
            "variant_kind": "colour", "order": order, "poster_score": score, "prescore": score, "svg_sha256": h,
            "print_sha256": h, "print_w": 7016, "print_h": 4961, "preview_sha256": h, "preview_w": 1200,
            "preview_h": 849, "title": "Fixture Tin", "plan": "Level plan", "date": None, "credit": "Source: x",
            "licence": "CC-BY-4.0", "style_version": "1", "renderer_version": "1", "tuning_basis": "rule:defaults",
            "print_size": "A2", "print_dpi": 300, "poster_reason": "a handsome sheet",
            "orientation": "landscape", "heat": None,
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
