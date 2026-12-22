# ruff: noqa: E501  (fixture rows are one line each)
"""The on-demand dossier tier: the generic work-item executor, pages, attachments on the AI port, and assembly. No
network, no model: a fake adapter answers what it is asked."""

from __future__ import annotations

import io
import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import jsonschema
import pyarrow as pa
import pytest

from minetl.facets.dossier.pages import page_count, render_pages
from minetl.facets.executors import load_builtin, lookup
from minetl.facets.ports import RunContext
from minetl.facets.runner import check_spec
from minetl.facets.runner_errors import FacetPendingError
from minetl.facets.spec import load_facets
from minetl.services.claude import (
    AiRequest,
    Answer,
    Answered,
    Attachment,
    Pending,
    SessionAdapter,
    api_schema,
    request_line,
)

CATALOG = Path(__file__).resolve().parents[2] / "catalog"
SITES = pa.Table.from_pydict(
    {
        "site_id": ["AMA-A"],
        "site_key": ["37000"],
        "name": ["VULCAN TIN"],
        "lon": [145.196],
        "lat": [-17.427],
        "depth_m": [453.0],
    }
)


def prompt_table(name: str) -> pa.Table:
    path = CATALOG / "minetl" / "prompts" / "dossier" / f"{name}.yaml"
    return pa.Table.from_pydict({"file": [path.name], "text": [path.read_text()]})


class FakeAi:
    """Answers every request with `reply(request)`; records what it was asked."""

    adapter, model = "fake", "claude-test"

    def __init__(self, reply: Any) -> None:
        self.reply, self.asked = reply, []

    def submit(self, requests: Sequence[AiRequest]) -> Answered:
        self.asked.extend(requests)
        answers = {
            r.custom_id: Answer(custom_id=r.custom_id, adapter="fake", model="claude-test", output=self.reply(r))
            for r in requests
        }
        return Answered(answers=answers, pending=Pending(custom_ids=()))


class Objects:
    def __init__(self, files: dict[str, bytes]) -> None:
        self.files = files

    def get(self, path: str) -> bytes | None:
        return self.files.get(path)


def ctx(ai: Any, objects: Any = None, **params: Any) -> RunContext:
    return RunContext(
        facet="dossier/t",
        catalog_dir=CATALOG,
        now=datetime(2026, 12, 22, tzinfo=UTC),
        ai=ai,
        objects=objects,
        params=params,
    )


def tiff(pages: int) -> bytes:
    from PIL import Image

    frames = [Image.new("L", (300, 400), color=40 * i) for i in range(pages)]
    buf = io.BytesIO()
    frames[0].save(buf, format="TIFF", save_all=True, append_images=frames[1:])
    return buf.getvalue()


def test_every_dossier_facet_and_prompt_loads() -> None:
    load_builtin()
    specs = {k: v for k, v in load_facets(CATALOG / "minetl" / "facets").items() if k.startswith("dossier/")}
    assert {"dossier/document_candidates", "dossier/document_triage", "dossier/site_dossier"} <= set(specs)
    for spec in specs.values():
        check_spec(spec)
    for path in (CATALOG / "minetl" / "prompts" / "dossier").glob("*.yaml"):
        jsonschema.Draft202012Validator.check_schema(
            json.loads(json.dumps(__import__("yaml").safe_load(path.read_text())["schema"]))
        )


def test_candidates_join_company_reports_to_the_catalogue_and_keep_uncatalogued_references() -> None:
    load_builtin()
    links = pa.Table.from_pydict(
        {
            "site_id": ["AMA-A", "AMA-A"],
            "source_id": ["m", "m"],
            "record_kind": ["company_report", "reference"],
            "record_id": ["CR 15690", "BR 1654"],
            "title": ["Company report CR 15690", "THE HERBERTON DISTRICT. (JENSEN 1939)"],
            "url": [None, None],
            "link_method": ["key", "key"],
            "link_level": ["site", "site"],
            "confidence": [1.0, 1.0],
        }
    )
    docs = pa.Table.from_pydict(
        {
            "urn": ["urn:minetl:document:gsq/cr015690"],
            "native_id": ["cr015690"],
            "title": ["REPORT ON THE VULCAN TIN PROSPECT"],
            "notes": ["n"],
            "end_date": [None],
            "start_date": [None],
            "open_file_date": [None],
            "is_open": [True],
            "landing_url": ["https://x/cr015690"],
        }
    )
    files = pa.Table.from_pydict(
        {
            "urn": ["urn:minetl:document:gsq/cr015690/2", "urn:minetl:document:gsq/cr015690/1"],
            "document_urn": ["urn:minetl:document:gsq/cr015690"] * 2,
            "file_id": ["2", "1"],
            "name": ["FIGURE 5: LONGITUDINAL PROJECTION", "BODY OF REPORT"],
            "format": ["JPEG", "tif"],
            "size_bytes": [770000, 1470000],
        }
    )
    rows = (
        lookup("rule", "document_candidates")
        .fn(
            ctx(
                None,
                links=["links"],
                documents="documents",
                files="files",
                key_formats={"company_report": {"pattern": r"^CR\s*0*(\d+)$", "native_id": "cr{0:0>6}"}},
            ),
            {"sites": SITES, "links": links, "documents": docs, "files": files},
        )
        .to_pylist()
    )
    got = {r["record_id"]: r for r in rows}
    assert got["CR 15690"]["in_catalogue"] and got["CR 15690"]["n_files"] == 2
    assert got["CR 15690"]["files"][0].startswith("urn:minetl:document:gsq/cr015690/1 | BODY")
    assert not got["BR 1654"]["in_catalogue"] and got["BR 1654"]["document_id"] == "ref:m:BR 1654"


def test_a_work_item_is_one_question_per_site_with_its_context_and_explodes_into_rows() -> None:
    load_builtin()
    candidates = pa.Table.from_pydict(
        {
            "site_id": ["AMA-A", "AMA-A"],
            "document_id": ["d1", "d2"],
            "title": ["Report on Vulcan", "Regional geochemistry"],
        }
    )
    text = pa.Table.from_pydict({"SITE_NO": [37000.0, 1.0], "TEXT": ["Main shaft 453 m", "elsewhere"]})
    ai = FakeAi(
        lambda r: {
            "notes": "n",
            "documents": [
                {"document_id": "d1", "score": 0.9, "keep": True, "reason": "about the site", "files": ["f1"]},
                {"document_id": "d2", "score": 0.1, "keep": False, "reason": "regional", "files": []},
            ],
        }
    )
    out = (
        lookup("infer", "work_item")
        .fn(
            ctx(
                ai,
                prompt="prompt",
                context={
                    "candidates": {"binding": "candidates"},
                    "record_text": {"binding": "text", "match": {"SITE_NO": "site_key"}, "columns": ["TEXT"]},
                },
                explode="documents",
                item_field="document_id",
                project={"kept": "keep", "score": "score", "wanted_files": "files"},
            ),
            {"sites": SITES, "prompt": prompt_table("document_triage"), "candidates": candidates, "text": text},
        )
        .to_pylist()
    )
    assert len(ai.asked) == 1
    given = json.loads(ai.asked[0].input)
    assert [c["document_id"] for c in given["candidates"]] == ["d1", "d2"]
    assert given["record_text"] == [{"TEXT": "Main shaft 453 m"}], (
        "context matched by SITE_NO = site_key, float key normalised"
    )
    assert ai.asked[0].prompt_version == "document_triage-1"
    assert {(r["item_id"], r["kept"]) for r in out} == {("d1", True), ("d2", False)}
    assert all(r["basis"] == "model:claude-test" and r["review_state"] == "proposed" for r in out)
    assert out[0]["wanted_files"] == ["f1"]


def test_pages_of_a_stored_original_become_attachments_and_a_survey_chooses_them() -> None:
    load_builtin()
    data = tiff(5)
    assert page_count(data) == 5 and [p.page for p in render_pages(data, [2, 4])] == [2, 4]
    triage = pa.Table.from_pydict({"site_id": ["AMA-A"], "item_id": ["doc"], "kept": [True]})
    fetched = pa.Table.from_pydict(
        {
            "site_id": ["AMA-A"],
            "document_urn": ["doc"],
            "file_urn": ["doc/1"],
            "name": ["body"],
            "sha256": ["abc"],
            "pages": [5],
        }
    )
    survey = pa.Table.from_pydict(
        {"site_id": ["AMA-A"], "file_urn": ["doc/1"], "purpose": ["text"], "pages": [["2", "3"]]}
    )
    ai = FakeAi(lambda r: {"summary": "s", "facts": [], "plans": [], "document": {}})
    lookup("infer", "work_item").fn(
        ctx(
            ai,
            Objects({"originals/sha256/abc": data}),
            prompt="prompt",
            per="triage",
            where={"kept": True},
            item_id="{item_id}",
            attachments={
                "binding": "fetched",
                "match": {"document_urn": "item_id"},
                "pages_from": {
                    "binding": "survey",
                    "match": {"file_urn": "file_urn"},
                    "column": "pages",
                    "where": {"purpose": ["text"]},
                },
                "label": "{name} p{page} of {pages}",
            },
        ),
        {
            "sites": SITES,
            "prompt": prompt_table("document_digest"),
            "triage": triage,
            "fetched": fetched,
            "survey": survey,
        },
    )
    (asked,) = ai.asked
    assert [a.label for a in asked.attachments] == ["body p2 of 5", "body p3 of 5"]
    other = AiRequest(**{**asked.model_dump(), "attachments": asked.attachments[:1]})
    assert other.custom_id != asked.custom_id, "the pictures are part of the question"


def test_the_session_adapter_writes_pictures_once_and_the_batch_line_embeds_them(tmp_path: Path) -> None:
    att = Attachment(sha256="ab" * 32, media_type="image/png", label="page 1", data=b"\x89PNGxx")
    req = AiRequest(subject="urn:minetl:site:a", input_hash="h", prompt_version="p-1", system="s", input="i",
                    output_schema={"type": "object", "properties": {"n": {"type": "integer", "minimum": 0}}}, attachments=(att,))  # fmt: skip
    got = SessionAdapter(tmp_path).submit([req])
    assert got.pending.custom_ids == (req.custom_id,)
    line = json.loads((tmp_path / "ai" / "requests.jsonl").read_text())
    assert Path(line["meta"]["attachments"][0]["path"]).read_bytes() == b"\x89PNGxx"
    assert line["params"]["messages"][0]["content"] == "i", "the session line carries no base64"
    embedded = request_line(req, "m", embed=True)["params"]
    assert embedded["messages"][0]["content"][1]["source"]["data"] == "iVBOR3h4"
    assert "minimum" not in json.dumps(embedded["output_config"]), "constraints the API refuses are stripped"
    assert api_schema({"maxLength": 3, "type": "string"}) == {"type": "string"}


def test_with_no_answer_the_facet_is_pending_and_the_work_item_is_written(tmp_path: Path) -> None:
    load_builtin()
    with pytest.raises(FacetPendingError):
        lookup("infer", "work_item").fn(
            ctx(SessionAdapter(tmp_path), prompt="prompt"), {"sites": SITES, "prompt": prompt_table("history")}
        )
    line = json.loads((tmp_path / "ai" / "requests.jsonl").read_text())
    assert line["meta"]["prompt_version"] == "history-1"


def test_the_dossier_document_validates_and_leaves_out_experimental_readings() -> None:
    load_builtin()

    def section(payload: dict[str, Any], item: str = "site") -> pa.Table:
        return pa.Table.from_pydict(
            {
                "site_id": ["AMA-A"],
                "item_id": [item],
                "payload": [json.dumps(payload)],
                "basis": ["model:claude-test"],
                "review_state": ["proposed"],
            }
        )

    empty = pa.Table.from_pydict(
        {
            "site_id": pa.array([], pa.string()),
            "item_id": pa.array([], pa.string()),
            "payload": pa.array([], pa.string()),
            "basis": pa.array([], pa.string()),
            "review_state": pa.array([], pa.string()),
        }
    )
    workings = section(
        {
            "summary": "s",
            "conflicts": [],
            "elements": [
                {
                    "id": "shaft-main",
                    "kind": "shaft",
                    "x": 0,
                    "y": 0,
                    "depth_m": 453,
                    "basis": {"position": "recorded", "depth": "model"},
                    "confidence": 0.8,
                    "evidence": [{"urn": "urn:minetl:document:gsq/cr015690/1", "page": 3}],
                    "estimate": None,
                }
            ],
        }
    )
    out = (
        lookup("rule", "site_dossier")
        .fn(
            ctx(
                None,
                sections={
                    "candidates": "candidates",
                    "fetched": "fetched",
                    "figures": "figures",
                    "triage": "triage",
                    "digest": "digest",
                    "plans": "plans",
                    "surface": "surface",
                    "workings": "workings",
                    "history": "history",
                    "openings": "openings",
                },
                record=["tenure"],
                notice="n",
            ),
            {
                "sites": SITES,
                "triage": section({"keep": True, "score": 0.9, "reason": "r"}, "doc"),
                "candidates": pa.Table.from_pydict(
                    {
                        "site_id": ["AMA-A"],
                        "document_id": ["doc"],
                        "title": ["Report"],
                        "date": ["1986-01-01"],
                        "record_id": ["CR 1"],
                    }
                ),
                "fetched": pa.Table.from_pydict({"site_id": ["AMA-A"], "document_urn": ["doc"], "pages": [12]}),
                "figures": pa.Table.from_pydict(
                    {
                        "site_id": ["AMA-A"],
                        "figure_urn": ["urn:minetl:original:sha256/ff"],
                        "kind": ["longitudinal_section"],
                        "plan_ids": [["long-1"]],
                        "destination": ["public"],
                    }
                ),
                "digest": empty,
                "plans": empty,
                "surface": section({"experimental": True, "annotations": []}),
                "workings": workings,
                "history": empty,
                "openings": section(
                    {
                        "hazards": [],
                        "portals": [
                            {
                                "kind": "adit",
                                "name": "No. 1 adit",
                                "length_m": 180,
                                "state": "unknown",
                                "cites": ["urn:minetl:document:gsq/cr015690/1#p3"],
                            }
                        ],
                    }
                ),
                "tenure": pa.Table.from_pydict({"SITE_NO": [37000], "TENURE": ["ML 3845"]}),
            },
        )
        .to_pylist()
    )
    doc = json.loads(out[0]["document"])
    schema = json.loads((CATALOG / "minetl" / "schemas" / "site_dossier.schema.json").read_text())
    jsonschema.validate(doc, schema)
    types = [s["type"] for s in doc["sections"]]
    assert "surface" not in types, "an experimental reading never reaches the dossier"
    w = next(s for s in doc["sections"] if s["type"] == "workings")
    assert w["elements"][0]["basis"] == {"position": "recorded", "depth": "model:claude-test"}
    assert next(s for s in doc["sections"] if s["type"] == "access")["facts"][-1]["value"] == "TENURE: ML 3845"
    docs = next(s for s in doc["sections"] if s["type"] == "documents")
    assert docs["items"][0] | {"year": 1986, "pages_fetched": 12, "kept": True} == docs["items"][0]
    assert docs["reasoning"] is not None and doc["method"]["steps"], "every model-read section and the whole say how"
    assert "figures" in types
    opened = next(s for s in doc["sections"] if s["type"] == "openings")
    assert opened["portals"][0]["length_m"] == 180 and opened["notice"] == "n"
    assert "verdict" not in json.dumps(doc), "the access assessment is private: never in the published dossier"


def test_plan_sheet_is_semantic_unstyled_and_deterministic() -> None:
    import xml.etree.ElementTree as ET

    from minetl.requests.converters import default_registry
    from minetl.requests.converters.plan_sheet import SHEET_JSON, SVG

    doc = {
        "site": {"id": "AMA-X", "name": "Test Mine", "lon": 145.2, "lat": -17.4},
        "workings": {
            "lode": {"strike_deg": 130},
            "elements": [
                {"id": "shaft", "kind": "shaft", "name": "Main shaft", "x": 0, "y": 0, "z": 0, "depth_m": 120,
                 "basis": {"position": "recorded"}, "confidence": 0.9, "evidence": []},
                {"id": "cr1-plan2/l100", "kind": "level", "name": "100' level", "path": [[0, 0, -30], [-20, 15, -30]],
                 "x": 0, "y": 0, "basis": {"position": "model"}, "confidence": 0.7, "evidence": []},
                {"id": "dump", "kind": "dump", "x": 20, "y": -20, "rings": [[[10, -10], [30, -12], [28, -30]]],
                 "basis": {"position": "model"}, "confidence": 0.4, "evidence": [{"note": "estimate: from LiDAR"}]},
            ],
            "unplaced": [{"id": "u", "kind": "adit", "why": "no tie"}],
        },
        "sources": [{"record_id": "CR1", "title": "A report"}],
        "review_state": "proposed",
        "basis": "model:test",
    }  # fmt: skip
    conv = default_registry().find(SHEET_JSON, SVG)
    assert conv is not None
    data = json.dumps(doc).encode()
    svg = conv.convert(data, SHEET_JSON)
    assert svg == conv.convert(data, SHEET_JSON)  # deterministic
    root = ET.fromstring(svg)
    ns = {"s": "http://www.w3.org/2000/svg"}
    sheets = [e.get("data-sheet") for e in root.findall("s:svg", ns)]
    assert sheets == ["plan", "level-cr1-plan2/l100", "long-section", "cross-section"]
    # each sheet carries its drawing's frame (to crop a thumbnail to the workings) and the plans it draws from
    from minetl.requests.handlers.dossier_build import sheet_index

    fit = {("AMA-X", "cr1-plan2"): {"n_ties": 3, "rms_m": 1.2, "method": "similarity"}}
    index = sheet_index(svg, fit, "AMA-X")
    assert [i["id"] for i in index] == sheets
    level_sheet = index[1]
    x, y, w, h = level_sheet["frame"]
    assert 0 < w < 841 and 0 < h < 594 and x > 12 and y > 12, "inside the drawing window, not the whole A1 page"
    assert level_sheet["plans"] == [{"plan_id": "cr1-plan2", "n_ties": 3, "rms_m": 1.2, "method": "similarity"}]
    shaft = root.find(".//s:polyline[@data-id='shaft']", ns)
    assert shaft is not None and "kind-shaft" in str(shaft.get("class")) and "basis-recorded" in str(shaft.get("class"))
    dump = root.find(".//s:polygon[@data-id='dump']", ns)
    assert dump is not None and " est" in str(dump.get("class"))
    level = root.find(".//s:polyline[@data-id='cr1-plan2/l100']", ns)
    assert level is not None and "level-band-0" in str(level.get("class"))
    # no colour is baked into an element: colours live only in the stylesheet, as custom properties
    assert not any(e.get("fill") or e.get("stroke") for e in root.iter())
    style = root.find("s:style", ns)
    assert style is not None and "var(--mp-shaft" in str(style.text)


def test_figure_kind_rules_read_the_name_then_the_text() -> None:
    import yaml

    from minetl.facets.rules import RuleSet

    spec = yaml.safe_load(Path("catalog/minetl/facets/dossier/document_figures.yaml").read_text())
    rules = RuleSet.model_validate(spec["executors"][0]["params"]["figure_kind"])
    base = {"single_page": "yes", "ocr": "", "wordy": "no", "photo": "no", "drawing": "no", "colour": "no"}
    assert rules.decide({**base, "name": "FIGURE 4: COMPOSITE CROSS SECTION"})[0] == "CROSS_SECTION"
    assert rules.decide({**base, "name": "PLAN OF 576 FT LEVEL"}) == ("LEVEL_PLAN", "name_rule")
    assert rules.decide({**base, "name": "LONGITUDINAL SECTION"})[0] == "LONGITUDINAL_SECTION"
    wordy = {**base, "name": "BODY OF REPORT", "wordy": "yes", "ocr": "The lode was worked " * 80}
    assert rules.decide(wordy) == ("TEXT_PAGE", "ocr_rule")
    assert rules.decide({**base, "name": "x", "ocr": "Section A - B\nScale 1:500"})[0] == "CROSS_SECTION"
    assert rules.decide({**base, "name": "x", "photo": "yes"}) == ("PHOTO", "image_rule")
    for term in spec["executors"][0]["params"]["plan_feature"]:
        assert term in yaml.safe_load(Path("catalog/ontology/plan_feature.yaml").read_text())["terms"]
    kinds = yaml.safe_load(Path("catalog/ontology/figure_kind.yaml").read_text())["terms"]
    assert all(r["then"] in kinds for r in spec["executors"][0]["params"]["figure_kind"]["rules"])


def test_pages_are_read_once_per_file_and_the_figure_rules_read_that_table(monkeypatch: pytest.MonkeyPatch) -> None:
    import dataclasses

    import yaml

    from minetl.facets.dossier import page_text

    load_builtin()
    read_pages: list[int] = []

    def fake(png: bytes, w: int, h: int) -> tuple[list[str], list[float]]:
        read_pages.append(w)
        return ["PLAN OF 576 FT LEVEL"], [0.1, 0.1, 0.5, 0.2]

    monkeypatch.setitem(page_text.ENGINES, "fake", lambda: (fake, "fake 1"))
    monkeypatch.setattr(page_text, "_loaded", {})
    fetched = pa.Table.from_pydict(
        {
            "site_id": ["AMA-A", "AMA-B"],
            "document_urn": ["doc", "doc"],
            "file_urn": ["doc/1", "doc/1"],
            "name": ["PLAN OF 576 FT LEVEL", "PLAN OF 576 FT LEVEL"],
            "sha256": ["abc", "abc"],
            "pages": [2, 2],
        }
    )
    store = Objects({"originals/sha256/abc": tiff(2)})
    read = lookup("rule", "page_text").fn(
        ctx(None, store, files="files", max_px=200, ocr=["absent", "fake"]), {"files": fetched}
    )
    assert read["engine"].to_pylist() == ["fake 1", "fake 1"] and len(read_pages) == 2, "the first engine there"
    assert read["boxes"][0].as_py() == [0.1, 0.1, 0.5, 0.2]
    assert read["sha256"].to_pylist() == ["abc", "abc"], "a file named twice is read once"
    assert read["page"].to_pylist() == [1, 2] and len(read["crop"][0].as_py()) == 4
    again = lookup("rule", "page_text").fn(
        dataclasses.replace(ctx(None, store, files="files", ocr=["fake"]), prior=read), {"files": fetched}
    )
    assert again.num_rows == 0, "a file already read by this engine is never read again"
    params = yaml.safe_load(Path("catalog/minetl/facets/dossier/document_figures.yaml").read_text())["executors"][0][
        "params"
    ]
    docx = pa.Table.from_pylist([{**fetched.to_pylist()[0], "sha256": "bad", "pages": 1}])
    skipped = lookup("rule", "page_text").fn(
        ctx(None, Objects({"originals/sha256/bad": b"PK\x03\x04 not a page"}), files="files", ocr=["fake"]),
        {"files": docx},
    )
    assert skipped["page"].to_pylist() == [0] and skipped["engine"][0].as_py().startswith("skipped: no pages")
    assert lookup("rule", "document_figures").fn(ctx(None, **params), {"sites": docx, "pages": skipped}).num_rows == 0
    spec = yaml.safe_load(Path("catalog/minetl/facets/dossier/document_figures.yaml").read_text())
    params = spec["executors"][0]["params"]
    figures = lookup("rule", "document_figures").fn(ctx(None, **params), {"sites": fetched, "pages": read})
    assert figures.num_rows == 4 and set(figures["kind"].to_pylist()) == {"LEVEL_PLAN"}
    assert set(figures["engine"].to_pylist()) == set(read["engine"].to_pylist())


def test_the_dossier_runs_only_on_request_and_only_for_listed_sites() -> None:
    import yaml

    from minetl.core.errors import MinetlError
    from minetl.core.ids import Urn
    from minetl.facets.runner import with_dependencies
    from minetl.facets.spec import REQUEST_GROUPS, load_facets
    from minetl.requests.handlers.dossier_build import DossierBuildHandler
    from minetl.requests.model import RequestSpec

    specs = load_facets(Path("catalog/minetl/facets"))
    scheduled = with_dependencies(specs, {k for k, s in specs.items() if s.group not in REQUEST_GROUPS})
    assert not any(k.startswith("dossier/") for k in scheduled)  # no dossier facet, model or not, runs on a schedule
    from minetl.jobs.facet_stage import plan_facets

    assert not any(k.startswith("dossier/") for k in plan_facets(Path("catalog"), ("arcgis", "ckan")).facet_ids)
    template = yaml.safe_load(Path("catalog/minetl/dossier.yaml").read_text())
    handler = DossierBuildHandler(None, template, read_derived=lambda *_: None, page_count=lambda _: 1)
    listed = Urn.parse("urn:minetl:site:av7mt7wmsc")
    handler.validate(RequestSpec(kind="dossier.build", targets=(listed,)))
    with pytest.raises(MinetlError, match="only for the sites listed"):
        handler.validate(RequestSpec(kind="dossier.build", targets=(Urn.parse("urn:minetl:site:aaaaaaaaaa"),)))


def test_a_file_already_in_the_fetch_index_is_not_fetched_again() -> None:
    import types

    import yaml

    from minetl.core.arrow import parquet_bytes
    from minetl.core.ids import Urn
    from minetl.core.paths import DERIVED
    from minetl.requests.handlers.dossier_build import FETCH_INDEX, FETCH_SCHEMA, DossierBuildHandler
    from minetl.requests.model import RequestSpec

    file_urn = "urn:minetl:document:au-qld-gsq-reports/cr1/f1"
    triage = pa.Table.from_pydict(
        {"site_id": ["AMA-AV7MT7WMSC"], "item_id": ["d"], "kept": [True], "wanted_files": [[file_urn]]}
    )
    row = {c: "" for c in FETCH_SCHEMA.names} | {"site_id": "AMA-AV7MT7WMSC", "file_urn": file_urn, "sha256": "ab"}
    row |= {"bytes": 1, "pages": 1}
    index = parquet_bytes(pa.Table.from_pylist([row], schema=FETCH_SCHEMA), {})

    def refuse(_: RequestSpec) -> None:
        raise AssertionError("an indexed file was fetched again")

    written: dict[str, bytes] = {}
    store = types.SimpleNamespace(
        get=lambda p: index if p == FETCH_INDEX else None, put=lambda p, b, **_: written.update({p: b})
    )
    ctx = types.SimpleNamespace(objects={DERIVED: store}, submit=refuse)
    template = yaml.safe_load(Path("catalog/minetl/dossier.yaml").read_text())
    handler = DossierBuildHandler(None, template, read_derived=lambda *_: triage, page_count=lambda _: 1)
    spec = RequestSpec(kind="dossier.build", targets=(Urn.parse("urn:minetl:site:av7mt7wmsc"),))
    results = handler._fetch(spec, ctx, {"from": "dossier/document_triage"})  # pyright: ignore[reportPrivateUsage, reportArgumentType]
    assert [r.sha256 for r in results] == ["ab"] and FETCH_INDEX in written


def test_blobs_are_pushed_once_and_addressed_by_hash_alone() -> None:
    from minetl.publish.blobs import Blob, push, verify
    from minetl.publish.layout import blob_path

    class Fake:
        def __init__(self) -> None:
            self.files: dict[str, bytes] = {}
            self.commits = 0

        def list_paths(self, repo: str) -> set[str]:
            return set(self.files)

        def add(self, repo: str, files: dict[str, bytes], message: str) -> None:
            self.files.update(files)
            self.commits += 1

    sha = "ab" + "0" * 62
    hub, blobs = Fake(), [Blob(sha, "svg", lambda: b"<svg/>")]
    assert push(hub, "r", blobs, "m").added == 1 and push(hub, "r", blobs, "m").added == 0 and hub.commits == 1
    assert blob_path(sha, "svg") == f"blobs/ab/{sha}.svg" and set(hub.files) == {blob_path(sha, "svg")}
    assert verify(lambda url: 200 if url.endswith(".svg") else 404, "https://x/blobs/", blobs) == []
    assert verify(lambda url: 404, "https://x/blobs/", blobs) == [f"{sha}.svg"]
    with pytest.raises(Exception, match="not a blob address"):
        blob_path("zz", "svg")


def test_plans_are_placed_by_a_least_squares_fit_of_their_ties_and_chain_to_sections() -> None:
    import math

    from minetl.facets.dossier.placement import _Known, place_site

    # a plan drawn 30 degrees off north, in metres, tied at three points; the true ground points are known
    rot = math.radians(30)

    def ground(x: float, y: float) -> tuple[float, float]:
        return (math.cos(rot) * x - math.sin(rot) * y + 5, math.sin(rot) * x + math.cos(rot) * y - 3)

    known = _Known({"o1": ground(0, 0), "o2": ground(100, 0)}, {"g1": ground(0, 50)})
    plan = {"id": "p1", "frame": "plan", "scale": "1:500", "confidence": 1.0, "bearing_deg": None,
            "ties": [{"plan": [0, 0], "ref": "opening:o1"}, {"plan": [100, 0], "ref": "opening:o2"},
                     {"plan": [0, 50], "ref": "mark:g1"}],
            "elements": [{"id": "shaft", "kind": "shaft", "path": [[0, 0, 0], [0, 0, -120]], "confidence": 0.9},
                         {"id": "d1", "kind": "drive", "path": [[0, 0, -60], [40, 0, -60]], "confidence": 0.8}]}  # fmt: skip
    section = {"id": "s1", "frame": "long_section", "scale": "1:1000", "confidence": 1.0, "bearing_deg": 90,
               "ties": [{"plan": [10, 0], "ref": "element:p1/shaft"}],
               "elements": [{"id": "l2", "kind": "level", "path": [[10, -90], [60, -90]], "confidence": 0.7}]}  # fmt: skip
    lonely = {"id": "x", "frame": "plan", "scale": "?", "confidence": 1.0, "ties": [],
              "elements": [{"id": "e", "kind": "stope", "path": [[0, 0]], "confidence": 0.5}]}  # fmt: skip
    rows = {(r["plan_id"], r["element_id"]): r for r in place_site([section, plan, lonely], known, "S")}
    shaft = rows[("p1", "shaft")]
    assert shaft["method"] == "rigid" and shaft["n_ties"] == 3 and shaft["rms_m"] < 0.01
    assert json.loads(shaft["path"])[0] == pytest.approx([5.0, -3.0, 0.0], abs=0.01)
    assert json.loads(rows[("p1", "d1")]["path"])[1][:2] == pytest.approx(list(ground(40, 0)), abs=0.01)
    level = rows[("s1", "l2")]  # placed through the plan's shaft, after the plan: x along 90 degrees, z kept
    assert level["placed"] and json.loads(level["path"])[1] == pytest.approx([55.0, -3.0, -90.0], abs=0.01)
    assert not rows[("x", "e")]["placed"] and "0 usable tie" in rows[("x", "e")]["reason"]


def test_plan_files_count_plans_of_the_workings_from_published_file_names() -> None:
    import re

    import yaml

    from minetl.facets.dossier.plan_files import plan_names

    spec = yaml.safe_load((CATALOG / "minetl" / "facets" / "dossier" / "plan_files.yaml").read_text())
    p = spec["executors"][0]["params"]
    inc, sub, exc = (re.compile(p[k], re.IGNORECASE) for k in ("include", "subject", "exclude"))
    files = [
        "urn:minetl:document:x/cr1/a | PLAN 2: GEOLOGY - 120 LEVEL | pdf | ",
        "urn:minetl:document:x/cr1/b | MIDAS SHEAR LODE: LONGITUDINAL SECTION: 1:480 | tif | ",
        "urn:minetl:document:x/cr1/c | FIGURE 8: DIAMOND DRILLHOLE LOCATION PLAN | pdf | ",
        "urn:minetl:document:x/cr1/d | PLATE 10: UNDERGROUND WORKINGS, GOVERNOR NORMAN MINE | pdf | ",
        "urn:minetl:document:x/cr1/e | PLAN SHOWING I.P. GRID | pdf | ",
    ]
    rows = [
        {"site_id": "AMA-A", "in_catalogue": True, "is_open": True, "files": files},
        {"site_id": "AMA-B", "in_catalogue": True, "is_open": False, "files": files},
    ]
    got = plan_names(rows, inc, sub, exc)
    assert [f.rsplit("/", 1)[1][0] for f in got["AMA-A"]] == ["a", "b", "d"]
    assert "AMA-B" not in got, "a closed document's files are not counted"


def test_an_imagery_caption_names_the_product_and_source_and_leaves_out_empty_brackets() -> None:
    from minetl.requests.handlers.dossier_build import imagery_caption

    spec = {"labels": {"lrm": "Local relief model"}}
    bare = {"product": "lrm", "source_id": "dem", "item_name": None, "epoch_year": None}
    assert imagery_caption(bare, spec, "State DEM", 250.0).startswith("Local relief model from State DEM, 250 m square")
    dated = {**bare, "product": "rgb", "item_name": "Cairns 2021", "epoch_year": 2021}
    assert imagery_caption(dated, spec, None, 250).startswith("rgb from dem (Cairns 2021 2021), 250 m square")
