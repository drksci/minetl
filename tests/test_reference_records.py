"""Reference records (SPEC-INGEST 13.2, contract 11; SPEC-MODEL 8): for each record of `catalog/reference/au_qld.yaml`,
the staged input rows and the expected statements and relations at the current rule versions, in
`tests/fixtures/reference/au_qld/<n>.json`. The test maps the stored rows offline and compares.

    uv run python tests/test_reference_records.py --write    # regenerate the fixtures from the local stage layer

Inputs are Queensland CC BY 4.0 data stored as text, except what must never be published: a name `party_kind_v1` reads
as a person, and Text of the kinds PERSONAL NOTES and ABORIGINAL SIGNIFICANT SITE, are replaced by "[withheld]" in the
stored input (the expected output is computed from the stored input, so the test is exact).
A record whose case no longer occurs in the staged data is listed in the fixture index as `missing`, not replaced.
"""

from __future__ import annotations

import base64
import datetime as dt
import json
import pathlib
import sys

import pyarrow as pa
import pytest
import yaml

from ama import config
from ama.model import checks, engine, mapping2, registry, statements as S
from ama.model.rules import names

REF = config.CATALOG / "reference" / "au_qld.yaml"
FIX = config.ROOT / "tests" / "fixtures" / "reference" / "au_qld"
WITHHELD = "[withheld]"
WITHHELD_TEXT_KINDS = {"PERSONAL NOTES", "ABORIGINAL SIGNIFICANT SITE"}
COAL = ("2", "101", "102", "103", "104", "105")


def key_column(product: str, table: str) -> str:
    if product == "au_qld_miningresources":
        return "site_no"
    if product == "au_qld_minocc_db":
        return "REFERENCE" if table in ("Biblio", "Company reports") else "SITE_NO"
    return {"14": "program_site_id", "62": "mine_no"}.get(
        table, "ams_id" if table in ("65", "70", "75", "85", "90", "95", "105", "110") else "objectid"
    )


def _enc(v):
    if isinstance(v, bytes):
        return {"__bytes__": base64.b64encode(v).decode()}
    if isinstance(v, dt.datetime):
        return {"__datetime__": v.isoformat()}
    if isinstance(v, dt.date):
        return {"__date__": v.isoformat()}
    return v


def _dec(v):
    if isinstance(v, dict):
        if "__bytes__" in v:
            return base64.b64decode(v["__bytes__"])
        if "__datetime__" in v:
            return dt.datetime.fromisoformat(v["__datetime__"])
        if "__date__" in v:
            return dt.date.fromisoformat(v["__date__"])
    return v


def _redact(row: dict) -> dict:
    out = dict(row)
    for col in ("Principal Holder Name", "Company Name"):
        if out.get(col) and names.party_kind(str(out[col])) in ("PERSON", "UNKNOWN"):
            out[col] = WITHHELD
    if str(out.get("Type of Text") or "").strip() in WITHHELD_TEXT_KINDS:
        out["TEXT"] = WITHHELD
    return out


def _norm_key(v) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = str(v).strip()
    return str(int(s)) if s.isdigit() else s


def summarise(mt: engine.MappedTable) -> dict:
    stm = sorted(
        (
            {
                "subject_id": r["subject_id"],
                "attribute": r["attribute"],
                "of_term": r["of_term"],
                "emit_key": r["emit_key"],
                "value_type": r["value_type"],
                "value": S.canonical_value(r["value_type"], r),
                "rank": r["rank"],
                "provenance": r["provenance"],
                "note": r["note"],
            }
            for r in mt.statements.to_pylist()
        ),
        key=lambda d: json.dumps(d, sort_keys=True),
    )
    rel = sorted(
        (
            {"relation": r["relation"], "from_id": r["from_id"], "to_id": r["to_id"], "role": r["role"]}
            for r in mt.relations.to_pylist()
        ),
        key=lambda d: json.dumps(d, sort_keys=True),
    )
    return {"statements": stm, "relations": rel}


def run_record(fx: dict, reg=None) -> dict:
    reg = reg or registry.load()
    rows = [{k: _dec(v) for k, v in r.items()} for r in fx["input"]]
    m = mapping2.load(fx["product"])
    ctx = {
        "live_sites": set(fx["context"]["live_sites"]),
        "own_sites": set(fx["context"]["own_sites"]),
        "joins": fx["context"].get("joins") or {},
    }
    mt = engine.map_table(fx["product"], fx["table_id"], pa.Table.from_pylist(rows), m, reg, ctx)
    out = summarise(mt)
    rule = fx.get("rule")
    if rule in (
        "depth_consistency_v1",
        "period_order_v1",
    ):  # checks run over the mapped statements, as the product step does
        st = mt.statements.to_pylist()
        if rule == "depth_consistency_v1":
            checks.depth_consistency_v1(st, reg.rule(rule).get("on_fail", {}))
        else:
            checks.period_order_v1(st, reg.rule(rule).get("on_fail", {}), engine._release_year(m))
        out["checked"] = sorted({(r["attribute"], r["rank"], r["reason"] or "") for r in st if r["checks_failed"]})
        out["checked"] = [list(x) for x in out["checked"]]
    return out


def write_fixtures() -> dict:
    spec = yaml.safe_load(REF.read_text())
    reg = registry.load()
    ctx = engine.queensland_context(reg)
    FIX.mkdir(parents=True, exist_ok=True)
    tables: dict[tuple, tuple] = {}
    index = []
    versions = {r["id"]: r["version"] for r in reg.rules.values()}
    for n, rec in enumerate(spec["records"], 1):
        p, table = rec["product"], str(rec["table"])
        man = engine.stage_manifest(p)
        candidates = COAL if table == "coal" else (table,)
        rows, tid = [], None
        for t in candidates:
            tid = next((x for x in man["tables"] if mapping2.table_key(x) == t), None)
            if tid is None:
                continue
            if (p, tid) not in tables:
                tables[(p, tid)] = engine.read_staged(p, tid, man).to_pylist()
            col = key_column(p, t)
            if col == "REFERENCE" and str(rec["key"]).isdigit():
                col = "SITE_NO"  # a link table's record named by its site (a site in neither release)
            rows = [
                r for r in tables[(p, tid)] if r.get(col) is not None and _norm_key(r[col]) == _norm_key(rec["key"])
            ]
            if rows:
                break
        if not rows:
            index.append({"n": n, **rec, "missing": True})
            continue
        rows = sorted((_redact(r) for r in rows), key=lambda r: str(r["_row"]))
        fx = {
            "n": n,
            **rec,
            "table_id": tid,
            "rule_versions": versions,
            "mapping_version": mapping2.load(p).version,
            "context": {
                "live_sites": sorted({k for k in [_norm_key(rec["key"])] if k in ctx.get("live_sites", set())}),
                "own_sites": sorted({k for k in [_norm_key(rec["key"])] if k in ctx.get("own_sites", set())}),
                "joins": {
                    j: {
                        k: v
                        for k, v in m.items()
                        if any(_norm_key(r.get("shaft_id") or r.get("shaftno") or "") == k for r in rows)
                    }
                    for j, m in (ctx.get("joins") or {}).items()
                }
                if table in ("44", "60")
                else {},
            },
            "input": [{k: _enc(v) for k, v in r.items()} for r in rows],
        }
        fx["expected"] = run_record(fx, reg)
        (FIX / f"{n:03d}.json").write_text(json.dumps(fx, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
        index.append({"n": n, **rec, "rows": len(rows)})
    (FIX / "index.json").write_text(json.dumps({"records": index}, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
    return {"records": len(index), "missing": sum(1 for i in index if i.get("missing"))}


FIXTURES = sorted(FIX.glob("[0-9][0-9][0-9].json")) if FIX.exists() else []


def test_every_reference_record_has_a_fixture_or_is_reported_missing():
    if not FIX.exists():
        pytest.skip("fixtures not written")
    spec = yaml.safe_load(REF.read_text())
    idx = json.loads((FIX / "index.json").read_text())["records"]
    assert len(idx) == len(spec["records"])
    assert len(FIXTURES) + sum(1 for i in idx if i.get("missing")) == len(spec["records"])


@pytest.mark.parametrize("path", FIXTURES, ids=[p.stem for p in FIXTURES])
def test_reference_record(path):
    fx = json.loads(path.read_text())
    reg = registry.load()
    for rid, v in fx["rule_versions"].items():
        if rid in reg.rules and reg.rules[rid]["version"] != v:
            pytest.fail(f"{rid} is at version {reg.rules[rid]['version']}, the fixture at {v}: regenerate it")
    assert run_record(fx, reg) == fx["expected"]


def test_albion_depth_is_deprecated_in_both_releases():
    alb = [
        json.loads(p.read_text())
        for p in FIXTURES
        if json.loads(p.read_text())["key"] == "578045"
        and json.loads(p.read_text()).get("rule") == "depth_consistency_v1"
    ]
    if not alb:
        pytest.skip("fixtures not written")
    assert len(alb) == 2 and all(
        ["depth_m", "deprecated", "check:depth_consistency_v1"] in fx["expected"]["checked"] for fx in alb
    )


def test_no_withheld_text_or_person_is_stored():
    for p in FIXTURES:
        for r in json.loads(p.read_text())["input"]:
            if str(r.get("Type of Text") or "").strip() in WITHHELD_TEXT_KINDS:
                assert r["TEXT"] == WITHHELD
            for col in ("Principal Holder Name", "Company Name"):
                if r.get(col) and r[col] != WITHHELD:
                    assert names.party_kind(r[col]) not in ("PERSON", "UNKNOWN")


if __name__ == "__main__":
    if sys.argv[1:] == ["--write"]:
        print(write_fixtures())
