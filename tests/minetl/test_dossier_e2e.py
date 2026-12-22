# ruff: noqa: E501  (fixture rows are one line each)
"""One fixture site through the whole dossier, end to end: `minetl dossier run` submits `dossier.build` over the real
template and facets, every stage runs (triage, fetch, scan, survey, ground, read, access, private, plans, synthesis,
figures, assemble, qa, scene, publish), each held stage's work items are exported with `items`, answered with canned
answers built from each prompt's own schema, and collected with `answer`, which resumes the run. Local stores in a
temporary root stand in for the buckets, the session adapter is the AI port, and the push is a fake. No network, no
model."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import yaml

from minetl.core.status import Destination
from minetl.facets.runner import Scope, output_file
from minetl.facets.spec import load_facets
from minetl.jobs.dossier import Workflow
from minetl.jobs.wiring import wire
from minetl.publish.artifacts import ArtifactStore
from minetl.requests.handlers.dossier_build import FETCH_INDEX, FETCH_SCHEMA
from minetl.services.claude import SessionAdapter

pytestmark = pytest.mark.slow  # about five minutes: every stage runs once per held stage, as a real resume does

CATALOG = Path(__file__).resolve().parents[2] / "catalog"
SITE = "AMA-FIXTURE001"
KEY = "99001"
DOC = "urn:minetl:document:au/qld/gsq-reports/cr001001"
WRONG = "urn:minetl:document:au/qld/gsq-reports/cr001002"
FILE = f"{DOC}/plan-1"


def minimal(schema: dict[str, Any]) -> Any:
    """The smallest instance a JSON Schema accepts (the prompts use objects, arrays, enums and bounds only)."""
    if "enum" in schema:
        return schema["enum"][0]
    kind = schema.get("type")
    kind = next((k for k in kind if k != "null"), "null") if isinstance(kind, list) else kind
    if kind == "object" or "properties" in schema:
        props = cast("dict[str, Any]", schema.get("properties") or {})
        return {k: minimal(props[k]) for k in schema.get("required") or []}
    if kind == "array":
        return [
            minimal(cast("dict[str, Any]", schema.get("items") or {})) for _ in range(int(schema.get("minItems") or 0))
        ]
    if kind == "string":
        return "x" * max(int(schema.get("minLength") or 0), 4)
    if kind in ("number", "integer"):
        return schema.get("minimum", 0)
    if kind == "boolean":
        return False
    return None


def canned(kind: str, schema: dict[str, Any]) -> dict[str, Any]:
    """A valid answer for one work item: the schema's minimum, with what the fixture needs to reach the next stage."""
    answer = cast("dict[str, Any]", minimal(schema))
    answer["reasoning_summary"] = ["1. read the input", "2. checked the record", "3. answered from the evidence"]
    if kind == "document_triage":
        answer["documents"] = [
            {"document_id": DOC, "score": 0.9, "keep": True, "reason": "the mine's own report", "files": [FILE]}
        ]
    elif kind == "document_survey":
        answer["reads"] = [
            {
                "file_urn": FILE,
                "purpose": "plan",
                "pages": ["1"],
                "reason": "a plan of the workings",
                "plan_kind": "mine_plan",
            }
        ]
    elif kind == "surface_reading":
        answer["annotations"] = [
            {
                "id": "a1",
                "class": "shaft",
                "x_m": 30.0,
                "y_m": 0.0,
                "confidence": 0.8,
                "picture": "rgb",
                "reason": "a collar",
            }
        ]
    elif kind == "print_select":
        answer["picks"] = [{"tile": 1, "reason": "the one plan"}]
    elif kind == "plan_digitise":
        answer["plans"] = [
            {
                "id": "p1",
                "kind": "mine_plan",
                "frame": "plan",
                "scale": "1:1000",
                "confidence": 0.8,
                "elements": [
                    {"id": "e1", "kind": "shaft", "path": [[0.0, 0.0, 0.0], [0.0, 0.0, -30.0]], "confidence": 0.8}
                ],
                "ties": [{"plan": [0.0, 0.0], "ref": "site_point"}, {"plan": [30.0, 0.0], "ref": "mark:a1"}],
            }
        ]
    elif kind == "workings_synthesis":
        answer["elements"] = [
            {
                "id": "shaft-main",
                "kind": "shaft",
                "name": "Main shaft",
                "x": 0.0,
                "y": 0.0,
                "z": 0.0,
                "depth_m": 30.0,
                "basis": {"position": "model"},
                "confidence": 0.8,
                "evidence": [],
            }
        ]
        answer["summary"] = "One shaft, placed from the plan and the ground mark."
    return answer


def _catalog(tmp: Path) -> Path:
    """The real catalogue, with a template listing only the fixture site and the fixture's own site file."""
    cat = tmp / "catalog"
    (cat / "minetl").mkdir(parents=True)
    for p in CATALOG.iterdir():
        if p.name not in ("minetl", "dossier"):
            (cat / p.name).symlink_to(p)
    for p in (CATALOG / "minetl").iterdir():
        if p.name != "dossier.yaml":
            (cat / "minetl" / p.name).symlink_to(p)
    template = yaml.safe_load((CATALOG / "minetl" / "dossier.yaml").read_text())
    template["sites"] = [SITE]
    (cat / "minetl" / "dossier.yaml").write_text(yaml.safe_dump(template, sort_keys=False))
    (cat / "dossier" / "sites").mkdir(parents=True)
    (cat / "dossier" / "sites" / f"{SITE}.yaml").write_text(yaml.safe_dump({
        "documents": {"exclude": [{"urn": WRONG, "reason": "a report on another mine of the same name"}]},
        "notes": ["the plan rests on two ties; a field check would settle the collar"],
    }))  # fmt: skip
    return cat


def _parquet(root: Path, rel: str, rows: list[dict[str, Any]], schema: pa.Schema | None = None) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows, schema=schema), path)  # pyright: ignore[reportUnknownMemberType]


def _root(tmp: Path, catalog: Path, page: bytes) -> Path:
    root = tmp / "root"
    _parquet(root, "registry/sites.parquet", [{
        "site_id": SITE, "site_key": KEY, "name": "FIXTURE TIN", "lon": 145.2, "lat": -17.43, "depth_m": 30.0,
        "length_m": 40.0, "width_m": 2.0, "status": "Abandoned", "primary_commodity_code": "SN", "size_class": "small",
        "coord_accuracy_m": 10.0, "work_extent": "30 m shaft", "description": "a small tin mine", "locality": "Nowhere"}])  # fmt: skip
    specs = load_facets(catalog / "minetl" / "facets")
    scope = Scope(frozenset({SITE}))
    link = {"site_id": SITE, "source_id": "au_qld_minocc_db", "record_kind": "company_report", "title": "Fixture Tin", "url": None,
            "link_method": "key", "link_level": "site", "confidence": 1.0, "evidence": "CR", "distance_km": None}  # fmt: skip
    _parquet(
        root,
        output_file(specs["discovery/company_report_links"], scope),
        [{**link, "record_id": "CR 1001"}, {**link, "record_id": "CR 1002"}],
    )
    _parquet(
        root,
        output_file(specs["discovery/biblio_links"], scope),
        [],
        pa.Table.from_pylist([link | {"record_id": ""}]).schema,
    )
    doc = {
        "source_id": "au_qld_gsq_reports",
        "notes": None,
        "end_date": "1970-01-01",
        "start_date": None,
        "open_file_date": None,
        "is_open": True,
    }
    _parquet(root, "source/au_qld_gsq_reports/documents.parquet", [
        {**doc, "native_id": "cr001001", "urn": DOC, "title": "Fixture Tin mine, plans", "landing_url": "https://example.org/1"},
        {**doc, "native_id": "cr001002", "urn": WRONG, "title": "Fixture Tin, another district", "landing_url": "https://example.org/2"}])  # fmt: skip
    _parquet(root, "source/au_qld_gsq_reports/document_files.parquet", [
        {"document_urn": DOC, "file_id": "plan-1", "urn": FILE, "name": "PLAN OF WORKINGS", "format": "tif", "size_bytes": len(page)},
        {"document_urn": WRONG, "file_id": "plan-1", "urn": f"{WRONG}/plan-1", "name": "PLAN", "format": "tif", "size_bytes": 1}])  # fmt: skip
    rec = {"SITE_NO": KEY}
    for part, extra in {"text": {"Type of Text": "Remarks", "TEXT": "A small shaft."}, "workings": {"WORKING": "shaft"},
                        "orebodyorient": {"STRIKE": 10.0}, "tenure": {"TENURE": "none"}, "minehist": {"YEAR": 1900},
                        "production": {"TONNES": 1.0}}.items():  # fmt: skip
        _parquet(root, f"source/au_qld_minocc_db/{part}.parquet", [{**rec, **extra}])
    _parquet(root, "source/au_qld_mineopenings/data.parquet", [{"minocc_id": KEY, "feature_type": "SHAFT", "feature_id": "7",
              "mine_name": "FIXTURE", "rem_status": "open", "direction": None, "geometry": "POINT (145.2 -17.43)"}])  # fmt: skip
    _parquet(root, "imagery/terrain_products.parquet", [], pa.schema([("point", pa.string()), ("products", pa.list_(pa.string())),
             ("status", pa.string()), ("fallback", pa.bool_()), ("source_id", pa.string())]))  # fmt: skip
    return root


@pytest.fixture
def page() -> bytes:
    import io

    from PIL import Image, ImageDraw

    im = Image.new("L", (600, 800), color=255)
    ImageDraw.Draw(im).line([(100, 100), (500, 700)], fill=0, width=4)
    buf = io.BytesIO()
    im.save(buf, format="TIFF")
    return buf.getvalue()


class FakePusher:
    def __init__(self) -> None:
        self.pushed: list[tuple[str, list[str]]] = []

    def push(self, request: Any, sites: Any) -> dict[str, Any]:
        self.pushed.append((str(request), list(sites)))
        return {"figures": 2, "unresolved": [], "manifests_missing": []}


def test_one_site_runs_end_to_end_through_items_and_answers(
    tmp_path: Path, page: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    import minetl.facets.dossier.page_text as page_text

    monkeypatch.setattr(page_text, "ENGINES", {})  # no OCR engine: the page is read as `none`, by rule only
    catalog = _catalog(tmp_path)
    root = _root(tmp_path, catalog, page)
    ai = SessionAdapter(root)
    wired = wire(root=root, catalog=catalog, ai=ai, trace=False)
    stored = ArtifactStore(wired.buckets).put(
        page, product="documents", media_type="image/tiff", ext="tif", destination=Destination.PUBLIC
    )
    row = {c: None for c in FETCH_SCHEMA.names} | {"site_id": SITE, "document_urn": DOC, "file_urn": FILE, "name": "PLAN OF WORKINGS",
                                                   "sha256": stored.sha256, "media_type": "image/tiff", "bytes": len(page), "pages": 1}  # fmt: skip
    wired.buckets["derived"].put(
        FETCH_INDEX, pq_bytes(pa.Table.from_pylist([row], schema=FETCH_SCHEMA)), overwrite=True
    )
    pusher = FakePusher()
    flow = Workflow(root, catalog, wired.engine, ai, pusher)

    report = flow.run(flow.select([SITE]))
    asked: list[str] = []
    for _ in range(12):  # each held stage: export its items, answer them, resume
        if report.state != "held":
            break
        assert report.held == "awaiting_model", report.lines()
        out = tmp_path / "items" / report.stage
        items = flow.export(out)
        assert items and {i.site_id for i in items} == {SITE}
        for item in items:
            folder = out / item.kind / item.site_id / item.custom_id
            assert all(
                (folder / f).exists() for f in ("system.txt", "input.json", "schema.json", "pictures.txt", "meta.json")
            )
            schema = json.loads((folder / "schema.json").read_text())
            (folder / "answer.json").write_text(json.dumps(canned(item.kind, schema)))
            asked.append(item.kind)
            if item.kind == "document_triage":  # the reviewer's exclusion is decided by rule, never asked
                assert DOC in (folder / "input.json").read_text() and WRONG not in (folder / "input.json").read_text()
        got, resumed = flow.answer(out)
        assert not got.invalid and got.added == len(items), got.lines()
        assert resumed is not None
        report = resumed
    assert report.state == "succeeded", report.lines()
    assert set(asked) == {"document_triage", "document_survey", "surface_reading", "document_digest", "recorded_openings",
                          "access_assessment", "plan_digitise", "workings_synthesis", "history",
                          "print_select", "print_style"}  # fmt: skip

    # the wrong report is listed with the reviewer's reason, not kept
    specs = load_facets(catalog / "minetl" / "facets")
    scope = Scope(frozenset({SITE}))
    dossier = pq.read_table(root / output_file(specs["dossier/site_dossier"], scope)).to_pylist()[0]  # pyright: ignore[reportUnknownMemberType]
    doc = json.loads(dossier["document"])
    docs = next(s for s in doc["sections"] if s["type"] == "documents")["items"]
    wrong = next(d for d in docs if d["document_id"] == WRONG)
    assert not wrong["kept"] and "another mine" in wrong["reason"]
    assert {s["type"] for s in doc["sections"]} >= {"documents", "digests", "plans", "workings", "history", "openings"}

    # the gates ran, nothing holds the site, and the report prints them with the reviewer's note
    assert report.qa and all(r["level"] != "hold" for r in report.qa)
    assert any(r["gate"] == "placement_rms_m" for r in report.qa)
    assert any("field check" in line for line in report.lines())
    # published: the dossier and the scene enhancements at their root paths, then pushed once
    assert (root / "derived/dossier/site_dossier/site_dossier.parquet").exists()
    assert (root / "derived/terrain/site_scene_enhanced/site_scene_enhanced.parquet").exists()
    assert pusher.pushed == [(report.request, [SITE])] and report.pushed and report.pushed["unresolved"] == []
    # the private assessment went to the ops bucket only
    assert wired.buckets["ops"].get("dossier/private/access_assessment.parquet") is not None

    # re-entrant: a second run changes nothing, asks nothing and pushes nothing again
    again = flow.run()
    assert again.state == "succeeded" and len(pusher.pushed) == 1 and not ai.pending


def pq_bytes(table: pa.Table) -> bytes:
    from minetl.core.arrow import parquet_bytes

    return parquet_bytes(table, {})
