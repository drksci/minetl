"""The CocoIndex app and the run around it: memoisation, determinism, ledger, stale data."""

from __future__ import annotations

import io
import json
import shutil
import zipfile

import pytest

from ama.stage import app, ledger as ledger_mod, manifest_reader, relate
from stage_fixtures import make_ctx, point, put_original, put_service, rec, table_entry, write_manifest


def snapshot(root) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def world(tmp_path):
    ctx = make_ctx(tmp_path)
    sites = [
        rec(str(i), {"CODE": f"S{i:04d}", "NAME": f"m{i}", "DEPTH": i % 9}, point(149 + i / 100, -35))
        for i in range(1, 80)
    ]
    works = [rec(str(i), {"SITE": f"S{i % 60 + 1:04d}", "KIND": "shaft"}) for i in range(1, 200)]
    h1, h2 = put_service(ctx, "prod", "sites", sites), put_service(ctx, "prod", "works", works)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("data/refs.csv", "REF,TITLE\n" + "\n".join(f"{i},title {i}" for i in range(30)) + "\n")
        zf.writestr("readme.pdf", "%PDF")
    h3 = put_original(ctx, "prod", buf.getvalue(), "zip")
    write_manifest(
        ctx,
        "prod",
        {
            "sites": table_entry(
                [h1],
                79,
                [("CODE", "esriFieldTypeString"), ("NAME", "esriFieldTypeString"), ("DEPTH", "esriFieldTypeInteger")],
                crs=4283,
            ),
            "works": table_entry([h2], 199),
        },
        originals=[{"sha256": h3, "ext": "zip", "bytes": len(buf.getvalue()), "name": "pack.zip"}],
        excluded={"7": "group layer"},
    )
    return ctx


def test_run_stages_profiles_relates_and_balances(tmp_path):
    ctx = world(tmp_path)
    report = app.run(ctx, db_path=tmp_path / "db")
    assert report["problems"] == [] and report["components"] == {"units": 3, "staged": 3, "unchanged": 0, "errors": 0}
    sm = json.loads((ctx.out_dir("stage") / "prod.json").read_text())
    assert set(sm["tables"]) == {"sites", "works", "data/refs.csv"}
    assert sm["tables"]["sites"]["rows"] == 79 and sm["tables"]["data/refs.csv"]["rows"] == 30
    assert sm["skipped_members"] == [
        {"unit": sm["skipped_members"][0]["unit"], "member": "readme.pdf", "reason": "no extractor for .pdf"}
    ]
    assert sm["excluded"] == {"7": "group layer"}
    assert all("value" not in str(c) for t in sm["tables"].values() for c in t["columns"])  # counts only in git
    led = json.loads((ctx.out_dir("ledger") / "prod.json").read_text())
    assert led["problems"] == [] and led["totals"]["rows_by_stage"] == {
        "discovered": 308,
        "fetched": 308,
        "persisted": 308,
        "staged": 308,
    }
    assert led["excluded"] == {"7": "group layer"}
    rel = json.loads((ctx.out_dir("relations") / "prod.json").read_text())
    assert any(m["child"]["table"] == "works" and m["parent"]["table"] == "sites" for m in rel["measured"])
    prof = json.loads(ctx.store.read("ama://profile/prod/sites.json"))
    assert prof["rows"] == 79 and prof["geometry"]["types"] == ["Point"]


def test_a_second_run_does_no_work(tmp_path):
    ctx = world(tmp_path)
    app.run(ctx, db_path=tmp_path / "db")
    before = snapshot(tmp_path)
    mtimes = {
        p: p.stat().st_mtime_ns
        for p in tmp_path.rglob("*")
        if p.is_file() and "db" not in p.relative_to(tmp_path).parts[:1]
    }
    report = app.run(ctx, db_path=tmp_path / "db")
    assert report["components"] == {"units": 3, "staged": 0, "unchanged": 3, "errors": 0}
    p = report["products"]["prod"]
    assert (p["stage_manifest_changed"], p["relations_rewritten"], p["ledger_changed"]) == (False, False, False)
    assert {k: v for k, v in snapshot(tmp_path).items() if not k.startswith("db/")} == {
        k: v for k, v in before.items() if not k.startswith("db/")
    }
    assert all(p.stat().st_mtime_ns == t for p, t in mtimes.items())  # nothing was rewritten


def test_a_cold_rebuild_gives_identical_bytes(tmp_path):
    ctx = world(tmp_path)
    app.run(ctx, db_path=tmp_path / "db1")
    first = {k: v for k, v in snapshot(tmp_path).items() if not k.startswith("db")}
    for d in ("stage", "profile", "manifests/stage", "manifests/ledger", "manifests/relations"):
        shutil.rmtree(tmp_path / d)
    report = app.run(ctx, db_path=tmp_path / "db2")  # empty CocoIndex state, empty outputs
    assert report["components"]["staged"] == 3
    assert {k: v for k, v in snapshot(tmp_path).items() if not k.startswith("db")} == first


def test_changed_evidence_restages_only_that_object_and_removes_stale_files(tmp_path):
    ctx = world(tmp_path)
    app.run(ctx, db_path=tmp_path / "db")
    m = json.loads((ctx.products_dir() / "prod.json").read_text())
    new = put_service(
        ctx, "prod", "works", [rec(str(i), {"SITE": f"S{i % 60 + 1:04d}", "KIND": "adit"}) for i in range(1, 150)]
    )
    m["tables"]["works"] = table_entry([new], 149)
    del m["tables"]["sites"]  # a table that disappears from the manifest
    (ctx.products_dir() / "prod.json").write_text(json.dumps(m))
    report = app.run(ctx, db_path=tmp_path / "db")
    assert report["components"]["staged"] == 1 and report["components"]["unchanged"] == 1
    assert report["products"]["prod"]["stale_files_removed"] >= 3
    assert not ctx.store.exists("ama://stage/prod/sites/part-0000.parquet") and not ctx.store.exists(
        "ama://profile/prod/sites.json"
    )


def test_stage_version_and_declared_fields_are_part_of_the_memo_key(tmp_path):
    ctx = world(tmp_path)
    app.run(ctx, db_path=tmp_path / "db")
    m = json.loads((ctx.products_dir() / "prod.json").read_text())
    m["tables"]["sites"]["fields"][2]["type"] = "esriFieldTypeString"  # a declared type changed, the object did not
    (ctx.products_dir() / "prod.json").write_text(json.dumps(m))
    assert app.run(ctx, db_path=tmp_path / "db")["components"]["staged"] == 1


def test_missing_evidence_fails_the_ledger_but_other_tables_still_stage(tmp_path):
    ctx = world(tmp_path)
    m = json.loads((ctx.products_dir() / "prod.json").read_text())
    m["tables"]["ghost"] = table_entry(["0" * 64], 12)
    (ctx.products_dir() / "prod.json").write_text(json.dumps(m))
    report = app.run(ctx, db_path=tmp_path / "db")
    assert report["components"]["errors"] == 1 and report["components"]["staged"] == 3
    assert any("ghost" in p and "12 rows unaccounted" in p for p in report["problems"])


def test_ledger_fails_when_a_row_goes_missing_after_staging(tmp_path):
    ctx = world(tmp_path)
    app.run(ctx, db_path=tmp_path / "db")
    assert ledger_mod.check(json.loads((ctx.out_dir("ledger") / "prod.json").read_text())) == []
    # lose a staged file: the ledger is rebuilt from what is there, so the imbalance shows
    (tmp_path / "stage/prod/works/part-0000.parquet").unlink()
    units = manifest_reader.units(manifest_reader.read(ctx, "prod"))
    tables, _, _ = app._load_results(ctx, "prod", units)
    expected = {
        u.table: {"discovered": u.publisher_rows, "fetched": u.rows, "reason": u.reason}
        for u in units
        if u.kind == "service"
    }
    led = ledger_mod.build(ctx, "prod", tables, expected, {})
    assert any("works: persisted 199 != staged 0" in p and "+199 rows unaccounted" in p for p in led["problems"])
    with pytest.raises(ledger_mod.LedgerError, match="does not balance"):
        ledger_mod.write(ctx, led)


def test_ledger_rows_stopped_for_a_stated_reason_balance(tmp_path):
    ctx = make_ctx(tmp_path)
    h = put_service(ctx, "p", "t", [rec(str(i), {"a": i}) for i in range(10)])
    write_manifest(
        ctx, "p", {"t": table_entry([h], 10, publisher_rows=25, partial=True)}
    )  # budget reached: 15 not fetched
    report = app.run(ctx, db_path=tmp_path / "db")
    assert report["problems"] == []
    led = json.loads((ctx.out_dir("ledger") / "p.json").read_text())
    d = led["tables"]["t"]["stages"][0]
    assert d["count"] == 25 and d["stopped"] == {"budget_reached": 15}
    # without a stated reason the same shortfall is an error
    write_manifest(ctx, "p", {"t": table_entry([h], 10, publisher_rows=25)})
    assert app.run(ctx, db_path=tmp_path / "db")["problems"]


def test_ledger_can_be_extended_by_later_stages_and_facets():
    stages = [
        ledger_mod.stage_entry("staged", 10, {"no_rule_yet": 3}),
        ledger_mod.stage_entry("mapped", 7, {"failed_check": 2}),
        ledger_mod.stage_entry("resolved", 5),
    ]
    assert ledger_mod.check_stages(stages, "t") == []
    stages[1]["count"] = 6
    assert ledger_mod.check_stages(stages, "t")
    led = {
        "tables": {
            "t": {
                "stages": [ledger_mod.stage_entry("staged", 4)],
                "facets": {
                    "depth": [
                        ledger_mod.stage_entry("eligible", 4, {"no_rule_yet": 1}),
                        ledger_mod.stage_entry("handled", 2),
                    ]
                },
            }
        }
    }
    assert any("[depth]" in p for p in ledger_mod.check(led))
    assert "made_up_reason" in str(
        ledger_mod.check_stages(
            [ledger_mod.stage_entry("a", 1, {"made_up_reason": 1}), ledger_mod.stage_entry("b", 0)], "t"
        )
    )


def test_this_app_has_its_own_state_apart_from_the_pipelines():
    from ama import config, pipeline

    assert app.DB_NAME != ".cocoindex_db" and pipeline.app is not None
    assert (config.ROOT / app.DB_NAME) != (config.ROOT / ".cocoindex_db")


def test_command_line_entry_point_on_synthetic_evidence(tmp_path):
    """`python -m ama.stage` against its own storage config and manifests directory."""
    import os
    import subprocess
    import sys

    cfg = tmp_path / "storage.yaml"
    cfg.write_text(
        'default: {base: "file://${REPO}/data"}\nlayers:\n  evidence: {base: "file://${REPO}/evidence"}\n'
        '  stage: {base: "file://${REPO}/stage"}\n  profile: {base: "file://${REPO}/profile"}\n'
    )
    from ama import store as store_mod
    from ama.stage import Context

    store = store_mod.open_store(store_mod.load_config(cfg), {"REPO": str(tmp_path)})
    ctx = Context(store, tmp_path / "manifests")
    h = put_service(ctx, "prod", "t", [rec(str(i), {"a": i, "b": f"v{i}"}, point(149, -35)) for i in range(20)])
    write_manifest(ctx, "prod", {"t": table_entry([h], 20, crs=4326)})
    env = dict(os.environ, REPO=str(tmp_path))
    args = [
        sys.executable,
        "-m",
        "ama.stage",
        "--store",
        str(cfg),
        "--manifests",
        str(tmp_path / "manifests"),
        "--db",
        str(tmp_path / "db"),
    ]
    out = subprocess.run(args + ["--product", "prod"], env=env, capture_output=True, text=True, timeout=300)
    assert out.returncode == 0, out.stderr[-500:]
    assert "units=1 staged=1 unchanged=0 errors=0" in out.stdout and "tables=1 rows_staged=20" in out.stdout
    assert (tmp_path / "manifests/stage/prod.json").exists() and (tmp_path / "stage/prod/t/part-0000.parquet").exists()
    again = subprocess.run(args, env=env, capture_output=True, text=True, timeout=300)
    assert "staged=0 unchanged=1" in again.stdout and "stage_manifest_changed=False" in again.stdout
    bad = subprocess.run(args + ["--product", "nope"], env=env, capture_output=True, text=True, timeout=300)
    assert bad.returncode != 0


def test_empty_tables_sharing_one_empty_object_are_separate_units():
    empty = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    manifest = {
        "product": "p",
        "tables": {t: {"objects": [empty], "rows": 0, "publisher_rows": 0} for t in ("202", "203", "204")},
    }
    units = manifest_reader.units(manifest)
    assert sorted(u.table for u in units) == ["202", "203", "204"] and len({u.key for u in units}) == 3
