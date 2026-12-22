"""Prints: the facet that picks and styles the sheets (canned model answers), the render stage on a small synthetic
scan, and the two pure steps under it (docs/minetl/PRINTS.md)."""

from __future__ import annotations

import io
import json
import shutil
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pytest
import yaml
from PIL import Image, ImageDraw

from minetl.core.arrow import read_parquet_bytes
from minetl.core.errors import FacetFailedError
from minetl.core.ids import Urn
from minetl.core.status import Destination
from minetl.facets.dossier import print_render, print_vectorise
from minetl.facets.dossier.plan_prints import contact_sheets
from minetl.facets.executors import load_builtin, lookup
from minetl.facets.ports import RunContext
from minetl.facets.runner import check_spec
from minetl.facets.runner_errors import FacetPendingError
from minetl.facets.spec import load_facets
from minetl.jobs.wiring import local_buckets
from minetl.publish.artifacts import ArtifactStore
from minetl.requests.handlers.dossier_build import DERIVED, PRINTS_INDEX, DossierBuildHandler
from minetl.services.claude import AiRequest, Answer, Answered, Pending, SessionAdapter, response_line

CATALOG = Path(__file__).resolve().parents[2] / "catalog"
SITE = "AMA-FIXTURE001"
DOC = "urn:minetl:document:au/qld/gsq-reports/cr019584"
TINY = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 600" data-full="1000 600" data-origin="0 0">'
    '<g id="fine" transform="translate(0,600) scale(0.1,-0.1)"><path d="M1000 1000 L9000 1000 L9000 5000z"/></g></svg>'
)
potrace = pytest.mark.skipif(shutil.which("potrace") is None, reason="the Potrace command line is not installed")


def scan() -> bytes:
    im = Image.new("L", (1600, 1000), 235)
    d = ImageDraw.Draw(im)
    for k in range(3):  # wavy workings: straight runs alone read as broken grid, not as the subject
        wave = [(x, 420 + 90 * k + 60 * np.sin(x / 22)) for x in range(500, 1100, 4)]
        d.line([(float(x), float(y)) for x, y in wave], fill=20, width=7, joint="curve")
    d.ellipse([740, 430, 830, 500], fill=15)
    out = io.BytesIO()
    im.save(out, format="PNG")
    return out.getvalue()


class Held:
    def __init__(self, files: dict[str, bytes]) -> None:
        self.files = files

    def get(self, path: str) -> bytes | None:
        return self.files.get(path.rsplit("/", 1)[1])


class CannedAi:
    adapter, model = "fake", "claude-test"

    def __init__(self, hold: bool = False) -> None:
        self.asked: list[AiRequest] = []
        self.hold = hold

    def submit(self, requests: Sequence[AiRequest]) -> Answered:
        self.asked += requests
        if self.hold:
            return Answered(answers={}, pending=Pending(custom_ids=tuple(r.custom_id for r in requests)))
        answers: dict[str, Answer] = {}
        for r in requests:
            out: dict[str, Any] = {"reasoning_summary": ["read", "checked", "answered"]}
            if r.prompt_version.startswith("print_select"):
                out["picks"] = [{"tile": 2, "reason": "handsome"}, {"tile": 9, "reason": "no such tile"}]
            else:
                out |= {"title": {"title": "Fixture Tin"}, "variants": {}}
            answers[r.custom_id] = Answer(custom_id=r.custom_id, adapter="fake", model=r.model or "", output=out)
        return Answered(answers=answers, pending=Pending(custom_ids=()))


def plan_prints(ai: CannedAi) -> pa.Table:
    load_builtin()
    spec = load_facets(CATALOG / "minetl" / "facets")["dossier/plan_prints"]
    check_spec(spec)

    def text(*paths: str) -> pa.Table:
        return pa.table({"text": [(CATALOG / p).read_text() for p in paths]})

    styles = sorted((CATALOG / "minetl/prints/styles").glob("*.yaml"))
    files = [{"site_id": SITE, "file_urn": f"{DOC}/{n}", "document_urn": DOC, "name": f"{n} level plan, August 1966",
              "sha256": n, "pages": 1} for n in ("a", "b", "gone")]  # fmt: skip
    survey = [{"site_id": SITE, "file_urn": f["file_urn"], "purpose": "plan", "pages": ["1"]} for f in files]
    inputs = {
        "sites": pa.Table.from_pylist([{"site_id": SITE, "name": "FIXTURE TIN", "locality": "Nowhere",
                                        "primary_commodity_code": "SN"}]),
        "survey": pa.Table.from_pylist(survey),
        "fetched": pa.Table.from_pylist(files),
        "pages": pa.table({"site_id": [SITE], "file_urn": [f"{DOC}/b"], "page": [1], "kind": ["LEVEL_PLAN"]}),
        "documents": pa.Table.from_pylist([{"site_id": SITE, "document_id": DOC, "record_id": "cr019584",
                                            "title": "Fixture Tin Report"}]),
        "figures": pa.table({"site_id": pa.array([], pa.string())}),
        "sources": text("sources/au.yaml"),
        "commodities": text("ontology/commodity.yaml"),
        "select": text("minetl/prompts/dossier/print_select.yaml"),
        "style": text("minetl/prompts/dossier/print_style.yaml"),
        "recipe": text("minetl/prints/recipe.yaml"),
        "styles": pa.table({"text": [p.read_text() for p in styles]}),
    }  # fmt: skip
    context = RunContext("dossier/plan_prints", CATALOG, datetime(2026, 12, 22, tzinfo=UTC), ai=ai,
                         objects=Held({"a": scan(), "b": scan()}), params=spec.executors[0].params)  # type: ignore[arg-type]  # fmt: skip
    return lookup("infer", "plan_prints").fn(context, inputs)


def test_one_call_picks_and_one_call_styles_each_pick() -> None:
    ai = CannedAi()
    (row,) = plan_prints(ai).to_pylist()
    select, style = ai.asked
    recipe = yaml.safe_load((CATALOG / "minetl/prints/recipe.yaml").read_text())
    assert (select.model, style.model) == (recipe["models"]["select"], recipe["models"]["style"])
    assert len(select.attachments) == 1 and [t["tile"] for t in json.loads(select.input)["tiles"]] == [1, 2]
    asked = json.loads(style.input)
    assert asked["style_version"] == recipe["style_version"]
    assert len(asked["styles"]) + len(asked["colour_variants"]) == len(recipe["variants"])
    assert (row["file_urn"], row["rank"], row["poster_score"], row["poster_reason"]) == (f"{DOC}/b", 1, 1.0, "handsome")
    assert (row["plan"], row["date"], row["commodity"]) == ("b level plan, August 1966", "August 1966", "Tin")
    assert row["credit"] == "Source: CR 19584, Fixture Tin Report, Geological Survey of Queensland · CC BY 4.0"
    assert row["sheet_id"].startswith("urn:minetl:original:sha256/") and row["spec_basis"].startswith("model:")
    assert "reasoning_summary" not in json.loads(row["spec"])


def test_an_unanswered_question_holds_the_facet() -> None:
    with pytest.raises(FacetPendingError):
        plan_prints(CannedAi(hold=True))


def test_contact_sheets_hold_twelve_tiles_each() -> None:
    tile = io.BytesIO()
    Image.new("L", (480, 300), 255).save(tile, format="PNG")
    assert len(contact_sheets([tile.getvalue()] * 13)) == 2


def test_an_answer_from_another_model_is_found_again(tmp_path: Path) -> None:
    request = AiRequest(subject="s", input_hash="h", prompt_version="v", system="", input="",
                        output_schema={"type": "object"}, max_tokens=10, model="asked-model")  # fmt: skip
    ai = SessionAdapter(tmp_path)
    assert ai.submit([request]).pending.custom_ids == (request.custom_id,)
    ai.responses_path.write_text(json.dumps(response_line(request.custom_id, {}, "other-model")) + "\n")
    ai.submit([request])
    ai.responses_path.unlink()
    assert ai.submit([request]).answers[request.custom_id].model == "other-model"


def test_each_variant_is_rendered_from_its_card() -> None:
    recipe, cards = print_render.read_recipe(CATALOG)
    assets = print_render.Assets.load(CATALOG)
    sheet = {"title": "Fixture Tin", "plan": "Level plan", "date": "1966", "place": None, "source": "Source: x"}
    for variant in recipe["variants"]:
        spec = {"title": {"title": "Fixture Tin"}, "remove": [[0.0, 0.0, 0.1, 0.1]], "accent": {"size": "large"}}
        svg, info = print_render.render(TINY, sheet, recipe, cards[variant["style"]], variant, spec, assets)
        assert "<text" not in svg and info["heat"] == variant["heat"] and info["title"] == "Fixture Tin"


def test_a_missing_tracer_is_named() -> None:
    with pytest.raises(FacetFailedError, match="no-such-potrace"):
        print_vectorise.find_potrace("no-such-potrace")


def test_a_blank_sheet_is_refused() -> None:
    with pytest.raises(FacetFailedError, match="no drawing"):
        print_vectorise.clean_layers(np.ones((400, 400), dtype=np.float32))


@potrace
def test_vectorise_is_deterministic_and_layered() -> None:
    a, b = (print_vectorise.vectorise(scan(), potrace="potrace") for _ in range(2))
    assert a == b
    assert [f'<g id="{n}"' in a.svg for n in print_vectorise.LAYERS] == [True] * 5


class Gate:
    def destination(self, item: object) -> Destination:
        return Destination.PUBLIC


class StageContext:
    gate = Gate()

    def __init__(self, root: Path) -> None:
        buckets = local_buckets(root)
        self.artifacts, self.objects = ArtifactStore(buckets), buckets

    def progress(self, fraction: float, message: str = "") -> None:
        pass


@potrace
def test_the_stage_renders_every_variant_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    catalog = tmp_path / "catalog"
    shutil.copytree(CATALOG / "minetl" / "prints", catalog / "minetl" / "prints")
    recipe_file = catalog / "minetl" / "prints" / "recipe.yaml"
    recipe = yaml.safe_load(recipe_file.read_text())
    recipe["print"]["dpi"] = 30  # a small raster: the test reads what is made, not its size
    recipe_file.write_text(yaml.safe_dump(recipe, sort_keys=False))
    spec_row = plan_prints(CannedAi()).to_pylist()[0]
    context = StageContext(tmp_path / "root")
    spec_row["source_sha256"] = context.artifacts.put(
        scan(), product="documents", media_type="image/png", ext="png", destination=Destination.PUBLIC
    ).sha256

    def read(_: str, __: Sequence[Urn]) -> pa.Table:
        return pa.Table.from_pylist([spec_row])

    handler = DossierBuildHandler(None, {"stages": []}, read_derived=read,
                                  page_count=lambda _: 1, catalog_dir=catalog)  # fmt: skip

    class Spec:
        targets = (Urn.parse("urn:minetl:site:fixture001"),)

    results = handler._prints(Spec(), context, {"specs": "dossier/plan_prints"})  # type: ignore[arg-type]  # pyright: ignore[reportPrivateUsage, reportArgumentType]
    index = context.objects[DERIVED].get(PRINTS_INDEX)
    assert index is not None
    rows = read_parquet_bytes(index).to_pylist()
    assert [r["variant"] for r in rows] == [v["key"] for v in sorted(recipe["variants"], key=lambda v: v["order"])]
    assert all(r["poster_reason"] == "handsome" and r["print_size"] == "A2" for r in rows)
    assert all(context.artifacts.pointer(r[k]) for r in rows for k in ("svg_sha256", "print_sha256", "preview_sha256"))

    def again(*_: object, **__: object) -> None:
        raise AssertionError("made twice")

    monkeypatch.setattr(print_vectorise, "vectorise", again)
    monkeypatch.setattr(print_render, "render", again)
    assert [r.sha256 for r in handler._prints(Spec(), context, {"specs": "x"})] == [r.sha256 for r in results]  # type: ignore[arg-type]  # pyright: ignore[reportPrivateUsage, reportArgumentType]
