# ruff: noqa: E501  (fixture rows are one line each)
"""The parts of the dossier workflow, each once: the one answer validation, a reviewer's overrides as data, the
triage and placement applying them, the QA gates, the fetch index, publishing only what passes, the post-push manifest
check, the runner's lock, and the export and collection of work items. No network, no model."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import jsonschema
import pyarrow as pa
import pytest
import yaml

from minetl.core.ids import document_urn
from minetl.facets.dossier import overrides as ov
from minetl.facets.dossier import qa
from minetl.facets.dossier.placement import plan_placement
from minetl.facets.dossier.work_item import work_item
from minetl.facets.ports import RunContext
from minetl.services.claude import AiRequest, Answer, Answered, Pending, conform

CATALOG = Path(__file__).resolve().parents[2] / "catalog"
SITE = "AMA-AAAAAAAAAA"


def ctx(**params: Any) -> RunContext:
    return RunContext(facet="dossier/t", catalog_dir=CATALOG, now=datetime(2026, 12, 22, tzinfo=UTC), params=params)


def overrides_table(files: dict[str, dict[str, Any]], sites: list[str]) -> pa.Table:
    schema = (CATALOG / "minetl" / "schemas" / "site_overrides.schema.json").read_text()
    return ov.site_overrides(ctx(files="files", schema="schema"), {
        "sites": pa.table({"site_id": sites}),
        "files": pa.table({"file": [f"{k}.yaml" for k in files], "text": [yaml.safe_dump(v) for v in files.values()]}),
        "schema": pa.table({"file": ["s.json"], "text": [schema]}),
    })  # fmt: skip


# -- the one validation -----------------------------------------------------------------------------------------------


def test_conform_trims_over_long_strings_then_validates_the_full_schema() -> None:
    schema = {"type": "object", "required": ["a"], "properties": {"a": {"type": "string", "maxLength": 5},
              "b": {"type": "array", "items": {"type": "string", "maxLength": 3}}}}  # fmt: skip
    assert conform({"a": "abcdefgh", "b": ["xyzw"]}, schema) == {"a": "abcd…", "b": ["xy…"]}
    with pytest.raises(jsonschema.ValidationError):
        conform({"b": []}, schema)


# -- overrides as data ------------------------------------------------------------------------------------------------


def test_the_seeded_site_files_validate_and_name_documents_by_their_urn() -> None:
    files = {p.stem: yaml.safe_load(p.read_text()) for p in (CATALOG / "dossier" / "sites").glob("*.yaml")}
    rows = overrides_table(files, list(files)).to_pylist()
    excluded = {r["ref"] for r in rows if r["kind"] == "exclude"}
    assert str(document_urn("au_qld_gsq_reports", "cr004973")) in excluded  # the code's own URN rule
    assert {"urn:minetl:document:au/qld/gsq-reports/cr017856"} <= excluded
    held = [r for r in rows if r["kind"] == "hold"]
    assert {"urn:minetl:document:au/qld/gsq-reports/cr005371"} <= {r["ref"] for r in held}  # site files grow
    assert any(r["kind"] == "note" and "second ground tie" in r["reason"] for r in rows)


def test_a_bad_site_file_fails_naming_the_file_and_a_site_without_one_has_no_rows() -> None:
    from minetl.core.errors import FacetFailedError

    with pytest.raises(FacetFailedError, match=f"{SITE}.yaml: documents/exclude/0"):
        overrides_table({SITE: {"documents": {"exclude": [{"urn": "CR 4973"}]}}}, [SITE])
    assert overrides_table({SITE: {"notes": ["a note"]}}, ["AMA-BBBBBBBBBB"]).num_rows == 0


def test_no_site_id_appears_in_python() -> None:
    src = Path(__file__).resolve().parents[2] / "src" / "minetl"
    listed = yaml.safe_load((CATALOG / "minetl" / "dossier.yaml").read_text())["sites"]
    hits = [f"{p.name}: {s}" for p in src.rglob("*.py") for s in listed if s in p.read_text()]
    assert not hits, hits


# -- the triage applies include and exclude -----------------------------------------------------------------------------


DOC_A, DOC_B, DOC_C = (f"urn:minetl:document:au/qld/gsq-reports/cr00000{i}" for i in (1, 2, 3))


def candidates() -> pa.Table:
    from minetl.facets.dossier.candidates import document_candidates

    links = pa.Table.from_pylist([{"site_id": SITE, "source_id": "x", "record_kind": "company_report", "record_id": rid, "title": None,
                                   "url": None, "link_method": "key", "link_level": "site", "confidence": 1.0} for rid in ("CR 1", "CR 2")])  # fmt: skip
    docs = pa.Table.from_pylist([{"native_id": f"cr00000{i}", "urn": u, "title": f"Report {i}", "is_open": True} for i, u in ((1, DOC_A), (2, DOC_B), (3, DOC_C))])  # fmt: skip
    files = pa.Table.from_pylist(
        [{"document_urn": DOC_C, "file_id": "a", "urn": f"{DOC_C}/a", "name": "OCR extract", "format": "docx", "size_bytes": 1},
         {"document_urn": DOC_C, "file_id": "f", "urn": f"{DOC_C}/f", "name": "PLAN", "format": "pdf", "size_bytes": 1}]
    )  # fmt: skip
    o = overrides_table({SITE: {"documents": {"exclude": [{"urn": DOC_B, "reason": "another mine"}], "include": [{"urn": DOC_C, "reason": "the lease file"}]}}}, [SITE])  # fmt: skip
    return document_candidates(
        ctx(links=["links"], documents="documents", files="files", overrides="overrides",
            key_formats={"company_report": {"pattern": r"^CR\s*0*(\d+)$", "native_id": "cr{0:0>6}"}}),
        {"sites": pa.table({"site_id": [SITE], "name": ["X"]}), "links": links, "documents": docs, "files": files, "overrides": o},
    )  # fmt: skip


def test_candidates_mark_the_reviewers_documents_and_the_triage_decides_them_by_rule() -> None:
    rows = {r["document_id"]: r for r in candidates().to_pylist()}
    assert rows[DOC_A]["override"] is None
    assert (rows[DOC_B]["override"], rows[DOC_B]["override_reason"]) == ("exclude", "another mine")
    assert rows[DOC_C]["override"] == "include" and rows[DOC_C]["link_method"] == "reviewer"
    decided = {
        r["item_id"]: r
        for r in ov.triage_overrides(
            ctx(candidates="c", max_files=8, formats=["pdf", "tif"]), {"c": candidates()}
        ).to_pylist()
    }
    assert set(decided) == {DOC_B, DOC_C}
    assert not decided[DOC_B]["kept"] and decided[DOC_C]["kept"] and decided[DOC_C]["wanted_files"] == [f"{DOC_C}/f"]


def test_a_group_members_links_are_its_leads_candidates_at_group_level() -> None:
    from minetl.facets.dossier.candidates import document_candidates

    member, other = "AMA-MEMBER0001", "AMA-OTHER00001"
    links = pa.Table.from_pylist([{"site_id": s, "source_id": "x", "record_kind": "company_report", "record_id": rid, "title": None,
                                   "url": None, "link_method": "key", "link_level": "site", "confidence": 1.0}
                                  for s, rid in ((SITE, "CR 1"), (member, "CR 2"), (other, "CR 3"))])  # fmt: skip
    docs = pa.Table.from_pylist([{"native_id": f"cr00000{i}", "urn": u, "title": f"Report {i}", "is_open": True} for i, u in ((1, DOC_A), (2, DOC_B), (3, DOC_C))])  # fmt: skip
    files = pa.table({"document_urn": pa.array([], pa.string()), "file_id": pa.array([], pa.string())})
    o = overrides_table({SITE: {"members": [{"site_id": member, "reason": "one mine, two records"}]}}, [SITE])
    rows = document_candidates(
        ctx(links=["links"], documents="documents", files="files", overrides="overrides",
            key_formats={"company_report": {"pattern": r"^CR\s*0*(\d+)$", "native_id": "cr{0:0>6}"}}),
        {"sites": pa.table({"site_id": [SITE], "name": ["X"]}), "links": links, "documents": docs, "files": files, "overrides": o},
    ).to_pylist()  # fmt: skip
    got = {(r["site_id"], r["document_id"]): r["link_level"] for r in rows}
    assert got == {(SITE, DOC_A): "site", (SITE, DOC_B): "group"}


class Recorder:
    adapter, model = "fake", "m"

    def __init__(self) -> None:
        self.asked: list[AiRequest] = []

    def submit(self, requests: Any) -> Answered:
        self.asked += list(requests)
        out = {
            r.custom_id: Answer(
                custom_id=r.custom_id,
                adapter="fake",
                model="m",
                output={"documents": [], "notes": "", "reasoning_summary": ["a", "b", "c"]},
            )
            for r in requests
        }
        return Answered(answers=out, pending=Pending(custom_ids=()))


def _ask(context: dict[str, Any], tables: dict[str, pa.Table]) -> AiRequest:
    ai = Recorder()
    prompt = (CATALOG / "minetl/prompts/dossier/document_triage.yaml").read_text()
    c = RunContext(facet="dossier/t", catalog_dir=CATALOG, now=datetime(2026, 12, 22, tzinfo=UTC), ai=ai,
                   params={"prompt": "prompt", "context": context, "explode": "documents", "item_field": "document_id"})  # fmt: skip
    work_item(
        c, {"sites": pa.table({"site_id": [SITE]}), "prompt": pa.table({"file": ["p"], "text": [prompt]}), **tables}
    )
    return ai.asked[0]


def test_an_optional_context_with_no_rows_leaves_the_question_and_its_cache_key_as_they_were() -> None:
    cands = pa.table({"site_id": [SITE], "document_id": [DOC_A], "override": pa.array([None], pa.string())})
    plain = _ask({"candidates": {"binding": "c", "columns": ["document_id"]}}, {"c": cands})
    empty = pa.table(
        {"site_id": pa.array([], pa.string()), "kind": pa.array([], pa.string()), "value": pa.array([], pa.string())}
    )
    with_reviewer = _ask({"candidates": {"binding": "c", "columns": ["document_id"], "where": {"override": None}},
                          "reviewer": {"binding": "o", "where": {"kind": ["tie", "ground_mark"]}, "columns": ["kind", "value"], "omit_empty": True}},
                         {"c": cands, "o": empty})  # fmt: skip
    assert with_reviewer.custom_id == plain.custom_id
    marked = _ask({"candidates": {"binding": "c", "columns": ["document_id"], "where": {"override": None}}},
                  {"c": pa.table({"site_id": [SITE, SITE], "document_id": [DOC_A, DOC_B], "override": [None, "exclude"]})})  # fmt: skip
    assert DOC_B not in marked.input and marked.custom_id == plain.custom_id  # an excluded document is never asked


# -- placement applies holds, tie hints and marks ---------------------------------------------------------------------


def _placed(files: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    plan = {"id": "p1", "frame": "plan", "scale": "1:1000", "confidence": 1.0, "ties": [{"plan": [0, 0], "ref": "site_point"}],
            "elements": [{"id": "e1", "kind": "shaft", "path": [[10, 0, 0]], "confidence": 1.0}]}  # fmt: skip
    plans = pa.table({"site_id": [SITE, SITE], "item_id": [f"{DOC_A}/f/p1", f"{DOC_B}/f/p2"],
                      "payload": [json.dumps(plan), json.dumps({**plan, "id": "p2"})]})  # fmt: skip
    empty = pa.table({"site_id": pa.array([], pa.string()), "payload": pa.array([], pa.string())})
    got = plan_placement(ctx(plans="plans", surface="surface", openings="openings", overrides="o"), {
        "sites": pa.table({"site_id": [SITE], "lon": [145.0], "lat": [-17.0], "site_key": ["1"]}), "plans": plans,
        "surface": empty, "openings": pa.table({"minocc_id": pa.array([], pa.string())}), "o": overrides_table(files, [SITE])})  # fmt: skip
    out: dict[str, list[dict[str, Any]]] = {}
    for r in got.to_pylist():
        out.setdefault(r["plan_id"], []).append(r)
    return out


def test_a_held_plan_is_not_placed_and_a_tie_hint_to_a_reviewers_mark_places_one() -> None:
    plain = _placed({})
    assert plain["p1"][0]["n_ties"] == 0 and not plain["p1"][0]["placed"]  # one tie and no north: unplaced
    got = _placed({SITE: {"plans": {"hold": [{"ref": DOC_B, "reason": "disagrees with the grid plates"}]},
                          "ground_marks": [{"id": "r1", "class": "shaft", "x_m": 40.0, "y_m": 0.0}],
                          "ties": [{"plan": "p1", "point": [40, 0], "to": "mark:r1"}]}})  # fmt: skip
    assert got["p2"][0]["method"] == "held" and not got["p2"][0]["placed"] and "grid plates" in got["p2"][0]["reason"]
    assert got["p1"][0]["placed"] and got["p1"][0]["n_ties"] == 2 and got["p1"][0]["rms_m"] == 0.0


def test_a_plan_tied_to_a_recorded_opening_places_from_the_sources_wkb_point() -> None:
    import shapely

    plan = {"id": "p1", "frame": "plan", "scale": "1:1000", "confidence": 1.0, "bearing_deg": 0,
            "ties": [{"plan": [0, 0], "ref": "opening:MF1"}],
            "elements": [{"id": "e1", "kind": "shaft", "path": [[0, 0, 0]], "confidence": 1.0}]}  # fmt: skip
    empty = pa.table({"site_id": pa.array([], pa.string()), "payload": pa.array([], pa.string())})
    lon = 145.0 + 100 / (111_320.0 * 0.9563)  # about 100 m east of the site at 17 S
    openings = pa.table({"minocc_id": [479619], "feature_id": ["MF1"],
                         "geometry_wkb": [shapely.to_wkb(shapely.Point(lon, -17.0))]})  # fmt: skip
    from minetl.facets.executors import lookup

    run = lookup("rule", "plan_placement").fn  # through the registry, as a run calls it
    got = run(ctx(plans="plans", surface="surface", openings="openings"), {
        "sites": pa.table({"site_id": [SITE], "lon": [145.0], "lat": [-17.0], "site_key": [479619]}),
        "plans": pa.table({"site_id": [SITE], "item_id": [f"{DOC_A}/f/p1"], "payload": [json.dumps(plan)]}),
        "surface": empty, "openings": openings}).to_pylist()  # fmt: skip
    assert got[0]["placed"] and got[0]["method"] == "one_tie_and_north"
    (x, y, *_) = json.loads(got[0]["path"])[0]
    assert abs(x - 100) < 1 and abs(y) < 1


# -- the QA gates -----------------------------------------------------------------------------------------------------


QA = yaml.safe_load((CATALOG / "minetl" / "dossier.yaml").read_text())["qa"]


def test_plan_gates_grade_fit_ties_and_unplaced_share() -> None:
    rows = [{"plan_id": "p1", "placed": True, "n_ties": 1, "rms_m": None, "method": "one_tie_and_north"},
            {"plan_id": "p2", "placed": True, "n_ties": 3, "rms_m": 42.0, "method": "rigid"},
            {"plan_id": "p3", "placed": False, "n_ties": 0, "rms_m": None, "method": None, "reason": "0 usable tie(s)"},
            {"plan_id": "p4", "placed": False, "n_ties": 0, "method": "held", "reason": "held: weak chain"}]  # fmt: skip
    got = {(r["gate"], r["subject"]): r for r in qa.plan_gates(SITE, rows, QA)}
    assert got[("plan_ties", "p1")]["level"] == "warn" and "second ground tie" in got[("plan_ties", "p1")]["needs"]
    assert got[("placement_rms_m", "p2")]["level"] == "hold" and got[("plan_ties", "p2")]["level"] == "pass"
    assert got[("plan_held", "p4")]["level"] == "pass" and "weak chain" in got[("plan_held", "p4")]["detail"]
    assert got[("unplaced_share", "site")]["value"] == pytest.approx(1 / 3, abs=1e-3)  # the held plan is aside
    loose = qa.thresholds({"qa": QA}, {"placement_rms_m": {"hold": 50}})  # a site's file overrides one key
    assert {r["level"] for r in qa.plan_gates(SITE, rows[1:2], loose) if r["gate"] == "placement_rms_m"} == {"warn"}


def test_every_working_is_drawn_once() -> None:
    el = {"kind": "shaft", "name": "Main shaft", "level": None, "x": 0.0, "y": 0.0, "z": 0.0}
    assert {
        r["level"]
        for r in qa.drawn_once(SITE, [{**el, "id": "a"}, {**el, "id": "b", "name": "Air shaft"}], QA["drawn_once"])
    } == {"pass"}
    same_id = qa.drawn_once(SITE, [{**el, "id": "a"}, {**el, "id": "a", "x": 50.0}], QA["drawn_once"])
    assert [r["subject"] for r in same_id if r["level"] == "hold"] == ["a"]
    stacked = qa.drawn_once(SITE, [{**el, "id": "a"}, {**el, "id": "b", "x": 3.0, "z": -60.0}], QA["drawn_once"])
    assert [(r["subject"], r["level"]) for r in stacked] == [("a|b", "hold")]  # the copy stacked below in another frame
    levels = [
        {**el, "kind": "drive", "name": "North drive", "level": lv, "id": lv, "z": z}
        for lv, z in (("100", -30.0), ("200", -60.0))
    ]
    assert {r["level"] for r in qa.drawn_once(SITE, levels, QA["drawn_once"])} == {"pass"}  # one name on two levels


def test_sections_must_be_present_and_non_empty() -> None:
    doc = {
        "sections": [
            {"type": "documents", "title": "D", "items": [{"x": 1}]},
            {"type": "history", "title": "H", "paragraphs": []},
        ]
    }
    got = {
        (r["subject"], r["level"])
        for r in qa.section_gates(SITE, doc, {"required": ["documents", "workings"], "level": "warn"})
    }
    assert got == {("workings", "warn"), ("history", "warn")}
    assert qa.section_gates(SITE, None, {})[0]["level"] == "hold"


def test_published_wording_never_implies_entry_and_gives_no_directions() -> None:
    notice = "Nothing here says a site is safe, open or legal to enter."
    doc = {"sections": [
        {"type": "openings", "notice": notice, "portals": [{"state": "The adit is not safe to enter and was sealed."}]},
        {"type": "history", "paragraphs": [{"text": "Miners said the main drive can still be entered; turn left at the dam."}]},
    ]}  # fmt: skip
    rows = qa.safety_gates(SITE, doc, QA["safety"])
    assert {r["subject"].split("#")[1].split("@")[0] for r in rows} == {"can_enter", "directions"}
    assert all(r["level"] == "hold" and r["subject"].startswith("history.") for r in rows)
    assert qa.safety_gates(SITE, {"sections": doc["sections"][:1]}, QA["safety"])[0]["level"] == "pass"
    assert qa.held_sites(pa.Table.from_pylist(rows)) == {SITE: [rows[0]["needs"], rows[1]["needs"]]}


def test_a_position_from_a_town_is_not_a_direction_but_a_route_is() -> None:
    def held(text: str) -> bool:
        doc = {"sections": [{"type": "access", "facts": [{"value": text}]}]}
        return qa.safety_gates(SITE, doc, QA["safety"])[0]["level"] == "hold"

    assert not held("SITE_LOCALITY: 9KM SE OF CHILLAGOE, 120KM WEST OF CAIRNS.")
    assert not held("One of several mines about 7 km south-east of Chillagoe.")
    assert all(held(t) for t in ("Head north from the gate.", "It lies 5 km along the track.", "Turn left at the dam.",
                                 "Park at the old yards."))  # fmt: skip


# -- the handler: fetch index and publishing --------------------------------------------------------------------------


def test_a_file_the_triage_no_longer_keeps_leaves_the_fetch_index() -> None:
    import types

    from minetl.core.arrow import parquet_bytes, read_parquet_bytes
    from minetl.core.ids import Urn
    from minetl.core.paths import DERIVED
    from minetl.requests.handlers.dossier_build import FETCH_INDEX, FETCH_SCHEMA, DossierBuildHandler
    from minetl.requests.model import RequestSpec

    site, other = "AMA-AV7MT7WMSC", "AMA-ALYKCK5LQU"
    row = {c: "" for c in FETCH_SCHEMA.names} | {"bytes": 1, "pages": 1, "sha256": "ab"}
    old = [row | {"site_id": site, "file_urn": f"{DOC_A}/f"}, row | {"site_id": site, "file_urn": f"{DOC_B}/f"},
           row | {"site_id": other, "file_urn": f"{DOC_B}/f"}]  # fmt: skip
    store: dict[str, bytes] = {FETCH_INDEX: parquet_bytes(pa.Table.from_pylist(old, schema=FETCH_SCHEMA), {})}
    objects = types.SimpleNamespace(get=store.get, put=lambda p, b, **_: store.update({p: b}))
    triage = pa.table({"site_id": [site], "item_id": [DOC_A], "kept": [True], "wanted_files": [[f"{DOC_A}/f"]]})
    handler = DossierBuildHandler(None, {"stages": []}, read_derived=lambda *_: triage, page_count=lambda _: 1)
    spec = RequestSpec(kind="dossier.build", targets=(Urn.parse("urn:minetl:site:av7mt7wmsc"),))
    handler._fetch(spec, types.SimpleNamespace(objects={DERIVED: objects}), {"from": "t"})  # pyright: ignore[reportPrivateUsage, reportArgumentType]
    kept = {(r["site_id"], r["file_urn"]) for r in read_parquet_bytes(store[FETCH_INDEX]).to_pylist()}
    assert kept == {(site, f"{DOC_A}/f"), (other, f"{DOC_B}/f")}


def test_a_site_the_gates_hold_is_not_published() -> None:
    from minetl.core.ids import Urn
    from minetl.requests.handlers.dossier_build import DossierBuildHandler
    from minetl.requests.model import RequestSpec

    a, b = "AMA-AV7MT7WMSC", "AMA-ALYKCK5LQU"
    tables = {"dossier/site_dossier": pa.table({"site_id": [a, b], "document": ["{}", "{}"]}),
              "dossier/qa": pa.table({"site_id": [b], "level": ["hold"], "needs": ["reword"], "gate": ["safety"], "detail": [""]})}  # fmt: skip
    written: dict[str, bytes] = {}
    handler = DossierBuildHandler(None, {"stages": []}, read_derived=lambda f, _: tables[f], page_count=lambda _: 1,
                                  write_root=lambda p, d: written.update({p: d}))  # fmt: skip
    spec = RequestSpec(
        kind="dossier.build", targets=(Urn.parse("urn:minetl:site:av7mt7wmsc"), Urn.parse("urn:minetl:site:alykck5lqu"))
    )
    handler._results(spec, {"from": "dossier/site_dossier", "table": "t", "hold": "dossier/qa"})  # pyright: ignore[reportPrivateUsage]
    from minetl.core.arrow import read_parquet_bytes

    assert read_parquet_bytes(written["t.parquet"])["site_id"].to_pylist() == [a]


# -- after the push: one manifest a table ------------------------------------------------------------------------------


def test_every_pushed_table_has_a_manifest_of_this_request(tmp_path: Path) -> None:
    import pyarrow.parquet as pq

    from minetl.core.ids import Urn
    from minetl.jobs.dossier import missing_manifests
    from minetl.publish.layout import result_table_file
    from minetl.publish.results import push_result

    class Hub:
        def __init__(self) -> None:
            self.files: dict[str, bytes] = {}

        def list_under(self, repo: str, prefix: str) -> set[str]:
            return {p for p in self.files if p.startswith(prefix)}

        def read(self, repo: str, path: str) -> bytes:
            return self.files[path]

        def add(self, repo: str, files: dict[str, bytes], message: str) -> None:
            self.files.update(files)

    tables = ["urn:minetl:table:derived/dossier/site-dossier", "urn:minetl:table:derived/terrain/site-scene-enhanced"]
    for t in tables:
        f = tmp_path / result_table_file(Urn.parse(t))
        f.parent.mkdir(parents=True)
        pq.write_table(pa.table({"site_id": ["AMA-A"]}), f)  # pyright: ignore[reportUnknownMemberType]
    hub, req = Hub(), "urn:minetl:request:r1"
    for t, facet in zip(tables, ("dossier/site_dossier", "terrain/site_scene_enhanced"), strict=True):
        push_result(hub, "repo", root=tmp_path, table=t, request=req, facet=facet)
    assert missing_manifests(hub, "repo", Urn.parse(req), tables) == []  # the second push kept the first's manifest
    lost = {p: d for p, d in hub.files.items() if "site-dossier" not in p or not p.startswith("results/manifests/")}
    hub.files = lost
    assert missing_manifests(hub, "repo", Urn.parse(req), tables) == [tables[0]]


# -- the runner: one a root, and the items it exports ------------------------------------------------------------------


def test_one_runner_a_root(tmp_path: Path) -> None:
    from minetl.core.errors import MinetlError
    from minetl.jobs.dossier import runner_lock

    with runner_lock(tmp_path), pytest.raises(MinetlError, match="another dossier runner"), runner_lock(tmp_path):
        pass
    with runner_lock(tmp_path):  # released
        pass


def test_items_are_this_requests_pending_ones_and_answers_are_validated(tmp_path: Path) -> None:
    from minetl.core.ids import Urn
    from minetl.jobs.dossier import Workflow, prompt_versions
    from minetl.requests.model import Request, RequestSpec, State
    from minetl.services.claude import SessionAdapter

    ai = SessionAdapter(tmp_path)
    triage = prompt_versions(CATALOG)["document_triage"]
    schema = {"type": "object", "required": ["notes"], "properties": {"notes": {"type": "string", "maxLength": 5}}}

    def asked(subject: str, version: str, text: str) -> AiRequest:
        return AiRequest(
            subject=subject,
            input_hash=text,
            prompt_version=version,
            system="s",
            input=json.dumps({"q": text}),
            output_schema=schema,
        )

    mine = asked("urn:minetl:site:aaaaaaaaaa", triage, "mine")
    stale = [
        asked("urn:minetl:site:aaaaaaaaaa", "document_triage-0", "old"),
        asked("urn:minetl:site:bbbbbbbbbb", triage, "other"),
    ]
    ai.submit([*stale, mine])
    spec = RequestSpec(kind="dossier.build", targets=(Urn.parse("urn:minetl:site:aaaaaaaaaa"),))
    request = Request.new(spec, "1", None, datetime(2026, 12, 22, tzinfo=UTC)).model_copy(update={"state": State.HELD})

    class Engine:
        def get(self, urn: Urn) -> Request:
            return request

    flow = Workflow(tmp_path, CATALOG, Engine(), ai)  # pyright: ignore[reportArgumentType]
    flow._save({"requests": [str(request.urn)], "pending": {str(request.urn): [r.custom_id for r in (*stale, mine)]}})  # pyright: ignore[reportPrivateUsage]
    items = flow.export(tmp_path / "out", kinds=["triage"])
    assert [i.custom_id for i in items] == [mine.custom_id]  # not another site's, not an old prompt version's
    folder = tmp_path / "out" / "document_triage" / "AMA-AAAAAAAAAA" / mine.custom_id
    assert json.loads((folder / "input.json").read_text()) == {"q": "mine"}
    (folder / "answer.json").write_text(json.dumps({"notes": "far too long"}))
    (folder / "model.txt").write_text("claude-sonnet-5-5")
    bad = tmp_path / "out" / "x" / "r-unknown"
    bad.mkdir(parents=True)
    (bad / "answer.json").write_text("{}")
    got, report = flow.answer(tmp_path / "out", resume=False)
    assert (got.added, len(got.invalid), report) == (1, 1, None)
    line = json.loads(ai.responses_path.read_text())
    assert line["custom_id"] == mine.custom_id and json.loads(line["result"]["message"]["content"][0]["text"]) == {
        "notes": "far…"
    }
    assert ai.submit([mine]).answers[mine.custom_id].output == {
        "notes": "far…"
    }  # the runner accepts what the CLI collected
    again, _ = flow.answer(tmp_path / "out", resume=False)
    assert (again.added, again.already) == (0, 1)


# -- the fetch stage: order, and progress kept -------------------------------------------------------------------------


def test_fetch_goes_in_rank_order_drawings_first_and_keeps_progress_when_interrupted() -> None:
    import types

    from minetl.core.arrow import parquet_bytes, read_parquet_bytes
    from minetl.core.ids import Urn
    from minetl.core.paths import DERIVED, OPS, SOURCES, source_table
    from minetl.requests.handlers.dossier_build import FETCH_INDEX, DossierBuildHandler
    from minetl.requests.model import RequestSpec

    first, second = "AMA-ZZZZZZZZZZ", "AMA-AAAAAAAAAA"  # rank order is the request's order, not the ids'
    doc = {s: f"urn:minetl:document:au/qld/gsq-reports/cr00000{i}" for i, s in enumerate((first, second))}
    names = ["Annual report"] * 9 + ["Figure 5: longitudinal projection", "Geology plan"]
    files = {s: [(f"{doc[s]}/f{i:02d}", name) for i, name in enumerate(names)] for s in doc}
    catalogue = pa.table({"urn": [u for s in doc for u, _ in files[s]], "name": [n for s in doc for _, n in files[s]]})

    def store(data: dict[str, bytes]) -> Any:
        def put(path: str, body: bytes, **_: object) -> None:
            data[path] = body

        return types.SimpleNamespace(get=data.get, put=put)

    derived: dict[str, bytes] = {}
    record = json.dumps({"sha256": "ab", "media_type": "image/tiff", "bytes": 1}).encode()
    asked: list[str] = []

    class Stop(Exception):
        pass

    def submit(spec: RequestSpec) -> Any:
        if len(asked) == 15:
            raise Stop
        asked.append(str(spec.targets[0]))
        return types.SimpleNamespace(state=types.SimpleNamespace(value="succeeded"))

    def recorded(_: str) -> bytes:
        return record

    def pointer(_: str) -> Any:
        return types.SimpleNamespace(bucket="b", path="p")

    def body(_: str) -> bytes:
        return b"x"

    def bucket(_: str) -> Any:
        return types.SimpleNamespace(get=body)

    ctx: Any = types.SimpleNamespace(
        submit=submit,
        objects={DERIVED: store(derived), OPS: types.SimpleNamespace(get=recorded),
                 SOURCES: store({source_table("au_qld_gsq_reports", "document_files"): parquet_bytes(catalogue, {})})},
        artifacts=types.SimpleNamespace(pointer=pointer, bucket=bucket),
    )  # fmt: skip
    triage = pa.table({"site_id": [second, first], "item_id": [doc[second], doc[first]], "kept": [True, True],
                       "wanted_files": [[u for u, _ in files[s]] for s in (second, first)]})  # fmt: skip

    def read(_: str, __: object) -> pa.Table:
        return triage

    def pages(_: bytes) -> int:
        return 1

    handler = DossierBuildHandler(None, {"stages": []}, read_derived=read, page_count=pages)
    spec = RequestSpec(
        kind="dossier.build", targets=(Urn.parse("urn:minetl:site:zzzzzzzzzz"), Urn.parse("urn:minetl:site:aaaaaaaaaa"))
    )
    how = {"from": "t", "max_files": 20, "first": ["PLAN", "PROJECTION"]}
    with pytest.raises(Stop):
        handler._fetch(spec, ctx, how)  # pyright: ignore[reportPrivateUsage]

    reports = [f"f{i:02d}" for i in range(9)]
    assert [u.rsplit("/", 1)[-1] for u in asked[:11]] == ["f09", "f10", *reports]
    assert all(u.startswith(doc[first]) for u in asked[:11]) and all(u.startswith(doc[second]) for u in asked[11:])
    assert read_parquet_bytes(derived[FETCH_INDEX]).num_rows == 10  # written during the stage, before it ended


# -- a chunked run: one request a few sites, in rank order -------------------------------------------------------------


def test_a_chunked_run_covers_every_request_and_answers_go_in_while_it_runs(tmp_path: Path) -> None:
    from minetl.core.errors import HeldError, MinetlError
    from minetl.core.ids import from_urn
    from minetl.jobs.dossier import KIND, Workflow, prompt_versions, runner_lock
    from minetl.jobs.wiring import wire
    from minetl.requests.ports import Context, Estimate, HandlerResult
    from minetl.services.claude import SessionAdapter

    ai = SessionAdapter(tmp_path)
    version = prompt_versions(CATALOG)["document_triage"]
    ran: list[list[str]] = []

    class Asks:
        kind, version = KIND, "1"

        def validate(self, spec: Any) -> None: ...

        def estimate(self, spec: Any, ctx: Context) -> Estimate:
            return Estimate()

        def run(self, spec: Any, ctx: Context) -> HandlerResult:
            ran.append([from_urn(t).machine_id for t in spec.targets])
            got = ai.submit([AiRequest(subject=str(t), input_hash=str(t), prompt_version=version, system="s", input="{}",
                                       output_schema={"type": "object"}) for t in spec.targets])  # fmt: skip
            if got.pending.custom_ids:
                raise HeldError("items", reason="awaiting_model")
            return HandlerResult()

    class Pushes:
        def __init__(self) -> None:
            self.sites: list[list[str]] = []

        def push(self, request: Any, sites: Any) -> dict[str, Any]:
            self.sites.append(list(sites))
            return {"figures": 0, "unresolved": [], "manifests_missing": []}

    engine = wire(root=tmp_path, catalog=CATALOG, ai=ai, trace=False).engine
    engine.handlers._handlers[KIND] = Asks()  # pyright: ignore[reportPrivateUsage, reportArgumentType]
    pusher, log = Pushes(), list[str]()
    flow = Workflow(tmp_path, CATALOG, engine, ai, pusher, log.append)
    sites = flow.listed()[:3]
    with pytest.raises(MinetlError, match="--chunk"):
        flow.run(chunk=2)

    report = flow.run(sites, chunk=2)
    assert ran == [sites[:2], sites[2:]] and len(flow.state()["requests"]) == 2
    assert report.state == "held" and [p.state for p in report.parts] == ["held", "held"]
    assert [x for x in report.lines() if x.startswith("chunk ")] == ["chunk 1 of 2", "chunk 2 of 2"]
    assert len(log) == 2 and flow.report().pending == report.pending

    out = tmp_path / "out"
    items = flow.export(out)
    assert sorted(i.site_id for i in items) == sorted(sites)
    for item in items:
        (out / item.kind / item.site_id / item.custom_id / "answer.json").write_text("{}")
    with runner_lock(tmp_path):  # a run is fetching later chunks
        got, resumed = flow.answer(out)
    assert got.added == 3 and resumed is None and "not resumed" in got.lines()[-1]

    done = flow.run()
    assert done.state == "succeeded" and done.ok and pusher.sites == [sites[:2], sites[2:]]
    flow.run()
    assert len(pusher.sites) == 2  # each request is pushed once


def test_a_document_two_sites_keep_is_matched_to_the_asking_sites_files_only() -> None:
    """The fetch index holds a file once per site that keeps its document: every model item matching fetched files
    (or the survey's pages of them) names the site, so the question does not grow as other sites are indexed."""
    per_site = {"fetched", "figures", "survey"}
    seen = 0
    for path in sorted((CATALOG / "minetl" / "facets" / "dossier").glob("*.yaml")):
        spec = yaml.safe_load(path.read_text())
        for ex in spec.get("executors") or []:
            params = ex.get("params") or {}
            uses = [*(params.get("context") or {}).values(), params.get("attachments") or {}]
            uses += [u["pages_from"] for u in uses if isinstance(u, dict) and "pages_from" in u]
            for use in uses:
                if isinstance(use, dict) and use.get("binding") in per_site and "match" in use:
                    seen += 1
                    assert "site_id" in use["match"], f"{path.name}: {use['binding']} matched by {use['match']}"
    assert seen >= 6
