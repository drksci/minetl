"""A group dossier: a member site's record, description and recorded openings feed every stage of its lead's dossier
(facets/dossier/members.py), and a site with no members is asked exactly as before."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import jsonschema
import pyarrow as pa
import pytest
import yaml

from minetl.facets.dossier import overrides as ov
from minetl.facets.dossier.assemble import site_dossier
from minetl.facets.dossier.members import members_of
from minetl.facets.dossier.placement import plan_placement
from minetl.facets.dossier.work_item import MEMBERS_NOTE, work_item
from minetl.facets.ports import RunContext
from minetl.facets.spec import load_facets
from minetl.services.claude import AiRequest, Answer, Answered, Pending

pytestmark = pytest.mark.fast

CATALOG = Path(__file__).resolve().parents[2] / "catalog"
LEAD, MEMBER, OTHER = "AMA-AAAAAAAAAA", "AMA-BBBBBBBBBB", "AMA-CCCCCCCCCC"
# the member about 200 m east and 200 m north of the lead
REGISTRY = pa.table({
    "site_id": [LEAD, MEMBER, OTHER], "site_key": ["1", "2", "3"], "name": ["PLUTO", "UNNAMED 2", "FAR AWAY"],
    "lon": [150.8, 150.8 + 200 / (111_320.0 * 0.9205), 151.5], "lat": [-23.0, -23.0 + 200 / 111_320.0, -23.5],
    "status": ["abandoned", "abandoned", "abandoned"], "depth_m": [None, 8.0, None],
    "description": ["pits", "main shaft 3 x 2 m, more than 8 m to water; a second shaft", "elsewhere"],
})  # fmt: skip
OPENINGS = pa.table({
    "minocc_id": ["1", "2"], "feature_type": ["pit", "shaft"], "feature_id": ["F1", "F9"], "mine_name": ["P", "U"],
    "rem_status": [None, "unrehabilitated"], "direction": [None, None],
    "geometry": ["POINT (150.8 -23.0)", f"POINT ({REGISTRY['lon'][1].as_py()} {REGISTRY['lat'][1].as_py()})"],
})  # fmt: skip
TEXT = pa.table({"SITE_NO": [1.0, 2.0], "Type of Text": ["Comments", "Comments"],
                 "TEXT": ["Shallow pits", "Main shaft more than 8 m to water"]})  # fmt: skip
TENURE = pa.table({"SITE_NO": [2.0], "TENURE": ["ML 1"]})


def ctx(ai: Any = None, **params: Any) -> RunContext:
    return RunContext(facet="dossier/t", catalog_dir=CATALOG, now=datetime(2026, 12, 22, tzinfo=UTC), ai=ai,
                      params=params)  # fmt: skip


def overrides(files: dict[str, dict[str, Any]]) -> pa.Table:
    schema = (CATALOG / "minetl" / "schemas" / "site_overrides.schema.json").read_text()
    return ov.site_overrides(ctx(files="files", schema="schema"), {
        "sites": pa.table({"site_id": [LEAD]}),
        "files": pa.table({"file": [f"{k}.yaml" for k in files], "text": [yaml.safe_dump(v) for v in files.values()]}),
        "schema": pa.table({"file": ["s.json"], "text": [schema]}),
    })  # fmt: skip


GROUP = {LEAD: {"members": [{"site_id": MEMBER, "reason": "the main shaft, 282 m away"}]}}


class Recorder:
    def __init__(self) -> None:
        self.asked: list[AiRequest] = []

    def submit(self, requests: list[AiRequest]) -> Answered:
        self.asked.extend(requests)
        out = {r.custom_id: Answer(custom_id=r.custom_id, adapter="fake", model="claude-test",
                                   output={"portals": [], "hazards": [], "reasoning_summary": ["a", "b", "c"]})
               for r in requests}  # fmt: skip
        return Answered(answers=out, pending=Pending(custom_ids=()))


def params_of(facet: str) -> dict[str, Any]:
    return dict(load_facets(CATALOG / "minetl" / "facets")[facet].executors[0].params)


def ask_openings(o: pa.Table, *, members: bool = True) -> AiRequest:
    """The recorded-openings work item of the lead, as the catalogue's facet declares it."""
    p = params_of("dossier/recorded_openings")
    if not members:
        p.pop("members")
    empty = pa.table({"site_id": pa.array([], pa.string()), "item_id": pa.array([], pa.string()),
                      "payload": pa.array([], pa.string())})  # fmt: skip
    prompt = (CATALOG / "minetl/prompts/dossier/recorded_openings.yaml").read_text()
    ai = Recorder()
    work_item(ctx(ai, **p), {
        "sites": REGISTRY.slice(0, 1), "registry": REGISTRY,
        "prompt": pa.table({"file": ["p"], "text": [prompt]}), "digest": empty, "surface": empty,
        "openings": OPENINGS, "text": TEXT, "tenure": TENURE, "overrides": o,
    })  # fmt: skip
    return ai.asked[0]


def test_a_members_record_and_openings_reach_the_work_item_tagged_with_its_id_distance_and_bearing() -> None:
    asked = ask_openings(overrides(GROUP))
    given = json.loads(asked.input)
    assert [r["feature_id"] for r in given["record_openings"]] == ["F1"]  # the lead's own, untagged
    (member,) = given["members"]
    assert member["member_site_id"] == MEMBER and member["site"]["name"] == "UNNAMED 2"
    assert member["distance_m"] == pytest.approx(282.8, abs=1.5) and member["bearing_deg"] == pytest.approx(45, abs=1)
    assert member["reason"] == "the main shaft, 282 m away"
    (opening,) = member["record_openings"]
    assert (
        opening["feature_id"] == "F9"
        and opening["member_site_id"] == MEMBER
        and opening["bearing_deg"] == member["bearing_deg"]
    )
    assert member["record_text"][0]["TEXT"] == "Main shaft more than 8 m to water"
    assert member["record_tenure"][0]["member_site_id"] == MEMBER
    assert MEMBERS_NOTE.strip() in asked.system and "`portals, hazards`" in asked.system
    portal = asked.output_schema["properties"]["portals"]["items"]["properties"]
    assert portal["site_id"]["type"] == ["string", "null"]


def test_a_site_without_members_is_asked_exactly_as_before() -> None:
    before = ask_openings(overrides({}), members=False)  # the facet as it was, with no members param at all
    for o in (overrides({}), overrides({LEAD: {"notes": ["a note"]}}), overrides({OTHER: GROUP[LEAD]})):
        now = ask_openings(o)
        assert (now.custom_id, now.input, now.system, now.output_schema) == (
            before.custom_id, before.input, before.system, before.output_schema)  # fmt: skip
    assert (
        "members" not in json.loads(before.input)
        and "site_id" not in before.output_schema["properties"]["portals"]["items"]["properties"]
    )
    assert ask_openings(overrides(GROUP)).custom_id != before.custom_id


def test_every_stage_that_reads_a_sites_record_reads_its_members() -> None:
    facets = load_facets(CATALOG / "minetl" / "facets")
    for fid in ("surface_reading", "recorded_openings", "workings_synthesis", "history", "access_assessment",
                "plan_digitise"):  # fmt: skip
        p = facets[f"dossier/{fid}"].executors[0].params
        record = sorted(k for k in p["context"] if k.startswith("record_"))
        assert sorted(p["members"]["contexts"]) == record, fid
    assert facets["dossier/plan_placement"].executors[0].params["registry"] == "registry"
    assert facets["dossier/site_dossier"].executors[0].params["group"] == {
        "overrides": "overrides",
        "registry": "registry",
    }


def test_a_plan_ties_to_a_members_recorded_position_and_its_openings() -> None:
    plan = {"id": "p1", "frame": "plan", "scale": "1:1000", "confidence": 1.0,
            "ties": [{"plan": [0, 0], "ref": "site_point"}, {"plan": [282.8, 0], "ref": f"site_point:{MEMBER}"},
                     {"plan": [282.8, 0], "ref": "opening:F9"}],
            "elements": [{"id": "shaft", "kind": "shaft", "path": [[282.8, 0, 0]], "confidence": 1.0}]}  # fmt: skip
    plans = pa.table({"site_id": [LEAD], "item_id": ["doc/f/p1"], "payload": [json.dumps(plan)]})
    empty = pa.table({"site_id": pa.array([], pa.string()), "payload": pa.array([], pa.string())})
    got = plan_placement(ctx(plans="plans", surface="surface", openings="openings", overrides="o", registry="r"), {
        "sites": REGISTRY.slice(0, 1), "plans": plans, "surface": empty,
        "openings": OPENINGS, "o": overrides(GROUP), "r": REGISTRY})  # fmt: skip
    (row,) = got.to_pylist()
    assert row["placed"] and row["n_ties"] == 3 and row["rms_m"] < 0.5  # turned 45 degrees onto the member


def test_the_dossier_lists_the_group_and_keeps_a_members_opening_with_its_id() -> None:
    def section(payload: dict[str, Any]) -> pa.Table:
        return pa.table({"site_id": [LEAD], "item_id": ["site"], "payload": [json.dumps(payload)],
                         "basis": ["model:claude-test"], "review_state": ["proposed"]})  # fmt: skip

    empty = pa.table({"site_id": pa.array([], pa.string())})
    portal = {"kind": "shaft", "name": "Main shaft", "matches": "opening:F9", "state": "standing",
              "cites": ["opening:F9"], "site_id": MEMBER}  # fmt: skip
    element = {"id": "shaft-main", "kind": "shaft", "x": 200.0, "y": 200.0, "depth_m": 8,
               "basis": {"position": "recorded"}, "confidence": 0.7, "evidence": [{"note": "opening:F9"}],
               "site_id": MEMBER}  # fmt: skip
    sections = {k: k for k in ("candidates", "fetched", "figures", "triage", "digest", "plans", "surface", "workings",
                               "history", "openings")}  # fmt: skip
    tables = {k: empty for k in sections}
    tables["openings"] = section({"portals": [portal], "hazards": []})
    tables["workings"] = section({"summary": "s", "conflicts": [], "elements": [element]})
    lead = REGISTRY.slice(0, 1)
    out = site_dossier(ctx(sections=sections, record=[], notice="n", group={"overrides": "o", "registry": "r"}),
                       {"sites": lead, **tables, "o": overrides(GROUP), "r": REGISTRY}).to_pylist()  # fmt: skip
    doc = json.loads(out[0]["document"])
    jsonschema.validate(doc, json.loads((CATALOG / "minetl" / "schemas" / "site_dossier.schema.json").read_text()))
    assert [(g["site_id"], g["role"]) for g in doc["group"]] == [(LEAD, "lead"), (MEMBER, "member")]
    assert doc["group"][1]["name"] == "UNNAMED 2" and doc["group"][1]["reason"].startswith("the main shaft")
    by_type = {s["type"]: s for s in doc["sections"]}
    assert by_type["openings"]["portals"][0]["site_id"] == MEMBER
    assert by_type["workings"]["elements"][0]["site_id"] == MEMBER
    plain = site_dossier(ctx(sections=sections, record=[], notice="n", group={"overrides": "o", "registry": "r"}),
                         {"sites": lead, **tables, "o": overrides({}), "r": REGISTRY}).to_pylist()  # fmt: skip
    assert "group" not in json.loads(plain[0]["document"])


def test_members_are_read_from_the_registry_relative_to_the_lead() -> None:
    lead = {LEAD: REGISTRY.to_pylist()[0]}
    (m,) = members_of(overrides(GROUP), REGISTRY, lead)[LEAD]
    assert m.east_m == pytest.approx(200, abs=1) and m.north_m == pytest.approx(200, abs=0.5)
    assert members_of(overrides({}), REGISTRY, lead) == {}


def test_the_dossier_document_names_a_working_and_its_sheet_once() -> None:
    element = {"id": "level-1", "kind": "level", "name": "1 Level (1/LEVEL)", "basis": {}, "confidence": 0.7}
    sheets = json.dumps([{"id": "s1", "title": "1 Level (1/LEVEL)"}])
    empty = pa.table({"site_id": pa.array([], pa.string())})
    names = ("candidates", "fetched", "figures", "triage", "digest", "plans", "surface", "workings", "history",
             "openings")  # fmt: skip
    tables = {k: empty for k in names}
    tables["workings"] = pa.table({"site_id": [LEAD], "item_id": ["site"], "basis": ["model:claude-test"],
                                   "payload": [json.dumps({"elements": [element]})],
                                   "review_state": ["proposed"]})  # fmt: skip
    tables["figures"] = pa.table({"site_id": [LEAD], "figure_urn": ["f"], "sha256": ["0"], "kind": ["plan_sheets"],
                                  "destination": ["public"], "store": ["blobs:x.svg"], "caption": ["c"],
                                  "licence": ["l"], "attribution": ["a"], "sheets": [sheets]})  # fmt: skip
    out = site_dossier(ctx(sections={k: k for k in names}, record=[], notice="n"),
                       {"sites": REGISTRY.slice(0, 1), **tables}).to_pylist()  # fmt: skip
    by_type = {s["type"]: s for s in json.loads(out[0]["document"])["sections"]}
    assert by_type["workings"]["elements"][0]["name"] == "1 Level"
    assert by_type["sheets"]["items"][0]["sheets"][0]["title"] == "1 Level"
